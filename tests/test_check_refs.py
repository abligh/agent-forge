"""Tests for agent_forge/check_refs.py (designs/0066): the refs the
check's hosts share, written and read through GitHub's git data API."""

import base64
import datetime
import json
import unittest

from agent_forge import check_refs


class FakeCall:
    """GitHub's REST API, answered by (method, path suffix) rules."""

    def __init__(self, **answers):
        self.answers = answers
        self.calls = []

    def __call__(self, url, token, scheme="Bearer", method="GET", body=None):
        self.calls.append((method, url.split("/repos/", 1)[-1], body))
        for key, answer in self.answers.items():
            want_method, _, part = key.partition(" ")
            if method == want_method and part in url:
                return answer
        return 404, {}


class CheckRefs(unittest.TestCase):

    def test_a_first_write_creates_the_ref(self):
        call = FakeCall(**{
            "POST git/trees": (201, {"sha": "t" * 40}),
            "POST git/commits": (201, {"sha": "c" * 40, "committer": {
                "date": "2026-11-30T12:00:00Z"}}),
            "PATCH git/refs/forge/check/home": (422, {}),
            "POST git/refs": (201, {})})
        commit, why, written = check_refs.write("tok", "o/r", "home",
                                                "queue.json", {"heads": []},
                                                call)
        self.assertEqual((commit, why), ("c" * 40, None))
        self.assertEqual(written, datetime.datetime(
            2026, 11, 30, 12, tzinfo=datetime.timezone.utc))
        tree = call.calls[0][2]["tree"][0]
        self.assertEqual((tree["path"], json.loads(tree["content"])),
                         ("queue.json", {"heads": []}))
        self.assertEqual(call.calls[1][2]["parents"], [])
        self.assertEqual(call.calls[2][2], {"sha": "c" * 40, "force": True})
        self.assertEqual(call.calls[3][2], {"ref": "refs/forge/check/home",
                                            "sha": "c" * 40})

    def test_a_refused_step_says_which(self):
        call = FakeCall(**{"POST git/trees": (403, {})})
        self.assertEqual(check_refs.write("tok", "o/r", "h", "f", {}, call),
                         (None, "tree: HTTP 403", None))

    def test_read(self):
        call = FakeCall(**{
            "GET git/commits/": (200, {"tree": {"sha": "t" * 40},
                                       "committer": {
                                           "date": "2026-11-30T12:00:00Z"}}),
            "GET git/trees/": (200, {"tree": [{"path": "queue.json",
                                               "sha": "b" * 40}]}),
            "GET git/blobs/": (200, {"content": base64.b64encode(
                b'{"heads": [1]}').decode(), "encoding": "base64"})})
        data, written = check_refs.read("tok", "o/r", "c" * 40,
                                        "queue.json", call)
        self.assertEqual(data, {"heads": [1]})
        self.assertEqual(written.hour, 12)
        self.assertEqual(check_refs.read("tok", "o/r", "c" * 40, "other",
                                         call), (None, None))

    def test_head_and_listed(self):
        call = FakeCall(**{"GET git/ref/forge/check/h": (
            200, {"object": {"sha": "c" * 40}}),
            "GET git/matching-refs/forge/check/": (200, [
                {"ref": "refs/forge/check/h", "object": {"sha": "c" * 40}},
                {"ref": "refs/heads/x", "object": {"sha": "d" * 40}}])})
        self.assertEqual(check_refs.head("tok", "o/r", "h", call), "c" * 40)
        self.assertIsNone(check_refs.head("tok", "o/r", "nope", call))
        self.assertEqual(check_refs.listed("tok", "o/r", call),
                         {"h": "c" * 40})

    def test_write_files_puts_bytes_in_blobs_and_text_inline(self):
        call = FakeCall(**{
            "POST git/blobs": (201, {"sha": "b" * 40}),
            "POST git/trees": (201, {"sha": "t" * 40}),
            "POST git/commits": (201, {"sha": "c" * 40}),
            "PATCH git/refs/forge/results/main/7": (200, {})})
        commit, why, _ = check_refs.write_files(
            "tok", "o/r", "refs/forge/results/main/7",
            {"look/a.png": b"\x89PNG\x00", "manifest.json": "{}\n"},
            "results of x on h", call)
        self.assertEqual((commit, why), ("c" * 40, None))
        blob = call.calls[0]
        self.assertEqual(blob[0], "POST")
        self.assertEqual(base64.b64decode(blob[2]["content"]),
                         b"\x89PNG\x00")
        self.assertEqual(blob[2]["encoding"], "base64")
        tree = {e["path"]: e for e in call.calls[1][2]["tree"]}
        self.assertEqual(tree["look/a.png"]["sha"], "b" * 40)
        self.assertNotIn("content", tree["look/a.png"])
        self.assertEqual(tree["manifest.json"]["content"], "{}\n")
        self.assertEqual(call.calls[2][2]["message"], "results of x on h")
        self.assertEqual(call.calls[3][1],
                         "o/r/git/refs/forge/results/main/7")

    def test_write_files_refuses_a_ref_outside_forge(self):
        call = FakeCall()
        commit, why, _ = check_refs.write_files(
            "tok", "o/r", "refs/heads/main", {"a": "b"}, "m", call)
        self.assertIsNone(commit)
        self.assertIn("not under refs/forge/", why)
        self.assertEqual(call.calls, [])

    def test_a_refused_blob_says_which(self):
        call = FakeCall(**{"POST git/blobs": (422, {})})
        self.assertEqual(check_refs.write_files(
            "tok", "o/r", "refs/forge/results/main/7", {"p.png": b"x"},
            "m", call), (None, "blob p.png: HTTP 422", None))

    def test_delete(self):
        call = FakeCall(**{"DELETE git/refs/forge/results/main/7": (204, {})})
        self.assertTrue(check_refs.delete(
            "tok", "o/r", "refs/forge/results/main/7", call))
        # Already gone counts as gone; a refusal doesn't.
        self.assertTrue(check_refs.delete(
            "tok", "o/r", "refs/forge/results/main/8", call))
        call = FakeCall(**{"DELETE git/refs/forge/results/": (403, {})})
        self.assertFalse(check_refs.delete(
            "tok", "o/r", "refs/forge/results/main/7", call))
        self.assertFalse(check_refs.delete("tok", "o/r", "refs/heads/x",
                                           call))
        self.assertEqual(len(call.calls), 1)

    def test_matching(self):
        call = FakeCall(**{"GET git/matching-refs/forge/results/": (200, [
            {"ref": "refs/forge/results/main/7", "object": {"sha": "c" * 40}},
            {"ref": "refs/forge/results/mac/9", "object": {"sha": "d" * 40}}])})
        self.assertEqual(check_refs.matching(
            "tok", "o/r", "refs/forge/results/", call),
            {"main/7": "c" * 40, "mac/9": "d" * 40})
        self.assertIsNone(check_refs.matching("tok", "o/r", "refs/heads/",
                                              call))


if __name__ == "__main__":
    unittest.main()
