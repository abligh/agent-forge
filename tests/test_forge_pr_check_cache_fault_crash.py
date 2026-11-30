"""Tests for `checks.cache_fault_crash` in forge-pr-check (agent-forge
#688): a step that dies by a signal in a crate the tree changes nothing
of, nor of what it depends on, is the slot's corrupt build of it: the
crate's caches go, and the head runs again once, at once."""

import os
import pathlib
import unittest

from agent_forge import config
from tests.helpers import example
from tests import test_forge_pr_check as base
from tests.test_forge_pr_check import SHA_A, FakeRun, done, pc

BASE = "b" * 40
PATTERN = (r"FAILED (?P<crate>[^/\s]+)/\S+ \S+ "
           r"\(killed by (?P<signal>SIG[A-Z0-9]+)\)")
TEST_CRASH = (
    "error: test failed, to rerun pass `-p my-widget --lib`\n\nCaused by:\n"
    "  process didn't exit successfully: `/s/cargo-target/debug/deps/"
    "my_widget-0123456789abcdef` (signal: 11, SIGSEGV: invalid memory "
    "reference)\n")
RUSTC_CRASH = (
    "error: could not compile `my-widget` (lib)\n\nCaused by:\n"
    "  process didn't exit successfully: `/t/bin/rustc --crate-name "
    "my_widget --edition=2024 crates/widget/src/lib.rs` (signal: 11, "
    "SIGSEGV: invalid memory reference)\n")
PROBE = ("  process didn't exit successfully: `/t/bin/rustc - --crate-name "
         "___ --print=file-names` (signal: 9, SIGKILL: kill)\n")

MANIFESTS = {
    "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n'
                  '[workspace.dependencies]\n'
                  'core = { path = "crates/core" }\n',
    "crates/widget/Cargo.toml": '[package]\nname = "my-widget"\n'
                                '[dependencies]\ncore = { workspace = true }\n'
                                'serde = "1"\n'
                                '[dev-dependencies]\n'
                                'helper = { path = "../helper" }\n',
    "crates/core/Cargo.toml": '[package]\nname = "core"\n',
    "crates/helper/Cargo.toml": '[package]\nname = "helper"\n',
    "crates/other/Cargo.toml": '[package]\nname = "other"\n'
                               '[dependencies]\n'
                               'my-widget = { path = "../widget" }\n',
}
FILES = sorted(MANIFESTS) + ["crates/widget/src/lib.rs",
                             "crates/widget/tests/packed.rs",
                             "crates/core/src/lib.rs",
                             "crates/other/src/main.rs", "Cargo.lock"]


def configured(signals=("SIGSEGV", "SIGBUS"), patterns=(PATTERN,),
               instance=None):
    data = example()
    if signals is not None:
        data["checks"]["cache_fault_crash"] = {
            "signals": list(signals), "patterns": list(patterns)}
    if instance:
        data["checks"]["instances"] = {instance: {
            "context": "other/check", "steps": [{"name": "t",
                                                 "run": ["true"]}]}}
    pc.configure(config.Project(data, None), instance)


def write_tree(wt):
    for path, text in MANIFESTS.items():
        full = os.path.join(wt, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        pathlib.Path(full).write_text(text)


def git_rules(wt, changed, diff_rc=0):
    """FakeRun rules for the git that untouched_crash asks in wt."""
    return [
        (lambda a: a[:4] == ["git", "-C", wt, "merge-base"],
         done([], 0, BASE + "\n")),
        (lambda a: a[:4] == ["git", "-C", wt, "diff"],
         done([], diff_rc, "".join(p + "\n" for p in changed))),
        (lambda a: a[:4] == ["git", "-C", wt, "ls-files"],
         done([], 0, "\0".join(FILES) + "\0")),
    ]


class CrashUnits(unittest.TestCase):

    def tearDown(self):
        pc.configure(config.Project(example(), None))

    def test_a_test_binary_cargo_reports(self):
        configured(patterns=())
        self.assertEqual(pc.crash_units(TEST_CRASH),
                         [("my_widget", "SIGSEGV")])

    def test_a_compiler_run(self):
        configured(patterns=())
        self.assertEqual(pc.crash_units(RUSTC_CRASH),
                         [("my_widget", "SIGSEGV")])

    def test_cargos_probe_is_no_crate(self):
        configured(patterns=())
        self.assertEqual(pc.crash_units(PROBE), [])

    def test_a_projects_own_runner_by_pattern(self):
        configured()
        self.assertEqual(pc.crash_units(
            "  FAILED my-widget/packed 2/2 (killed by SIGSEGV)\n"),
            [("my_widget", "SIGSEGV")])

    def test_an_instance_inherits_it(self):
        configured(instance="mac")
        self.assertEqual(pc.CACHE_FAULT_CRASH["signals"],
                         ("SIGSEGV", "SIGBUS"))


class UntouchedCrash(base.StateCase):

    def setUp(self):
        super().setUp()
        configured()
        self.addCleanup(pc.configure, config.Project(example(), None))
        self.wt = os.path.join(self.state_dir, "wt")
        write_tree(self.wt)

    def crash(self, changed, tail=TEST_CRASH, rc=1, diff_rc=0):
        run = FakeRun(*git_rules(self.wt, changed, diff_rc))
        return pc.untouched_crash([{"name": "ok", "rc": 0, "tail": ""},
                                   {"name": "test", "rc": rc, "tail": tail}],
                                  self.wt, SHA_A, run)

    def test_off_unless_configured(self):
        pc.configure(config.Project(example(), None))
        self.assertIsNone(pc.CACHE_FAULT_CRASH)
        self.assertIsNone(self.crash(["crates/other/src/main.rs"]))

    def test_a_crash_in_a_crate_the_tree_leaves_alone(self):
        step, entry, crates = self.crash(["crates/other/src/main.rs",
                                          "docs/x.md"])
        self.assertEqual(step, "test")
        self.assertEqual(entry, ("my_widget killed by SIGSEGV, in a crate "
                                 "the tree doesn't change",))
        # The crate, its targets and what it depends on by path, not
        # what depends on it.
        self.assertEqual(crates, {"my_widget", "packed", "core", "helper"})

    def test_a_change_to_the_crate_is_a_real_crash(self):
        self.assertIsNone(self.crash(["crates/widget/src/lib.rs"]))

    def test_a_change_to_what_it_depends_on_is_a_real_crash(self):
        self.assertIsNone(self.crash(["crates/core/src/lib.rs"]))
        self.assertIsNone(self.crash(["crates/helper/Cargo.toml"]))

    def test_the_lock_file_workspace_or_toolchain_reach_every_crate(self):
        for path in ("Cargo.lock", "Cargo.toml", ".cargo/config.toml",
                     "rust-toolchain.toml"):
            self.assertIsNone(self.crash([path]), path)

    def test_only_the_configured_signals(self):
        self.assertIsNone(self.crash(
            ["docs/x.md"], tail="FAILED my-widget/p 1/2 (killed by SIGABRT)"))

    def test_a_projects_runner_by_pattern(self):
        self.assertIsNotNone(self.crash(
            ["docs/x.md"], tail="FAILED my-widget/p 1/2 (killed by SIGSEGV)"))

    def test_a_crate_it_can_not_place_is_not_its(self):
        self.assertIsNone(self.crash(
            ["docs/x.md"], tail="FAILED nowhere/p 1/2 (killed by SIGSEGV)"))

    def test_nothing_when_what_changed_can_not_be_read(self):
        self.assertIsNone(self.crash(["docs/x.md"], diff_rc=128))

    def test_only_a_failed_step(self):
        self.assertIsNone(self.crash(["docs/x.md"], rc=0))


class CrashWorker(base.StateCase):

    work, queue = base.Worker.work, base.Worker.queue

    def setUp(self):
        super().setUp()
        configured()
        self.addCleanup(pc.configure, config.Project(example(), None))
        self.wt = os.path.join(self.state_dir, pc.slot_name("wt", 1))
        write_tree(self.wt)
        # A corrupt build with no incremental state: only its
        # fingerprint, which must go so that cargo builds it again.
        self.print_ = os.path.join(self.state_dir, "cargo-target", "debug",
                                   ".fingerprint", "my-widget-0f0f")
        self.other = os.path.join(self.state_dir, "cargo-target", "debug",
                                  ".fingerprint", "other-0f0f")
        for path in (self.print_, self.other):
            os.makedirs(path)
            pathlib.Path(path, "lib").write_text("x")

    def crashing(self, times, changed=("crates/other/src/main.rs",)):
        runs = []

        def step(args):
            runs.append(1)
            if len(runs) <= times:
                return done(args, 1, "", TEST_CRASH)
            return done(args, 0)
        self.runs = runs
        return FakeRun((lambda a: "FETCH_HEAD" in a,
                        done([], 0, SHA_A + "\n")),
                       *git_rules(self.wt, changed),
                       (lambda a: a[0] == "make" and a[-1] == "test", step))

    def logged(self):
        return pathlib.Path(self.state_dir, "verdicts.log").read_text()

    def test_the_crate_is_cleaned_and_the_head_run_again(self):
        self.queue()
        posts = []
        rc = self.work(self.crashing(1),
                       post=lambda *a: posts.append(a) or True)
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.runs), 2)
        self.assertFalse(os.path.exists(self.print_))
        self.assertTrue(os.path.exists(self.other))
        self.assertTrue(self.state()["results"][SHA_A]["ok"])
        self.assertEqual([p[1] for p in posts], ["pending", "success"])
        self.assertIn('CACHE-FAULT #7 aaaaaaaaaa in slot 1: test: its tail '
                      'has ["my_widget killed by SIGSEGV, in a crate the '
                      'tree doesn\'t change"]; no verdict; cleared 0 '
                      'incremental directories and 1 fingerprints, and run '
                      'again now', self.logged())

    def test_a_second_crash_stands_red(self):
        self.queue()
        self.assertEqual(self.work(self.crashing(2)), 1)
        self.assertEqual(len(self.runs), 2)
        self.assertEqual(self.state()["results"][SHA_A]["failed"], ["test"])
        self.assertIn("again, after its cache was cleared; the red stands",
                      self.logged())

    def test_a_crash_in_a_crate_the_tree_changes_runs_once(self):
        self.queue()
        self.assertEqual(self.work(self.crashing(
            1, changed=("crates/widget/src/lib.rs",))), 1)
        self.assertEqual(len(self.runs), 1)
        self.assertTrue(os.path.exists(self.print_))
        self.assertNotIn("CACHE-FAULT", self.logged())


if __name__ == "__main__":
    unittest.main()
