"""Claims on a head, for checks.helpers (designs/0066).

A host that wants to run a head posts a pending status in the run's
context, `running on <host>, lease <minutes>`, waits SETTLE_S for
GitHub's replicas to catch up, and reads the head's statuses back. The
live claim with the lowest status id wins: GitHub numbers statuses in
the order they arrive, so every host that reads them agrees, and every
other claimer stands down.

A claim is live when the poster's App posted it, it names a host whose
claims count (the home host, or a helper that isn't draining), it is
younger than the lease by GitHub's own clock, and that host hasn't
posted a final status on the head since. GitHub's clock is the
`created_at` it gave the claim just posted, plus the seconds since:
never a host's own clock.

Only the first page of a head's statuses (the newest 100) is read. A
live claim is younger than the lease, and so is anything that ends it,
so a page holds them all unless a head gets more than 100 statuses in
one lease.
"""

import datetime
import re
import time

from agent_forge import github

# How long after posting a claim its host waits before reading the
# statuses back.
SETTLE_S = 5
CLAIM_RE = re.compile(r"^running on (\S+), lease (\d+)$")
# A final status names its host first: "green on <host>: ...",
# "red on <host> with main at ...".
FINAL_RE = re.compile(r"^(?:green|red) on ([^\s:,()]+)")
FINAL_STATES = ("success", "failure", "error")
PAGE = 100


def text(host, lease_minutes):
    """A claim's description."""
    return "running on %s, lease %d" % (host, lease_minutes)


def stamp(text_):
    """GitHub's `created_at` as an aware datetime, or None."""
    try:
        return datetime.datetime.strptime(
            text_, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def live(statuses, context, poster, hosts, lease, now):
    """[(id, host, created_at)] of the live claims in `statuses` (a
    commit's statuses, as GitHub lists them), lowest id first: posted
    in `context` by `poster` (an App's login), naming one of `hosts`,
    younger than `lease` (a timedelta) at `now` (GitHub's time), and
    not followed by a final status from the same host."""
    poster = (poster or "").lower()
    claims, ended = [], {}
    for status in statuses or ():
        if not isinstance(status, dict) \
                or status.get("context") != context \
                or ((status.get("creator") or {}).get("login") or "").lower() \
                != poster or not isinstance(status.get("id"), int):
            continue
        said = status.get("description") or ""
        if status.get("state") == "pending":
            got = CLAIM_RE.match(said)
            if got:
                claims.append((status["id"], got.group(1),
                               stamp(status.get("created_at"))))
        elif status.get("state") in FINAL_STATES:
            got = FINAL_RE.match(said)
            if got:
                host = got.group(1)
                ended[host] = max(ended.get(host, 0), status["id"])
    return sorted((i, host, at) for i, host, at in claims
                  if host in hosts and at is not None
                  and now - at < lease and i > ended.get(host, 0))


def winner(statuses, context, poster, hosts, lease, now):
    """The host whose live claim has the lowest id, or None."""
    got = live(statuses, context, poster, hosts, lease, now)
    return (got[0][1], got[0][2]) if got else (None, None)


class Claimer:
    """Posts and judges claims as the poster's App. `token()` gives its
    token or None; `call` is agent_forge.github's api_call or a stand-in.
    `hosts()` gives the hosts whose claims count now."""

    def __init__(self, token, repo, poster, host, hosts, lease_minutes,
                 call=github.api_call, settle=SETTLE_S, sleep=time.sleep,
                 timer=time.monotonic):
        self.token, self.repo, self.poster = token, repo, poster
        self.host, self.hosts = host, hosts
        self.lease_minutes = lease_minutes
        self.call, self.settle = call, settle
        self.sleep, self.timer = sleep, timer

    @property
    def lease(self):
        return datetime.timedelta(minutes=self.lease_minutes)

    def claim(self, sha, context):
        """Claim `sha` in `context`, and judge it: {"won", "winner",
        "at" (the winner's claim's created_at), "now" (GitHub's time as
        the statuses were read), "id" (this claim's)}, or (None, why)
        when GitHub could not be written or read."""
        tok = self.token()
        if not tok:
            return None, "could not mint %s's token" % self.poster
        status, body = github.rest(
            tok, "POST", "/repos/%s/statuses/%s" % (self.repo, sha),
            {"state": "pending", "context": context,
             "description": text(self.host, self.lease_minutes)},
            self.call)
        posted = self.timer()
        at = stamp((body or {}).get("created_at")) \
            if isinstance(body, dict) else None
        if status != 201 or at is None:
            return None, "HTTP %s %s" % (status, (body or {}).get(
                "message", "") if isinstance(body, dict) else "")
        if self.settle:
            self.sleep(self.settle)
        status, listed = github.rest(
            tok, "GET", "/repos/%s/commits/%s/statuses?per_page=%d"
            % (self.repo, sha, PAGE), None, self.call)
        if status != 200 or not isinstance(listed, list):
            return None, "statuses: HTTP %s" % status
        now = at + datetime.timedelta(seconds=self.timer() - posted)
        host, since = winner(listed, context, self.poster, self.hosts(),
                             self.lease, now)
        return {"won": host == self.host, "winner": host, "at": since,
                "now": now, "id": body.get("id"), "posted_at": at}, None
