"""The Merger's predicted commits are dated by their inputs, not 2000.

A train that lands fast-forwards the default branch onto its
predictions, so a fixed date put hundreds of commits on main dated
2000-01-01, outside every date range a search asks for.
"""

import os
import subprocess
import tempfile
import unittest

from tests.test_forge_merger import m


def git(repo, *args, date=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    return subprocess.run(["git", "-C", repo] + list(args), check=True,
                          capture_output=True, text=True,
                          env=env).stdout.strip()


class AheadDate(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        git(self.repo, "init", "-q")
        tree = git(self.repo, "write-tree")
        self.old = git(self.repo, "commit-tree", tree, "-m", "old",
                       date="@1764000000 +0000")
        self.new = git(self.repo, "commit-tree", tree, "-m", "new",
                       date="@1764600000 +0000")
        self.tree = tree

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_newest_input_dates_it(self):
        self.assertEqual(m.ahead_date(self.repo, [self.old, self.new]),
                         "@1764600000 +0000")
        self.assertEqual(m.ahead_date(self.repo, [self.new, self.old]),
                         "@1764600000 +0000")

    def test_a_commit_made_from_the_same_inputs_is_the_same(self):
        def make():
            return subprocess.run(
                ["git", "-C", self.repo, "commit-tree", "--no-gpg-sign",
                 self.tree, "-p", self.old, "-m", "forge-merger: #5 ahead"],
                capture_output=True, text=True, check=True,
                env=m.ahead_env(self.repo, [self.old, self.new])
            ).stdout.strip()
        first = make()
        self.assertEqual(make(), first)
        self.assertEqual(git(self.repo, "show", "-s", "--format=%ct %an",
                             first), "1764600000 forge-merger")

    def test_unreadable_inputs_fall_back_to_the_fixed_date(self):
        self.assertEqual(m.ahead_date(self.repo, ["0" * 40]), m.AHEAD_DATE)
        self.assertEqual(m.ahead_date(None, [self.old]), m.AHEAD_DATE)
        self.assertEqual(m.ahead_date(self.repo, []), m.AHEAD_DATE)
        self.assertEqual(m.ahead_env()["GIT_COMMITTER_DATE"], m.AHEAD_DATE)


if __name__ == "__main__":
    unittest.main()
