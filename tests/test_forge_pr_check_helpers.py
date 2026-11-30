"""Tests for checks.helpers (designs/0066): helper hosts that run heads
from the home host's queue. Step 1: the configuration, the toolchain
digest every verdict carries, and the rule that takes another host's
verdict only when its step and toolchain digests are this host's."""

import datetime
import socket
import unittest

from agent_forge import config
from tests.helpers import example
from tests.test_forge_pr_check import T0, FakeRun, done, pc

SHA_A = "a" * 40
SHA_B = "b" * 40
TREE = "e" * 40


def with_helpers(**helpers):
    data = example()
    data["checks"]["helpers"] = helpers
    return data


def configure(**helpers):
    pc.configure(config.Project(with_helpers(**helpers), None))
    # Another test's main() may have left the cron checkout set.
    pc.TOOLCHAIN_CWD = None


def reset():
    pc.configure(config.Project(example(), None))


class Validation(unittest.TestCase):

    def test_a_block_is_accepted(self):
        self.assertEqual(config.check(with_helpers(
            lease_minutes=20, renew_minutes=8,
            toolchain=[["rustc", "-vV"], ["cargo", "-V"]],
            hosts={"build-2": {"slots": 4, "cache_limit": "300G"},
                   "build-3": {"slots": 4, "drain": True}})), [])

    def test_an_empty_block_is_accepted(self):
        self.assertEqual(config.check(with_helpers()), [])

    def test_the_lease_must_outlast_its_renewal(self):
        self.assertEqual(config.check(with_helpers(lease_minutes=8)), [
            "checks.helpers.lease_minutes (8) must be more than "
            "renew_minutes (8)"])
        self.assertEqual(config.check(with_helpers(
            lease_minutes=5, renew_minutes=6)), [
            "checks.helpers.lease_minutes (5) must be more than "
            "renew_minutes (6)"])
        self.assertEqual(config.check(with_helpers(renew_minutes=0)), [
            "checks.helpers.renew_minutes must be at least 1"])

    def test_a_helper_cant_be_the_home_host(self):
        self.assertEqual(config.check(with_helpers(
            hosts={"build.example.org": {}})), [
            "checks.helpers.hosts.build.example.org: the home host (host) "
            "can't be its own helper"])

    def test_a_hosts_block_is_checked_as_checks_is(self):
        self.assertEqual(sorted(config.check(with_helpers(hosts={
            "b2": {"slots": 0, "cache_limit": "lots", "drain": "yes",
                   "steps": []}}))), sorted([
            "checks.helpers.hosts.b2: unknown key 'steps'",
            "checks.helpers.hosts.b2.drain must be true or false",
            "checks.helpers.hosts.b2.slots must be at least 1",
            "checks.helpers.hosts.b2.cache_limit must be a size such as 40G "
            "(K, M, G or T)"]))

    def test_toolchain_commands_are_lists_of_strings(self):
        self.assertEqual(config.check(with_helpers(
            toolchain=[["rustc", "-vV"], [], "cargo -V"])), [
            "checks.helpers.toolchain[1] must be a command, a list of "
            "non-empty strings",
            "checks.helpers.toolchain[2] must be a command, a list of "
            "non-empty strings"])

    def test_unknown_keys_are_refused(self):
        self.assertEqual(config.check(with_helpers(lease=3)), [
            "checks.helpers: unknown key 'lease'"])

    def test_refused_in_an_instance(self):
        data = example()
        data["machinery"]["MacChecker"] = {"app_id": None,
                                           "installation_id": None}
        data["checks"]["instances"] = {"mac": {
            "host": "mac-1", "context": "ci/mac", "poster": "MacChecker",
            "steps": [{"name": "mac", "run": ["make", "mac"]}],
            "helpers": {}}}
        self.assertEqual(config.check(data), [
            "checks.instances.mac: unknown key 'helpers'"])

    def test_the_lease_defaults(self):
        self.assertEqual(config.helper_lease({}), (20, 8))
        self.assertEqual(config.helper_lease(None), (20, 8))
        self.assertEqual(config.helper_lease({"lease_minutes": 30}), (30, 8))


class Configure(unittest.TestCase):

    def tearDown(self):
        reset()

    def test_off_by_default(self):
        self.assertIsNone(pc.HELPERS)
        self.assertEqual(pc.TOOLCHAIN, ())
        self.assertIsNone(pc.toolchain_digest(FakeRun()))

    def test_the_toolchain(self):
        configure(toolchain=[["rustc", "-vV"]])
        self.assertEqual(pc.TOOLCHAIN, (("rustc", "-vV"),))
        self.assertEqual(pc.HELPERS, {"toolchain": [["rustc", "-vV"]]})


class ToolchainDigest(unittest.TestCase):

    def setUp(self):
        configure(toolchain=[["rustc", "-vV"], ["cargo", "-V"]])

    def tearDown(self):
        reset()

    def test_a_digest_of_what_the_commands_print(self):
        run = FakeRun((lambda a: a[0] == "rustc", done([], 0, "rustc 1.90\n")),
                      (lambda a: a[0] == "cargo", done([], 0, "cargo 1.90\n")))
        first = pc.toolchain_digest(run, cwd="/checkout")
        self.assertEqual(len(first), 16)
        self.assertEqual([c["args"] for c in run.calls],
                         [["rustc", "-vV"], ["cargo", "-V"]])
        self.assertEqual({c["cwd"] for c in run.calls}, {"/checkout"})
        # Once a process.
        self.assertEqual(pc.toolchain_digest(run, cwd="/checkout"), first)
        self.assertEqual(len(run.calls), 2)
        # Another toolchain digests otherwise.
        pc._TOOLCHAIN_DIGESTS.clear()
        other = FakeRun((lambda a: a[0] == "rustc",
                         done([], 0, "rustc 1.91\n")),
                        (lambda a: a[0] == "cargo",
                         done([], 0, "cargo 1.90\n")))
        self.assertNotEqual(pc.toolchain_digest(other, cwd="/checkout"),
                            first)

    def test_a_failing_command_gives_none(self):
        run = FakeRun((lambda a: a[0] == "rustc", done([], 0, "rustc\n")),
                      (lambda a: a[0] == "cargo", done([], 127, "", "nope")))
        self.assertIsNone(pc.toolchain_digest(run, cwd="/x"))

    def test_a_missing_command_gives_none(self):
        def run(args, cwd=None, env=None, timeout=None):
            raise FileNotFoundError(args[0])
        self.assertIsNone(pc.toolchain_digest(run, cwd="/y"))

    def test_with_toolchain(self):
        pc._TOOLCHAIN_DIGESTS[None] = "d" * 16
        self.assertEqual(pc.with_toolchain({"ok": True}),
                         {"ok": True, "toolchain": "d" * 16})
        pc._TOOLCHAIN_DIGESTS[None] = None
        self.assertEqual(pc.with_toolchain({"ok": True}), {"ok": True})


def verdict(host, toolchain=None, ok=True, finished=T0):
    record = {"ok": ok, "tree": TREE, "host": host,
              "steps": pc.steps_digest(), "finished": pc.iso(finished),
              "pr": 7, "failed": [] if ok else ["test"]}
    if toolchain is not None:
        record["toolchain"] = toolchain
    return record


class ReuseRule(unittest.TestCase):
    """`tested` and `foreign` take another host's verdict only with the
    same step and toolchain digests (designs/0066 "What trusts what")."""

    def tearDown(self):
        reset()

    def when(self):
        return T0 + datetime.timedelta(minutes=5)

    def test_without_a_toolchain_only_this_hosts_count(self):
        state = {"results": {SHA_A: verdict("build-2", "d" * 16)}}
        self.assertIsNone(pc.tested(state, TREE, self.when(), ok=True))
        self.assertTrue(pc.foreign(state["results"][SHA_A], self.when()))
        state["results"][SHA_B] = verdict(socket.gethostname())
        self.assertEqual(pc.tested(state, TREE, self.when(), ok=True), SHA_B)
        self.assertFalse(pc.foreign(state["results"][SHA_B], self.when()))

    def test_the_same_toolchain_on_another_host_counts(self):
        configure(toolchain=[["rustc", "-vV"]])
        pc._TOOLCHAIN_DIGESTS[None] = "d" * 16
        state = {"results": {SHA_A: verdict("build-2", "d" * 16)}}
        self.assertEqual(pc.tested(state, TREE, self.when(), ok=True), SHA_A)
        self.assertFalse(pc.foreign(state["results"][SHA_A], self.when()))

    def test_another_toolchain_doesnt(self):
        configure(toolchain=[["rustc", "-vV"]])
        pc._TOOLCHAIN_DIGESTS[None] = "d" * 16
        state = {"results": {SHA_A: verdict("build-2", "f" * 16),
                             SHA_B: verdict("build-3")}}
        self.assertIsNone(pc.tested(state, TREE, self.when(), ok=True))
        self.assertTrue(pc.foreign(state["results"][SHA_A], self.when()))
        self.assertTrue(pc.foreign(state["results"][SHA_B], self.when()))

    def test_no_digest_here_takes_nothing_from_elsewhere(self):
        configure(toolchain=[["rustc", "-vV"]])
        pc._TOOLCHAIN_DIGESTS[None] = None
        state = {"results": {SHA_A: verdict("build-2", None)}}
        state["results"][SHA_A]["toolchain"] = None
        self.assertIsNone(pc.tested(state, TREE, self.when(), ok=True))

    def test_the_steps_digest_still_applies(self):
        configure(toolchain=[["rustc", "-vV"]])
        pc._TOOLCHAIN_DIGESTS[None] = "d" * 16
        record = verdict("build-2", "d" * 16)
        record["steps"] = "0" * 16
        state = {"results": {SHA_A: record}}
        self.assertIsNone(pc.tested(state, TREE, self.when(), ok=True))
        self.assertTrue(pc.foreign(record, self.when()))


class RecordsCarryIt(unittest.TestCase):
    """A match records this host's toolchain digest."""

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.state_dir = self._tmp.name
        configure(toolchain=[["rustc", "-vV"]])
        pc._TOOLCHAIN_DIGESTS[None] = "d" * 16

    def tearDown(self):
        self._tmp.cleanup()
        reset()

    def test_a_match(self):
        state = pc.load(self.state_dir)
        state["results"][SHA_A] = verdict(socket.gethostname(), "d" * 16)
        state["waiting"][SHA_B] = {"pr": 8, "since": pc.iso(T0)}
        pc.save(self.state_dir, state)
        pc.matched(self.state_dir, SHA_B, 8, SHA_A, TREE, T0, None,
                   out=lambda line: None)
        self.assertEqual(pc.load(self.state_dir)["results"][SHA_B][
            "toolchain"], "d" * 16)


if __name__ == "__main__":
    unittest.main()


# Step 2: claims and leases on the home host.

from tests import test_forge_pr_check as base  # noqa: E402
from tests.test_forge_pr_check import StateCase, heads_tsv, is_pulls  # noqa: E402


class FakeClaimer:
    """Stands in for claims.Claimer: each claim gets the next answer."""

    lease_minutes = 20
    lease = datetime.timedelta(minutes=20)

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def claim(self, sha, context):
        self.calls.append((sha, context))
        return self.answers.pop(0)


def won(host="build.example.org"):
    return {"won": True, "winner": host, "at": T0, "now": T0}, None


def lost(host="build-2", at=T0):
    return {"won": False, "winner": host, "at": at, "now": T0}, None


class WorkerClaims(StateCase):

    run_for = base.Worker.run_for
    queue = base.Worker.queue

    def setUp(self):
        super().setUp()
        configure(hosts={"build-2": {}})

    def tearDown(self):
        reset()
        super().tearDown()

    def claim_work(self, claimer, post=None, chain=None):
        os.makedirs(os.path.join(self.state_dir, "wt", ".git"),
                    exist_ok=True)
        posts = []
        clock = iter([T0, T0, T0 + datetime.timedelta(minutes=10),
                      T0 + datetime.timedelta(minutes=10)])
        rc = pc.worker("/repo", self.state_dir, SHA_A, 7, self.run_for(),
                       self.lines.append, lambda: next(clock),
                       post or (lambda *a, **k: posts.append(a) or True),
                       chain, claims=claimer)
        return rc, posts

    def test_a_won_claim_runs_and_posts_no_other_pending(self):
        self.queue()
        claimer = FakeClaimer(won())
        rc, posts = self.claim_work(claimer)
        self.assertEqual(rc, 0)
        self.assertEqual(claimer.calls, [(SHA_A, "vm/build-and-test")])
        self.assertEqual([p[1] for p in posts], ["success"])
        self.assertTrue(self.state()["results"][SHA_A]["ok"])

    def test_a_lost_claim_runs_nothing_and_marks_the_head(self):
        self.queue()
        chained = []
        rc, posts = self.claim_work(FakeClaimer(lost()),
                                    chain=lambda: chained.append(1) or
                                    ["forge-cron-run", "x"])
        self.assertEqual((rc, posts), (0, []))
        entry = self.state()["waiting"][SHA_A]
        self.assertEqual(entry["claimed"], {
            "host": "build-2",
            "until": pc.iso(T0 + datetime.timedelta(minutes=20))})
        self.assertNotIn(SHA_A, self.state()["results"])
        self.assertEqual(chained, [1])
        logged = pathlib.Path(self.state_dir, "verdicts.log").read_text()
        self.assertIn("CLAIM-LOST #7 aaaaaaaaaa to build-2", logged)

    def test_the_lapse_is_from_the_winners_claim(self):
        self.queue()
        self.claim_work(FakeClaimer(lost(at=T0 - datetime.timedelta(
            minutes=15))))
        self.assertEqual(self.state()["waiting"][SHA_A]["claimed"]["until"],
                         pc.iso(T0 + datetime.timedelta(minutes=5)))

    def test_a_failed_claim_leaves_it_waiting_unchained(self):
        self.queue()
        chained = []
        rc, posts = self.claim_work(FakeClaimer((None, "HTTP 403 no")),
                                    chain=lambda: chained.append(1))
        self.assertEqual((rc, posts, chained), (2, [], []))
        self.assertIn("CLAIM-FAILED #7 aaaaaaaaaa: HTTP 403 no; left "
                      "waiting", self.lines)
        self.assertNotIn("claimed", self.state()["waiting"][SHA_A])

    def test_a_run_stopped_for_a_lost_claim_stays_waiting(self):
        import signal
        self.queue()
        self.addCleanup(signal.signal, signal.SIGTERM,
                        signal.getsignal(signal.SIGTERM))

        def beaten(args):
            # The tick marks it claimed elsewhere, then stops the run.
            state = self.state()
            state["waiting"][SHA_A]["claimed"] = {
                "host": "build-2",
                "until": pc.iso(T0 + datetime.timedelta(minutes=20))}
            self.write_state(state)
            os.kill(os.getpid(), signal.SIGTERM)
            return done(args)
        run = self.run_for()
        run.rules.insert(0, (lambda a: a == ["make", "test"], beaten))
        os.makedirs(os.path.join(self.state_dir, "wt", ".git"),
                    exist_ok=True)
        posts = []
        clock = iter([T0, T0, T0 + datetime.timedelta(minutes=10)])
        rc = pc.worker("/repo", self.state_dir, SHA_A, 7, run,
                       self.lines.append, lambda: next(clock),
                       lambda *a, **k: posts.append(a) or True,
                       claims=FakeClaimer(won()))
        self.assertEqual(rc, 3)
        self.assertEqual(posts, [])
        entry = self.state()["waiting"][SHA_A]
        self.assertNotIn("started", entry)
        self.assertIn("STOPPED #7 aaaaaaaaaa after 600s: its claim was lost "
                      "to build-2; no verdict here", pathlib.Path(
                          self.state_dir, "verdicts.log").read_text())

    def test_without_claims_the_running_pending_is_posted(self):
        self.queue()
        posts = []
        os.makedirs(os.path.join(self.state_dir, "wt", ".git"),
                    exist_ok=True)
        clock = iter([T0, T0 + datetime.timedelta(minutes=10)])
        pc.worker("/repo", self.state_dir, SHA_A, 7, self.run_for(),
                  self.lines.append, lambda: next(clock),
                  lambda *a, **k: posts.append(a) or True)
        self.assertEqual([p[1] for p in posts], ["pending", "success"])


import pathlib  # noqa: E402
import os  # noqa: E402


class TickClaims(StateCase):

    hold = base.Tick.hold

    def setUp(self):
        super().setUp()
        configure(hosts={"build-2": {}})

    def tearDown(self):
        reset()
        super().tearDown()

    def claim_tick(self, claimer, heads, stopped=None):
        run = FakeRun((is_pulls, done([], 0, heads_tsv(*heads))))
        self.spawned = []
        stopped = [] if stopped is None else stopped
        return pc.tick(self.state_dir, "tok", run,
                       lambda *a, **k: self.spawned.append(a),
                       self.lines.append, when=T0,
                       post=lambda *a, **k: True, slots=2,
                       stop=lambda pid: stopped.append(pid) or True,
                       claims=claimer)

    def running(self, posted):
        self.write_state({"waiting": {SHA_A: {
            "pr": 7, "since": pc.iso(T0 - datetime.timedelta(hours=1)),
            "started": pc.iso(T0 - datetime.timedelta(hours=1)),
            "claim": {"posted": pc.iso(posted),
                      "context": "vm/build-and-test"}}}})
        self.hold(1, "#7 %s %s pid=4242" % (SHA_A, pc.iso(T0)))

    def test_a_claim_not_yet_due_isnt_renewed(self):
        self.running(T0 - datetime.timedelta(minutes=7))
        claimer = FakeClaimer()
        self.claim_tick(claimer, [(7, SHA_A, REPO, "false")])
        self.assertEqual(claimer.calls, [])

    def test_a_due_claim_is_renewed(self):
        self.running(T0 - datetime.timedelta(minutes=8))
        claimer = FakeClaimer(won())
        self.claim_tick(claimer, [(7, SHA_A, REPO, "false")])
        self.assertEqual(claimer.calls, [(SHA_A, "vm/build-and-test")])
        self.assertEqual(self.state()["waiting"][SHA_A]["claim"]["posted"],
                         pc.iso(T0))
        self.assertIn("RENEWED #7 aaaaaaaaaa: its claim, lease 20 minutes",
                      self.lines)

    def test_a_renewal_another_host_beats_stops_the_run(self):
        self.running(T0 - datetime.timedelta(minutes=30))
        stopped = []
        self.claim_tick(FakeClaimer(lost()), [(7, SHA_A, REPO, "false")],
                        stopped)
        self.assertEqual(stopped, [4242])
        entry = self.state()["waiting"][SHA_A]
        self.assertEqual(entry["claimed"]["host"], "build-2")
        logged = pathlib.Path(self.state_dir, "verdicts.log").read_text()
        self.assertIn("STOPPED-CLAIM #7 aaaaaaaaaa: build-2's claim comes "
                      "first now; stopping the run (pid 4242)", logged)

    def test_a_head_claimed_elsewhere_isnt_started(self):
        self.write_state({"waiting": {
            SHA_A: {"pr": 7, "since": pc.iso(T0 - datetime.timedelta(
                hours=1)), "claimed": {"host": "build-2", "until": pc.iso(
                    T0 + datetime.timedelta(minutes=5))}},
            SHA_B: {"pr": 8, "since": pc.iso(T0)}}})
        self.claim_tick(FakeClaimer(), [(7, SHA_A, REPO, "false"),
                                        (8, SHA_B, REPO, "false")])
        self.assertEqual([a[1] for a in self.spawned], [SHA_B])

    def test_once_the_lease_lapses_it_is_started_again(self):
        self.write_state({"waiting": {SHA_A: {
            "pr": 7, "since": pc.iso(T0 - datetime.timedelta(hours=1)),
            "claimed": {"host": "build-2", "until": pc.iso(T0)}}}})
        self.claim_tick(FakeClaimer(), [(7, SHA_A, REPO, "false")])
        self.assertEqual([a[1] for a in self.spawned], [SHA_A])


REPO = "example/widget"


class ClaimHosts(unittest.TestCase):

    def tearDown(self):
        reset()

    def test_home_and_the_helpers_not_draining(self):
        configure(hosts={"build-2": {}, "build-3": {"drain": True}})
        self.assertEqual(pc.claim_hosts(), {"build.example.org", "build-2"})
        self.assertEqual(pc.renew_every(), datetime.timedelta(minutes=8))
