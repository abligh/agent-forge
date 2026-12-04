"""Tests for checks.publish_results (designs/0071, step 2): a red run's
matching result files published to refs/forge/results/<check>/<pr>,
and the refs of closed pull requests pruned. GitHub is a fake Refs."""

import json
import os
import unittest

from agent_forge import config
from tests.helpers import example
from tests.test_forge_pr_check import (T0, FakeRun, StateCase, done,
                                       heads_tsv, is_pulls, pc)

SHA_A = "a" * 40
SHA_B = "b" * 40
REPO = "example/widget"


def configure(publish=None, instance=None, block=None):
    data = example()
    if publish is not None:
        data["checks"]["publish_results"] = publish
    if instance is not None:
        data["checks"]["instances"] = {instance: dict(
            {"context": "vm/mac", "steps": [{"name": "look",
                                              "run": ["make", "look"]}]},
            **(block or {}))}
    pc.configure(config.Project(data, None), instance)


def reset():
    pc.configure(config.Project(example(), None))


class FakeRefs:

    def __init__(self, fail=False, listed=None, states=None):
        self.fail, self.listed = fail, listed
        self.states = states or {}
        self.writes, self.deleted, self.asked = [], [], []

    def write_files(self, ref, files, message):
        if self.fail:
            return None, "blob look/a.png: HTTP 403", None
        self.writes.append((ref, files, message))
        return "c" * 40, None, T0

    def matching(self, prefix):
        self.prefix = prefix
        return self.listed

    def pull_state(self, pr):
        self.asked.append(pr)
        return self.states.get(pr)

    def delete(self, ref):
        self.deleted.append(ref)
        return True


class Globs(unittest.TestCase):

    def match(self, glob, path):
        return bool(pc.glob_re(glob).match(path))

    def test_star_and_question_mark_stay_in_a_directory(self):
        self.assertTrue(self.match("look/*.png", "look/a.png"))
        self.assertFalse(self.match("look/*.png", "look/sub/a.png"))
        self.assertFalse(self.match("look/*.png", "look/a.png.txt"))
        self.assertTrue(self.match("look/?.png", "look/a.png"))
        self.assertFalse(self.match("look/?.png", "look/ab.png"))
        self.assertFalse(self.match("look?a.png", "look/a.png"))

    def test_double_star_crosses_directories(self):
        self.assertTrue(self.match("look/**", "look/sub/deep/a.png"))
        self.assertTrue(self.match("look/**/*.png", "look/a.png"))
        self.assertTrue(self.match("look/**/*.png", "look/x/y/a.png"))
        self.assertFalse(self.match("look/**/*.png", "other/a.png"))

    def test_other_characters_are_literal(self):
        self.assertTrue(self.match("a+b/[1].png", "a+b/[1].png"))
        self.assertFalse(self.match("a.b/*", "aXb/c"))


class Gather(StateCase):

    def put(self, rel, data=b"x"):
        path = os.path.join(self.state_dir, "res", rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def gather(self, globs, max_bytes=100, file_max=50):
        return pc.results_to_publish(os.path.join(self.state_dir, "res"),
                                     globs, max_bytes, file_max)

    def test_only_matching_files_and_never_links(self):
        self.put("look/a.png", b"\x89PNG")
        self.put("look/a.json", b"{}")
        secret = self.put("other/key.png", b"s")
        os.symlink(secret, os.path.join(self.state_dir, "res", "look",
                                        "link.png"))
        os.symlink(os.path.dirname(secret),
                   os.path.join(self.state_dir, "res", "look", "dir"))
        files, left = self.gather(["look/**/*.png"])
        self.assertEqual(files, {"look/a.png": b"\x89PNG"})
        self.assertEqual(left, {})

    def test_a_file_over_its_cap_is_left_out(self):
        self.put("look/big.png", b"x" * 51)
        self.put("look/ok.png", b"x" * 50)
        files, left = self.gather(["look/*.png"])
        self.assertEqual(list(files), ["look/ok.png"])
        self.assertEqual(left, {"look/big.png":
                                "over file_max_bytes (51 bytes)"})

    def test_over_the_run_cap_the_last_by_path_go(self):
        for name in "abcd":
            self.put("look/%s.png" % name, b"x" * 40)
        files, left = self.gather(["look/*.png"])
        self.assertEqual(sorted(files), ["look/a.png", "look/b.png"])
        self.assertEqual(left, {"look/c.png": "over max_bytes",
                                "look/d.png": "over max_bytes"})


class Publish(StateCase):

    def setUp(self):
        super().setUp()
        configure({"files": ["look/*.png"], "max_bytes": "1K",
                   "file_max_bytes": "100"})

    def tearDown(self):
        reset()
        super().tearDown()

    def red(self, sha=SHA_A, pr=7, files=None, **extra):
        mark = os.path.join(pc.RESULTS_DIR, sha)
        for rel, data in (files if files is not None
                          else {"look/a.png": b"\x89PNG"}).items():
            path = os.path.join(self.state_dir, mark, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(data)
        record = {"pr": pr, "ok": False, "failed": ["look"], "posted": True,
                  "finished": pc.iso(T0),
                  "results": {"dir": mark, "steps": {"look": "look"}}}
        record.update(extra)
        state = self.state()
        state["results"][sha] = record
        self.write_state(state)

    def publish(self, refs, open_shas=(SHA_A, SHA_B)):
        pc.publish_results(self.state_dir, refs, set(open_shas),
                           self.lines.append)

    def test_configured(self):
        self.assertEqual(pc.PUBLISH_RESULTS, {
            "files": ("look/*.png",), "max_bytes": 1024,
            "file_max_bytes": 100})
        configure({"files": ["a/*"]})
        self.assertEqual((pc.PUBLISH_RESULTS["max_bytes"],
                          pc.PUBLISH_RESULTS["file_max_bytes"]),
                         (20 << 20, 4 << 20))
        reset()
        self.assertIsNone(pc.PUBLISH_RESULTS)

    def test_a_red_heads_files_and_manifest(self):
        self.red(files={"look/a.png": b"\x89PNG", "look/b.png": b"x" * 101,
                        "look/c.txt": b"no"})
        refs = FakeRefs()
        self.publish(refs)
        [(ref, files, message)] = refs.writes
        self.assertEqual(ref, "refs/forge/results/main/7")
        self.assertEqual(message, "results of %s on build.example.org"
                         % SHA_A)
        self.assertEqual(sorted(files), ["look/a.png", "manifest.json"])
        self.assertEqual(files["look/a.png"], b"\x89PNG")
        self.assertEqual(json.loads(files["manifest.json"]), {
            "pr": 7, "sha": SHA_A, "check": "main",
            "host": "build.example.org", "finished": pc.iso(T0),
            "files": {"look/a.png": 4},
            "left_out": {"look/b.png": "over file_max_bytes (101 bytes)"}})
        self.assertTrue(self.state()["results"][SHA_A]["published"])
        self.assertTrue(self.lines[0].endswith(
            "RESULTS-PUBLISHED #7 aaaaaaaaaa: 1 files, 4 bytes to "
            "refs/forge/results/main/7; left out 1"))
        # Published once.
        self.publish(refs)
        self.assertEqual(len(refs.writes), 1)

    def test_a_refused_write_is_pending_and_tried_again(self):
        self.red()
        refs = FakeRefs(fail=True)
        self.publish(refs)
        self.assertNotIn("published", self.state()["results"][SHA_A])
        self.assertIn("RESULTS-PENDING #7 aaaaaaaaaa: blob look/a.png: "
                      "HTTP 403; tried again next tick", self.lines[0])
        refs.fail = False
        self.publish(refs)
        self.assertEqual(len(refs.writes), 1)
        self.assertTrue(self.state()["results"][SHA_A]["published"])

    def test_nothing_matched_writes_nothing(self):
        self.red(files={"look/a.txt": b"no"})
        refs = FakeRefs()
        self.publish(refs)
        self.assertEqual(refs.writes, [])
        self.assertTrue(self.state()["results"][SHA_A]["published"])

    def test_what_is_never_published(self):
        refs = FakeRefs()
        cases = [dict(ok=True), dict(posted=False), dict(ahead=True),
                 dict(main=True, pr=0), dict(results={})]
        for extra in cases:
            self.write_state({})
            self.red(**extra)
            self.publish(refs)
        self.write_state({})
        self.red()
        self.publish(refs, open_shas=(SHA_B,))   # no longer the head
        self.assertEqual(refs.writes, [])

    def test_off_without_the_key(self):
        reset()
        self.red()
        refs = FakeRefs()
        self.publish(refs)
        self.assertEqual(refs.writes, [])

    def test_a_tick_publishes_at_most_a_few(self):
        for i, sha in enumerate(("1" * 40, "2" * 40, "3" * 40)):
            self.red(sha=sha, pr=10 + i)
        refs = FakeRefs()
        self.publish(refs, open_shas=("1" * 40, "2" * 40, "3" * 40))
        self.assertEqual(len(refs.writes), pc.PUBLISH_PER_TICK)

    def test_an_instance_publishes_under_its_name(self):
        configure(instance="mac", block={"publish_results": {
            "files": ["look/*.png"]}})
        self.red()
        refs = FakeRefs()
        self.publish(refs)
        self.assertEqual(refs.writes[0][0], "refs/forge/results/mac/7")
        self.assertEqual(json.loads(refs.writes[0][1]["manifest.json"])[
            "check"], "mac")

    def test_an_instance_does_not_inherit(self):
        configure({"files": ["look/*.png"]}, instance="mac")
        self.assertIsNone(pc.PUBLISH_RESULTS)

    def test_the_tick_publishes_after_posting(self):
        self.red()
        refs = FakeRefs(listed={})
        run = FakeRun((is_pulls, done([], 0, heads_tsv(
            (7, SHA_A, REPO, "false")))))
        pc.tick(self.state_dir, "tok", run, lambda *a: None,
                self.lines.append, when=T0, post=lambda *a, **k: True,
                slots=1, results=refs)
        self.assertEqual(refs.writes[0][0], "refs/forge/results/main/7")
        self.assertEqual(refs.prefix, "refs/forge/results/main/")


class Prune(unittest.TestCase):

    def setUp(self):
        configure({"files": ["look/*.png"]})
        self.lines = []

    def tearDown(self):
        reset()

    def test_closed_pull_requests_refs_go(self):
        refs = FakeRefs(listed={"7": "x", "8": "x", "9": "x", "junk": "x"},
                        states={8: "closed", 9: "open"})
        pc.prune_published(refs, {7}, self.lines.append)
        self.assertEqual(refs.asked, [8, 9])
        self.assertEqual(refs.deleted, ["refs/forge/results/main/8"])
        self.assertEqual(self.lines, [
            "RESULTS-PRUNED #8: refs/forge/results/main/8, its pull "
            "request closed"])

    def test_an_unread_state_deletes_nothing(self):
        refs = FakeRefs(listed={"8": "x"}, states={})
        pc.prune_published(refs, set(), self.lines.append)
        self.assertEqual(refs.deleted, [])

    def test_an_unread_list_deletes_nothing(self):
        refs = FakeRefs(listed=None)
        pc.prune_published(refs, set(), self.lines.append)
        self.assertEqual(refs.deleted, [])
        self.assertTrue(self.lines[0].startswith("RESULTS-UNLISTED"))

    def test_at_most_a_tick(self):
        listed = {str(n): "x" for n in range(100, 150)}
        refs = FakeRefs(listed=listed, states={n: "closed"
                                               for n in range(100, 150)})
        pc.prune_published(refs, set(), self.lines.append)
        self.assertEqual(len(refs.deleted), pc.PRUNE_PER_TICK)


class Config(unittest.TestCase):

    def problems(self, publish, instance=False):
        data = example()
        if instance:
            data["checks"]["instances"] = {"mac": {
                "context": "vm/mac", "steps": [], "publish_results": publish}}
        else:
            data["checks"]["publish_results"] = publish
        return "\n".join(config.check(data))

    def test_a_good_block(self):
        good = {"files": ["look/*.png", "look/**/*.json"],
                "max_bytes": "20M", "file_max_bytes": "4M"}
        self.assertNotIn("publish_results", self.problems(good))
        self.assertNotIn("publish_results", self.problems(good, True))

    def test_bad_blocks(self):
        where = "checks.publish_results"
        self.assertIn(where + ".files must be a list of one glob or more",
                      self.problems({"files": []}))
        self.assertIn(where + ".files must be a list of one glob or more",
                      self.problems({}))
        self.assertIn("'/etc/*' must be relative",
                      self.problems({"files": ["/etc/*"]}))
        self.assertIn("'look/../x' must be relative",
                      self.problems({"files": ["look/../x"]}))
        self.assertIn(where + ".max_bytes must be a size",
                      self.problems({"files": ["a"], "max_bytes": "lots"}))
        self.assertIn("unknown key 'globs'",
                      self.problems({"files": ["a"], "globs": []}))
        self.assertIn("checks.instances.mac.publish_results.files: '/x'",
                      self.problems({"files": ["/x"]}, True))


if __name__ == "__main__":
    unittest.main()
