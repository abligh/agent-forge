"""Tests for bin/forge-quiet: holding a shared host quiet, and asking
whether it is held (the holds themselves: tests/test_quiet.py)."""

import datetime
import json
import os
import sys
import tempfile
import unittest

from agent_forge import config, quiet
from tests.fake_untimed import FakeHost
from tests.helpers import example, load_tool

fq = load_tool("forge-quiet")

T0 = datetime.datetime(2026, 10, 19, 15, 0, tzinfo=datetime.timezone.utc)


def minutes(n):
    return datetime.timedelta(minutes=n)


class Cli(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self._tmp.name, "quiet")
        os.makedirs(self.dir)
        self.lines = []
        self.now = T0
        self.env = {"FORGE_QUIET_DIR": self.dir, "FORGE_AGENT": "Carol",
                    "FORGE_CONFIG": os.path.join(self._tmp.name, "none.json")}

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *argv, env=None, sleep=None):
        def slept(seconds):
            self.now += datetime.timedelta(seconds=seconds)
        return fq.main(list(argv), environ=self.env if env is None else env,
                       clock=lambda: self.now, sleep=sleep or slept,
                       out=self.lines.append)

    def test_hold_status_release(self):
        self.assertEqual(self.run_cli("status"), 0)
        self.assertEqual(self.run_cli("hold", "15", "pause", "test"), 0)
        self.assertEqual(self.run_cli("status"), 1)
        self.assertIn("held: Carol until 2026-10-19T15:15:00Z: "
                      "pause test", self.lines)
        self.assertEqual(self.run_cli("release"), 0)
        self.assertEqual(self.run_cli("status"), 0)

    def test_status_waits_for_the_holds_to_end(self):
        quiet.hold(self.dir, "A", 10, "x", T0)
        self.assertEqual(self.run_cli("status", "--wait", "30"), 0)
        self.assertGreaterEqual(self.now, T0 + minutes(10))
        self.assertLess(self.now, T0 + minutes(11))

    def test_status_gives_up_when_the_wait_runs_out(self):
        quiet.hold(self.dir, "A", 60, "x", T0)
        self.assertEqual(self.run_cli("status", "--wait", "5"), 1)
        self.assertLess(self.now, T0 + minutes(6))

    def test_no_directory_means_nothing_is_held(self):
        env = dict(self.env)
        del env["FORGE_QUIET_DIR"]
        self.assertEqual(self.run_cli("status", env=env), 0)
        self.assertEqual(self.run_cli("hold", "5", "x", env=env), 2)

    def test_no_holder_is_refused(self):
        env = dict(self.env)
        del env["FORGE_AGENT"]
        self.assertEqual(self.run_cli("hold", "5", "x", env=env), 2)
        self.assertEqual(self.run_cli("hold", "5", "x", "--as", "Me", env=env),
                         0)

    def test_too_long_a_hold_is_refused(self):
        self.assertEqual(self.run_cli("hold", "121", "x"), 2)
        self.assertEqual(os.listdir(self.dir), [])

    def test_the_configuration_names_the_directory_and_the_limit(self):
        path = os.path.join(self._tmp.name, "config.json")
        data = example()
        data["quiet"] = {"dir": self.dir, "max_minutes": 200}
        with open(path, "w") as handle:
            json.dump(data, handle)
        env = {"FORGE_CONFIG": path, "FORGE_AGENT": "A"}
        self.assertEqual(self.run_cli("hold", "180", "long", env=env), 0)
        self.assertEqual(self.run_cli("status", env=env), 1)


class Settle(unittest.TestCase):
    """hold's settle command: run after the hold is written, until it
    passes or its time runs out."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self._tmp.name, "quiet")
        os.makedirs(self.dir)
        self.root = os.path.join(self._tmp.name, "checkout")
        os.makedirs(os.path.dirname(os.path.join(self.root,
                                                 config.CONFIG_NAME)))
        self.path = os.path.join(self.root, config.CONFIG_NAME)
        self.write({"dir": self.dir, "settle": ["tools/busy", "--host"],
                    "settle_minutes": 5})
        self.env = {"FORGE_CONFIG": self.path, "FORGE_AGENT": "Carol"}
        self.lines, self.calls, self.now = [], [], T0
        self.results = []

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, section):
        data = example()
        data["quiet"] = section
        with open(self.path, "w") as handle:
            json.dump(data, handle)

    def run_cli(self, *argv):
        def slept(seconds):
            self.now += datetime.timedelta(seconds=seconds)

        def run(args, cwd, env):
            # The hold is on disk before the command first runs.
            self.calls.append((args, cwd, dict(env),
                               quiet.live(self.dir, self.now)))
            return self.results.pop(0) if self.results else (0, "")
        return fq.main(list(argv), environ=self.env, clock=lambda: self.now,
                       sleep=slept, out=self.lines.append, run=run)

    def test_it_runs_after_the_hold_with_the_hold_in_its_environment(self):
        self.assertEqual(self.run_cli("hold", "20", "timing"), 0)
        (args, cwd, env, holds), = self.calls
        self.assertEqual(args, [os.path.join(self.root, "tools/busy"),
                                "--host"])
        self.assertEqual(cwd, self.root)
        self.assertEqual([h[0] for h in holds], ["Carol"])
        self.assertEqual((env["FORGE_QUIET_HOLDER"], env["FORGE_QUIET_MINUTES"],
                          env["FORGE_QUIET_UNTIL"], env["FORGE_QUIET_DIR"]),
                         ("Carol", "20", "2026-10-19T15:20:00Z", self.dir))
        self.assertEqual(self.lines[-1],
                         "settled; held by Carol until 2026-10-19T15:20:00Z")

    def test_it_waits_until_the_command_passes(self):
        self.results = [(1, "deploy 41 building"), (1, "deploy 41 building"),
                        (0, "")]
        self.assertEqual(self.run_cli("hold", "20", "timing"), 0)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.now, T0 + datetime.timedelta(seconds=60))
        # A repeated message is said once.
        self.assertEqual(self.lines.count("settling: deploy 41 building"), 1)

    def test_settling_does_not_spend_the_hold(self):
        # 4 minutes of a busy host, then settled: the 20-minute hold
        # runs 20 minutes from then, and was live all along.
        self.results = [(1, "deploy 41 building")] * 8
        self.assertEqual(self.run_cli("hold", "20", "timing"), 0)
        settled = T0 + datetime.timedelta(seconds=30 * 8)
        self.assertEqual(self.now, settled)
        self.assertTrue(all(holds for *_, holds in self.calls))
        (_, until, _), = quiet.live(self.dir, self.now)
        self.assertEqual(until, settled + minutes(20))
        self.assertEqual(self.calls[-1][2]["FORGE_QUIET_UNTIL"],
                         quiet.stamp(settled + minutes(20)))

    def test_a_failing_command_is_an_error_and_ends_the_wait(self):
        self.results = [(2, "gh auth login")] * 100
        self.assertEqual(self.run_cli("hold", "20", "timing"), 3)
        self.assertEqual(len(self.calls), fq.SETTLE_ERRORS)
        self.assertIn("settling: settle error (exit 2): gh auth login",
                      self.lines)
        self.assertIn("failed 3 times in a row", self.lines[-1])
        self.assertEqual([h[0] for h in quiet.live(self.dir, self.now)],
                         ["Carol"])

    def test_an_error_between_busy_runs_is_waited_out(self):
        self.results = [(2, "timeout"), (1, "busy"), (2, "timeout"),
                        (2, "timeout"), (1, "busy"), (0, "")]
        self.assertEqual(self.run_cli("hold", "20", "timing"), 0)
        self.assertEqual(len(self.calls), 6)

    def test_running_out_keeps_the_hold_and_exits_3(self):
        self.results = [(1, "deploy 41 building")] * 100
        self.assertEqual(self.run_cli("hold", "20", "timing"), 3)
        self.assertLessEqual(self.now, T0 + minutes(5))
        self.assertIn("deploy 41 building", self.lines[-1])
        self.assertEqual([h[0] for h in quiet.live(self.dir, self.now)],
                         ["Carol"])

    def test_no_settle_and_release_skip_it(self):
        self.assertEqual(self.run_cli("hold", "20", "x", "--no-settle"), 0)
        self.assertEqual(self.run_cli("release"), 0)
        self.assertEqual(self.run_cli("status"), 0)
        self.assertEqual(self.calls, [])

    def test_a_forge_tool_runs_from_the_installation(self):
        self.write({"dir": self.dir, "settle": ["forge-thing"]})
        self.assertEqual(self.run_cli("hold", "20", "x"), 0)
        self.assertEqual(self.calls[0][0], [os.path.join(fq.BIN,
                                                         "forge-thing")])

    def test_one_real_run_reports_what_the_command_said(self):
        status, text = fq.run_settle(
            [sys.executable, "-c", "import sys; print('busy', flush=True); "
             "print('more', file=sys.stderr); sys.exit(1)"], None, None)
        self.assertEqual((status, text.split()), (1, ["busy", "more"]))
        status, text = fq.run_settle(
            [os.path.join(self._tmp.name, "missing")], None, None)
        self.assertEqual(status, 127)


class Untimed(unittest.TestCase):
    """What hold, release, status and thaw do to forge-untimed's scopes
    (designs/0020), against a fake systemd and docker."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = os.path.join(self._tmp.name, "quiet")
        os.makedirs(self.dir)
        self.path = os.path.join(self._tmp.name, "config.json")
        self.write(True)
        self.env = {"FORGE_CONFIG": self.path, "FORGE_AGENT": "Holder",
                    "XDG_RUNTIME_DIR": "/run/user/1000"}
        self.host = FakeHost()
        self.lines, self.now = [], T0
        self.on_sleep = None

    def write(self, enabled, **section):
        data = example()
        data["quiet"] = dict({"dir": self.dir, "settle_minutes": 5,
                              "untimed": {"enabled": enabled}}, **section)
        with open(self.path, "w") as handle:
            json.dump(data, handle)

    def run_cli(self, *argv, sh=None):
        def slept(seconds):
            self.now += datetime.timedelta(seconds=seconds)
            if self.on_sleep:
                self.on_sleep()
        return fq.main(list(argv), environ=self.env, clock=lambda: self.now,
                       sleep=slept, out=self.lines.append,
                       sh=sh or self.host)

    def timers(self):
        return [c for c in self.host.calls if c[0] == "timer"]

    def test_hold_freezes_and_stops_skipping_the_holder_and_arms_a_timer(self):
        fr = self.host.scope("Ann", "freeze")
        st = self.host.scope("Bob", "stop")
        own = self.host.scope("Holder", "stop")
        self.host.box("c1", fr)
        self.assertEqual(self.run_cli("hold", "20", "timing"), 0)
        self.assertEqual(self.host.units[fr]["FreezerState"], "frozen")
        self.assertNotIn(st, self.host.units)
        self.assertIn(own, self.host.units)
        self.assertIn(("docker-pause", "c1"), self.host.calls)
        # Armed once for the hold, and again once settled: one timer.
        self.assertEqual({c[1] for c in self.timers()},
                         {"forge-quiet-thaw-20261019T152000Z"})
        self.assertEqual(self.host.timers,
                         {"forge-quiet-thaw-20261019T152000Z"})
        args = self.timers()[0][2]
        self.assertIn("--on-active=%ds" % (20 * 60 + fq.THAW_SLACK_S), args)
        self.assertEqual(args[-5:], ["--dir", self.dir, "thaw", "--slice",
                                     "forge-untimed.slice"])

    def test_off_by_default_nothing_is_touched(self):
        self.write(False)
        fr = self.host.scope("Ann", "freeze", freezer="frozen")

        def never(args, **_):
            raise AssertionError("ran %r" % args)
        self.assertEqual(self.run_cli("hold", "20", "timing", sh=never), 0)
        self.assertEqual(self.run_cli("release", sh=never), 0)
        self.assertEqual(self.run_cli("status", sh=never), 0)
        self.assertEqual(self.host.units[fr]["FreezerState"], "frozen")

    def test_hold_waits_for_finish_scopes(self):
        fi = self.host.scope("Cat", "finish")
        polls = []

        def ends():
            polls.append(self.now)
            if len(polls) == 3:
                del self.host.units[fi]
        self.on_sleep = ends
        self.assertEqual(self.run_cli("hold", "20", "timing"), 0)
        self.assertIn("untimed: waiting for %s to finish" % fi, self.lines)
        self.assertIn("untimed: finished", self.lines)
        # Waiting doesn't spend the hold.
        (holder, until, _), = quiet.live(self.dir, self.now)
        self.assertEqual(until, self.now + minutes(20))
        self.assertEqual(self.timers(), [])

    def test_finish_work_still_running_at_the_end_is_exit_3(self):
        fi = self.host.scope("Cat", "finish")
        self.host.scope("Ann", "freeze")
        self.assertEqual(self.run_cli("hold", "20", "timing"), 3)
        self.assertTrue(any("untimed work still running after 5 minutes"
                            in l and fi in l for l in self.lines))
        # Frozen work still gets its thaw timer: the first, and the
        # renewed hold's.
        self.assertEqual(len(self.timers()), 2)

    def test_release_thaws_only_when_no_hold_is_live(self):
        fr = self.host.scope("Ann", "freeze", freezer="frozen")
        quiet.hold(self.dir, "Other", 30, "theirs", T0)
        self.run_cli("hold", "10", "mine")
        self.assertEqual(self.run_cli("release"), 0)
        self.assertEqual(self.host.units[fr]["FreezerState"], "frozen")
        # ...and arms a timer for the hold still live.
        self.assertEqual(self.timers()[-1][1],
                         "forge-quiet-thaw-20261019T153000Z")
        quiet.release(self.dir, "Other")
        self.assertEqual(self.run_cli("release"), 0)
        self.assertEqual(self.host.units[fr]["FreezerState"], "running")

    def test_status_thaws_when_no_hold_is_live(self):
        fr = self.host.scope("Ann", "freeze")
        self.run_cli("hold", "10", "mine")
        self.assertEqual(self.run_cli("status"), 1)
        self.assertEqual(self.host.units[fr]["FreezerState"], "frozen")
        self.now += minutes(11)
        self.assertEqual(self.run_cli("status"), 0)
        self.assertEqual(self.host.units[fr]["FreezerState"], "running")

    def test_thaw_on_expiry(self):
        fr = self.host.scope("Ann", "freeze")
        self.run_cli("hold", "10", "mine")
        self.assertEqual(self.run_cli("--dir", self.dir, "thaw"), 1)
        self.assertEqual(self.host.units[fr]["FreezerState"], "frozen")
        self.now += minutes(10) + datetime.timedelta(seconds=5)
        self.assertEqual(self.run_cli("--dir", self.dir, "thaw", "--slice",
                                      "forge-untimed.slice"), 0)
        self.assertEqual(self.host.units[fr]["FreezerState"], "running")

    def test_thaw_with_another_slice_leaves_this_one(self):
        fr = self.host.scope("Ann", "freeze", freezer="frozen")
        self.assertEqual(self.run_cli("thaw", "--slice", "other.slice"), 0)
        self.assertEqual(self.host.units[fr]["FreezerState"], "frozen")

    def test_untimed_keys_are_checked(self):
        data = example()
        data["quiet"] = {"dir": "/x", "untimed": {
            "enabled": True, "default_on_hold": "stop",
            "slice": "widget-work.slice"}}
        self.assertEqual(config.check(data), [])
        data["quiet"]["untimed"] = {"enabled": "yes", "default_on_hold":
                                    "pause", "slice": "work", "other": 1}
        problems = config.check(data)
        self.assertIn("quiet.untimed.enabled must be true or false", problems)
        self.assertIn("quiet.untimed: unknown key 'other'", problems)
        self.assertIn("quiet.untimed.default_on_hold must be one of freeze, "
                      "finish, stop", problems)
        self.assertIn("quiet.untimed.slice must be a systemd slice's name, "
                      "ending .slice", problems)


class ConfigSection(unittest.TestCase):

    def base(self):
        return example()

    def test_a_quiet_section_is_checked(self):
        data = self.base()
        data["quiet"] = {"dir": "/var/lib/x-quiet"}
        self.assertEqual(config.check(data), [])
        data["quiet"] = {"dir": "", "max_minutes": 0, "other": 1}
        problems = config.check(data)
        self.assertIn("quiet: unknown key 'other'", problems)
        self.assertIn("quiet: missing 'dir'", problems)
        self.assertIn("quiet.max_minutes must be at least 1", problems)
        data["quiet"] = {"dir": "/x", "settle": [], "settle_minutes": 0}
        problems = config.check(data)
        self.assertIn("quiet.settle must be a non-empty list of strings",
                      problems)
        self.assertIn("quiet.settle_minutes must be at least 1", problems)
        data["quiet"] = {"dir": "/x", "settle": ["tools/busy"],
                         "settle_minutes": 10}
        self.assertEqual(config.check(data), [])


if __name__ == "__main__":
    unittest.main()
