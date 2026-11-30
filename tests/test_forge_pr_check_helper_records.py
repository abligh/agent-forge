"""Tests for checks.helpers step 4 (designs/0066): the home host reads
each helper's records into its own state, after checking them against
the head's status and tree, and the Merger sees the helpers' running
heads and the failed steps' tails they carry."""

import datetime
import json
import os
import tempfile
import unittest

from agent_forge import config
from tests.helpers import example, load_tool
from tests.test_forge_pr_check import (T0, FakeRun, StateCase, done,
                                       heads_tsv, is_pulls, pc)

m = load_tool("forge-merger")

SHA_A = "a" * 40
SHA_B = "b" * 40
SHA_C = "c" * 40
TREE = "e" * 40
CTX = "vm/build-and-test"


def configure(**helpers):
    data = example()
    data["checks"]["helpers"] = helpers
    pc.configure(config.Project(data, None))
    pc.TOOLCHAIN_CWD = None


def reset():
    pc.configure(config.Project(example(), None))


def final(state, description="green on build-2 in 30s", login=None):
    return {"id": 5, "state": state, "context": CTX,
            "description": description,
            "creator": {"login": login or pc.POSTER_LOGIN}}


class FakeRefs:

    def __init__(self, records=None, running=(), statuses=None,
                 commit="r" * 40, written=T0):
        self.data = {"host": "build-2", "records": records or {},
                     "running": list(running)}
        self.statuses_ = statuses or {}
        self.commit, self.written = commit, written
        self.reads = []

    def read(self, host, name, known=None):
        self.reads.append((host, name, known))
        if host != "build-2":
            return None
        if known == self.commit:
            return self.commit, None, None
        return self.commit, self.data, self.written

    def statuses(self, sha):
        return self.statuses_.get(sha, [])


def record(ok=True, tree=TREE, host="build-2", **more):
    got = {"pr": 7, "ok": ok, "failed": [] if ok else ["test"],
           "finished": pc.iso(T0), "tree": tree, "host": host,
           "steps": pc.steps_digest(), "toolchain": "d" * 16}
    got.update(more)
    return got


def git_tree(tree=TREE):
    return FakeRun((lambda a: "^{tree}" in a[-1], done([], 0, tree + "\n")))


class MergeHelpers(StateCase):

    def setUp(self):
        super().setUp()
        configure(hosts={"build-2": {}})

    def tearDown(self):
        reset()
        super().tearDown()

    def merge(self, refs, run=None, when=T0):
        return pc.merge_helpers(self.state_dir, refs, "/repo", when,
                                run or git_tree(), self.lines.append)

    def test_a_record_that_agrees_is_taken(self):
        self.write_state({"waiting": {SHA_A: {"pr": 7, "since": pc.iso(T0)}}})
        refs = FakeRefs({SHA_A: record()}, statuses={SHA_A: [
            final("success")]})
        self.assertEqual(self.merge(refs), 1)
        state = self.state()
        self.assertEqual(state["results"][SHA_A]["host"], "build-2")
        self.assertIs(state["results"][SHA_A]["posted"], True)
        self.assertNotIn(SHA_A, state["waiting"])
        self.assertEqual(state["helper_refs"]["build-2"]["commit"], "r" * 40)
        self.assertIn("RECORD #7 aaaaaaaaaa from build-2: green",
                      self.lines[-1])
        # An unmoved ref isn't read again.
        self.merge(refs)
        self.assertEqual(refs.reads[-1], ("build-2", "records.json",
                                          "r" * 40))

    def test_a_record_whose_status_disagrees_is_refused(self):
        refs = FakeRefs({SHA_A: record()}, statuses={SHA_A: [
            final("failure", "red on build-2: test failed")]})
        self.assertEqual(self.merge(refs), 0)
        self.assertNotIn(SHA_A, self.state()["results"])
        self.assertIn("RECORD-REFUSED #7 aaaaaaaaaa from build-2: its status "
                      "is failure", self.lines[-1])
        self.assertEqual(self.state()["helper_refs"]["build-2"]["refused"],
                         [SHA_A])

    def test_only_the_posters_status_counts(self):
        refs = FakeRefs({SHA_A: record()}, statuses={SHA_A: [
            final("success", login="mallory")]})
        self.assertEqual(self.merge(refs), 0)
        self.assertIn("no final status", self.lines[-1])

    def test_a_record_whose_tree_isnt_the_heads_is_refused(self):
        refs = FakeRefs({SHA_A: record(tree="f" * 40)}, statuses={SHA_A: [
            final("success")]})
        self.assertEqual(self.merge(refs), 0)
        self.assertIn("its tree is ffffffffff, not the head's eeeeeeeeee",
                      self.lines[-1])

    def test_a_record_from_another_host_name_is_refused(self):
        refs = FakeRefs({SHA_A: record(host="build-9")}, statuses={SHA_A: [
            final("success")]})
        self.assertEqual(self.merge(refs), 0)
        self.assertIn("it says it is from 'build-9'", self.lines[-1])

    def test_this_hosts_own_verdict_stays(self):
        mine = {"pr": 7, "ok": False, "failed": ["test"],
                "finished": pc.iso(T0)}
        self.write_state({"results": {SHA_A: mine}})
        refs = FakeRefs({SHA_A: record()}, statuses={SHA_A: [
            final("success")]})
        self.assertEqual(self.merge(refs), 0)
        self.assertEqual(self.state()["results"][SHA_A], mine)

    def test_a_host_taken_out_is_ignored(self):
        configure(hosts={})
        configure(hosts={"build-3": {}})
        refs = FakeRefs({SHA_A: record()}, statuses={SHA_A: [
            final("success")]})
        self.assertEqual(self.merge(refs), 0)
        self.assertEqual([r[0] for r in refs.reads], ["build-3"])

    def test_running_heads_are_marked_claimed(self):
        self.write_state({"waiting": {SHA_B: {"pr": 8, "since": pc.iso(T0),
                                              "started": pc.iso(T0)}}})
        refs = FakeRefs(running=[{"pr": 8, "sha": SHA_B,
                                  "started": pc.iso(T0)}],
                        written=T0 - datetime.timedelta(minutes=2))
        self.merge(refs)
        state = self.state()
        until = pc.iso(T0 + datetime.timedelta(minutes=18))
        self.assertEqual(state["waiting"][SHA_B]["claimed"],
                         {"host": "build-2", "until": until})
        self.assertNotIn("started", state["waiting"][SHA_B])
        self.assertEqual(state["helper_running"], [{
            "pr": 8, "sha": SHA_B, "started": pc.iso(T0), "host": "build-2",
            "until": until}])
        self.assertIn(SHA_B, pc.claimed_elsewhere(state, T0))
        # Once their lease lapses, they are no longer running there.
        self.merge(refs, when=T0 + datetime.timedelta(minutes=19))
        self.assertEqual(self.state()["helper_running"], [])

    def test_the_tick_reads_them(self):
        self.write_state({"waiting": {SHA_A: {"pr": 7, "since": pc.iso(T0)}}})
        refs = FakeRefs({SHA_A: record()}, statuses={SHA_A: [
            final("success")]})
        run = FakeRun((is_pulls, done([], 0, heads_tsv(
            (7, SHA_A, "example/widget", "false")))),
            (lambda a: "^{tree}" in a[-1], done([], 0, TREE + "\n")))
        spawned = []
        pc.tick(self.state_dir, "tok", run, lambda *a, **k: spawned.append(a),
                self.lines.append, when=T0, slots=2, checkout="/repo",
                refs=refs)
        self.assertEqual(spawned, [])
        self.assertIn(SHA_A, self.state()["results"])


class ExpectedTree(unittest.TestCase):

    def tearDown(self):
        reset()

    def test_the_heads_tree_fetching_it_when_missing(self):
        run = FakeRun((lambda a: "cat-file" in a, done([], 1)),
                      (lambda a: "^{tree}" in a[-1], done([], 0, TREE + "\n")))
        self.assertEqual(pc.expected_tree("/repo", SHA_A, {"pr": 7}, run),
                         TREE)
        self.assertIn(["git", "-C", "/repo", "fetch", "-q", "origin",
                       "refs/pull/7/head"], [c["args"] for c in run.calls])

    def test_merged_with_the_base(self):
        run = FakeRun((lambda a: "--is-ancestor" in a, done([], 1)),
                      (lambda a: "merge-tree" in a,
                       done([], 0, "f" * 40 + "\n")))
        self.assertEqual(pc.expected_tree("/repo", SHA_A, {
            "pr": 7, "base": SHA_B, "merged": SHA_C}, run), "f" * 40)


class Merger(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def test_load_check_state_adds_the_helpers_running_heads(self):
        now = datetime.datetime.now(datetime.timezone.utc)
        later = (now + datetime.timedelta(minutes=5)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        gone = (now - datetime.timedelta(minutes=5)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        with open(os.path.join(self._tmp.name, "state.json"), "w") as handle:
            json.dump({"results": {}, "helper_running": [
                {"pr": 8, "sha": SHA_B, "started": "2026-11-30T12:00:00Z",
                 "host": "build-2", "until": later},
                {"pr": 9, "sha": SHA_C, "started": "2026-11-30T12:00:00Z",
                 "host": "build-2", "until": gone}]}, handle)
        got = m.load_check_state(self._tmp.name)
        self.assertEqual(got["running"], [{
            "pr": 8, "sha": SHA_B, "started": "2026-11-30T12:00:00Z",
            "host": "build-2"}])

    def test_a_helpers_tails_come_from_its_record(self):
        result = {"failed": ["test"], "tails": {
            "test": "\n".join("line %d" % n for n in range(40))}}
        text = m.step_log_tail({"dir": self._tmp.name}, result, "test")
        self.assertEqual(text.splitlines()[0], "line 10")
        self.assertEqual(m.step_log_tail({"dir": self._tmp.name}, result,
                                         "vet"), "")


if __name__ == "__main__":
    unittest.main()
