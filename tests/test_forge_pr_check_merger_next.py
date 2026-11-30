"""Tests for labels.merger_next (designs/0043): with no fresh next.json,
as on another host's instance, the open pull request the Merger
labelled is the Merger's, and its head goes first."""

import datetime
import json
import os
import unittest

from agent_forge import config
from tests.helpers import example
from tests.test_forge_pr_check import (REPO, SHA_A, SHA_B, SHA_C, T0,
                                       FakeRun, StateCase, done, is_pulls,
                                       pc)
from tests.test_forge_pr_check_instances import with_mac

LABEL = "Merger:next"


def labelled_project(instance=None):
    data = with_mac() if instance else example()
    data.setdefault("labels", {})["merger_next"] = LABEL
    return config.Project(data, None), instance


def rows(*heads):
    """open_heads' TSV for (pr, sha, labels) triples."""
    return "".join("%d\t%s\t%s\tfalse\t\t%s\n" % (pr, sha, REPO,
                                                   json.dumps(labels))
                   for pr, sha, labels in heads)


class MergerNext(StateCase):

    def setUp(self):
        super().setUp()
        pc.configure(*labelled_project())
        self.addCleanup(pc.configure, config.Project(example(), None))
        # #7 is the oldest, so it goes first unless something says not.
        self.write_state({"waiting": {SHA_A: {
            "pr": 7, "since": pc.iso(T0 - datetime.timedelta(hours=1))}}})

    def tick(self, heads, merger_dir=None):
        run = FakeRun((is_pulls, done([], 0, rows(*heads))))
        self.spawned = []
        pc.tick(self.state_dir, "tok", run,
                lambda *a: self.spawned.append(a), self.lines.append,
                when=T0, slots=1, merger_dir=merger_dir)
        return [a[2] for a in self.spawned]

    def merger_says(self, pr, age=datetime.timedelta(minutes=1)):
        merger = os.path.join(self._tmp.name, "merger")
        os.makedirs(merger, exist_ok=True)
        with open(os.path.join(merger, "next.json"), "w") as handle:
            json.dump({"at": pc.iso(T0 - age), "pr": pr}, handle)
        return merger

    def test_the_labelled_one_goes_first_without_next_json(self):
        self.assertEqual(self.tick([(7, SHA_A, []), (8, SHA_B, [LABEL])]),
                         [8])
        self.assertEqual(self.lines, ["STARTED #8 bbbbbbbbbb; 1 waiting, "
                                      "first: the Merger waits on it"])

    def test_a_fresh_next_json_wins(self):
        self.assertEqual(self.tick(
            [(7, SHA_A, []), (8, SHA_B, [LABEL]), (9, SHA_C, [])],
            self.merger_says(9)), [9])

    def test_a_stale_next_json_gives_way_to_the_label(self):
        self.assertEqual(self.tick(
            [(7, SHA_A, []), (8, SHA_B, [LABEL]), (9, SHA_C, [])],
            self.merger_says(9, pc.MERGER_FRESH * 2)), [8])

    def test_two_labelled_name_nothing(self):
        self.assertEqual(self.tick(
            [(7, SHA_A, []), (8, SHA_B, [LABEL]), (9, SHA_C, [LABEL])]),
            [7])

    def test_off_without_the_key(self):
        pc.configure(config.Project(example(), None))
        self.assertIsNone(pc.MERGER_NEXT_LABEL)
        self.assertEqual(self.tick([(7, SHA_A, []), (8, SHA_B, [LABEL])]),
                         [7])

    def test_an_instance_reads_it_too(self):
        # The instance has no next.json: its host isn't the Merger's.
        pc.configure(*labelled_project("mac"))
        self.assertFalse(pc.MERGER_FIRST)
        self.assertEqual(pc.MERGER_NEXT_LABEL, LABEL)
        self.assertEqual(self.tick([(7, SHA_A, []), (8, SHA_B, [LABEL])]),
                         [8])


class Labelled(unittest.TestCase):

    def tearDown(self):
        pc.configure(config.Project(example(), None))

    def test_exactly_one(self):
        pc.configure(*labelled_project())
        heads = [(7, SHA_A, REPO, False, "", ["x"]),
                 (8, SHA_B, REPO, False, "", [LABEL, "x"])]
        self.assertEqual(pc.merger_labelled(heads), 8)
        self.assertIsNone(pc.merger_labelled(
            heads + [(9, SHA_C, REPO, False, "", [LABEL])]))
        self.assertIsNone(pc.merger_labelled(heads[:1]))
        # A head listed without labels carries none.
        self.assertIsNone(pc.merger_labelled([(7, SHA_A, REPO, False)]))

    def test_none_when_off(self):
        self.assertIsNone(pc.merger_labelled(
            [(8, SHA_B, REPO, False, "", [LABEL])]))


if __name__ == "__main__":
    unittest.main()
