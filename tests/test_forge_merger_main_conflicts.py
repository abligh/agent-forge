"""agent-forge #667: an open pull request on the default branch whose
head no longer merges with it is told so, once per head."""

import os
import subprocess
import tempfile
import unittest

from tests import test_forge_merger as tfm

m = tfm.m


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True,
                          capture_output=True, text=True).stdout.strip()


class MainConflicts(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.repo = os.path.join(self.dir, "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        self.write("a.txt", "one\n")
        self.base = self.commit("base")
        git(self.repo, "checkout", "-q", "-b", "pr")
        self.write("a.txt", "pr\n")
        self.conflicting = self.commit("pr")
        git(self.repo, "checkout", "-q", "main")
        self.write("b.txt", "clean\n")
        git(self.repo, "checkout", "-q", "-b", "clean", "main")
        self.clean = self.commit("clean")
        git(self.repo, "checkout", "-q", "main")
        self.write("a.txt", "main\n")
        self.tip = self.commit("main moves")
        self.state = os.path.join(self.dir, "state")
        os.makedirs(self.state)
        self.lines = []

    def write(self, name, text):
        with open(os.path.join(self.repo, name), "w") as f:
            f.write(text)
        git(self.repo, "add", name)

    def commit(self, message):
        git(self.repo, "commit", "-q", "-m", message)
        return git(self.repo, "rev-parse", "HEAD")

    def tick(self, prs, candidates=(), said=None, live=True, github=None):
        github = github or tfm.FakeGitHub({})
        done = m.main_conflicts(self.state, self.repo, prs, list(candidates),
                                said or {}, github, live, self.tip,
                                m.now_utc(), self.lines.append)
        return done, github

    def test_a_conflicting_head_is_told_once(self):
        prs = [tfm.pr(5, head=self.conflicting, reviews=[]),
               tfm.pr(6, head=self.clean, reviews=[])]
        done, github = self.tick(prs)
        self.assertEqual([d["pr"] for d in done], [5])
        self.assertEqual(done[0]["paths"], ["a.txt"])
        self.assertEqual(len(github.writes), 1)
        body = github.writes[0][2]["body"]
        self.assertTrue(body.startswith("Not-a-review"))
        self.assertIn("`a.txt`", body)
        again, github = self.tick(prs)
        self.assertEqual((again, github.writes), ([], []))

    def test_told_again_only_for_a_new_head(self):
        self.tick([tfm.pr(5, head=self.conflicting)])
        git(self.repo, "checkout", "-q", "pr")
        self.write("c.txt", "more\n")
        newer = self.commit("still conflicts")
        git(self.repo, "checkout", "-q", "main")
        done, github = self.tick([tfm.pr(5, head=newer)])
        self.assertEqual(len(github.writes), 1)

    def test_candidates_drafts_layers_and_handed_back_heads_are_left(self):
        prs = [tfm.pr(5, head=self.conflicting),
               tfm.pr(6, head=self.conflicting, draft=True),
               tfm.pr(7, head=self.conflicting, base="b5"),
               tfm.pr(8, head=self.conflicting)]
        done, github = self.tick(prs, candidates=[prs[0]],
                                 said={"8": {"head": self.conflicting}})
        self.assertEqual((done, github.writes), ([], []))

    def test_dry_run_writes_nothing(self):
        done, github = self.tick([tfm.pr(5, head=self.conflicting)],
                                 live=False)
        self.assertEqual(github.writes, [])
        self.assertEqual(len(done), 1)
        self.assertFalse(os.path.exists(
            os.path.join(self.state, m.MAIN_CONFLICT_FILE)))

    def test_capped_per_tick(self):
        cap = m.MAIN_CONFLICT_PER_TICK
        m.MAIN_CONFLICT_PER_TICK = 1
        try:
            prs = [tfm.pr(5, head=self.conflicting),
                   tfm.pr(6, head=self.conflicting)]
            first, _ = self.tick(prs)
            second, _ = self.tick(prs)
        finally:
            m.MAIN_CONFLICT_PER_TICK = cap
        self.assertEqual([d["pr"] for d in first + second], [5, 6])


if __name__ == "__main__":
    unittest.main()


class Configured(unittest.TestCase):
    """configure() must set the module's MAIN_CONFLICTS, not a local of
    the same name: v0.4.257 shipped with it missing from the global list,
    so `merge.main_conflicts: true` never took effect."""

    def tearDown(self):
        m.configure(tfm.project())

    def test_the_setting_reaches_the_tick(self):
        m.configure(tfm.project(main_conflicts=True))
        self.assertIs(m.MAIN_CONFLICTS, True)

    def test_it_is_off_by_default(self):
        m.configure(tfm.project())
        self.assertIs(m.MAIN_CONFLICTS, False)
