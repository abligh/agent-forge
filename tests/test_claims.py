"""Tests for agent_forge/claims.py (designs/0066): a host claims a head
with a leased pending status, and the live claim with the lowest id
wins."""

import datetime
import unittest

from agent_forge import claims

T0 = datetime.datetime(2026, 11, 30, 12, 0, 0, tzinfo=datetime.timezone.utc)
LEASE = datetime.timedelta(minutes=20)
CTX = "ci/build-and-test"
POSTER = "merger[bot]"
HOSTS = {"home", "build-2"}


def status(id_, state, description, at, context=CTX, login=POSTER):
    return {"id": id_, "state": state, "description": description,
            "context": context, "created_at": at.strftime(
                "%Y-%m-%dT%H:%M:%SZ"), "creator": {"login": login}}


def claim(id_, host, at):
    return status(id_, "pending", claims.text(host, 20), at)


class Live(unittest.TestCase):

    def live(self, statuses, now=T0):
        return [(i, h) for i, h, _ in claims.live(
            statuses, CTX, POSTER, HOSTS, LEASE, now)]

    def test_the_lowest_id_wins(self):
        statuses = [claim(3, "home", T0), claim(2, "build-2", T0)]
        self.assertEqual(self.live(statuses), [(2, "build-2"), (3, "home")])
        self.assertEqual(claims.winner(statuses, CTX, POSTER, HOSTS, LEASE,
                                       T0)[0], "build-2")

    def test_a_lapsed_claim_isnt_live(self):
        old = T0 - LEASE
        self.assertEqual(self.live([claim(2, "build-2", old),
                                    claim(3, "home", T0)]), [(3, "home")])
        self.assertEqual(self.live([claim(2, "build-2", old + datetime.
                                          timedelta(seconds=1))]),
                         [(2, "build-2")])

    def test_only_the_posters_claims_in_the_context_count(self):
        self.assertEqual(self.live([
            status(1, "pending", claims.text("home", 20), T0,
                   login="mallory"),
            status(2, "pending", claims.text("home", 20), T0,
                   context="other"),
            status(3, "pending", "running on home since 12:00Z", T0)]), [])

    def test_unknown_or_draining_hosts_dont_count(self):
        self.assertEqual(self.live([claim(1, "build-9", T0)]), [])

    def test_a_final_status_ends_that_hosts_earlier_claims(self):
        statuses = [claim(1, "build-2", T0),
                    status(2, "success", "green on build-2 in 300s", T0),
                    claim(3, "home", T0)]
        self.assertEqual(self.live(statuses), [(3, "home")])
        # Not another host's, nor a later claim of its own.
        statuses += [claim(4, "build-2", T0),
                     status(5, "failure", "red on home: test failed", T0)]
        self.assertEqual(self.live(statuses), [(4, "build-2")])

    def test_final_descriptions(self):
        for said, host in (("green on h1: tree tested as abc (x)", "h1"),
                           ("red on h2 with main at abc: test failed", "h2"),
                           ("green on h3 in 4s", "h3")):
            self.assertEqual(claims.FINAL_RE.match(said).group(1), host)


class FakeCall:

    def __init__(self, listed, posted=201):
        self.listed, self.posted = listed, posted
        self.calls = []

    def __call__(self, url, token, scheme="Bearer", method="GET", body=None):
        self.calls.append((method, url, body))
        if method == "POST":
            if self.posted != 201:
                return self.posted, {"message": "no"}
            return 201, {"id": 9, "created_at": "2026-11-30T12:00:00Z"}
        return 200, self.listed


class Claimer(unittest.TestCase):

    def claimer(self, call, token="tok"):
        slept = []
        got = claims.Claimer(lambda: token, "o/r", POSTER, "home",
                             lambda: HOSTS, 20, call, settle=5,
                             sleep=slept.append, timer=lambda: 0.0)
        return got, slept

    def test_a_won_claim(self):
        call = FakeCall([claim(9, "home", T0)])
        claimer, slept = self.claimer(call)
        got, why = claimer.claim("s" * 40, CTX)
        self.assertIsNone(why)
        self.assertEqual((got["won"], got["winner"], got["now"]),
                         (True, "home", T0))
        self.assertEqual(slept, [5])
        method, url, body = call.calls[0]
        self.assertEqual((method, body), ("POST", {
            "state": "pending", "context": CTX,
            "description": "running on home, lease 20"}))
        self.assertTrue(url.endswith("/repos/o/r/statuses/" + "s" * 40))
        self.assertIn("/repos/o/r/commits/%s/statuses?per_page=100"
                      % ("s" * 40), call.calls[1][1])

    def test_a_lost_claim(self):
        call = FakeCall([claim(9, "home", T0), claim(8, "build-2", T0)])
        got, _ = self.claimer(call)[0].claim("s" * 40, CTX)
        self.assertEqual((got["won"], got["winner"]), (False, "build-2"))

    def test_a_refused_post(self):
        got, why = self.claimer(FakeCall([], posted=403))[0].claim("s", CTX)
        self.assertIsNone(got)
        self.assertIn("403", why)

    def test_no_token(self):
        got, why = self.claimer(FakeCall([]), token=None)[0].claim("s", CTX)
        self.assertIsNone(got)
        self.assertIn("token", why)


if __name__ == "__main__":
    unittest.main()
