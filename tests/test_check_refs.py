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


if __name__ == "__main__":
    unittest.main()
