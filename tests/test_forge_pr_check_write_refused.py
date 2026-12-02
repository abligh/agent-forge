"""Tests for agent-forge #707: `checks.write_refused_alert` messages
agents when GitHub goes on refusing the build check's writes (401 or
403), again while it lasts, and once more when writes work again."""

import datetime
import json
import os
import unittest

from agent_forge import config
from tests.helpers import example

from tests.test_forge_pr_check import FakeRun, StateCase, done, is_mint, pc

T0 = datetime.datetime(2026, 11, 24, 12, 0, tzinfo=datetime.timezone.utc)
MINUTE = datetime.timedelta(minutes=1)
LABEL_PATH = "/repos/example/widget/issues/12/labels"
REFUSED = "Resource not accessible by integration"


def configured(alert=None):
    data = example()
    if alert is not None:
        data["checks"]["write_refused_alert"] = alert
    pc.configure(config.Project(data, None))


class Sender:
    """A stand-in for the relay sender: records (name, text), and
    answers `problem` (None: taken)."""

    def __init__(self, problem=None):
        self.sent = []
        self.problem = problem

    def __call__(self, name, text):
        self.sent.append((name, text))
        return self.problem


class Config(unittest.TestCase):

    def tearDown(self):
        configured()

    def problems(self, alert):
        data = example()
        data["checks"]["write_refused_alert"] = alert
        return config.check(data)

    def test_good_and_bad_settings(self):
        self.assertEqual(self.problems({"tell": ["LeadDev"]}), [])
        self.assertEqual(self.problems({
            "tell": ["LeadDev", "Reviewer"], "after_minutes": 10,
            "retell_minutes": 60}), [])
        self.assertEqual(self.problems({}), [
            "checks.write_refused_alert.tell must name at least one agent"])
        self.assertEqual(self.problems({"tell": ["Nobody"]}), [
            "checks.write_refused_alert.tell: 'Nobody' is not an agent"])
        self.assertEqual(self.problems({"tell": ["LeadDev"],
                                        "retell_minutes": 0}), [
            "checks.write_refused_alert.retell_minutes must be at least 1"])
        self.assertIn("unknown key 'room'", self.problems(
            {"tell": ["LeadDev"], "room": "x"})[0])

    def test_an_instance_may_set_it(self):
        data = example()
        data["checks"]["instances"] = {"second": {
            "context": "second/check", "steps": [],
            "write_refused_alert": {"tell": ["Nobody"]}}}
        self.assertEqual(config.check(data), [
            "checks.instances.second.write_refused_alert.tell: 'Nobody' "
            "is not an agent"])

    def test_off_without_it_and_defaults_with_it(self):
        configured()
        self.assertIsNone(pc.WRITE_REFUSED_ALERT)
        configured({"tell": ["LeadDev"]})
        self.assertEqual(pc.WRITE_REFUSED_ALERT, {
            "tell": ("LeadDev",), "after": 30 * MINUTE,
            "retell": 240 * MINUTE})


class Kinds(unittest.TestCase):

    def test_a_coarse_word_never_the_path(self):
        for path, kind in (
                ("/repos/o/r/issues/12/labels", "labels"),
                ("repos/o/r/issues/12/labels/Status%3Acomments", "labels"),
                ("https://api.github.com/repos/o/r/issues/12/comments",
                 "comments"),
                ("/repos/o/r/issues/12", "issues"),
                ("/repos/o/r/issues", "issues"),
                ("/repos/o/r/statuses/" + "a" * 40, "statuses"),
                ("/repos/o/r/git/refs/heads/pulls", "refs"),
                ("/repos/o/r/pulls/3/requested_reviewers",
                 "requested_reviewers"),
                ("/app/installations/1/access_tokens", "other")):
            self.assertEqual(pc.write_kind(path), kind, path)


class Recording(StateCase):
    """What both write paths note: `recording`'s REST calls and `gh`'s."""

    def setUp(self):
        super().setUp()
        configured({"tell": ["LeadDev"]})
        pc.WRITE_LOG = os.path.join(self.state_dir, pc.WRITE_REFUSED_NAME)

    def tearDown(self):
        configured()
        super().tearDown()

    def log(self):
        return pc.load_write_log(pc.WRITE_LOG)

    def call(self, status, message=REFUSED):
        return pc.recording(lambda url, token, **kw: (
            status, {"message": message}))

    def test_a_403_write_is_counted_with_what_github_said(self):
        call = self.call(403)
        call("https://api.github.com" + LABEL_PATH, "tok", scheme="token",
             method="POST", body={})
        call("https://api.github.com" + LABEL_PATH, "tok", scheme="token",
             method="POST", body={})
        streak = self.log()["streak"]
        self.assertEqual((streak["count"], streak["kind"], streak["status"],
                          streak["method"], streak["message"]),
                         (2, "labels", 403, "POST", REFUSED))

    def test_a_401_counts_too(self):
        self.call(401)("https://x" + LABEL_PATH, "tok", method="DELETE")
        self.assertEqual(self.log()["streak"]["status"], 401)

    def test_a_404_a_422_a_read_and_no_answer_are_not_counted(self):
        for status, method in ((404, "POST"), (422, "PATCH"), (403, "GET"),
                               (0, "POST"), (502, "POST")):
            self.call(status)("https://x" + LABEL_PATH, "tok",
                              method=method)
        self.assertFalse(os.path.exists(pc.WRITE_LOG))

    def test_minting_the_token_is_not_a_repository_write(self):
        self.call(403)("https://x/app/installations/1/access_tokens", "jwt",
                       method="POST")
        self.assertFalse(os.path.exists(pc.WRITE_LOG))

    def test_a_success_with_nothing_recorded_writes_nothing(self):
        self.call(201)("https://x" + LABEL_PATH, "tok", method="POST")
        self.assertFalse(os.path.exists(pc.WRITE_LOG))

    def test_a_success_ends_an_untold_streak_silently(self):
        self.call(403)("https://x" + LABEL_PATH, "tok", method="POST")
        self.call(200)("https://x/repos/o/r/statuses/abc", "tok",
                       method="POST")
        self.assertFalse(os.path.exists(pc.WRITE_LOG))

    def test_gh_writes_are_noted_from_its_error_text(self):
        run = FakeRun((lambda a: "-X" in a, done(
            [], 1, "", "gh: %s (HTTP 403)\n" % REFUSED)))
        pc.gh(["-X", "DELETE", "repos/o/r/issues/7/labels/Rerun"], "tok",
              run)
        pc.gh(["repos/o/r/pulls?state=open"], "tok", run)
        streak = self.log()["streak"]
        self.assertEqual((streak["count"], streak["kind"], streak["method"],
                          streak["status"], streak["message"]),
                         (1, "labels", "DELETE", 403, REFUSED))
        run = FakeRun((lambda a: "-X" in a, done(
            [], 1, "", "gh: Validation Failed (HTTP 422)\n")))
        pc.gh(["-X", "POST", "repos/o/r/issues/7/comments"], "tok", run)
        self.assertEqual(self.log()["streak"]["count"], 1)

    def test_nothing_is_recorded_when_off(self):
        configured()
        self.call(403)("https://x" + LABEL_PATH, "tok", method="POST")
        self.assertEqual(os.listdir(self.state_dir), [])


class Telling(StateCase):

    def setUp(self):
        super().setUp()
        configured({"tell": ["LeadDev", "Reviewer"]})
        pc.WRITE_LOG = os.path.join(self.state_dir, pc.WRITE_REFUSED_NAME)
        self.send = Sender()

    def tearDown(self):
        configured()
        super().tearDown()

    def refuse(self, when, status=403):
        pc.note_write("POST", LABEL_PATH, status, REFUSED, when=when)

    def tick(self, when, send=None):
        pc.tell_write_refused(self.state_dir, when, send or self.send,
                              self.lines.append)

    def test_a_streak_past_the_limit_is_told_once(self):
        self.refuse(T0)
        self.tick(T0 + 29 * MINUTE)
        self.assertEqual(self.send.sent, [])
        self.refuse(T0 + 29 * MINUTE)
        self.tick(T0 + 30 * MINUTE)
        self.assertEqual([name for name, _ in self.send.sent],
                         ["LeadDev", "Reviewer"])
        text = self.send.sent[0][1]
        for part in ("`vm/build-and-test`", "on build.example.org",
                     "2 write(s) by Merger", "since 2026-11-24T12:00:00Z",
                     "POST labels, HTTP 403", REFUSED):
            self.assertIn(part, text)
        self.assertEqual(self.lines, ["WRITE-REFUSED-TOLD: LeadDev,Reviewer"])
        self.tick(T0 + 31 * MINUTE)
        self.tick(T0 + 269 * MINUTE)
        self.assertEqual(len(self.send.sent), 2)

    def test_it_is_told_again_after_retell(self):
        self.refuse(T0)
        self.tick(T0 + 30 * MINUTE)
        self.refuse(T0 + 200 * MINUTE)
        self.tick(T0 + 270 * MINUTE)
        self.assertEqual(len(self.send.sent), 4)
        self.assertIn("2 write(s)", self.send.sent[-1][1])

    def test_a_success_ends_it_and_says_so_once(self):
        self.refuse(T0)
        self.tick(T0 + 30 * MINUTE)
        pc.note_write("POST", "/repos/o/r/issues/3/comments", 201,
                      when=T0 + 40 * MINUTE)
        self.tick(T0 + 41 * MINUTE)
        self.assertEqual(len(self.send.sent), 4)
        self.assertIn("takes Merger's writes again, since "
                      "2026-11-24T12:40:00Z", self.send.sent[-1][1])
        self.assertEqual(self.lines[-1], "WRITES-WORK-TOLD: LeadDev,Reviewer")
        self.tick(T0 + 300 * MINUTE)
        self.assertEqual(len(self.send.sent), 4)
        self.assertFalse(os.path.exists(pc.WRITE_LOG))

    def test_a_streak_ended_before_the_limit_says_nothing(self):
        self.refuse(T0)
        pc.note_write("POST", LABEL_PATH, 200, when=T0 + 10 * MINUTE)
        self.tick(T0 + 60 * MINUTE)
        self.assertEqual(self.send.sent, [])

    def test_a_new_streak_after_a_success_waits_its_own_limit(self):
        self.refuse(T0)
        self.tick(T0 + 30 * MINUTE)
        pc.note_write("PATCH", LABEL_PATH, 200, when=T0 + 40 * MINUTE)
        self.refuse(T0 + 41 * MINUTE)
        self.tick(T0 + 42 * MINUTE)
        self.assertEqual(len(self.send.sent), 4)
        self.assertIn("again", self.send.sent[-1][1])
        self.tick(T0 + 71 * MINUTE)
        self.assertEqual(len(self.send.sent), 6)
        self.assertIn("since 2026-11-24T12:41:00Z", self.send.sent[-1][1])

    def test_404s_and_422s_never_make_a_streak(self):
        for status in (404, 422):
            pc.note_write("POST", LABEL_PATH, status, when=T0)
        self.tick(T0 + 60 * MINUTE)
        self.assertEqual(self.send.sent, [])

    def test_a_message_nobody_took_is_tried_again_next_tick(self):
        self.refuse(T0)
        self.tick(T0 + 30 * MINUTE, Sender("relay down"))
        self.assertEqual(self.lines, [
            "WRITE-REFUSED-TOLD: nobody; LeadDev: relay down; "
            "Reviewer: relay down"])
        self.tick(T0 + 31 * MINUTE)
        self.assertEqual(len(self.send.sent), 2)

    def test_no_sender_tells_nobody(self):
        self.refuse(T0)
        pc.tell_write_refused(self.state_dir, T0 + 60 * MINUTE, None,
                              self.lines.append)
        self.assertEqual(self.lines, [])
        self.assertNotIn("told", pc.load_write_log(pc.WRITE_LOG)["streak"])

    def test_an_instance_is_named(self):
        data = example()
        data["checks"]["instances"] = {"second": {
            "context": "second/check", "steps": [],
            "write_refused_alert": {"tell": ["LeadDev"]}}}
        pc.configure(config.Project(data, None), "second")
        pc.WRITE_LOG = os.path.join(self.state_dir, pc.WRITE_REFUSED_NAME)
        self.refuse(T0)
        self.tick(T0 + 30 * MINUTE)
        self.assertEqual(len(self.send.sent), 1)
        self.assertIn("instance second (`second/check`)",
                      self.send.sent[0][1])


class MainTells(StateCase):
    """Only a posting tick tells, through the sender main is given."""

    def setUp(self):
        super().setUp()
        self.checkout = os.path.join(self._tmp.name, "cron")
        os.makedirs(os.path.join(self.checkout, ".agent-forge"))
        self.environ = {"HOME": self._tmp.name,
                        "FORGE_CRON_CHECKOUT": self.checkout}
        data = example()
        data["checks"]["write_refused_alert"] = {"tell": ["LeadDev"],
                                                 "after_minutes": 1}
        with open(os.path.join(self.checkout, config.CONFIG_NAME), "w") as f:
            json.dump(data, f)
        with open(os.path.join(self.state_dir, pc.WRITE_REFUSED_NAME),
                  "w") as f:
            json.dump({"streak": {"first": "2026-11-24T12:00:00Z",
                                  "count": 3, "kind": "labels",
                                  "method": "POST", "status": 403,
                                  "message": REFUSED}}, f)
        self.send = Sender()
        self.made = []

    def tearDown(self):
        configured()
        super().tearDown()

    def sender(self, project, environ):
        self.made.append(project.name)
        return self.send

    def run_main(self, *argv):
        run = FakeRun((lambda a: "--show-toplevel" in a,
                       done([], 0, self.checkout + "\n")),
                      (is_mint, done([], 0, "tok\n")))
        return pc.main(["--state-dir", self.state_dir] + list(argv), run,
                       lambda *a: None, self.lines.append,
                       environ=self.environ, sender=self.sender)

    def test_a_dry_run_sends_nothing(self):
        self.assertEqual(self.run_main(), 0)
        self.assertEqual((self.made, self.send.sent), ([], []))

    def test_a_posting_tick_sends(self):
        self.assertEqual(self.run_main("--post"), 0)
        self.assertEqual([name for name, _ in self.send.sent], ["LeadDev"])
        self.assertIn("WRITE-REFUSED-TOLD: LeadDev", self.lines)
        self.assertEqual(pc.WRITE_LOG, os.path.join(
            self.state_dir, pc.WRITE_REFUSED_NAME))


if __name__ == "__main__":
    unittest.main()
