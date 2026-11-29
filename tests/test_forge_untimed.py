"""Tests for bin/forge-untimed: running untimed work in a scope a quiet
hold can freeze, waiting for live holds first, and listing it. systemd
and docker are faked; nothing real is started, frozen or stopped (one
opt-in test, below, uses the real user manager)."""

import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from agent_forge import quiet, untimed
from tests.fake_untimed import FakeHost
from tests.helpers import ROOT, example, load_tool

fu = load_tool("forge-untimed")

T0 = datetime.datetime(2026, 10, 20, 9, 0, tzinfo=datetime.timezone.utc)


class Cli(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.quiet = os.path.join(tmp.name, "quiet")
        os.makedirs(self.quiet)
        self.runtime = os.path.join(tmp.name, "run")
        self.env = {"FORGE_QUIET_DIR": self.quiet, "FORGE_AGENT": "Carol",
                    "XDG_RUNTIME_DIR": self.runtime,
                    "FORGE_CONFIG": os.path.join(tmp.name, "none.json")}
        self.host = FakeHost()
        self.now = T0
        self.lines, self.printed, self.spawned = [], [], []
        self.exit = 0
        self.priority = 0

    def spawn(self, argv, env):
        self.spawned.append((argv, env))
        self.now += datetime.timedelta(minutes=3)
        return self.exit

    def run_cli(self, *argv, env=None):
        def slept(seconds):
            self.now += datetime.timedelta(seconds=seconds)
        return fu.main(list(argv), environ=self.env if env is None else env,
                       run=self.host, spawn_cmd=self.spawn,
                       clock=lambda: self.now, sleep=slept,
                       out=self.lines.append, emit=self.printed.append,
                       is_alive=lambda pid: True, nice=lambda: self.priority)

    def test_runs_the_command_in_a_scope(self):
        self.assertEqual(self.run_cli("--", "make", "gate"), 0)
        [(argv, env)] = self.spawned
        scope = "forge-untimed-Carol-make-1.scope"
        self.assertEqual(argv, [
            "systemd-run", "--user", "--scope", "--quiet", "--collect",
            "--unit=" + scope, "--slice=forge-untimed.slice",
            "--description=forge-untimed mode=freeze agent=Carol label=make",
            "--property=TimeoutStopSec=10s", "--",
            "nice", "-n", "10", "make", "gate"])
        self.assertEqual(env["FORGE_UNTIMED_SCOPE"], scope)
        self.assertEqual(env["FORGE_AGENT"], "Carol")

    def test_options(self):
        self.priority = 5
        self.assertEqual(self.run_cli("--on-hold", "finish", "--name",
                                      "the tests", "--", "make", "test"), 0)
        argv = self.spawned[0][0]
        self.assertIn("--unit=forge-untimed-Carol-the_tests-1.scope", argv)
        self.assertIn("--description=forge-untimed mode=finish agent=Carol "
                      "label=the tests", argv)
        self.assertEqual(argv[argv.index("--") + 1:],
                         ["nice", "-n", "5", "make", "test"])

    def test_already_nice_enough(self):
        self.priority = 15
        self.run_cli("--", "make")
        argv = self.spawned[0][0]
        self.assertEqual(argv[argv.index("--") + 1:], ["make"])

    def test_without_dashes_too(self):
        self.assertEqual(self.run_cli("make", "-j4"), 0)
        self.assertEqual(self.spawned[0][0][-2:], ["make", "-j4"])

    def test_the_exit_status_is_the_commands(self):
        self.exit = 3
        self.assertEqual(self.run_cli("--", "false"), 3)
        self.exit = -9
        self.assertEqual(self.run_cli("--", "killed"), 137)

    def test_a_program_that_cant_start(self):
        def spawn(argv, env):
            raise FileNotFoundError(2, "No such file", argv[0])
        got = fu.main(["--", "x"], environ=self.env, run=self.host,
                      spawn_cmd=spawn, clock=lambda: T0,
                      out=self.lines.append, nice=lambda: 0)
        self.assertEqual(got, 127)

    def test_bad_arguments_are_125(self):
        self.assertEqual(self.run_cli(), fu.FAILED)
        self.assertEqual(self.run_cli("--"), fu.FAILED)
        self.assertEqual(self.run_cli("--on-hold", "pause", "--", "x"),
                         fu.FAILED)
        self.assertEqual(self.run_cli("--bogus", "x"), fu.FAILED)
        env = dict(self.env)
        del env["FORGE_AGENT"]
        self.assertEqual(self.run_cli("--", "x", env=env), fu.FAILED)
        self.assertEqual(self.spawned, [])

    def test_waits_while_a_hold_is_live(self):
        quiet.hold(self.quiet, "Ann", 10, "timing", T0)
        self.assertEqual(self.run_cli("--", "make"), 0)
        self.assertGreaterEqual(self.now - datetime.timedelta(minutes=3),
                                T0 + datetime.timedelta(minutes=10))
        self.assertIn("forge-untimed: waiting for the quiet hold to end: "
                      "Ann until 2026-10-20T09:10:00Z: timing", self.lines)
        self.assertEqual(len(self.spawned), 1)

    def test_no_wait_starts_at_once(self):
        quiet.hold(self.quiet, "Ann", 10, "timing", T0)
        self.assertEqual(self.run_cli("--no-wait", "--", "make"), 0)
        self.assertEqual(self.now, T0 + datetime.timedelta(minutes=3))

    def test_the_agents_own_hold_doesnt_hold_her_up(self):
        quiet.hold(self.quiet, "Carol", 10, "timing", T0)
        self.run_cli("--", "make")
        self.assertEqual(self.now, T0 + datetime.timedelta(minutes=3))

    def test_without_a_user_manager_it_runs_directly(self):
        self.host.manager = "offline"
        self.assertEqual(self.run_cli("--", "make"), 0)
        argv, env = self.spawned[0]
        self.assertEqual(argv, ["nice", "-n", "10", "make"])
        self.assertNotIn("FORGE_UNTIMED_SCOPE", env)
        self.assertTrue(any("no systemd user manager" in l
                            for l in self.lines))

    def test_the_configuration_names_the_mode_and_slice(self):
        path = os.path.join(self.tmp, "config.json")
        data = example()
        data["quiet"] = {"dir": self.quiet, "untimed": {
            "default_on_hold": "stop", "slice": "widget-work.slice"}}
        with open(path, "w") as handle:
            json.dump(data, handle)
        env = dict(self.env, FORGE_CONFIG=path)
        del env["FORGE_QUIET_DIR"]
        self.run_cli("--", "make", env=env)
        argv = self.spawned[0][0]
        self.assertIn("--slice=widget-work.slice", argv)
        self.assertIn("--description=forge-untimed mode=stop agent=Carol "
                      "label=make", argv)

    def test_list(self):
        self.assertEqual(self.run_cli("list"), 0)
        self.assertEqual(self.printed, ["no untimed work"])
        self.printed.clear()
        self.exit = 2
        self.run_cli("--", "make")
        folder = untimed.runtime_dir(self.env)
        untimed.new_record(folder, "Ann", "build", "freeze", 1, T0)
        running = untimed.new_record(folder, "Bob", "tests", "finish", 1, T0)
        untimed.update_record(folder, running, state="running")
        self.host.scope("Bob", "finish", label="tests", freezer="frozen")
        self.host.scope("Dan", "stop", label="review")
        self.run_cli("list")
        text = "\n".join(self.printed)
        self.assertRegex(text, r"forge-untimed-Carol-make-1.scope +Carol +"
                               r"make +freeze +ended \(exit 2\)")
        self.assertRegex(text, r"forge-untimed-Ann-build-1.scope +Ann +build"
                               r" +freeze +waiting")
        self.assertRegex(text, r"Bob +tests +finish +frozen")
        self.assertRegex(text, r"forge-untimed-Dan-review-1.scope +Dan +"
                               r"review +stop +running")


def user_manager():
    if os.environ.get("FORGE_UNTIMED_REAL_TEST") != "1":
        return False
    if not shutil.which("systemd-run"):
        return False
    got = subprocess.run(["systemctl", "--user", "is-system-running"],
                         capture_output=True, text=True)
    return got.stdout.strip() in fu.MANAGER_UP


@unittest.skipUnless(user_manager(), "opt-in (FORGE_UNTIMED_REAL_TEST=1) "
                     "and needs a systemd user manager")
class RealScope(unittest.TestCase):
    """The design's one real test, on a slice of its own so that it
    touches no other scope on the host: a busy loop under forge-untimed
    is frozen by a hold and runs again when it is released."""

    def test_a_hold_freezes_a_busy_loop(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = os.path.join(tmp.name, "quiet")
        os.makedirs(folder)
        slice_ = "forge-untimed-test-%d.slice" % os.getpid()
        path = os.path.join(tmp.name, "config.json")
        data = example()
        data["quiet"] = {"dir": folder, "untimed": {
            "enabled": True, "slice": slice_}}
        with open(path, "w") as handle:
            json.dump(data, handle)
        env = dict(os.environ, FORGE_CONFIG=path, FORGE_AGENT="Tester",
                   XDG_RUNTIME_DIR=os.path.join(tmp.name, "run"))
        env.pop("FORGE_QUIET_DIR", None)
        loop = subprocess.Popen(
            [sys.executable, str(ROOT / "bin" / "forge-untimed"), "--name",
             "busy", "--", sys.executable, "-c", "while True: pass"],
            env=env)
        self.addCleanup(loop.kill)
        scope = "forge-untimed-Tester-busy-1.scope"
        self.addCleanup(subprocess.run, ["systemctl", "--user", "stop",
                                         scope], capture_output=True)

        def show(prop):
            return subprocess.run(
                ["systemctl", "--user", "show", "-p", prop, "--value",
                 scope], capture_output=True, text=True).stdout.strip()
        for _ in range(50):
            if show("ActiveState") == "active":
                break
            time.sleep(0.1)
        quiet_tool = [sys.executable, str(ROOT / "bin" / "forge-quiet")]
        hold_env = dict(env, FORGE_AGENT="Holder")
        subprocess.run(quiet_tool + ["hold", "5", "real test"], env=hold_env,
                       check=True, capture_output=True)
        self.addCleanup(subprocess.run, quiet_tool + ["release"],
                        env=hold_env, capture_output=True)
        self.assertEqual(show("FreezerState"), "frozen")
        before = show("CPUUsageNSec")
        time.sleep(1)
        if before.isdigit():
            self.assertEqual(show("CPUUsageNSec"), before)
        subprocess.run(quiet_tool + ["release"], env=hold_env, check=True,
                       capture_output=True)
        self.assertEqual(show("FreezerState"), "running")


if __name__ == "__main__":
    unittest.main()
