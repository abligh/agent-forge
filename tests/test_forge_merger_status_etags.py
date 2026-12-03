"""agent-forge #736: the Merger reads a head's statuses as conditional
requests, so an unchanged list costs no call against the installation's
hourly allowance (GitHub doesn't count a 304)."""

import datetime
import json
import os
import tempfile
import unittest

from tests.helpers import done, load_tool

m = load_tool("forge-merger")

SHA = "a" * 40
PATH = "repos/o/r/commits/%s/statuses?per_page=100" % SHA
ARGS = ("--paginate", PATH)
LIST = [{"context": "vm/x", "state": "success"}]


def reply(code, etag=None, body="", link=None):
    head = ["HTTP/2.0 %d" % code]
    if etag:
        head.append("Etag: %s" % etag)
    if link:
        head.append('Link: <https://x/?page=2>; rel="next"')
    return "\r\n".join(head) + "\r\n\r\n" + body


class StatusEtags(unittest.TestCase):

    def setUp(self):
        self.calls = []
        self.answers = []

    def run_(self, args, env=None):
        self.calls.append(args)
        return self.answers.pop(0)

    def test_an_unchanged_list_is_a_304_from_the_cache(self):
        etags = {}
        github = m.GitHub("t", self.run_, etags)
        self.answers = [done([], 0, reply(200, '"e1"', json.dumps(LIST)))]
        self.assertEqual(github.api(*ARGS), LIST)
        self.assertEqual(self.calls[-1], ["gh", "api", "-i", PATH])
        self.assertEqual(etags[PATH]["etag"], '"e1"')
        self.answers = [done([], 1, reply(304), "gh: HTTP 304")]
        self.assertEqual(github.api(*ARGS), LIST)
        self.assertEqual(self.calls[-1], ["gh", "api", "-i", "-H",
                                          'If-None-Match: "e1"', PATH])

    def test_a_changed_list_replaces_the_cached_one(self):
        etags = {PATH: {"etag": '"e1"', "value": LIST, "used": "x"}}
        new = LIST + [{"context": "vm/y", "state": "failure"}]
        self.answers = [done([], 0, reply(200, '"e2"', json.dumps(new)))]
        self.assertEqual(m.GitHub("t", self.run_, etags).api(*ARGS), new)
        self.assertEqual(etags[PATH]["etag"], '"e2"')

    def test_a_list_past_one_page_is_read_whole(self):
        etags = {}
        whole = [{"n": i} for i in range(150)]
        self.answers = [
            done([], 0, reply(200, '"e1"', json.dumps(whole[:100]),
                              link=True)),
            done([], 0, json.dumps(whole[:100]) + json.dumps(whole[100:]))]
        self.assertEqual(m.GitHub("t", self.run_, etags).api(*ARGS), whole)
        self.assertEqual(self.calls[-1], ["gh", "api"] + list(ARGS))
        self.assertEqual(etags[PATH]["value"], whole)

    def test_a_refusal_is_an_error_not_the_cache(self):
        etags = {PATH: {"etag": '"e1"', "value": LIST, "used": "x"}}
        self.answers = [done([], 1, reply(403), "gh: HTTP 403")]
        with self.assertRaises(RuntimeError):
            m.GitHub("t", self.run_, etags).api(*ARGS)

    def test_prefetch_asks_conditionally_too(self):
        etags = {PATH: {"etag": '"e1"', "value": LIST, "used": "x"}}
        github = m.GitHub("t", self.run_, etags)
        self.answers = [done([], 1, reply(304), "gh: HTTP 304")]
        github.prefetch([ARGS])
        self.assertEqual(github.api(*ARGS), LIST)
        self.assertEqual(len(self.calls), 1)

    def test_other_reads_and_no_cache_are_as_before(self):
        self.answers = [done([], 0, json.dumps(LIST))]
        self.assertEqual(m.GitHub("t", self.run_).api(*ARGS), LIST)
        self.assertEqual(self.calls[-1], ["gh", "api"] + list(ARGS))
        self.answers = [done([], 0, "{}")]
        m.GitHub("t", self.run_, {}).api("repos/o/r/pulls/1")
        self.assertEqual(self.calls[-1], ["gh", "api", "repos/o/r/pulls/1"])

    def test_the_cache_keeps_only_recent_entries(self):
        when = datetime.datetime(2026, 12, 3, 20, 0,
                                 tzinfo=datetime.timezone.utc)
        with tempfile.TemporaryDirectory() as state_dir:
            m.save_etags(state_dir, {
                "new": {"etag": "a", "value": [], "used": m.iso(when)},
                "old": {"etag": "b", "value": [], "used": m.iso(
                    when - m.ETAG_KEEP - datetime.timedelta(minutes=1))},
                "bad": {"etag": "c"}}, when)
            self.assertEqual(list(m.load_etags(state_dir)), ["new"])
            os.remove(os.path.join(state_dir, m.ETAG_FILE))
            self.assertEqual(m.load_etags(state_dir), {})


if __name__ == "__main__":
    unittest.main()
