"""Tests for bin/forge-worktree-identity. Real git throughout where git's
scoping is the point; GitHub is faked."""
import contextlib
import io
import os
import shutil
import tempfile
import unittest

from agent_forge import config, github
from tests.helpers import EXAMPLE, Repo, example, load_tool

tool = load_tool("forge-worktree-identity")
LD_ID = 4242
LD_EMAIL = "4242+leaddevwidgetagent[bot]@users.noreply.github.com"
SSH = "git@github.com:example/widget.git"


def project():
    return config.Project(example(), str(EXAMPLE))


class BotUserId(unittest.TestCase):

    def lookup(self, user, minted=True):
        calls = []

        def call(url, token, scheme="Bearer", method="GET", body=None):
            calls.append((url, token))
            return 200, user
        tok = github.token
        github.token = (lambda *a, **k: "ghs_own") if minted else \
            (lambda *a, **k: (_ for _ in ()).throw(github.MintError(6, "no")))
        try:
            return github.bot_user_id(project(), "LeadDev", call), calls
        finally:
            github.token = tok

    def test_a_bot_answer_is_its_id_asked_with_the_agent_s_token(self):
        got, calls = self.lookup({"id": LD_ID, "type": "Bot"})
        self.assertEqual(got, LD_ID)
        self.assertEqual(calls, [("https://api.github.com/users/"
                                  "leaddevwidgetagent%5Bbot%5D", "ghs_own")])

    def test_a_user_that_is_not_a_bot_is_refused(self):
        self.assertIsNone(self.lookup({"id": 1, "type": "User"})[0])

    def test_without_a_token_it_asks_anonymously(self):
        got, calls = self.lookup({"id": LD_ID, "type": "Bot"}, minted=False)
        self.assertEqual((got, calls[0][1]), (LD_ID, None))

    def test_the_noreply_email(self):
        self.assertEqual(github.noreply_email(project(), "LeadDev", LD_ID),
                         LD_EMAIL)


class Worktrees(unittest.TestCase):

    def setUp(self):
        self.r = Repo(self)
        self.main_wt = os.path.join(self.r.dir, "main")
        self.wt = os.path.join(self.r.dir, "wt")
        self.r.git(self.r.dir, "init", "-q", "-b", "main", self.main_wt)
        self.r.git(self.main_wt, "remote", "add", "origin", SSH)
        self.r.git(self.main_wt, "config", "user.name", "Anonymous Agent")
        self.r.git(self.main_wt, "config", "user.email", "agent@example.org")
        self.r.git(self.main_wt, "commit", "-q", "--allow-empty", "-m", "base")
        self.r.git(self.main_wt, "worktree", "add", "-q", self.wt, "-b", "wt")
        self.helper = "!" + self.script("ours", "x-access-token", "ghs_ours")
        self.out, self.err = [], []

    def script(self, name, user, password):
        path = os.path.join(self.r.dir, name)
        with open(path, "w") as handle:
            handle.write("#!/bin/sh\n[ \"$1\" = get ] || exit 0\n"
                         "cat >/dev/null\nprintf 'username=%s\\npassword=%s\\n'\n"
                         % (user, password))
        os.chmod(path, 0o755)
        return path

    def main(self, *argv, cwd=None, lookup=lambda p, a: LD_ID):
        self.out, self.err = [], []
        return tool.main(list(argv), self.r.run(cwd or self.wt), project,
                         lookup, self.helper, self.out.append,
                         self.err.append)

    def read(self, cwd, *args):
        return self.r.git(cwd, *args, check=False).stdout

    def ident(self, cwd):
        return (self.read(cwd, "config", "--get", "user.name").strip(),
                self.read(cwd, "config", "--get", "user.email").strip())

    def fill(self, cwd):
        return self.r.git(cwd, "credential", "fill", input="protocol=https\n"
                          "host=github.com\npath=example/widget.git\n\n")


class Identity(Worktrees):

    def test_stamping_one_worktree_leaves_the_others(self):
        self.assertEqual(self.main("LeadDev"), 0)
        self.assertEqual(self.ident(self.wt), ("LeadDev", LD_EMAIL))
        self.assertEqual(self.ident(self.main_wt),
                         ("Anonymous Agent", "agent@example.org"))
        self.assertEqual(self.main("--check", "LeadDev", cwd=self.main_wt), 1)

    def test_check_refuses_an_inherited_identity(self):
        self.main("LeadDev")
        other = os.path.join(self.r.dir, "other")
        self.r.git(self.wt, "worktree", "add", "-q", other, "-b", "other")
        self.assertEqual(self.main("--check", "UIDev", cwd=other), 1)
        self.assertIn("commits as LeadDev", self.err[0])

    def test_check_writes_nothing(self):
        self.assertEqual(self.main("--check", "LeadDev"), 1)
        self.assertIn("run without --check", self.err[0])
        self.assertEqual(self.read(self.wt, "config", "--worktree", "--list",
                                   ), "")

    def test_unknown_agent_and_unresolvable_bot_are_2(self):
        self.assertEqual(self.main("Merger"), 2)
        self.assertEqual(self.main("LeadDev", lookup=lambda p, a: None), 2)
        self.assertIn("could not resolve leaddevwidgetagent[bot]", self.err[0])
        self.assertEqual(self.ident(self.wt),
                         ("Anonymous Agent", "agent@example.org"))


class PushApp(Worktrees):

    URL = "https://github.com/example/widget.git"

    def test_pushes_over_https_and_still_fetches_over_ssh(self):
        self.assertEqual(self.main("--push", "app", "LeadDev"), 0)
        self.assertIn("pushes as leaddevwidgetagent[bot]", self.out[-1])
        self.assertEqual(self.read(self.wt, "remote", "get-url", "--push",
                                   "origin").strip(), self.URL)
        self.assertEqual(self.read(self.wt, "remote", "get-url",
                                   "origin").strip(), SSH)

    def test_a_clone_of_another_repository_is_refused(self):
        self.r.git(self.wt, "remote", "set-url", "origin",
                   "git@github.com:example/other.git")
        self.assertEqual(self.main("--push", "app", "LeadDev"), 2)
        self.assertIn("origin is example/other, not the project's "
                      "repository example/widget", self.err[-1])
        self.assertIn("--repo example/other", self.err[-1])
        self.assertEqual(self.read(self.wt, "config", "--worktree", "--get",
                                   "remote.origin.pushurl"), "")

    def test_repo_names_the_clone_s_own_repository(self):
        self.r.git(self.wt, "remote", "set-url", "origin",
                   "https://github.com/Example/Other.git")
        self.assertEqual(self.main("--push", "app", "--repo", "example/other",
                                   "LeadDev"), 0)
        self.assertEqual(self.read(self.wt, "remote", "get-url", "--push",
                                   "origin").strip(),
                         "https://github.com/example/other.git")
        self.assertEqual(self.main("--check", "--push", "app", "--repo",
                                   "example/other", "LeadDev"), 0)

    def test_repo_must_be_the_origin(self):
        self.assertEqual(self.main("--push", "app", "--repo", "example/other",
                                   "LeadDev"), 2)
        self.assertIn("--repo example/other is not this clone's origin, "
                      "example/widget", self.err[-1])

    def test_check_fails_a_push_url_left_from_the_home_repository(self):
        self.main("--push", "app", "LeadDev")
        self.r.git(self.wt, "remote", "set-url", "origin",
                   "git@github.com:example/other.git")
        self.assertEqual(self.main("--check", "--push", "app", "LeadDev"), 2)
        self.assertEqual(self.main("--check", "--push", "app", "--repo",
                                   "example/other", "LeadDev"), 1)

    def test_an_origin_off_github_is_refused(self):
        self.r.git(self.wt, "remote", "set-url", "origin",
                   "https://example.org/widget.git")
        self.assertEqual(self.main("--push", "app", "LeadDev"), 2)
        self.assertIn("names no GitHub repository", self.err[-1])

    def test_repo_needs_push(self):
        with contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            tool.main(["--repo", "example/other", "LeadDev"])

    def test_only_this_worktree_changes(self):
        self.main("--push", "app", "LeadDev")
        self.assertEqual(self.read(self.main_wt, "remote", "get-url",
                                   "--push", "origin").strip(), SSH)
        shared = self.read(self.main_wt, "config", "--local", "--list")
        self.assertNotIn("pushurl", shared)
        self.assertNotIn("credential.", shared)

    def test_running_again_changes_nothing(self):
        path = os.path.join(self.main_wt, ".git", "worktrees", "wt",
                            "config.worktree")
        self.main("--push", "app", "LeadDev")
        with open(path) as handle:
            first = handle.read()
        self.assertEqual(self.main("--push", "app", "LeadDev"), 0)
        with open(path) as handle:
            self.assertEqual(handle.read(), first)

    def test_git_asks_only_our_helper_even_with_a_global_one(self):
        other = self.script("other", "someone", "their-secret")
        for key in ("credential.helper", tool.HELPER_KEY):
            self.r.git(self.r.dir, "config", "--global", key, "!" + other)
        self.assertIn("username=someone", self.fill(self.wt).stdout)
        self.main("--push", "app", "LeadDev")
        got = self.fill(self.wt).stdout
        self.assertIn("username=x-access-token\npassword=ghs_ours", got)
        self.assertNotIn("someone", got)

    def test_check_before_and_after(self):
        self.assertEqual(self.main("--check", "--push", "app", "LeadDev"), 1)
        self.main("LeadDev")
        self.assertEqual(self.main("--check", "--push", "app", "LeadDev"), 1)
        self.assertIn("does not push as LeadDev's App", self.err[0])
        self.main("--push", "app", "LeadDev")
        self.assertEqual(self.main("--check", "--push", "app", "LeadDev"), 0)

    def test_a_stale_helper_is_replaced_not_added_to(self):
        self.main("LeadDev")
        self.r.git(self.wt, "config", "--worktree", "--add", tool.HELPER_KEY,
                   "!old")
        self.main("--push", "app", "LeadDev")
        self.assertEqual(self.read(self.wt, "config", "--worktree",
                                   "--get-all", tool.HELPER_KEY),
                         "\n" + self.helper + "\n")

    def test_a_matching_value_at_another_scope_is_not_this_worktree_s(self):
        self.main("LeadDev")
        for key, values in tool.push_settings("example/widget",
                                              self.helper).items():
            for value in values:
                self.r.git(self.main_wt, "config", "--local", "--add", key,
                           value)
        self.assertEqual(self.main("--check", "--push", "app", "LeadDev"), 1)
        self.assertEqual(self.main("--push", "app", "LeadDev"), 0)

    def test_helper_names_the_helper_stored(self):
        stable = "!" + self.script("stable", "x-access-token", "ghs_ours")
        self.assertEqual(self.main("--push", "app", "--helper", stable,
                                   "LeadDev"), 0)
        self.assertEqual(self.read(self.wt, "config", "--worktree",
                                   "--get-all", tool.HELPER_KEY),
                         "\n" + stable + "\n")
        self.assertEqual(self.main("--check", "--push", "app", "--helper",
                                   stable, "LeadDev"), 0)
        # The default helper is not the one stored, so --check fails.
        self.assertEqual(self.main("--check", "--push", "app", "LeadDev"), 1)
        self.assertIn("ghs_ours", self.fill(self.wt).stdout)

    def test_helper_without_push_is_a_usage_error(self):
        for argv in (["--helper", "!x", "LeadDev"],
                     ["--push", "app", "--helper", "", "LeadDev"]):
            with self.subTest(argv=argv), \
                    self.assertRaises(SystemExit) as raised, \
                    contextlib.redirect_stderr(io.StringIO()):
                self.main(*argv)
            self.assertEqual(raised.exception.code, 2)

    def test_the_default_helper_is_the_one_beside_this_tool(self):
        self.assertEqual(tool.HELPER, "!" + os.path.join(
            tool.stable_bin(os.path.dirname(os.path.realpath(
                tool.__file__))), "forge-git-credential"))


class StableBin(unittest.TestCase):
    """agent-forge #648: a release's helper path outlives the release."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.realpath(self.tmp.name)

    def release(self, name="agent-forge"):
        """An installation in forge-install --versions' layout:
        `<install>` a link to `<install>.d/<sha>`."""
        install = os.path.join(self.root, name)
        release = os.path.join(install + ".d", "a" * 40)
        os.makedirs(os.path.join(release, "bin"))
        os.symlink(release, install)
        return install, os.path.join(release, "bin")

    def test_a_release_stores_the_installation_link(self):
        install, here = self.release()
        self.assertEqual(tool.stable_bin(here), os.path.join(install, "bin"))

    def test_it_survives_the_next_pin(self):
        # The link moves to a new release and the old one is deleted: the
        # path stored before still names a helper.
        install, here = self.release()
        stored = os.path.join(tool.stable_bin(here), "forge-git-credential")
        new = os.path.join(install + ".d", "b" * 40, "bin")
        os.makedirs(new)
        open(os.path.join(new, "forge-git-credential"), "w").close()
        os.remove(install)
        os.symlink(os.path.dirname(new), install)
        shutil.rmtree(os.path.dirname(here))
        self.assertTrue(os.path.exists(stored))

    def test_a_plain_checkout_stores_its_own_path(self):
        here = os.path.join(self.root, "agent-forge", "bin")
        os.makedirs(here)
        self.assertEqual(tool.stable_bin(here), here)

    def test_a_dot_d_without_its_link_stores_its_own_path(self):
        here = os.path.join(self.root, "agent-forge.d", "a" * 40, "bin")
        os.makedirs(here)
        self.assertEqual(tool.stable_bin(here), here)


if __name__ == "__main__":
    unittest.main()
