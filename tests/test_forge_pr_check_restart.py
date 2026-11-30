"""Tests for agent-forge #623: forge-pr-check runs a head again, once and
by itself, when a container restart cuts its run short."""

import datetime
import os
import pathlib
import tempfile
import unittest

from agent_forge import config
from tests.helpers import example
from tests import test_forge_pr_check as base
from tests.test_forge_pr_check import (REPO, SHA_A, T0, FakeRun, done,
                                       is_pulls, pc)

AUTHOR = "leaddevwidgetagent[bot]"
SINCE = pc.iso(T0 - datetime.timedelta(hours=1))
RAN = T0 - datetime.timedelta(minutes=20)


class ContainerStarted(unittest.TestCase):

    def test_reads_process_one_after_boot(self):
        with tempfile.TemporaryDirectory() as proc:
            pathlib.Path(proc, "stat").write_text(
                "cpu  1 2 3\nbtime 1800000000\nprocesses 9\n")
            os.makedirs(os.path.join(proc, "1"))
            hz = os.sysconf("SC_CLK_TCK")
            fields = ["S"] + ["0"] * 18 + [str(60 * hz)] + ["0"] * 10
            pathlib.Path(proc, "1", "stat").write_text(
                "1 (init (a b)) " + " ".join(fields) + "\n")
            self.assertEqual(pc.container_started(proc),
                             datetime.datetime.fromtimestamp(
                                 1800000060, datetime.timezone.utc))

    def test_none_when_unreadable(self):
        with tempfile.TemporaryDirectory() as proc:
            self.assertIsNone(pc.container_started(proc))


class RestartTick(base.StateCase):

    def setUp(self):
        super().setUp()
        pc.configure(config.Project(example(), None))
        self.posts = []
        self.boot = T0 - datetime.timedelta(days=1)
        pc.BOOTED = lambda: self.boot

    def tearDown(self):
        pc.BOOTED = None
        pc.configure(config.Project(example(), None))
        super().tearDown()

    def tick(self):
        text = "7\t%s\t%s\tfalse\t%s\t[]\n" % (SHA_A, REPO, AUTHOR)
        self.run = FakeRun((is_pulls, done([], 0, text)))
        self.spawned = []
        return pc.tick(self.state_dir, "tok", self.run,
                       lambda *a: self.spawned.append(a), self.lines.append,
                       when=T0, post=lambda *a: self.posts.append(a) or True,
                       slots=1)

    def queue(self, pid=999999, **more):
        entry = {"pr": 7, "since": SINCE, "started": pc.iso(RAN),
                 "running": {"pid": pid, "slot": 1, "at": pc.iso(RAN)}}
        entry.update(more)
        self.write_state({"waiting": {SHA_A: entry}})

    def logged(self):
        path = pathlib.Path(self.state_dir, "verdicts.log")
        return path.read_text() if path.exists() else ""

    def test_a_worker_gone_with_no_verdict_is_queued_again_once(self):
        self.queue()
        self.assertEqual(self.tick(), 0)
        entry = self.state()["waiting"][SHA_A]
        self.assertEqual(entry["since"], SINCE)  # its old place
        self.assertEqual(entry["restarts"], 1)
        self.assertNotIn("running", entry)
        self.assertNotIn("reruns", self.state())  # not labels.rerun's
        self.assertNotIn(SHA_A, self.state()["results"])
        self.assertEqual(self.spawned, [(self.state_dir, SHA_A, 7, True, 1)])
        self.assertIn("RESTARTED #7 aaaaaaaaaa: run cut short by a "
                      "container restart at %s (its worker (pid 999999) is "
                      "gone with no verdict); queued again" % pc.iso(T0),
                      self.logged())
        self.assertIn((SHA_A, "pending", "queued again: a container restart "
                       "at %s cut its run short; it keeps its place"
                       % T0.strftime("%H:%MZ")), self.posts)
        self.assertFalse([p for p in self.posts if p[1] in ("failure",
                                                            "error")])

    def test_a_container_started_after_the_run_is_queued_again(self):
        # The lock still names a live worker with that pid (a pid reused
        # after the restart), but the container started after the run.
        self.boot = RAN + datetime.timedelta(minutes=5)
        self.queue(pid=os.getpid())
        lock = pc.try_lock(pc.lock_path(self.state_dir, 1), "#7 %s %s pid=%d"
                           % (SHA_A, pc.iso(RAN), os.getpid()))
        try:
            self.tick()
        finally:
            lock.close()
        entry = self.state()["waiting"][SHA_A]
        self.assertEqual(entry["restarts"], 1)
        self.assertNotIn("running", entry)
        self.assertIn("RESTARTED #7 aaaaaaaaaa: run cut short by a "
                      "container restart at %s (the container started at "
                      "%s, after the run); queued again"
                      % (pc.iso(self.boot), pc.iso(self.boot)), self.logged())
        self.assertIn((SHA_A, "pending", "queued again: a container restart "
                       "at %s cut its run short; it keeps its place"
                       % self.boot.strftime("%H:%MZ")), self.posts)

    def test_a_second_cut_short_run_is_an_error_not_run_again(self):
        self.queue(restarts=1)
        self.tick()
        entry = self.state()["waiting"][SHA_A]
        self.assertGreaterEqual(entry["faults"], pc.MAX_ERRORS)
        self.assertNotIn("running", entry)
        self.assertEqual(self.spawned, [])
        self.assertIn((SHA_A, "error", "not run: a container restart cut its "
                       "run short twice (host fault)"), self.posts)
        self.assertIn("GAVE-UP #7 aaaaaaaaaa: a container restart cut its run "
                      "short a second time", self.logged())

    def test_a_live_run_is_left_alone(self):
        self.queue(pid=os.getpid())
        lock = pc.try_lock(pc.lock_path(self.state_dir, 1), "#7 %s %s pid=%d"
                           % (SHA_A, pc.iso(RAN), os.getpid()))
        try:
            self.tick()
        finally:
            lock.close()
        entry = self.state()["waiting"][SHA_A]
        self.assertIn("running", entry)
        self.assertNotIn("restarts", entry)
        self.assertNotIn("RESTARTED", self.logged())
        self.assertEqual(self.posts, [])


class RestartWorker(base.StateCase):
    # Worker's helpers, not its tests.
    run_for = base.Worker.run_for
    work = base.Worker.work
    queue = base.Worker.queue

    def setUp(self):
        super().setUp()
        pc.BOOTED = lambda: T0 - datetime.timedelta(days=1)

    def tearDown(self):
        pc.BOOTED = None
        super().tearDown()

    def test_an_ordinary_red_stands_and_is_not_queued_again(self):
        self.queue()
        posts = []
        self.assertEqual(self.work(self.run_for(failing=("test",)),
                                   post=lambda *a: posts.append(a) or True), 1)
        state = self.state()
        self.assertFalse(state["results"][SHA_A]["ok"])
        self.assertNotIn(SHA_A, state["waiting"])
        # A tick afterwards finds nothing cut short.
        restarted = pc.take_restarts(state, None, T0, self.state_dir,
                                     self.lines.append)
        self.assertEqual(restarted, [])
        self.assertTrue(any(p[1] == "failure" for p in posts))

    def test_a_host_fault_exit_takes_its_mark_off(self):
        self.queue()
        run = FakeRun((lambda a: "FETCH_HEAD" in a, done([], 0, SHA_A + "\n")),
                      (lambda a: a[0] in ("make", "npm"),
                       done([], 127, "", "make: *** [x] Error 127\n")))
        self.assertEqual(self.work(run), 2)
        entry = self.state()["waiting"][SHA_A]
        self.assertNotIn("running", entry)
        self.assertEqual(entry["faults"], 1)

    def test_the_mark_is_on_while_it_runs(self):
        self.queue()
        seen = []

        def run(args, **kw):
            if args and args[0] in ("make", "npm"):
                seen.append(self.state()["waiting"][SHA_A].get("running"))
            return self.run_for()(args, **kw)
        self.work(run)
        self.assertTrue(seen)
        self.assertEqual(seen[0]["pid"], os.getpid())
        self.assertEqual(seen[0]["slot"], 1)


if __name__ == "__main__":
    unittest.main()
