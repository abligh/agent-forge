"""Tests for merge.test_ahead.blocked_by in forge-merger (designs/0035,
first amendment, section 2): a pull request held only by a
`Blocked-by:` naming queued, approved pull requests is predicted
straight after the last of them, and stays held until they merge."""

import json
import os
import unittest

from agent_forge import config
from tests import test_forge_merger as tfm
from tests.helpers import example

m = tfm.m
T1 = tfm.T1


def pr(number, body="", base="main", branch=None):
    got = tfm.pr(number, body=body, base=base)
    if branch:
        got["headRefName"] = branch
    return got


class BlockedWaiting(unittest.TestCase):

    def test_only_those_held_by_open_pull_requests(self):
        prs = [pr(5), pr(6, "Blocked-by: #5"), pr(7, "Blocked-by: #5, #90"),
               pr(8, "Blocked-by: #5"), pr(9, "Blocked-by: #5", base="b5")]
        held = {"6": "Blocked-by: #5", "7": "Blocked-by: #5, #90",
                "8": "labelled hold", "9": "Blocked-by: #5"}
        # #90 is an open issue: #7 stays held. #8 is held for something
        # else, #9 isn't on the default branch.
        found = m.blocked_waiting(prs, held, {5, 6, 7, 8, 9, 90}, None)
        self.assertEqual({n: sorted(named) for n, (_, named) in
                          found.items()}, {6: [5]})

    def test_not_one_that_would_be_held_anyway(self):
        unapproved = dict(pr(6, "Blocked-by: #5"), reviews=[])
        self.assertEqual(m.blocked_waiting(
            [pr(5), unapproved], {"6": "Blocked-by: #5"}, {5, 6}, None), {})


class BlockedFollowers(unittest.TestCase):

    def ready(self, *items):
        return {p["number"]: (p, {"oid": "x"}, set(named))
                for p, named in items}

    def test_after_the_last_of_its_blockers(self):
        five, six, seven = pr(5), pr(6), pr(7)
        eight, nine = pr(8), pr(9)
        of = m.blocked_followers([five, six, seven], None, self.ready(
            (eight, {5, 6}), (nine, {8})))
        self.assertEqual([p["number"] for p, _ in of(five)], [])
        # #8 waits for #6, the later of its blockers; #9 for #8.
        self.assertEqual([p["number"] for p, _ in of(six)], [8, 9])
        self.assertEqual(of(seven), [])

    def test_after_a_stack_layer_and_its_base(self):
        five, layer, eight = pr(5), pr(10, base="b5"), pr(8)
        of = m.blocked_followers(
            [five], lambda p: [(layer, {})] if p is five else [],
            self.ready((eight, {10})))
        self.assertEqual([p["number"] for p, _ in of(five)], [10, 8])

    def test_one_whose_blocker_isnt_queued_is_left_out(self):
        five, eight = pr(5), pr(8)
        of = m.blocked_followers([five], None, self.ready((eight, {5, 6})))
        self.assertEqual(of(five), [])


class WithLayersDefer(unittest.TestCase):

    def test_one_that_cant_join_a_running_batch_goes_first_next(self):
        five, six, seven, eight = pr(5), pr(6), pr(7), pr(8)
        last = {"entries": [{"pr": 5, "head": five["headRefOid"]},
                            {"pr": 6, "head": six["headRefOid"]}],
                "batch": {"size": 2}}
        layers_of = lambda p: [(eight, {})] if p is five else []
        got, owed = m.with_layers([five, six, seven], layers_of, last, 2,
                                  frozenset({8}))
        self.assertEqual([p["number"] for p in got], [5, 6, 8, 7])
        # A stack's layer is left out, as before.
        got, _ = m.with_layers([five, six, seven], layers_of, last, 2)
        self.assertEqual([p["number"] for p in got], [5, 6, 7])

    def test_into_a_batch_not_yet_run(self):
        five, six, eight = pr(5), pr(6), pr(8)
        got, owed = m.with_layers(
            [five, six], lambda p: [(eight, {})] if p is five else [], {}, 2,
            frozenset({8}))
        self.assertEqual([p["number"] for p in got], [5, 8, 6])
        self.assertEqual(owed, [6])


class Configuration(unittest.TestCase):

    def test_it_needs_batches(self):
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {
            "batch": 2, "blocked_by": True}
        self.assertEqual(config.check(data), [])
        data["merge"]["test_ahead"] = {"batch": 1, "batches": 1,
                                       "trains": "off", "blocked_by": True}
        self.assertEqual(config.check(data), [
            "merge.test_ahead.blocked_by needs merge.test_ahead.batch "
            "above 1"])

    def test_off_by_default(self):
        m.configure(tfm.project(test_ahead={"batch": 2}))
        self.addCleanup(m.configure, tfm.project())
        self.assertIs(m.AHEAD_BLOCKED_BY, False)
        m.configure(tfm.project(test_ahead={"batch": 2, "blocked_by": True}))
        self.assertIs(m.AHEAD_BLOCKED_BY, True)


class BlockedTick(tfm.RepoCase):
    """A live tick predicts a blocked pull request after its blocker."""

    item = tfm.Decide.item
    tick = tfm.Tick.tick

    def setUp(self):
        super().setUp()
        self.advance_main()
        self.head = self.repo.merge("origin/main")
        self.repo.publish_pr(5, self.head)
        self.addCleanup(m.configure, tfm.project())

    def blocked(self, number=6, body="Blocked-by: #5"):
        self.repo.branch("other", "origin/main")
        sha = self.repo.commit("o.txt", "other\n", "other")
        self.repo.publish_pr(number, sha)
        self.repo.branch("feature", "feature")
        return tfm.pr(number, T1, head=sha, body=body,
                      reviews=[tfm.review(tfm.REVIEWER, oid=sha)])

    def ahead(self):
        return m.load_json(os.path.join(self.state, m.AHEAD_FILE), {})

    def run_tick(self, ahead):
        m.configure(tfm.project(test_ahead=ahead))
        record, _ = self.tick([self.item(), self.blocked()],
                              conclusions=(None,), live=True)
        return record

    def test_it_joins_its_blockers_batch_and_stays_held(self):
        record = self.run_tick({"batch": 2, "blocked_by": True})
        self.assertEqual(record["held"]["6"], "Blocked-by: #5")
        self.assertEqual(record["batch"], [5, 6])
        self.assertEqual([e["pr"] for e in self.ahead()["entries"]], [5, 6])
        self.assertEqual([d["pr"] for d in record["decisions"]], [5])

    def test_in_a_train_too(self):
        record = self.run_tick({"batch": 2, "batches": 1, "trains": "live",
                                "blocked_by": True})
        self.assertEqual(record["batch"], [5, 6])
        self.assertEqual(record["trains"], [[5, 6]])

    def test_without_the_key_it_waits(self):
        for ahead in ({"batch": 2}, {"batch": 2, "batches": 1,
                                     "trains": "live"}):
            record = self.run_tick(ahead)
            self.assertEqual(record["held"]["6"], "Blocked-by: #5")
            self.assertEqual([e["pr"] for e in self.ahead()["entries"]],
                             [5])

    def test_its_blocker_merges_on_the_batchs_green(self):
        # Held as blocked, it still counts as the batch's: the batch
        # holds, and #5 merges covered by its top.
        m.configure(tfm.project(test_ahead={"batch": 2, "blocked_by": True}))
        six = self.blocked()
        self.tick([self.item(), six], conclusions=(None,), live=True)
        top = self.ahead()["entries"][1]
        self.assertEqual(top["pr"], 6)
        green = {"results": {top["sha"]: {"tree": top["tree"], "ok": True}}}
        covered = {tfm.SLUG + "/commits/": [tfm.status(
            description="green: covered by batch #6 (tested as 1234567890)")]}
        record, _ = self.tick([self.item(), six], extra=covered,
                              check_state=green, minutes=1, live=True)
        self.assertEqual(record["decisions"][0]["action"], "MERGE")
        self.assertIs(record["decisions"][0]["covered"], True)
        # Without the key, #6 isn't the batch's, and #5 waits.
        m.configure(tfm.project(test_ahead={"batch": 2}))
        record, _ = self.tick([self.item(), six], extra=covered,
                              check_state=green, minutes=2)
        self.assertEqual(record["decisions"][0]["action"], "WAIT")

    def test_a_blocker_that_is_an_issue_keeps_it_out(self):
        m.configure(tfm.project(test_ahead={"batch": 2, "blocked_by": True}))
        record, _ = self.tick(
            [self.item(), self.blocked(body="Blocked-by: #5, #77")],
            issues=(77,), conclusions=(None,), live=True)
        self.assertEqual(record["held"]["6"], "Blocked-by: #5, #77")
        self.assertEqual([e["pr"] for e in self.ahead()["entries"]], [5])
        # Once the issue is closed, only #5 holds it.
        record, _ = self.tick(
            [self.item(), self.blocked(body="Blocked-by: #5, #77")],
            conclusions=(None,), live=True, minutes=1)
        self.assertEqual([e["pr"] for e in self.ahead()["entries"]], [5, 6])


if __name__ == "__main__":
    unittest.main()
