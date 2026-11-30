"""Tests for forge-pr-check's checks.merge_only (docs/designs/0067): a
quick run of a head that only merges the default branch cleanly onto a
head already green here runs the steps it names, compared with that
first parent."""

import datetime
import os
import pathlib
import unittest
from unittest import mock

from agent_forge import config
from tests.helpers import example
from tests.test_forge_pr_check import (
    SHA_A, SHA_B, SHA_C, T0, TREE_1, TREE_2, FakeRun, StateCase, done, empty,
    pc, verdict)
from tests.test_forge_pr_check_quick import QUICK_CONTEXT, quick_on

# SHA_A, the head, merges SHA_C (on the default branch) into SHA_B.
FIRST, SECOND = SHA_B, SHA_C


def merge_only_on(test, steps=("fmt-check", "doc-check")):
    """checks.quick and checks.merge_only on for one test."""
    data = example()
    for step in data["checks"]["steps"]:
        if step["name"] == "test":
            step["tier"] = "train"
    data["checks"]["quick"] = {}
    data["checks"]["merge_only"] = {"steps": list(steps)}
    pc.configure(config.Project(data, None))
    test.addCleanup(pc.configure, config.Project(example(), None))


def git_rules(parents=(FIRST, SECOND), on_main=True, merged=TREE_1,
              head_tree=TREE_1, conflict=False):
    """FakeRun rules for merge_only_from's git: the head's parents,
    whether the second is on the default branch, the merge of the two,
    and the head's tree."""
    return [
        (lambda a: "rev-list" in a and "--parents" in a,
         done([], 0, " ".join((SHA_A,) + tuple(parents)) + "\n")),
        (lambda a: "--is-ancestor" in a and SECOND in a,
         done([], 0 if on_main else 1)),
        (lambda a: "merge-tree" in a,
         done([], 1 if conflict else 0,
              (merged or "") + ("\nCONFLICT (content)\n" if conflict
                                else "\n"))),
        (lambda a: a[-1].endswith("^{tree}"), done([], 0, head_tree + "\n")),
    ]


def green(state=None, **more):
    """A state whose results hold a green quick verdict on FIRST."""
    state = state or empty()
    state["results"][FIRST] = verdict(pr=7, tree=TREE_2, tier="quick",
                                      **more)
    return state


class Configure(unittest.TestCase):

    def tearDown(self):
        pc.configure(config.Project(example(), None))

    def test_off_unless_configured(self):
        pc.configure(config.Project(example(), None))
        self.assertIsNone(pc.MERGE_ONLY)

    def test_set_with_quick(self):
        merge_only_on(self)
        self.assertEqual(pc.MERGE_ONLY, ("fmt-check", "doc-check"))

    def test_off_without_quick(self):
        # The configuration refuses it; the check ignores it too.
        data = example()
        data["checks"]["merge_only"] = {"steps": ["vet"]}
        pc.configure(config.Project(data, None))
        self.assertIsNone(pc.MERGE_ONLY)


class Recognise(unittest.TestCase):
    """merge_only_from: the four tests, in order."""

    def setUp(self):
        merge_only_on(self)

    def check(self, state, **rules):
        return pc.merge_only_from("/wt", SHA_A, state,
                                  FakeRun(*git_rules(**rules)))

    def test_a_clean_merge_onto_a_green_head(self):
        self.assertEqual(self.check(green()), (FIRST, None))

    def test_a_full_green_counts_too(self):
        state = empty()
        state["results"][FIRST] = verdict(pr=7, tier="full")
        self.assertEqual(self.check(state), (FIRST, None))

    def test_not_a_merge(self):
        self.assertEqual(self.check(green(), parents=(FIRST,)),
                         (None, "not a merge of two parents"))

    def test_the_second_parent_is_not_on_the_default_branch(self):
        # Such as an upper stack layer merging the layer below.
        self.assertEqual(self.check(green(), on_main=False),
                         (None, "its second parent is not on main"))

    def test_parents_that_conflict(self):
        self.assertEqual(self.check(green(), conflict=True),
                         (None, "its parents conflict"))

    def test_a_merge_resolved_or_changed_by_hand(self):
        self.assertEqual(self.check(green(), head_tree=TREE_2),
                         (None, "it changes the merge of its parents"))

    def test_a_first_parent_with_no_verdict_or_a_red_one(self):
        why = "its first parent bbbbbbbbbb has no green verdict here"
        self.assertEqual(self.check(empty()), (None, why))
        state = empty()
        state["results"][FIRST] = verdict(pr=7, ok=False)
        self.assertEqual(self.check(state), (None, why))

    def test_a_first_parent_green_with_other_steps(self):
        self.assertEqual(self.check(green(steps="0" * 16)), (
            None, "its first parent's verdict is from other steps"))


class Choose(unittest.TestCase):
    """With `since`, the head is compared with its first parent."""

    def setUp(self):
        merge_only_on(self)

    def test_choose_takes_since_as_its_base(self):
        run = FakeRun()
        got = pc.choose("/wt", SHA_A, "/nowhere", run, names=["vet"],
                        since=FIRST)
        self.assertFalse(any("merge-base" in c["args"] for c in run.calls))
        self.assertEqual(got, {"every": "no dependency record for these "
                                        "steps"})

    def test_choose_fresh_too(self):
        run = FakeRun()
        pc.choose_fresh("/wt", SHA_A, "/nowhere", run, names=["vet"],
                        since=FIRST)
        self.assertFalse(any("merge-base" in c["args"] for c in run.calls))


class Tested(unittest.TestCase):

    def setUp(self):
        merge_only_on(self)

    def test_a_merge_only_green_is_never_matched_by_its_tree(self):
        state = empty()
        state["results"][SHA_A] = verdict(
            tier="quick", merge_only={"from": FIRST, "steps": ["vet"]})
        self.assertIsNone(pc.tested(state, TREE_1, T0, ok=True, quick=True))


class Worker(StateCase):

    def setUp(self):
        super().setUp()
        merge_only_on(self)
        self.posts = []

    def post(self, sha, state, description, context=None):
        self.posts.append((sha, state, description,
                           context or "vm/build-and-test"))
        return True

    def queue(self, state):
        state.setdefault("waiting", {})[SHA_A] = {
            "pr": 7, "since": pc.iso(T0 - datetime.timedelta(minutes=3))}
        self.write_state(state)

    def quick(self, run):
        os.makedirs(os.path.join(self.state_dir, "wt-quick", ".git"),
                    exist_ok=True)
        clock = iter([T0, T0 + datetime.timedelta(minutes=10)])
        return pc.worker("/repo", self.state_dir, SHA_A, 7, run,
                         self.lines.append, lambda: next(clock),
                         pc.tiered_poster(self.post, self.state_dir),
                         slot=pc.QUICK_SLOT + 1, quick=True)

    def run_for(self, **rules):
        return FakeRun(*git_rules(**rules),
                       (lambda a: "FETCH_HEAD" in a,
                        done([], 0, SHA_A + "\n")))

    def made(self, run):
        return [(c["args"][-1], c["env"]) for c in run.calls
                if c["args"][0] == "make"]

    def logged(self):
        return pathlib.Path(self.state_dir, "verdicts.log").read_text()

    def test_a_merge_only_head_runs_the_named_steps_from_its_parent(self):
        self.queue(green())
        run = self.run_for()
        self.assertEqual(self.quick(run), 0)
        made = self.made(run)
        self.assertEqual([name for name, _ in made],
                         ["fmt-check", "doc-check"])
        for _, env in made:
            self.assertEqual((env["CHECK_BASE"], env["CHECK_MERGE_ONLY"]),
                             (FIRST, FIRST))
        record = self.state()["results"][SHA_A]
        self.assertEqual((record["tier"], record["ok"]), ("quick", True))
        self.assertEqual(record["merge_only"], {
            "from": FIRST, "steps": ["fmt-check", "doc-check"]})
        self.assertEqual(record["steps"], pc.steps_digest())
        self.assertIn("VERDICT #7 aaaaaaaaaa: green", self.logged())
        self.assertIn(" merge-only from bbbbbbbbbb tier=quick", self.logged())
        final = self.posts[-1]
        self.assertEqual((final[1], final[3]), ("success", QUICK_CONTEXT))
        self.assertIn("merge-only from bbbbbbbbbb", final[2])
        self.assertTrue(any("merge-only: a clean merge onto bbbbbbbbbb"
                            in line for line in self.lines))
        # The process's steps are the whole list again.
        self.assertEqual(len(pc.STEPS), 5)

    def test_a_head_that_is_not_merge_only_runs_its_whole_tier(self):
        self.queue(empty())
        run = self.run_for()
        self.quick(run)
        self.assertEqual([name for name, _ in self.made(run)],
                         ["fmt-check", "vet", "doc-check"])
        record = self.state()["results"][SHA_A]
        self.assertNotIn("merge_only", record)
        # And its verdict says its steps, for a later merge onto it.
        self.assertEqual(record["steps"], pc.steps_digest())
        self.assertTrue(any("not merge-only: its first parent" in line
                            for line in self.lines))

    def test_labels_rerun_forces_a_whole_run(self):
        self.queue(green())
        run = self.run_for()
        with mock.patch.object(pc, "RERUN_LABEL", "rerun"), \
                mock.patch.object(pc, "forced",
                                           lambda state, sha: True):
            self.quick(run)
        self.assertEqual([name for name, _ in self.made(run)],
                         ["fmt-check", "vet", "doc-check"])

    def test_a_full_run_is_never_merge_only(self):
        self.write_state(green())
        os.makedirs(os.path.join(self.state_dir, "wt", ".git"),
                    exist_ok=True)
        clock = iter([T0, T0 + datetime.timedelta(minutes=10)])
        run = self.run_for()
        pc.worker("/repo", self.state_dir, SHA_A, 7, run, self.lines.append,
                  lambda: next(clock), ahead=True)
        self.assertEqual([name for name, _ in self.made(run)],
                         ["fmt-check", "vet", "test", "doc-check"])
        self.assertNotIn("merge_only", self.state()["results"][SHA_A])


if __name__ == "__main__":
    unittest.main()
