"""Tests for checks.helpers step 3 (designs/0066): the shared refs, the
home host's published queue, and helper mode: a helper takes heads
from that queue, and writes its verdicts and running heads to its own
ref."""

import datetime
import gzip
import json
import os
import socket
import unittest

from agent_forge import config
from tests import test_forge_pr_check as base
from tests.helpers import example
from tests.test_forge_pr_check import (T0, FakeRun, StateCase, done,
                                       heads_tsv, is_pulls, pc)

SHA_A = "a" * 40
SHA_B = "b" * 40
SHA_C = "c" * 40
REPO = "example/widget"
HOME = "build.example.org"


def configure(**helpers):
    data = example()
    data["checks"]["helpers"] = helpers
    pc.configure(config.Project(data, None))
    pc.TOOLCHAIN_CWD = None


def reset():
    pc.configure(config.Project(example(), None))


class Roles(unittest.TestCase):

    def tearDown(self):
        reset()

    def test_without_helpers_every_host_is_home(self):
        self.assertEqual(pc.role_of("anything"), "home")

    def test_home_a_helper_or_neither(self):
        configure(hosts={"build-2": {"slots": 4}})
        self.assertEqual(pc.role_of(HOME), "home")
        self.assertEqual(pc.role_of("build"), "home")
        self.assertEqual(pc.role_of("build-2"), "build-2")
        self.assertIsNone(pc.role_of("elsewhere"))

    def test_the_name_can_be_given(self):
        self.assertEqual(pc.host_name({"FORGE_PR_CHECK_HOST": "b2"}), "b2")
        self.assertEqual(pc.host_name({}), socket.gethostname())

    def test_a_helper_runs_with_its_own_block(self):
        configure(hosts={"build-2": {"slots": 4, "cache_limit": "300G",
                                     "caches": {"X": "x"}}})
        pc.become_helper("build-2")
        self.assertEqual((pc.HELPER, pc.HOST, pc.HOME_HOST, pc.SLOTS,
                          pc.CACHE_LIMIT, pc.CACHES),
                         ("build-2", "build-2", HOME, 4, 300 << 30,
                          {"X": "x"}))
        self.assertEqual((pc.TEST_AHEAD, pc.MERGER_FIRST, pc.DEPENDS,
                          pc.FAST_LANE_S, pc.RERUN_LABEL),
                         (False, False, False, None, None))
        self.assertEqual(pc.claim_host(), "build-2")
        self.assertEqual(pc.claim_hosts(), {HOME, "build-2"})
        self.assertFalse(pc.draining())

    def test_drain(self):
        configure(hosts={"build-3": {"drain": True}})
        pc.become_helper("build-3")
        self.assertTrue(pc.draining())

    def test_neither_exits_with_a_message(self):
        configure(hosts={"build-2": {}})
        data = example()
        data["checks"]["helpers"] = {"hosts": {"build-2": {}}}
        lines = []
        with base.mock.patch.object(pc.config, "load",
                                    return_value=config.Project(data, None)):
            rc = pc.main(["--checkout", "/repo"], run=FakeRun(
                (lambda a: "rev-parse" in a, done([], 0, "/repo\n"))),
                out=lines.append, environ={"FORGE_PR_CHECK_HOST": "nope"})
        self.assertEqual(rc, 2)
        self.assertTrue(lines[0].startswith("NOT-A-CHECK-HOST: nope"))


class FakeRefs:

    def __init__(self, queue=None, written=T0, fail=False, queued=T0):
        self.queue, self.written, self.fail = queue, written, fail
        self.queued = queued
        self.writes = []

    def write(self, name, data):
        if self.fail:
            return None, "ref: HTTP 403", None
        self.writes.append((name, data))
        return "c" * 40, None, self.written

    def read(self, host, name, known=None):
        if self.queue is None:
            return None
        return "q" * 40, self.queue, self.queued


class Publish(StateCase):

    def setUp(self):
        super().setUp()
        configure(hosts={"build-2": {}})

    def tearDown(self):
        reset()
        super().tearDown()

    def waiting(self):
        self.write_state({"waiting": {
            SHA_A: {"pr": 7, "since": pc.iso(T0 - datetime.timedelta(
                minutes=30))},
            SHA_B: {"pr": 8, "since": pc.iso(T0 - datetime.timedelta(
                minutes=40)), "urgent": True},
            SHA_C: {"pr": 9, "since": pc.iso(T0 - datetime.timedelta(
                minutes=50)), "claimed": {"host": "build-2", "until": pc.iso(
                    T0 + datetime.timedelta(minutes=30))}},
            "d" * 40: {"pr": 0, "main": True, "since": pc.iso(T0)}}})

    def test_the_queue_is_next_heads_order(self):
        self.waiting()
        items = pc.queue_items(self.state_dir, None, T0)
        self.assertEqual([(i["pr"], i["urgent"]) for i in items],
                         [(8, True), (7, False)])
        self.assertEqual(pc.queue_items(self.state_dir, None, T0, {SHA_B}),
                         [items[1]])

    def test_published_when_changed_or_half_a_lease_old(self):
        self.waiting()
        refs = FakeRefs()
        self.assertTrue(pc.publish_queue(self.state_dir, refs, None, T0,
                                         self.lines.append))
        name, data = refs.writes[0]
        self.assertEqual((name, data["host"], len(data["heads"]),
                          data["published"]),
                         ("queue.json", HOME, 2, pc.iso(T0)))
        self.assertIn("QUEUE-PUBLISHED: 2 heads to refs/forge/check/"
                      + HOME, self.lines)
        later = T0 + datetime.timedelta(minutes=9)
        self.assertFalse(pc.publish_queue(self.state_dir, refs, None, later,
                                          self.lines.append))
        later = T0 + datetime.timedelta(minutes=10)
        self.assertTrue(pc.publish_queue(self.state_dir, refs, None, later,
                                         self.lines.append))
        state = self.state()
        del state["waiting"][SHA_A]
        self.write_state(state)
        self.assertTrue(pc.publish_queue(self.state_dir, refs, None,
                                         later + datetime.timedelta(
                                             minutes=1), self.lines.append))
        self.assertEqual(len(refs.writes[-1][1]["heads"]), 1)

    def test_a_refused_write_is_pending(self):
        self.waiting()
        self.assertFalse(pc.publish_queue(self.state_dir, FakeRefs(fail=True),
                                          None, T0, self.lines.append))
        self.assertIn("QUEUE-PENDING", self.lines[0])
        self.assertNotIn("queue_published", self.state())


class Records(StateCase):

    def setUp(self):
        super().setUp()
        configure(hosts={"build-2": {}}, toolchain=[["rustc", "-vV"]])
        pc.become_helper("build-2")
        pc._TOOLCHAIN_DIGESTS[None] = "d" * 16

    def tearDown(self):
        reset()
        super().tearDown()

    def red(self):
        logs = os.path.join(self.state_dir, "logs", SHA_A)
        os.makedirs(logs)
        with gzip.open(os.path.join(logs, "test.log.gz"), "wt") as handle:
            for n in range(40):
                handle.write("%d.5 1 line %d\n" % (n, n))
        self.write_state({"results": {
            SHA_A: {"pr": 7, "ok": False, "failed": ["test"],
                    "finished": pc.iso(T0), "logs": "logs/" + SHA_A,
                    "tree": "e" * 40, "host": "build-2", "posted": True},
            SHA_B: {"pr": 0, "ok": True, "failed": [], "main": True,
                    "finished": pc.iso(T0)}},
            "waiting": {SHA_C: {"pr": 9, "claim": {"posted": pc.iso(T0)}}}})

    def test_the_records_carry_host_toolchain_and_tails(self):
        self.red()
        fields = {1: (9, SHA_C, pc.iso(T0), 42, False), 2: None}
        data = pc.helper_records(self.state_dir, self.state(), fields, T0)
        self.assertEqual(list(data["records"]), [SHA_A])
        record = data["records"][SHA_A]
        self.assertEqual((record["host"], record["toolchain"]),
                         ("build-2", "d" * 16))
        self.assertNotIn("posted", record)
        tail = record["tails"]["test"].splitlines()
        self.assertEqual((len(tail), tail[0], tail[-1]),
                         (30, "line 10", "line 39"))
        self.assertEqual(data["running"], [{"pr": 9, "sha": SHA_C,
                                            "started": pc.iso(T0)}])

    def test_written_when_changed_or_renew_minutes_old(self):
        self.red()
        refs = FakeRefs()
        pc.publish_records(self.state_dir, refs, {}, T0, self.lines.append)
        pc.publish_records(self.state_dir, refs, {},
                           T0 + datetime.timedelta(minutes=7),
                           self.lines.append)
        self.assertEqual(len(refs.writes), 1)
        pc.publish_records(self.state_dir, refs, {},
                           T0 + datetime.timedelta(minutes=8),
                           self.lines.append)
        self.assertEqual(len(refs.writes), 2)
        self.assertEqual(refs.writes[0][0], "records.json")

    def test_clock_skew(self):
        self.red()
        refs = FakeRefs(written=T0 - datetime.timedelta(seconds=90))
        pc.publish_records(self.state_dir, refs, {}, T0, self.lines.append)
        self.assertEqual(self.state()["skew"], 90)
        self.assertIn("CLOCK-SKEW: this host's clock is 90s from GitHub's; "
                      "claiming nothing", self.lines)
        # Written again next tick, and cleared once the clocks agree.
        refs.written = T0 + datetime.timedelta(minutes=1)
        pc.publish_records(self.state_dir, refs, {},
                           T0 + datetime.timedelta(minutes=1),
                           self.lines.append)
        self.assertNotIn("skew", self.state())

    def test_a_refused_write_is_pending(self):
        self.red()
        pc.publish_records(self.state_dir, FakeRefs(fail=True), {}, T0,
                           self.lines.append)
        self.assertIn("RECORD-PENDING", self.lines[0])


class HelperTick(StateCase):

    hold = base.Tick.hold

    def setUp(self):
        super().setUp()
        configure(hosts={"build-2": {"slots": 2}})
        pc.become_helper("build-2")

    def tearDown(self):
        reset()
        super().tearDown()

    def queue(self, *heads):
        return {"host": HOME, "heads": [
            {"pr": pr, "sha": sha, "since": pc.iso(T0), "urgent": False}
            for pr, sha in heads]}

    def tick(self, refs, heads, stopped=None, slots=2):
        run = FakeRun((is_pulls, done([], 0, heads_tsv(*heads))))
        self.spawned = []
        stopped = [] if stopped is None else stopped
        return pc.helper_tick(
            self.state_dir, "tok", run,
            lambda *a, **k: self.spawned.append(a), self.lines.append,
            when=T0, post=lambda *a, **k: True, slots=slots,
            checkout="/repo", refs=refs,
            stop=lambda pid: stopped.append(pid) or True)

    def test_takes_the_first_heads_of_the_queue(self):
        refs = FakeRefs(self.queue((8, SHA_B), (7, SHA_A), (9, SHA_C)))
        heads = [(7, SHA_A, REPO, "false"), (8, SHA_B, REPO, "false"),
                 (9, SHA_C, REPO, "false")]
        self.assertEqual(self.tick(refs, heads), 0)
        self.assertEqual([(a[1], a[2], a[4]) for a in self.spawned],
                         [(SHA_B, 8, 1), (SHA_A, 7, 2)])
        self.assertIn("STARTED #8 bbbbbbbbbb, from %s's queue" % HOME,
                      self.lines)
        self.assertEqual(self.state()["waiting"][SHA_B]["started"],
                         pc.iso(T0))
        # The next tick doesn't start them again, just started.
        self.tick(refs, heads)
        self.assertEqual([a[1] for a in self.spawned], [SHA_C])

    def test_skips_what_isnt_a_head_has_a_verdict_or_is_claimed(self):
        self.write_state({"results": {SHA_A: {"ok": True, "pr": 7,
                                              "finished": pc.iso(T0)}},
                          "waiting": {SHA_C: {"pr": 9, "claimed": {
                              "host": HOME, "until": pc.iso(
                                  T0 + datetime.timedelta(minutes=5))}}}})
        refs = FakeRefs(self.queue((7, SHA_A), (8, SHA_B), (9, SHA_C),
                                   (10, "d" * 40)))
        self.tick(refs, [(7, SHA_A, REPO, "false"), (8, "e" * 40, REPO,
                                                     "false"),
                         (9, SHA_C, REPO, "false"),
                         (10, "d" * 40, "someone/fork", "false")])
        self.assertEqual(self.spawned, [])
        self.assertIn("IDLE: nothing in %s's queue to take" % HOME,
                      self.lines)

    def test_a_stale_queue_is_skipped(self):
        refs = FakeRefs(self.queue((7, SHA_A)),
                        queued=T0 - datetime.timedelta(minutes=41))
        self.tick(refs, [(7, SHA_A, REPO, "false")])
        self.assertEqual(self.spawned, [])
        self.assertTrue(any(l.startswith("QUEUE-STALE") for l in self.lines))

    def test_no_queue(self):
        self.tick(FakeRefs(None), [(7, SHA_A, REPO, "false")])
        self.assertIn("NO-QUEUE: could not read refs/forge/check/" + HOME,
                      self.lines)

    def test_draining_takes_nothing(self):
        configure(hosts={"build-2": {"drain": True}})
        pc.become_helper("build-2")
        self.tick(FakeRefs(self.queue((7, SHA_A))),
                  [(7, SHA_A, REPO, "false")])
        self.assertEqual(self.spawned, [])
        self.assertTrue(any(l.startswith("DRAINING") for l in self.lines))

    def test_a_skewed_clock_takes_nothing(self):
        self.write_state({"skew": 90})
        self.tick(FakeRefs(self.queue((7, SHA_A)),
                           written=T0 - datetime.timedelta(seconds=90)),
                  [(7, SHA_A, REPO, "false")])
        self.assertEqual(self.spawned, [])

    def test_a_run_of_a_head_gone_is_stopped(self):
        self.hold(1, "#7 %s %s pid=4242" % (SHA_A, pc.iso(T0)))
        stopped = []
        self.tick(FakeRefs(self.queue()), [(8, SHA_B, REPO, "false")],
                  stopped)
        self.assertEqual(stopped, [4242])

    def test_records_are_written(self):
        refs = FakeRefs(self.queue())
        self.tick(refs, [])
        self.assertEqual(refs.writes[0][0], "records.json")
        self.assertEqual(refs.writes[0][1]["host"], "build-2")


if __name__ == "__main__":
    unittest.main()
