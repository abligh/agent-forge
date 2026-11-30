"""agent-forge #622: an approved pull request held by a `Defer-until:`
that isn't a time is told so once per head and value."""

import tempfile
import unittest

from tests import test_forge_merger as tfm

m = tfm.m


class Undated(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_reason_names_the_value(self):
        pr = tfm.pr(5, body="Defer-until: #4 merges")
        _, why = m.eligible(pr, {5}, m.now_utc())
        self.assertEqual(m.UNDATED_RE.match(why).group(1), "#4 merges")

    def test_a_time_is_not_undated(self):
        pr = tfm.pr(5, body="Defer-until: 2999-01-01T00:00:00Z")
        _, why = m.eligible(pr, {5}, m.now_utc())
        self.assertIsNone(m.UNDATED_RE.match(why))

    def test_said_once_per_head_and_value(self):
        github = tfm.FakeGitHub({})
        prs = [tfm.pr(5, head="a" * 40)]
        first = m.tell_undated(self.dir, github, prs, {5: "#4 merges"}, True)
        again = m.tell_undated(self.dir, github, prs, {5: "#4 merges"}, True)
        self.assertEqual([e["result"] for e in first + again],
                         ["done", "already said"])
        self.assertEqual(len(github.writes), 1)
        body = github.writes[0][2]["body"]
        self.assertTrue(body.startswith("Not-a-review"))
        self.assertIn("`Defer-until: #4 merges`", body)
        self.assertIn("Blocked-by: #N", body)

    def test_a_new_head_is_told_again(self):
        github = tfm.FakeGitHub({})
        m.tell_undated(self.dir, github, [tfm.pr(5, head="a" * 40)],
                       {5: "#4 merges"}, True)
        m.tell_undated(self.dir, github, [tfm.pr(5, head="b" * 40)],
                       {5: "#4 merges"}, True)
        self.assertEqual(len(github.writes), 2)

    def test_dry_run_writes_nothing(self):
        github = tfm.FakeGitHub({})
        told = m.tell_undated(self.dir, github, [tfm.pr(5)],
                              {5: "soon"}, False)
        self.assertEqual(github.writes, [])
        self.assertNotIn("result", told[0])


if __name__ == "__main__":
    unittest.main()
