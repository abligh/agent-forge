"""Tests for forge-pr-check's checks.lower_layers_first
(docs/designs/0068): a head with fewer open pull requests beneath it in
its stack is checked first."""

import datetime
import unittest

from agent_forge import config
from tests.helpers import example
from tests.test_forge_pr_check import (
    REPO, SHA_A, SHA_B, SHA_C, T0, FakeRun, StateCase, done, is_pulls, pc)

SHA_D = "d" * 40
SHA_E = "e" * 40
LEAD = "leaddevwidgetagent[bot]"


def layers_on(test, on=True, **checks):
    """checks.lower_layers_first `on` for one test, with `checks` too."""
    data = example()
    data["checks"]["lower_layers_first"] = on
    data["checks"].update(checks)
    pc.configure(config.Project(data, None))
    test.addCleanup(pc.configure, config.Project(example(), None))


def ago(minutes):
    return pc.iso(T0 - datetime.timedelta(minutes=minutes))


def head(pr, sha, ref, base, repo=REPO, draft=False):
    """An open_heads tuple."""
    return (pr, sha, repo, draft, "", [], ref, base)


def waiting(**entries):
    """A state whose waiting heads are `entries`, sha -> entry."""
    return {"waiting": dict(entries), "results": {}, "refused": {}}


class Configure(unittest.TestCase):

    def tearDown(self):
        pc.configure(config.Project(example(), None))

    def test_off_unless_configured(self):
        self.assertFalse(pc.LOWER_LAYERS_FIRST)

    def test_on(self):
        layers_on(self)
        self.assertTrue(pc.LOWER_LAYERS_FIRST)

    def test_an_instance_keeps_its_own_order(self):
        data = example()
        data["checks"]["lower_layers_first"] = True
        data["checks"]["instances"] = {"mac": {
            "context": "mac/build", "steps": [{"name": "m", "run": ["m"]}]}}
        pc.configure(config.Project(data, None), "mac")
        self.assertFalse(pc.LOWER_LAYERS_FIRST)

    def test_the_configuration_checks_it(self):
        data = example()
        data["checks"]["lower_layers_first"] = "yes"
        self.assertEqual(config.check(data), [
            "checks.lower_layers_first must be true or false"])
        data["checks"]["lower_layers_first"] = True
        self.assertEqual(config.check(data), [])

    def test_refused_in_an_instance_block(self):
        data = example()
        data["checks"]["instances"] = {"mac": {
            "context": "mac/build", "lower_layers_first": True,
            "steps": [{"name": "m", "run": ["m"]}]}}
        self.assertEqual(config.check(data), [
            "checks.instances.mac.lower_layers_first: only checks may set "
            "it, since it belongs to the context the Merger requires"])


class OpenHeads(unittest.TestCase):

    def test_reads_the_branches(self):
        text = "7\t%s\t%s\tfalse\t%s\t[]\tlayer\tbase\n" % (SHA_A, REPO, LEAD)
        run = FakeRun((is_pulls, done([], 0, text)))
        self.assertEqual(pc.open_heads("t", run),
                         [(7, SHA_A, REPO, False, LEAD, [], "layer", "base")])
        asked = " ".join(run.calls[0]["args"])
        self.assertIn(".head.ref", asked)
        self.assertIn(".base.ref", asked)

    def test_a_short_line_has_no_branches(self):
        text = "7\t%s\t%s\tfalse\n" % (SHA_A, REPO)
        run = FakeRun((is_pulls, done([], 0, text)))
        self.assertEqual(pc.open_heads("t", run)[0][6:], ("", ""))


class Depths(unittest.TestCase):

    def test_a_stack(self):
        self.assertEqual(pc.layer_depths([
            head(1, SHA_A, "one", "main"),
            head(2, SHA_B, "two", "one"),
            head(3, SHA_C, "three", "two"),
            head(4, SHA_D, "beside", "one")]), {1: 0, 2: 1, 3: 2, 4: 1})

    def test_a_base_no_open_pull_request_has_is_the_bottom(self):
        self.assertEqual(pc.layer_depths([
            head(1, SHA_A, "one", "release"),
            head(2, SHA_B, "two", "one")]), {1: 0, 2: 1})

    def test_a_fork_branch_is_no_layer(self):
        # A fork's branch of the same name isn't this repository's.
        self.assertEqual(pc.layer_depths([
            head(1, SHA_A, "one", "main", repo="someone/widget"),
            head(2, SHA_B, "two", "one")]), {1: 0, 2: 0})

    def test_a_cycle_of_bases_ends(self):
        self.assertEqual(pc.layer_depths([
            head(1, SHA_A, "one", "two"),
            head(2, SHA_B, "two", "one"),
            head(3, SHA_C, "three", "one")]), {1: 1, 2: 1, 3: 2})

    def test_short_tuples_are_depth_zero(self):
        self.assertEqual(pc.layer_depths([(1, SHA_A, REPO, False)]), {1: 0})


class NoteHeads(unittest.TestCase):

    def note(self, state, depths):
        pc.note_heads(state, [head(1, SHA_A, "one", "main"),
                              head(2, SHA_B, "two", "one")], T0, None,
                      out=lambda *a: None, depths=depths)

    def test_the_depth_is_kept_on_the_head(self):
        layers_on(self)
        state = waiting()
        self.note(state, {1: 0, 2: 1})
        self.assertNotIn("depth", state["waiting"][SHA_A])
        self.assertEqual(state["waiting"][SHA_B]["depth"], 1)

    def test_it_falls_as_the_layers_beneath_merge(self):
        layers_on(self)
        state = waiting()
        self.note(state, {1: 0, 2: 1})
        self.note(state, {1: 0, 2: 0})
        self.assertNotIn("depth", state["waiting"][SHA_B])

    def test_off_keeps_none(self):
        layers_on(self, on=False)
        state = waiting(**{SHA_B: {"pr": 2, "since": ago(1), "depth": 3}})
        self.note(state, {1: 0, 2: 1})
        self.assertNotIn("depth", state["waiting"][SHA_B])


class Order(unittest.TestCase):
    """next_head and lane_head with depth."""

    def test_a_lower_layer_goes_before_an_older_upper_one(self):
        layers_on(self)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(10)},
            SHA_B: {"pr": 2, "since": ago(60), "depth": 1}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_A, 1))

    def test_off_the_oldest_goes_first(self):
        layers_on(self, on=False)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(10)},
            SHA_B: {"pr": 2, "since": ago(60), "depth": 1}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_B, 2))

    def test_it_never_bars(self):
        layers_on(self)
        state = waiting(**{SHA_B: {"pr": 2, "since": ago(60), "depth": 4}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_B, 2))

    def test_the_same_depth_keeps_the_present_order(self):
        layers_on(self)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(10), "depth": 1},
            SHA_B: {"pr": 2, "since": ago(60), "depth": 1},
            SHA_C: {"pr": 3, "since": ago(90), "depth": 2}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_B, 2))

    def test_urgent_keeps_its_order(self):
        layers_on(self)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(10), "urgent": True},
            SHA_B: {"pr": 2, "since": ago(60), "depth": 2, "urgent": True}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_B, 2))

    def test_the_mergers_own_goes_before_depth(self):
        layers_on(self)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(60)},
            SHA_B: {"pr": 2, "since": ago(10), "depth": 3}})
        self.assertEqual(pc.next_head(state, first_pr=2, when=T0), (SHA_B, 2))

    def test_first_authors_go_before_depth(self):
        layers_on(self, first_authors=["LeadDev"])
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(60)},
            SHA_B: {"pr": 2, "since": ago(10), "depth": 3, "author": LEAD}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_B, 2))

    def test_a_failure_to_prepare_still_goes_behind(self):
        layers_on(self)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(60), "errors": 1},
            SHA_B: {"pr": 2, "since": ago(10), "depth": 3}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_B, 2))

    def test_merge_order_terms_go_before_depth(self):
        layers_on(self, order="merge")
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(60)},
            SHA_B: {"pr": 2, "since": ago(10), "depth": 1},
            SHA_C: {"pr": 3, "since": ago(90)}})
        self.assertEqual(pc.next_head(state, when=T0, unblocks={2},
                                      blocked={3}), (SHA_B, 2))
        self.assertEqual(pc.next_head(state, when=T0, blocked={3}),
                         (SHA_A, 1))

    def test_approved_after_the_mergers_own_and_predictions(self):
        layers_on(self, approved_first=True)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(10), "approved": True},
            SHA_B: {"pr": 2, "since": ago(60), "depth": 2, "approved": True},
            SHA_C: {"pr": 3, "since": ago(70), "depth": 1, "approved": True}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_A, 1))
        self.assertEqual(pc.next_head(state, when=T0, queued={2}),
                         (SHA_B, 2))
        self.assertEqual(pc.next_head(state, first_pr=3, when=T0),
                         (SHA_C, 3))

    def test_approved_depth_goes_before_held(self):
        layers_on(self, approved_first=True)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(10), "approved": True},
            SHA_B: {"pr": 2, "since": ago(60), "depth": 1, "approved": True}})
        # A held base still goes before a layer on it.
        self.assertEqual(pc.next_head(state, when=T0, blocked={1}),
                         (SHA_A, 1))

    def test_approved_depth_goes_before_overdue(self):
        layers_on(self, approved_first=True, max_wait_minutes=30)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(10), "queued": ago(10),
                    "approved": True},
            SHA_B: {"pr": 2, "since": ago(90), "queued": ago(90),
                    "depth": 1, "approved": True}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_A, 1))

    def test_overdue_by_depth_first(self):
        layers_on(self, max_wait_minutes=30)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(40)},
            SHA_B: {"pr": 2, "since": ago(90), "depth": 1},
            SHA_C: {"pr": 3, "since": ago(5)}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_A, 1))

    def test_overdue_still_before_the_rest(self):
        layers_on(self, max_wait_minutes=30)
        state = waiting(**{
            SHA_B: {"pr": 2, "since": ago(90), "depth": 1},
            SHA_C: {"pr": 3, "since": ago(5)}})
        self.assertEqual(pc.next_head(state, when=T0), (SHA_B, 2))

    def test_the_fast_lane(self):
        layers_on(self)
        state = waiting(**{
            SHA_A: {"pr": 1, "since": ago(10)},
            SHA_B: {"pr": 2, "since": ago(60), "depth": 1},
            SHA_E: {"pr": 5, "since": ago(90), "depth": 2, "errors": 1}})
        cheap = {SHA_A, SHA_B, SHA_E}
        self.assertEqual(pc.lane_head(state, cheap, when=T0), (SHA_A, 1))
        layers_on(self, on=False)
        self.assertEqual(pc.lane_head(state, cheap, when=T0), (SHA_B, 2))

    def test_an_odd_depth_counts_as_none(self):
        layers_on(self)
        for odd in (True, "2", -1, None):
            state = waiting(**{
                SHA_A: {"pr": 1, "since": ago(10), "depth": 1},
                SHA_B: {"pr": 2, "since": ago(60), "depth": odd}})
            self.assertEqual(pc.next_head(state, when=T0), (SHA_B, 2))


class Tick(StateCase):

    def tick(self):
        text = "".join("%d\t%s\t%s\tfalse\t\t[]\t%s\t%s\n" % row for row in [
            (7, SHA_A, REPO, "base", "main"),
            (8, SHA_B, REPO, "layer", "base"),
            (9, SHA_C, REPO, "top", "layer")])
        run = FakeRun((is_pulls, done([], 0, text)))
        self.spawned = []
        pc.tick(self.state_dir, "tok", run,
                lambda *a: self.spawned.append(a), self.lines.append,
                when=T0, slots=1)

    def test_the_base_starts_first_and_the_layers_keep_their_depth(self):
        layers_on(self)
        self.write_state(waiting(**{
            SHA_C: {"pr": 9, "since": ago(90), "queued": ago(90)},
            SHA_B: {"pr": 8, "since": ago(60), "queued": ago(60)}}))
        self.tick()
        self.assertEqual(self.spawned[0][1:3], (SHA_A, 7))
        got = self.state()["waiting"]
        self.assertEqual((got[SHA_B].get("depth"), got[SHA_C].get("depth")),
                         (1, 2))

    def test_off_the_oldest_starts_first(self):
        layers_on(self, on=False)
        self.write_state(waiting(**{
            SHA_C: {"pr": 9, "since": ago(90), "queued": ago(90)}}))
        self.tick()
        self.assertEqual(self.spawned[0][1:3], (SHA_C, 9))
        self.assertNotIn("depth", self.state()["waiting"][SHA_C])


if __name__ == "__main__":
    unittest.main()
