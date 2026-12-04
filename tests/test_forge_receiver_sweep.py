"""Tests for bin/forge-receiver-sweep, and the cursor paging it reads
with. GitHub is a fake `call` and a fake `paged`; nothing mints a token
or reaches GitHub."""

import json
import os
import tempfile
import unittest

from agent_forge import config, github
from tests.helpers import example, load_tool

sw = load_tool("forge-receiver-sweep")


def delivery(n, guid, status="OK", event="issues", action="opened"):
    return {"id": 9000000000000000000 + n, "guid": guid, "status": status,
            "status_code": 202 if status == "OK" else 500, "event": event,
            "action": action, "delivered_at": "2026-12-04T07:00:%02dZ" % n}


class ToRedeliver(unittest.TestCase):
    def test_one_per_guid_newest_first_skipping_ok_and_seen(self):
        ds = [delivery(9, "a", "failed"),   # newest attempt of a
              delivery(8, "b", "OK"),
              delivery(7, "a", "failed"),
              delivery(6, "c", "failed"),   # c failed, later OK below
              delivery(5, "c", "OK"),
              delivery(4, "d", "failed"),   # d: the receiver took it
              delivery(3, "e", "failed")]
        got = sw.to_redeliver(ds, {"d"})
        self.assertEqual([d["id"] - 9000000000000000000 for d in got],
                         [9, 3])

    def test_no_guid_is_skipped(self):
        self.assertEqual(sw.to_redeliver([{"id": 1, "status": "x"}], set()),
                         [])


class CursorPaged(unittest.TestCase):
    def pages(self, *bodies, fail_at=None):
        seen = []

        def call(url, token, scheme="Bearer"):
            n = len(seen)
            seen.append(url)
            if n == fail_at:
                return 502, {}, None
            nxt = "https://api.github.com/next?cursor=%d" % (n + 1) \
                if n + 1 < len(bodies) else None
            return 200, bodies[n], nxt
        return call, seen

    def test_follows_next_links(self):
        call, seen = self.pages([1, 2], [3, 4], [5])
        self.assertEqual(github.cursor_paged("t", "/x", 100, call),
                         (200, [1, 2, 3, 4, 5], False))
        self.assertEqual(seen[1], "https://api.github.com/next?cursor=1")

    def test_stops_at_the_limit_and_says_so(self):
        call, seen = self.pages([1, 2], [3, 4], [5])
        self.assertEqual(github.cursor_paged("t", "/x", 3, call),
                         (200, [1, 2, 3], True))
        self.assertEqual(len(seen), 2)

    def test_exactly_the_limit_at_the_end_is_not_cut(self):
        call, _ = self.pages([1, 2], [3])
        self.assertEqual(github.cursor_paged("t", "/x", 3, call),
                         (200, [1, 2, 3], False))

    def test_a_later_failure_returns_nothing(self):
        call, _ = self.pages([1, 2], [3, 4], fail_at=1)
        self.assertEqual(github.cursor_paged("t", "/x", 100, call),
                         (502, [], False))

    def test_next_link(self):
        header = ('<https://api.github.com/a?cursor=v1_9>; rel="next", '
                  '<https://api.github.com/a>; rel="first"')
        self.assertEqual(github.next_link(header),
                         "https://api.github.com/a?cursor=v1_9")
        self.assertIsNone(github.next_link('<https://x>; rel="first"'))
        self.assertIsNone(github.next_link(""))


class Main(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        self.checkout = os.path.join(root, "cron")
        self.data = example()
        self.data["receiver"]["hook_id"] = 42
        self.write()
        self.state = os.path.join(root, "state")
        self.environ = {"FORGE_STATE_DIR": self.state, "GH_TOKEN": "tok",
                        "HOME": root}
        self.repo = config.Project(self.data, None).repo
        self.posted, self.lines, self.errors, self.listed = [], [], [], []
        self.answer = 202
        self.deliveries = []

    def write(self):
        path = os.path.join(self.checkout, config.CONFIG_NAME)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            json.dump(self.data, handle)

    def seen(self, guids):
        where = os.path.join(self.state, config.Project(
            self.data, None).name, "receiver")
        os.makedirs(where, exist_ok=True)
        with open(os.path.join(where, sw.SEEN_FILE), "w") as handle:
            json.dump(guids, handle)

    def call(self, url, token, scheme="Bearer", method="GET", body=None):
        if method == "POST":
            self.posted.append(url)
            return self.answer, {"message": "nope"}
        if url.endswith("/repos/%s/hooks" % self.repo):
            return 200, [
                {"id": 7, "config": {"url": "https://ci.example.org/other"}},
                {"id": 8, "config": {"url": "https://ci.example.org/hook"}}]
        return 404, {}

    def paged(self, token, path, limit):
        self.listed.append((token, path, limit))
        return 200, self.deliveries[:limit], len(self.deliveries) > limit

    def run_main(self, *argv):
        return sw.main(["--checkout", self.checkout] + list(argv),
                       out=self.lines.append, err=self.errors.append,
                       environ=self.environ, call=self.call,
                       paged=self.paged, sleep=lambda s: None)

    def test_redelivers_what_was_missed_once_per_guid(self):
        self.deliveries = [delivery(3, "a", "failed"),
                           delivery(2, "a", "failed"),
                           delivery(1, "b", "OK")]
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(len(self.posted), 1)
        self.assertTrue(self.posted[0].endswith(
            "/repos/%s/hooks/42/deliveries/%d/attempts"
            % (self.repo, 9000000000000000003)))
        self.assertEqual(self.listed[0][0], "tok")
        self.assertIn("/hooks/42/deliveries?per_page=100", self.listed[0][1])
        self.assertEqual(self.listed[0][2], 1000)
        self.assertIn("asked GitHub to redeliver 1, 0 refused", self.lines)

    def test_skips_what_the_receiver_has_seen(self):
        self.seen(["a"])
        self.deliveries = [delivery(3, "a", "failed")]
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.posted, [])

    def test_dry_run_asks_for_none(self):
        self.deliveries = [delivery(3, "a", "failed")]
        self.assertEqual(self.run_main("--dry-run"), 0)
        self.assertEqual(self.posted, [])
        self.assertIn("--dry-run: asked for none", self.lines)

    def test_a_refusal_exits_1(self):
        self.answer = 422
        self.deliveries = [delivery(3, "a", "failed")]
        self.assertEqual(self.run_main(), 1)
        self.assertTrue(self.errors[0].startswith("REFUSED "))

    def test_an_unread_list_exits_2(self):
        self.paged = lambda token, path, limit: (502, [], False)
        self.assertEqual(self.run_main(), 2)
        self.assertTrue(self.errors[0].startswith("NO-LIST:"))

    def test_the_limit_is_said(self):
        self.data["receiver"]["sweep_pages"] = 1
        self.write()
        self.deliveries = [delivery(n % 60, "g%d" % n) for n in range(150)]
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.listed[0][2], 100)
        self.assertTrue(self.lines[0].startswith("LIMIT:"))

    def test_finds_the_hook_by_path_without_hook_id(self):
        del self.data["receiver"]["hook_id"]
        self.write()
        self.assertEqual(self.run_main(), 0)
        self.assertIn("/hooks/8/deliveries", self.listed[0][1])

    def test_no_single_hook_exits_2(self):
        del self.data["receiver"]["hook_id"]
        self.data["receiver"]["path"] = "/elsewhere"
        self.write()
        self.assertEqual(self.run_main(), 2)
        self.assertTrue(self.errors[0].startswith("NO-HOOK:"))

    def test_no_token_exits_2(self):
        del self.environ["GH_TOKEN"]
        self.assertEqual(self.run_main(), 2)
        self.assertTrue(self.errors[0].startswith("NO-TOKEN:"))


class Config(unittest.TestCase):
    def problems(self, **receiver):
        data = example()
        data["receiver"].update(receiver)
        return "\n".join(config.check(data))

    def test_the_sweep_keys_are_checked(self):
        self.assertEqual(self.problems(hook_id=1, sweep_pages=3,
                                       sweep_as="Merger"), "")
        self.assertIn("receiver.sweep_pages must be at least 1",
                      self.problems(sweep_pages=0))
        self.assertIn("receiver.sweep_as 'Nobody' is not in machinery",
                      self.problems(sweep_as="Nobody"))


if __name__ == "__main__":
    unittest.main()
