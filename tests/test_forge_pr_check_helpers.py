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
