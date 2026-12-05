"""Tests for bin/forge-router.

Each rule is tested against a GraphQL response built in the shape the
router's query returns, passed through `fetch` as a fake `gh api`
would hand it over, so the flattening is exercised with the rules. The
relay is a fake `post`, or a fake opener for the HTTP layer: no test
reaches the network, mints a token or touches the real state.
"""

import datetime
import http.client
import io
import json
import os
import pathlib
import tempfile
import unittest
import urllib.error
from unittest import mock

from agent_forge import config
from agent_forge import rules_default as rules
from tests.helpers import example, load_tool

r = load_tool("forge-router")
r.configure(config.Project(example(), None))

LEADDEV = "leaddevwidgetagent[bot]"
REVIEWER = "reviewerwidgetagent[bot]"
HELPER = "helperbot[bot]"
MERGER = "mergerwidgetagent"  # GraphQL leaves "[bot]" off
OWNER = "example-owner"
HEAD = "5b257c8" + "0" * 33
BACK = "Not merging %s: x.\n\n— Merger" % HEAD[:10]
OLD = "1a2b3c4" + "0" * 33     # a commit before the head
MID = "9d8e7f6" + "0" * 33
T0 = "2026-10-09T10:00:00Z"
T1 = "2026-10-09T11:00:00Z"
T2 = "2026-10-09T12:00:00Z"
T3 = "2026-10-09T13:00:00Z"
NOW = datetime.datetime(2026, 10, 9, 14, 0, tzinfo=datetime.timezone.utc)



def roster(agents, machinery=None):
    """A Roster of the example project with these agents."""
    data = example()
    data["agents"] = agents
    if machinery is not None:
        data["machinery"] = machinery
    return rules.Roster(config.Project(data, None))


# The example project, for the tests that pin what it says.
LIVE = rules.Roster(config.Project(example(), None))
# The rules are tested against the example's LeadDev, Reviewer and
# Helper, with Reviewer the one reviewer. TWO, below, adds a second.
ROSTER = roster({name: example()["agents"][name]
                 for name in ("LeadDev", "Reviewer", "Helper")})


# --- fixtures in GraphQL's shape --------------------------------------------


def review(who, state, at, rid=900, oid=HEAD):
    return {"databaseId": rid, "author": {"login": who}, "state": state,
            "submittedAt": at, "body": "", "commit": {"oid": oid},
            "comments": {"totalCount": 0}}


# GitHub numbers comments in posting order, and the stamps are corrected
# to match (agent_forge/stamps.py), so give a fixture's comments ids that
# rise with their times (or share one).
def comment(who, at, body="text", cid=700):
    return {"databaseId": cid, "author": {"login": who}, "createdAt": at,
            "body": body}


def status(state, at=T1, creator=MERGER, context="vm/build-and-test"):
    return {"context": context, "state": state, "createdAt": at,
            "creator": {"login": creator}}


def pr_node(number=41, author=LEADDEV, labels=(), draft=False,
            reviews=(), comments=(), statuses=(status("SUCCESS"),),
            commits=((OLD, 1), (HEAD, 1)), head=HEAD, files=()):
    """`commits` are (oid, parent count), oldest first; the last is the
    head. `files` are (path, changed lines)."""
    return {"number": number, "isDraft": draft, "headRefOid": head,
            "author": {"login": author},
            "files": {"nodes": [{"path": p, "additions": n, "deletions": 0}
                                for p, n in files]},
            "labels": {"nodes": [{"name": l} for l in labels]},
            "reviews": {"nodes": list(reviews)},
            "comments": {"nodes": list(comments)},
            "commits": {"nodes": [
                {"commit": {"oid": oid, "parents": {"totalCount": parents}}}
                for oid, parents in commits]},
            "headCommit": {"nodes": [{"commit": {
                "oid": commits[-1][0],
                "status": {"contexts": list(statuses)} if statuses
                else None}}]}}


def issue_node(number=22, author=LEADDEV, labels=(), comments=(), body="",
               created=T0, edited=None):
    return {"number": number, "author": {"login": author}, "body": body,
            "createdAt": created, "lastEditedAt": edited,
            "labels": {"nodes": [{"name": l} for l in labels]},
            "comments": {"nodes": list(comments)}}


def response(prs=(), issues=(), more_prs=None, more_issues=None):
    repo = {}
    if prs is not None:
        repo["pullRequests"] = {
            "pageInfo": {"hasNextPage": bool(more_prs),
                         "endCursor": more_prs},
            "nodes": json.loads(json.dumps(list(prs)))}
    if issues is not None:
        repo["issues"] = {
            "pageInfo": {"hasNextPage": bool(more_issues),
                         "endCursor": more_issues},
            "nodes": json.loads(json.dumps(list(issues)))}
    return {"data": {"repository": repo}}


class FakeGitHub:
    """Answers each `gh api graphql` call with the next page."""

    def __init__(self, *pages):
        self.pages = list(pages)
        self.calls = []

    def api(self, *args):
        self.calls.append(args)
        if args[0] != "graphql":
            raise AssertionError("unexpected gh api %r" % (args,))
        if not self.pages:
            raise AssertionError("no page left for %r" % (args,))
        return self.pages.pop(0)


class FailingGitHub:
    def api(self, *args):
        raise RuntimeError("gh api graphql: HTTP 502")


def decide_pr(node):
    prs, _ = r.fetch(FakeGitHub(response([node], [])))
    return rules.route_pr(prs[0], ROSTER)


def decide_issue(node):
    _, issues = r.fetch(FakeGitHub(response([], [node])))
    return rules.route_issue(issues[0], ROSTER)


class Mapping(unittest.TestCase):

    def test_bot_logins_map_to_roles_with_or_without_the_suffix(self):
        for login in (LEADDEV, "leaddevwidgetagent", "LeadDevWidgetAgent"):
            self.assertEqual(ROSTER.who(login), "LeadDev")
        self.assertEqual(ROSTER.who(REVIEWER), "Reviewer")
        self.assertEqual(ROSTER.who("helperbot[bot]"), "Helper")

    def test_the_merger_is_known_but_not_an_agent(self):
        self.assertEqual(ROSTER.who(MERGER + "[bot]"), "Merger")
        self.assertFalse(ROSTER.is_agent("Merger"))
        self.assertTrue(ROSTER.is_agent("LeadDev"))

    def test_anyone_else_is_their_login(self):
        self.assertEqual(ROSTER.who(OWNER), OWNER)
        self.assertFalse(ROSTER.is_agent(OWNER))
        self.assertEqual(ROSTER.who(None), "ghost")

    def test_session_names(self):
        self.assertEqual(ROSTER.session_name("LeadDev"), "WidgetLeadDev")
        self.assertEqual(ROSTER.session_name("Reviewer"), "WidgetReviewer")
        two = roster({"Painter": {"session_name": "Brush"}, "Plain": {}})
        self.assertEqual(two.session_name("Painter"), "Brush")
        self.assertEqual(two.session_name("Plain"), "WidgetPlain")

    def test_a_configured_session_name(self):
        self.assertEqual(ROSTER.session_name("Helper"), "Helper")

    def test_signatures_cover_agents_and_the_merger(self):
        self.assertEqual(LIVE.signatures(), {
            "— LeadDev", "— Reviewer", "— UIDev", "— UIReviewer",
            "— Helper", "— Merger"})

    def test_every_agent_wakes_by_its_session_name(self):
        for name in ("LeadDev", "UIDev", "UIReviewer"):
            self.assertEqual(LIVE.session_name(name), "Widget" + name)
            self.assertTrue(LIVE.is_agent(name))


class PullRequestRules(unittest.TestCase):

    def assertTurn(self, decision, who, rule, event=None):
        self.assertEqual((decision["who"], decision["rule"]), (who, rule),
                         decision)
        if event is not None:
            self.assertEqual(decision["event"], event)

    def assertNobody(self, decision, rule):
        self.assertIsNone(decision["who"], decision)
        self.assertEqual(decision["rule"], rule, decision)

    # Rule 1.
    def test_1_a_draft_is_nobodys(self):
        self.assertNobody(decide_pr(pr_node(draft=True)), 1)

    def test_1_the_mergers_train_is_nobodys(self):
        train = dict(pr_node(), headRefName="forge/train-15769-15820")
        self.assertNobody(decide_pr(train), 1)
        ours = dict(pr_node(), headRefName="xe/forge-train-docs")
        self.assertNotEqual(decide_pr(ours)["rule"], 1)

    def test_1_waiting_labels_are_nobodys(self):
        for label in ("Status:waiting-owner", "Status:waiting-external"):
            self.assertNobody(decide_pr(pr_node(labels=[label])), 1)

    # Rule 23 (agent-forge #274).
    def test_23_manual_mode_offers_a_green_pr_to_its_author(self):
        self.addCleanup(setattr, rules, "MANUAL", False)
        rules.MANUAL = True
        d = decide_pr(pr_node())
        self.assertTurn(d, "LeadDev", 23)
        self.assertIn("is green at 5b257c8: check it with forge-merger "
                      "--ready 41, then merge it", d["line"])
        self.assertNobody(decide_pr(pr_node(
            labels=["Status:waiting-for-a-fix"])), 23)
        # Red is still rule 4's, pending rule 5's.
        self.assertTurn(decide_pr(pr_node(statuses=[status("FAILURE")])),
                        "LeadDev", 4)
        rules.MANUAL = False
        self.assertNotEqual(decide_pr(pr_node())["rule"], 23)

    # Rule 6 with merge.approval green.
    def test_6_with_green_approval_a_green_pr_is_the_mergers(self):
        self.addCleanup(setattr, rules, "GREEN_APPROVES", False)
        rules.GREEN_APPROVES = True
        self.assertNobody(decide_pr(pr_node(author=REVIEWER)), 6)
        # Red is still its author's.
        self.assertTurn(decide_pr(pr_node(
            author=REVIEWER, statuses=[status("FAILURE")])), "Reviewer", 4)
        # The owner's remark after the push holds it: the author's.
        d = decide_pr(pr_node(author=REVIEWER,
                              comments=[comment(OWNER, T3)]))
        self.assertNotEqual(d["rule"], 6)

    # Rule 2.
    def test_2_a_plain_hand_back_is_the_authors(self):
        body = "Not merging 5b257c8: it conflicts.\n\n— Merger"
        d = decide_pr(pr_node(reviews=[review(REVIEWER, "APPROVED", T1)],
                              comments=[comment(MERGER, T2, body, 61)]))
        self.assertTurn(d, "LeadDev", 2, T2)
        self.assertEqual(d["line"],
                         "#41 the Merger handed it back (comment 61)")

    def test_2_a_stacked_layers_conflict_note_is_the_authors(self):
        # The Merger's own text for a layer that conflicts with the head
        # it is built on: "Not merging <head> yet:". The author restacks
        # it, whatever its Blocked-by line names (agent-forge, 2026-11-20:
        # four such layers sat with nobody for up to a day).
        merger = load_tool("forge-merger")
        body = merger.CONFLICT_NOTE % (HEAD[:10], "Restack it.",
                                       merger.SIGNATURE)
        node = pr_node(reviews=[review(REVIEWER, "APPROVED", T1)],
                       comments=[comment(MERGER, T2, body, 62)])
        node["body"] = "Blocked-by: #7\n"
        d = decide_pr(node)
        self.assertTurn(d, "LeadDev", 2, T2)

    def test_2_a_holding_note_is_not_a_hand_back(self):
        # "Holding <head>: it conflicts with #N, which has right of way"
        # waits for #N; it is nobody's to act on.
        body = "Holding %s: it conflicts with #9, which has right of way." \
            % HEAD[:10]
        d = decide_pr(pr_node(reviews=[review(REVIEWER, "APPROVED", T1)],
                              comments=[comment(MERGER, T2, body)]))
        self.assertNotEqual(d["rule"], 2)

    def test_2_a_not_a_review_hand_back_is_reviewers(self):
        body = "Not-a-review\n\nNot merging 5b257c8: x.\n\n— Merger"
        d = decide_pr(pr_node(reviews=[review(REVIEWER, "APPROVED", T1)],
                              comments=[comment(MERGER + "[bot]", T2, body)]))
        self.assertTurn(d, "Reviewer", 2, T2)

    def test_2_a_hand_back_of_an_older_head_has_gone_stale(self):
        # The author pushed a fix: a push is neither comment nor review,
        # so only the head the hand-back names can tell.
        for body in ("Not merging %s: it conflicts.\n\n— Merger" % OLD[:10],
                     "Not-a-review\n\nNot merging %s: x.\n\n— Merger"
                     % OLD[:10]):
            d = decide_pr(pr_node(comments=[comment(MERGER, T2, body)]))
            self.assertTurn(d, "Reviewer", 8)

    def test_2_a_merger_comment_naming_no_head_is_not_a_hand_back(self):
        d = decide_pr(pr_node(comments=[comment(MERGER, T2, "Not merging")]))
        self.assertNotEqual(d["rule"], 2)

    def test_2_does_not_hold_once_the_author_has_replied(self):
        d = decide_pr(pr_node(
            reviews=[review(REVIEWER, "APPROVED", T1)],
            comments=[comment(MERGER, T2, BACK),
                      comment(LEADDEV, T3, "fixed")]))
        self.assertNotEqual(d["rule"], 2)

    def test_2_does_not_hold_once_a_review_is_newer(self):
        d = decide_pr(pr_node(
            reviews=[review(REVIEWER, "APPROVED", T3)],
            comments=[comment(MERGER, T2, BACK)]))
        self.assertNotEqual(d["rule"], 2)

    def test_2_a_third_partys_later_comment_does_not_end_it(self):
        d = decide_pr(pr_node(comments=[comment(MERGER, T2, BACK),
                                        comment("someone", T3)]))
        self.assertTurn(d, "LeadDev", 2, T2)

    # Rule 3.
    def test_3_changes_requested_since_the_push_is_the_authors(self):
        d = decide_pr(pr_node(reviews=[review(REVIEWER, "CHANGES_REQUESTED",
                                              T1, 55)]))
        self.assertTurn(d, "LeadDev", 3, T1)
        self.assertEqual(d["line"],
                         "#41 Reviewer asked for changes (review 55)")

    def test_3_a_commented_review_is_the_authors(self):
        d = decide_pr(pr_node(reviews=[review(REVIEWER, "COMMENTED", T1)]))
        self.assertTurn(d, "LeadDev", 3)
        self.assertIn("Reviewer commented", d["line"])

    def test_3_not_once_the_author_has_answered(self):
        d = decide_pr(pr_node(reviews=[review(REVIEWER, "COMMENTED", T1)],
                              comments=[comment(LEADDEV, T2)]))
        self.assertTurn(d, "Reviewer", 8)

    def test_3_not_for_a_review_of_an_older_commit(self):
        d = decide_pr(pr_node(reviews=[
            review(REVIEWER, "CHANGES_REQUESTED", T1, oid=OLD)]))
        self.assertTurn(d, "Reviewer", 8)

    def test_3_only_reviewers_review_counts(self):
        d = decide_pr(pr_node(reviews=[review("someone", "CHANGES_REQUESTED",
                                              T1)]))
        self.assertTurn(d, "Reviewer", 8)

    def test_3_a_pushing_agents_request_is_the_authors(self):
        request = dict(review(HELPER, "CHANGES_REQUESTED", T1, 56),
                       authorCanPushToRepository=True)
        d = decide_pr(pr_node(reviews=[request]))
        self.assertTurn(d, "LeadDev", 3, T1)
        self.assertIn("Helper asked for changes (review 56)", d["line"])

    def test_8_a_pushing_agents_answered_request_is_theirs(self):
        # The Merger holds it on that request, as GitHub does, whatever
        # the reviewer approved since; without this it was nobody's.
        request = dict(review(HELPER, "CHANGES_REQUESTED", T1, 56, oid=OLD),
                       authorCanPushToRepository=True)
        d = decide_pr(pr_node(
            reviews=[request, review(REVIEWER, "APPROVED", T2)],
            statuses=[status("SUCCESS", T2)]))
        self.assertTurn(d, "Helper", 8)
        self.assertIn("you asked for changes (review 56)", d["line"])

    def test_8_a_pushing_strangers_answered_request_is_nobodys(self):
        request = dict(review("someone", "CHANGES_REQUESTED", T1, 56,
                              oid=OLD), authorCanPushToRepository=True)
        d = decide_pr(pr_node(reviews=[request],
                              statuses=[status("SUCCESS", T2)]))
        self.assertEqual((d["who"], d["rule"]), (None, 8))

    def test_3_a_request_stands_across_the_mergers_merges_of_main(self):
        # #458: asked for changes at OLD, then main merged in.
        d = decide_pr(pr_node(
            reviews=[review(REVIEWER, "CHANGES_REQUESTED", T1, 55, oid=OLD)],
            commits=((OLD, 1), (HEAD, 2))))
        self.assertTurn(d, "LeadDev", 3, T1)
        self.assertIn("Reviewer asked for changes (review 55)", d["line"])

    def test_3_a_pushed_fix_makes_it_the_reviewers_again(self):
        d = decide_pr(pr_node(
            reviews=[review(REVIEWER, "CHANGES_REQUESTED", T1, 55, oid=OLD)],
            statuses=[status("SUCCESS", T2)]))
        self.assertTurn(d, "Reviewer", 8, T2)
        self.assertIn("you asked for changes (review 55)", d["line"])

    def test_8_unreviewed_not_while_the_reviewer_has_said_since(self):
        # agent-forge #530: a hold comment ("Blocked-by #N is open").
        base = dict(statuses=[status("SUCCESS", T2)])
        d = decide_pr(pr_node(comments=[comment(REVIEWER, T3)], **base))
        self.assertNobody(d, 8)
        d = decide_pr(pr_node(comments=[comment(REVIEWER, T1)], **base))
        self.assertTurn(d, "Reviewer", 8, T2)
        d = decide_pr(pr_node(comments=[comment(REVIEWER, T2),
                                        comment(LEADDEV, T3)], **base))
        self.assertTurn(d, "Reviewer", 8, T3)

    def test_8_not_while_the_reviewer_has_said_since(self):
        # agent-forge #515: "waits for the Mac run after 22:00Z".
        base = dict(reviews=[review(REVIEWER, "CHANGES_REQUESTED", T1, 55,
                                    oid=OLD)],
                    statuses=[status("SUCCESS", T2)])
        d = decide_pr(pr_node(comments=[comment(REVIEWER, T3)], **base))
        self.assertNobody(d, 8)
        d = decide_pr(pr_node(comments=[comment(REVIEWER, T1)], **base))
        self.assertTurn(d, "Reviewer", 8, T2)
        d = decide_pr(pr_node(comments=[comment(REVIEWER, T2),
                                        comment(LEADDEV, T3)], **base))
        self.assertTurn(d, "Reviewer", 8, T3)

    def test_3_the_owners_request_is_the_authors_until_answered(self):
        d = decide_pr(pr_node(reviews=[review(OWNER, "CHANGES_REQUESTED",
                                              T1)]))
        self.assertTurn(d, "LeadDev", 3, T1)
        d = decide_pr(pr_node(reviews=[review(OWNER, "CHANGES_REQUESTED",
                                              T1)],
                              comments=[comment(LEADDEV, T2)]))
        self.assertNobody(d, 8)

    # Rule 4.
    def test_4_a_red_check_is_the_authors(self):
        for state in ("FAILURE", "ERROR"):
            d = decide_pr(pr_node(statuses=[status(state, T1)]))
            self.assertTurn(d, "LeadDev", 4, T1)
            self.assertEqual(d["line"], "#41 vm/build-and-test is %s at "
                             "5b257c8" % state.lower())

    def test_4_only_the_mergers_status_counts(self):
        d = decide_pr(pr_node(statuses=[status("FAILURE", creator=OWNER)]))
        self.assertNobody(d, 5)

    def test_4_the_newest_of_the_mergers_statuses_counts(self):
        d = decide_pr(pr_node(statuses=[status("FAILURE", T1),
                                        status("SUCCESS", T2)]))
        self.assertTurn(d, "Reviewer", 8)

    # Rule 5.
    def test_5_pending_or_absent_is_nobodys(self):
        self.assertNobody(decide_pr(pr_node(statuses=[status("PENDING")])), 5)
        self.assertNobody(decide_pr(pr_node(statuses=())), 5)

    def test_5_a_status_on_another_commit_is_absent(self):
        node = pr_node()
        node["headCommit"]["nodes"][0]["commit"]["oid"] = "f" * 40
        self.assertNobody(decide_pr(node), 5)

    # Rule 6.
    def test_6_approved_since_the_push_and_quiet_is_the_mergers(self):
        self.assertNobody(decide_pr(pr_node(
            reviews=[review(REVIEWER, "APPROVED", T1)])), 6)

    def test_6_not_when_something_was_said_since(self):
        d = decide_pr(pr_node(reviews=[review(REVIEWER, "APPROVED", T1)],
                              comments=[comment("shelldevwidgetagent[bot]", T2,
                                                "why this?")]))
        self.assertTurn(d, "Reviewer", 8, T2)

    def test_6_the_authors_thanks_since_is_not_a_hold(self):
        # As the Merger reads it: an author who wants it held drafts it.
        self.assertNobody(decide_pr(pr_node(
            reviews=[review(REVIEWER, "APPROVED", T1)],
            comments=[comment(LEADDEV, T2, "thanks")])), 6)

    def test_6_an_approval_covers_the_head_through_merges(self):
        # The Merger's update-branch merges of main after the approval.
        commits = ((OLD, 1), (MID, 2), (HEAD, 2))
        self.assertNobody(decide_pr(pr_node(commits=commits, reviews=[
            review(REVIEWER, "APPROVED", T1, oid=OLD)])), 6)

    def test_8_an_approval_then_a_non_merge_commit_needs_review(self):
        commits = ((OLD, 1), (MID, 2), (HEAD, 1))
        self.assertTurn(decide_pr(pr_node(commits=commits, reviews=[
            review(REVIEWER, "APPROVED", T1, oid=OLD)])), "Reviewer", 8)

    def test_8_an_approval_of_a_commit_no_longer_on_the_pr(self):
        # After a force-push the approved commit is gone.
        self.assertTurn(decide_pr(pr_node(reviews=[
            review(REVIEWER, "APPROVED", T1, oid="e" * 40)])), "Reviewer", 8)

    def test_8_a_review_of_an_older_commit_is_not_a_review_of_the_head(self):
        # The head was committed before the review was written, but
        # reached the pull request after it: the clock says reviewed,
        # the commit says not.
        d = decide_pr(pr_node(reviews=[
            review(REVIEWER, "APPROVED", T3, oid=OLD)],
            statuses=[status("SUCCESS", T1)]))
        self.assertTurn(d, "Reviewer", 8)
        d = decide_pr(pr_node(reviews=[
            review(REVIEWER, "COMMENTED", T3, oid=OLD)]))
        self.assertTurn(d, "Reviewer", 8)

    # Rule 7.
    def test_7_reviewers_own_green_pull_request_is_hers(self):
        # agent-forge #374: with no second reviewer, it is the author's
        # to merge, close, or ask about; a surface sat for days.
        d = decide_pr(pr_node(author=REVIEWER))
        self.assertTurn(d, "Reviewer", 7, T1)
        self.assertEqual(d["line"], "#41 is green at 5b257c8, and nobody but "
                         "you can review it: merge it, close it, or ask "
                         "the owner")

    # Rule 8.
    def test_8_green_and_unreviewed_is_reviewers(self):
        d = decide_pr(pr_node())
        self.assertTurn(d, "Reviewer", 8, T1)
        self.assertEqual(d["line"], "#41 needs your review (green at 5b257c8)")

    def test_8_an_armed_approval_is_nobodys_turn(self):
        # agent-forge #745: the approval waits for a slow check; the
        # reviewer was offered it again every idle period.
        self.addCleanup(setattr, rules, "ARMED", rules.ARMED)
        rules.ARMED = "Review:armed"
        self.assertNobody(decide_pr(pr_node(labels=["Review:armed"])), 8)
        self.assertTurn(decide_pr(pr_node()), "Reviewer", 8, T1)
        rules.ARMED = None
        self.assertTurn(decide_pr(pr_node(labels=["Review:armed"])),
                        "Reviewer", 8, T1)

    def test_8_the_authors_later_comment_is_the_event(self):
        d = decide_pr(pr_node(comments=[comment(LEADDEV, T3)]))
        self.assertTurn(d, "Reviewer", 8, T3)

    def test_8_the_owners_later_review_is_the_event(self):
        # A reviewer who waits for the owner's approval on a code-owned
        # path was never woken by it.
        d = decide_pr(pr_node(reviews=[review(OWNER, "APPROVED", T3)]))
        self.assertTurn(d, "Reviewer", 8, T3)

    def test_8_falls_to_someone_not_an_agent(self):
        d = decide_pr(pr_node(author=OWNER))
        self.assertTurn(d, "Reviewer", 8)
        d = decide_pr(pr_node(author=OWNER,
                              statuses=[status("FAILURE")]))
        self.assertTurn(d, OWNER, 4)

    def test_8_a_remark_after_the_approval_is_the_approvers(self):
        # Green, Reviewer approved, then someone else spoke after it. The
        # Merger holds it until a newer approval, and this used to match
        # no rule, so nobody was told: an approved, green pull request
        # sat for hours.
        d = decide_pr(pr_node(reviews=[review(REVIEWER, "APPROVED", T1)],
                              comments=[comment("someone", T2)]))
        self.assertTurn(d, "Reviewer", 8, T2)
        self.assertIn("approve again", d["line"])


def blockers_page(**found):
    """The answer to the Blocked-by query: n<number> -> its state."""
    return {"data": {"repository": {
        k: ({"state": v[0], "closedAt": v[1]} if v else None)
        for k, v in found.items()}}}


class GitHubFailingOn:
    """FakeGitHub, but a Blocked-by query naming `bad` fails, as GitHub
    fails a query naming a number that doesn't exist."""

    def __init__(self, bad, *pages):
        self.bad, self.fake = bad, FakeGitHub(*pages)

    def api(self, *args):
        if any("n%d:" % self.bad in a for a in args):
            raise RuntimeError("gh api graphql: Could not resolve")
        return self.fake.api(*args)


class UnblockedRule(unittest.TestCase):
    """Rule 14: an issue whose Blocked-by items have all closed."""

    BODY = "Next step.\n\nBlocked-by: #1\nBlocked-by: #2\n"

    def decide(self, *pages, issues=None, github=None):
        node = issue_node(number=30, labels=["Owner:LeadDev"], body=self.BODY)
        github = github or FakeGitHub(response([], issues or [node]), *pages)
        _, got = r.fetch(github)
        return rules.route_issue(got[0], ROSTER), github

    def test_one_still_open_is_nobodys(self):
        d, _ = self.decide(blockers_page(n1=("MERGED", T2)),
                           issues=[issue_node(number=30, labels=["Owner:LeadDev"],
                                              body=self.BODY),
                                   issue_node(number=2)])
        self.assertIsNone(d["who"])

    LINE = ("#30 says Blocked-by: #1, #2, but they are all closed or "
            "merged: carry on with it, and replace the line with what it "
            "waits for now, or Blocked-by: none.")

    def test_all_closed_is_the_owners_with_the_last_close(self):
        d, github = self.decide(blockers_page(n1=("MERGED", T1),
                                              n2=("CLOSED", T2)))
        self.assertEqual((d["who"], d["rule"], d["event"]),
                         ("LeadDev", 14, T2))
        self.assertEqual(d["line"], self.LINE)
        self.assertEqual(d["reminder"], rules.HOURLY)
        self.assertEqual(len(github.calls), 2)

    def test_a_line_written_after_the_close_still_wakes(self):
        # Level, not edge: a line naming only closed items is stale
        # whenever it was written.
        node = issue_node(number=30, labels=["Owner:LeadDev"], body=self.BODY,
                          edited=T3)
        d, _ = self.decide(blockers_page(n1=("MERGED", T1),
                                         n2=("CLOSED", T2)), issues=[node])
        self.assertEqual((d["who"], d["rule"], d["event"]),
                         ("LeadDev", 14, T2))

    def test_the_owner_speaking_after_the_close_keeps_the_same_turn(self):
        # Her comment leaves the line as it was: the same turn, so it is
        # reminded rather than woken afresh.
        node = issue_node(number=30, labels=["Owner:LeadDev"], body=self.BODY,
                          comments=[comment(LEADDEV, T3)])
        d, _ = self.decide(blockers_page(n1=("MERGED", T1),
                                         n2=("CLOSED", T2)), issues=[node])
        self.assertEqual((d["who"], d["rule"], d["event"]),
                         ("LeadDev", 14, T2))

    def test_none_ends_it(self):
        node = issue_node(number=30, labels=["Owner:LeadDev"],
                          body="Blocked-by: none\n")
        github = FakeGitHub(response([], [node]))
        d, _ = self.decide(github=github)
        self.assertIsNone(d["who"])

    def test_no_owner_label_goes_to_the_author(self):
        node = issue_node(number=30, author=REVIEWER, body=self.BODY)
        d, _ = self.decide(blockers_page(n1=("MERGED", T1),
                                         n2=("CLOSED", T2)), issues=[node])
        self.assertEqual((d["who"], d["rule"]), ("Reviewer", 14))

    def test_a_line_in_code_does_not_count_and_no_query_is_made(self):
        node = issue_node(number=30, labels=["Owner:LeadDev"],
                          body="```\nBlocked-by: #1\n```\n")
        github = FakeGitHub(response([], [node]))
        d, _ = self.decide(github=github)
        self.assertIsNone(d["who"])
        self.assertEqual(len(github.calls), 1)

    def test_a_number_naming_nothing_is_left_out(self):
        github = GitHubFailingOn(
            2, response([], [issue_node(number=30, labels=["Owner:LeadDev"],
                                        body=self.BODY)]),
            blockers_page(n1=("MERGED", T1)))
        d, _ = self.decide(github=github)
        self.assertEqual((d["who"], d["rule"], d["event"]),
                         ("LeadDev", 14, T1))
        self.assertEqual(d["line"],
                         "#30 says Blocked-by: #1, but it is closed or "
                         "merged: carry on with it, and replace the line "
                         "with what it waits for now, or Blocked-by: none.")


class ReviewWaitingHeads(unittest.TestCase):
    """Rule 27 (designs/0063): with router.review_waiting_heads, an
    unreviewed head whose check has been pending checks.max_wait_minutes
    is its reviewer's, to arm."""

    NOW = datetime.datetime(2026, 10, 9, 13, 0, tzinfo=datetime.timezone.utc)

    def setUp(self):
        patcher = mock.patch.object(rules, "REVIEW_WAITING",
                                    datetime.timedelta(minutes=30))
        patcher.start()
        self.addCleanup(patcher.stop)

    def decide(self, node):
        prs, _ = r.fetch(FakeGitHub(response([node], [])))
        return rules.route_pr(prs[0], ROSTER, self.NOW)

    def node(self, at=T1, **kw):
        node = pr_node(statuses=[status("PENDING", at)], **kw)
        node["headCommit"]["nodes"][0]["commit"]["committedDate"] = T0
        return node

    def test_a_long_pending_unreviewed_head_is_the_reviewers(self):
        d = self.decide(self.node())
        self.assertTurn(d, "Reviewer", 27, T1)
        self.assertIn("its check has waited 120 minutes", d["line"])

    def test_not_before_the_cap(self):
        d = self.decide(self.node(at="2026-10-09T12:45:00Z"))
        self.assertEqual((d["who"], d["rule"]), (None, 5))

    def test_not_once_reviewed_at_the_head(self):
        d = self.decide(self.node(reviews=[review(REVIEWER, "APPROVED",
                                                  T2)]))
        self.assertEqual(d["rule"], 5)

    def test_not_when_the_reviewer_has_spoken_since_the_push(self):
        d = self.decide(self.node(comments=[comment(REVIEWER, T2)]))
        self.assertEqual(d["rule"], 5)

    def test_off_without_the_key(self):
        with mock.patch.object(rules, "REVIEW_WAITING", None):
            d = self.decide(self.node())
        self.assertEqual((d["who"], d["rule"]), (None, 5))

    def assertTurn(self, d, who, rule, event=None):
        PullRequestRules.assertTurn(self, d, who, rule, event)


class HeldRed(unittest.TestCase):
    """Rule 4: a red head the Merger holds ("Holding <head>:") is
    nobody's while the hold is its newest word, newer than the author's
    and younger than the right of way (agent-forge, 2026-11-21)."""

    HOLD = ("Holding %s: it conflicts with #7, which has right of way."
            "\n\n— Merger")

    def decide(self, comments, minutes_after=10):
        node = pr_node(statuses=[status("FAILURE", T1)],
                       comments=comments)
        github = FakeGitHub(response([node], []))
        prs, _ = r.fetch(github)
        when = (datetime.datetime(2026, 10, 9, 12, tzinfo=datetime.timezone.utc)
                + datetime.timedelta(minutes=minutes_after))
        return rules.route_pr(prs[0], ROSTER, when)

    def test_a_held_head_is_nobodys(self):
        d = self.decide([comment(MERGER, T2, self.HOLD % HEAD[:10], 701)])
        self.assertEqual((d["who"], d["rule"]), (None, 4))
        self.assertEqual(d["why"], "red, and the Merger holds it (comment 701)")

    def test_a_hold_of_an_older_head_does_not_hold(self):
        d = self.decide([comment(MERGER, T2, self.HOLD % OLD[:10], 701)])
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 4))

    def test_a_hold_past_the_right_of_way_does_not_hold(self):
        d = self.decide([comment(MERGER, T2, self.HOLD % HEAD[:10], 701)],
                        minutes_after=61)
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 4))

    def test_the_author_speaking_after_the_hold_takes_the_turn_back(self):
        d = self.decide([comment(MERGER, T2, self.HOLD % HEAD[:10], 701),
                         comment(LEADDEV, "2026-10-09T12:05:00Z",
                                 "text", 702)])
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 4))

    def test_a_newer_hand_back_is_rule_2s(self):
        d = self.decide([comment(MERGER, T2, self.HOLD % HEAD[:10], 701),
                         comment(MERGER, "2026-10-09T12:05:00Z", BACK, 702)])
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 2))


class BlockedRed(unittest.TestCase):
    """Rule 4: a red pull request whose body's `Blocked-by:` names an
    open item is the Merger's to hold, not its author's turn."""

    def node(self, body="Blocked-by: #5\n", state="FAILURE"):
        node = pr_node(statuses=[status(state, T1)])
        node["body"] = body
        return node

    def decide(self, node, *pages, issues=()):
        github = FakeGitHub(response([node], list(issues)), *pages)
        prs, _ = r.fetch(github)
        return rules.route_pr(prs[0], ROSTER), github

    def test_blocked_by_an_open_item_is_nobodys(self):
        d, github = self.decide(self.node(), issues=[issue_node(number=5)])
        self.assertIsNone(d["who"])
        self.assertEqual(d["rule"], 4)
        self.assertEqual(d["why"],
                         "red, and blocked by #5: the Merger holds it")
        # The open blocker is known from the listing: no second query.
        self.assertEqual(len(github.calls), 1)

    def test_blocked_by_an_open_pull_request_is_nobodys(self):
        base = pr_node(number=5)
        github = FakeGitHub(response([self.node(), base], []))
        prs, _ = r.fetch(github)
        mine = [p for p in prs if p["number"] == 41][0]
        self.assertIsNone(rules.route_pr(mine, ROSTER)["who"])

    def test_once_the_blocker_has_closed_the_red_is_the_authors(self):
        d, github = self.decide(self.node(),
                                blockers_page(n5=("MERGED", T1)))
        self.assertEqual((d["who"], d["rule"], d["event"]),
                         ("LeadDev", 4, T1))
        self.assertEqual(len(github.calls), 2)

    def test_a_number_naming_nothing_does_not_hold(self):
        # As for an issue (rule 14), a number GitHub can't resolve is
        # left out, so a mistyped line doesn't hide a red for ever.
        github = GitHubFailingOn(5, response([self.node()], []))
        prs, _ = r.fetch(github)
        d = rules.route_pr(prs[0], ROSTER)
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 4))

    def test_without_a_line_a_red_is_the_authors(self):
        d, github = self.decide(self.node(body="Fixes #9\n"))
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 4))
        self.assertEqual(len(github.calls), 1)

    def test_a_line_in_code_does_not_hold(self):
        d, _ = self.decide(self.node(body="```\nBlocked-by: #5\n```\n"),
                           issues=[issue_node(number=5)])
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 4))

    def test_a_blocked_green_is_still_reviewed(self):
        d, _ = self.decide(self.node(state="SUCCESS"),
                           issues=[issue_node(number=5)])
        self.assertEqual((d["who"], d["rule"]), ("Reviewer", 8))


class IssueRules(unittest.TestCase):

    def assertTurn(self, decision, who, rule, event=None):
        self.assertEqual((decision["who"], decision["rule"]), (who, rule),
                         decision)
        if event is not None:
            self.assertEqual(decision["event"], event)

    def assertNobody(self, decision, rule):
        self.assertIsNone(decision["who"], decision)
        self.assertEqual(decision["rule"], rule, decision)

    # Rule 9.
    def test_9_waiting_external_is_nobodys(self):
        self.assertNobody(decide_issue(issue_node(
            labels=["Status:waiting-external", "Owner:LeadDev"],
            comments=[comment(OWNER, T2)])), 9)

    # Rule 10.
    def test_10_issue_22_the_owner_answered_goes_to_the_author(self):
        # #22 had no Owner: label; LeadDev opened it and asked.
        d = decide_issue(issue_node(
            number=22, labels=["Status:waiting-owner", "task"],
            comments=[comment(LEADDEV, T1, "Parking this on you"),
                      comment(OWNER, T2, "Yes, do it.", 6088707208)]))
        self.assertTurn(d, "LeadDev", 10, T2)
        self.assertEqual(d["line"], "#22 example-owner answered (comment 6088707208)")

    def test_10_issue_637_another_agents_newer_ask_is_unanswered(self):
        # The owner answered an earlier ask; another agent then asked
        # again on LeadDev's issue. That answer isn't to this ask.
        d = decide_issue(issue_node(
            labels=["Status:waiting-owner", "Owner:LeadDev"],
            comments=[comment(LEADDEV, T1, "v1?", 1),
                      comment(OWNER, T2, "Approved", 2),
                      comment(REVIEWER, T3, "v2?", 3)]))
        self.assertNotEqual(d["rule"], 10, d)
        d = decide_issue(issue_node(
            labels=["Status:waiting-owner", "Owner:LeadDev"],
            comments=[comment(LEADDEV, T1, "v1?", 1),
                      comment(OWNER, T2, "Approved", 2),
                      comment(REVIEWER, T3, "v2?", 3),
                      comment(OWNER, "2026-10-09T13:30:00Z", "v2 approved", 4)]))
        self.assertTurn(d, "LeadDev", 10, "2026-10-09T13:30:00Z")

    def test_10_the_owner_label_wins_over_the_author(self):
        d = decide_issue(issue_node(
            author=REVIEWER, labels=["Status:waiting-owner", "Owner:LeadDev"],
            comments=[comment(OWNER, T2)]))
        self.assertTurn(d, "LeadDev", 10)

    def test_10_the_newest_answer_is_the_event(self):
        d = decide_issue(issue_node(
            labels=["Status:waiting-owner"],
            comments=[comment(LEADDEV, T0, cid=0), comment(OWNER, T1, cid=1),
                      comment(OWNER, T3, cid=3)]))
        self.assertTurn(d, "LeadDev", 10, T3)

    def test_10_an_agent_signing_under_owners_login_is_not_the_owner(self):
        for sig in ("— LeadDev", "— Reviewer", "— Merger"):
            d = decide_issue(issue_node(
                labels=["Status:waiting-owner"],
                comments=[comment(LEADDEV, T1),
                          comment(OWNER, T2, "Done.\n\n%s\n\n" % sig)]))
            self.assertNobody(d, 11)

    def test_10_a_signature_not_on_the_last_line_is_still_the_owner(self):
        d = decide_issue(issue_node(
            labels=["Status:waiting-owner"],
            comments=[comment(OWNER, T2, "> — LeadDev\n\nAgreed.")]))
        self.assertTurn(d, "LeadDev", 10)

    # Rule 11.
    def test_11_waiting_on_the_owner_with_no_answer_is_nobodys(self):
        self.assertNobody(decide_issue(issue_node(
            labels=["Status:waiting-owner"],
            comments=[comment(OWNER, T1), comment(LEADDEV, T2)])), 11)

    # Rule 12.
    def test_12_someone_elses_newer_comment_is_the_owners(self):
        d = decide_issue(issue_node(
            labels=["Owner:LeadDev"],
            comments=[comment(LEADDEV, T1, cid=7),
                      comment(REVIEWER, T2, cid=8)]))
        self.assertTurn(d, "LeadDev", 12, T2)
        self.assertEqual(d["line"],
                         "#22 has a comment by Reviewer (comment 8)")

    def test_12_not_when_the_owner_spoke_last(self):
        self.assertNobody(decide_issue(issue_node(
            labels=["Owner:LeadDev"],
            comments=[comment(REVIEWER, T1), comment(LEADDEV, T2)])), None)

    def test_12_an_owner_who_never_commented(self):
        d = decide_issue(issue_node(labels=["Owner:Reviewer"],
                                    comments=[comment(LEADDEV, T1)]))
        self.assertTurn(d, "Reviewer", 12)

    # Rule 13.
    def test_13_issue_78_the_owner_answered_and_took_the_label_off(self):
        # #78: LeadDev asked, no Owner:; the owner approved and removed
        # Status:waiting-owner in the same minute.
        d = decide_issue(issue_node(
            number=78, comments=[comment(LEADDEV, T1, "Ready."),
                                 comment(OWNER, T2, "Approved.", 6094)]))
        self.assertTurn(d, "LeadDev", 13, T2)
        self.assertEqual(d["line"], "#78 example-owner answered (comment 6094)")

    def test_13_not_when_the_author_spoke_last(self):
        self.assertNobody(decide_issue(issue_node(
            comments=[comment(OWNER, T1), comment(LEADDEV, T2)])), None)

    def test_13_an_agent_signing_under_owners_login_is_not_the_owner(self):
        self.assertNobody(decide_issue(issue_node(
            comments=[comment(OWNER, T2, "Done.\n\n— Reviewer")])), None)

    def test_13_an_owner_label_leaves_it_to_rule_12(self):
        d = decide_issue(issue_node(
            labels=["Owner:Reviewer"],
            comments=[comment(REVIEWER, T1), comment(OWNER, T2)]))
        self.assertTurn(d, "Reviewer", 12)

    def test_no_owner_and_no_word_from_the_owner_is_nobodys(self):
        self.assertNobody(decide_issue(issue_node(
            comments=[comment(LEADDEV, T1), comment(REVIEWER, T2)])), None)


RENDER = "renderreviewerwidgetagent[bot]"
TWO = roster({
    "LeadDev": {},
    "Reviewer": {"kind": "reviewer",
                 "reviews": ["designs/**", "crates/doc/**"]},
    "RenderReviewer": {"kind": "reviewer",
                       "reviews": ["crates/raster/**", "web/**"]},
}, {"Merger": {"app_id": 1, "installation_id": 2}})


def decide_two(node):
    prs, _ = r.fetch(FakeGitHub(response([node], [])))
    return rules.route_pr(prs[0], TWO)


class TwoReviewers(unittest.TestCase):
    """Reviewers have areas."""

    def who(self, files, author=LEADDEV):
        prs, _ = r.fetch(FakeGitHub(response(
            [pr_node(author=author, files=files)], [])))
        return TWO.reviewer_for(prs[0])

    def test_the_area_with_the_most_changed_lines(self):
        self.assertEqual(self.who([("crates/raster/src/a.rs", 300),
                                   ("designs/0004-x.md", 20)]),
                         "RenderReviewer")
        self.assertEqual(self.who([("crates/raster/src/a.rs", 20),
                                   ("crates/doc/src/b.rs", 300)]),
                         "Reviewer")

    def test_a_tie_and_unmatched_paths_go_to_the_first_listed(self):
        self.assertEqual(self.who([("web/a.ts", 10), ("designs/a.md", 10)]),
                         "Reviewer")
        self.assertEqual(self.who([("Makefile", 50), ("web/a.ts", 40)]),
                         "Reviewer")
        self.assertEqual(self.who([]), "Reviewer")

    def test_a_reviewers_own_goes_to_the_other(self):
        self.assertEqual(self.who([("designs/a.md", 10)], author=REVIEWER),
                         "RenderReviewer")
        self.assertEqual(self.who([("web/a.ts", 10)], author=RENDER),
                         "Reviewer")

    def test_8_a_raster_pull_request_wakes_render_reviewer(self):
        d = decide_two(pr_node(files=[("crates/raster/src/a.rs",
                                       100)]))
        self.assertEqual((d["who"], d["rule"]), ("RenderReviewer", 8))

    def test_3_either_reviewers_changes_go_to_the_author(self):
        d = decide_two(pr_node(reviews=[review(RENDER, "CHANGES_REQUESTED",
                                               T2)]))
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 3))
        self.assertIn("RenderReviewer asked for changes", d["line"])

    def test_3_another_reviewers_approval_does_not_lift_a_request(self):
        # #458 exactly: changes asked at the old head, the other
        # reviewer's approval four seconds later, then main merged in.
        node = pr_node(
            reviews=[review(RENDER, "CHANGES_REQUESTED", T1, 55, oid=OLD),
                     review(REVIEWER, "APPROVED", T2, 56, oid=OLD)],
            commits=((OLD, 1), (HEAD, 2)))
        d = decide_two(node)
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 3))
        self.assertIn("RenderReviewer asked for changes", d["line"])
        # Answered: RenderReviewer's to review again, never the Merger's.
        node["comments"]["nodes"].append(comment(LEADDEV, T3))
        d = decide_two(node)
        self.assertEqual((d["who"], d["rule"]), ("RenderReviewer", 8))

    def test_6_either_reviewers_approval_is_the_mergers(self):
        d = decide_two(pr_node(reviews=[review(RENDER, "APPROVED", T2)]))
        self.assertEqual((d["who"], d["rule"]), (None, 6))

    def test_2_not_a_review_goes_to_the_approver(self):
        d = decide_two(pr_node(
            files=[("designs/a.md", 100)],
            reviews=[review(RENDER, "APPROVED", T1)],
            comments=[comment(MERGER, T2, "Not-a-review\n\n" + BACK)]))
        self.assertEqual((d["who"], d["rule"]), ("RenderReviewer", 2))

    def test_2_not_while_the_approver_has_answered_it(self):
        # agent-forge #530: re-read and armed, its check still queued.
        base = dict(files=[("designs/a.md", 100)],
                    reviews=[review(RENDER, "APPROVED", T1)])
        d = decide_two(pr_node(comments=[
            comment(MERGER, T2, "Not-a-review\n\n" + BACK),
            comment(RENDER, T3)], **base))
        self.assertEqual((d["who"], d["rule"]), (None, 2))
        d = decide_two(pr_node(comments=[
            comment(RENDER, T1),
            comment(MERGER, T2, "Not-a-review\n\n" + BACK)], **base))
        self.assertEqual((d["who"], d["rule"]), ("RenderReviewer", 2))

    def test_7_with_one_reviewer_its_own_is_nobodys(self):
        one = roster({"LeadDev": {}, "Reviewer": {"kind": "reviewer"}})
        prs, _ = r.fetch(FakeGitHub(response([pr_node(author=REVIEWER)],
                                             [])))
        self.assertEqual(rules.route_pr(prs[0], one)["rule"], 7)

    def test_the_example_has_two_reviewers_reviewer_first(self):
        # Reviewer first: unmatched lines go to the reviewer listed first.
        self.assertEqual(LIVE.reviewers(), ["Reviewer", "UIReviewer"])

    def test_the_example_areas(self):
        def who(path):
            prs, _ = r.fetch(FakeGitHub(response(
                [pr_node(author=LEADDEV, files=[(path, 10)])], [])))
            return LIVE.reviewer_for(prs[0])
        for path, reviewer in [
                ("docs/a.md", "Reviewer"), ("tools/x", "Reviewer"),
                ("src/core/a.py", "Reviewer"),
                ("web/src/main.ts", "UIReviewer"), ("Makefile", "Reviewer")]:
            self.assertEqual(who(path), reviewer, path)


REVIEWER2 = "reviewer2widgetagent[bot]"
SHARED = roster({
    "LeadDev": {},
    "Reviewer": {"kind": "reviewer", "reviews": ["designs/**", "web/**"]},
    "Reviewer2": {"kind": "reviewer", "reviews": ["web/**", "designs/**"]},
    "RenderReviewer": {"kind": "reviewer", "reviews": ["crates/**"]},
})


class SharedReviewers(unittest.TestCase):
    """Reviewers with the same globs share the work by pull request."""

    def who(self, number, files=(("designs/a.md", 10),), author=LEADDEV):
        prs, _ = r.fetch(FakeGitHub(response(
            [pr_node(number, author=author, files=list(files))], [])))
        return SHARED.reviewer_for(prs[0])

    def test_by_number_in_the_configurations_order(self):
        self.assertEqual([self.who(n) for n in (40, 41, 42, 43)],
                         ["Reviewer", "Reviewer2", "Reviewer", "Reviewer2"])

    def test_a_pull_request_keeps_its_reviewer(self):
        self.assertEqual(self.who(41), self.who(41, [("web/a.ts", 500)]))

    def test_only_the_area_that_wins_is_shared(self):
        self.assertEqual([self.who(n, [("crates/x.rs", 10)])
                          for n in (40, 41)],
                         ["RenderReviewer", "RenderReviewer"])

    def test_a_sharers_own_goes_to_the_other(self):
        self.assertEqual([self.who(n, author=REVIEWER2) for n in (40, 41)],
                         ["Reviewer", "Reviewer"])

    def test_reviewers_without_globs_do_not_share(self):
        plain = roster({"LeadDev": {}, "A": {"kind": "reviewer"},
                        "B": {"kind": "reviewer"}})
        prs, _ = r.fetch(FakeGitHub(response(
            [pr_node(41, files=[("x", 1)])], [])))
        self.assertEqual(plain.reviewer_for(prs[0]), "A")

    def test_8_the_turn_goes_to_the_sharer_by_number(self):
        prs, _ = r.fetch(FakeGitHub(response(
            [pr_node(43, files=[("designs/a.md", 10)])], [])))
        d = rules.route_pr(prs[0], SHARED)
        self.assertEqual((d["who"], d["rule"]), ("Reviewer2", 8))


class AwayReviewers(unittest.TestCase):
    """A reviewer who is away is passed over; her stand-in takes her
    globs as well as her own."""

    AWAY = roster({
        "LeadDev": {},
        "Reviewer": {"kind": "reviewer", "reviews": ["designs/**"],
                     "away": "Reviewer2"},
        "Reviewer2": {"kind": "reviewer", "reviews": ["designs/**"]},
        "RenderReviewer": {"kind": "reviewer", "reviews": ["crates/**"],
                           "away": "Reviewer2"},
    })

    def who(self, number, files):
        prs, _ = r.fetch(FakeGitHub(response(
            [pr_node(number, files=list(files))], [])))
        return self.AWAY.reviewer_for(prs[0])

    def test_every_review_goes_to_the_one_here(self):
        for number in (40, 41):
            for files in ([("designs/a.md", 10)], [("crates/x.rs", 10)],
                          [("Makefile", 10)]):
                self.assertEqual(self.who(number, files), "Reviewer2")

    def test_her_globs_follow_her_to_her_stand_in(self):
        mixed = roster({
            "LeadDev": {},
            "Reviewer": {"kind": "reviewer", "reviews": ["designs/**"]},
            "RenderReviewer": {"kind": "reviewer", "reviews": ["crates/**"],
                               "away": "Reviewer2"},
            "Reviewer2": {"kind": "reviewer", "reviews": ["web/**"]},
        })
        prs, _ = r.fetch(FakeGitHub(response(
            [pr_node(41, files=[("crates/x.rs", 10)])], [])))
        self.assertEqual(mixed.reviewer_for(prs[0]), "Reviewer2")


class Fetch(unittest.TestCase):

    def test_pages_each_connection_until_done(self):
        github = FakeGitHub(
            response([pr_node(1)], [issue_node(2)], more_prs="P1",
                     more_issues="I1"),
            response([pr_node(3)], [issue_node(4)], more_issues="I2"),
            response(None, [issue_node(5)]))
        prs, issues = r.fetch(github)
        self.assertEqual([p["number"] for p in prs], [1, 3])
        self.assertEqual([i["number"] for i in issues], [2, 4, 5])
        first, second, third = github.calls
        self.assertIn("prs=true", first)
        self.assertIn("prCursor=P1", second)
        self.assertIn("issueCursor=I1", second)
        self.assertIn("prs=false", third)
        self.assertIn("issueCursor=I2", third)


class StateCase(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.join(tmp.name, "router")
        self.lines = []
        self.posts = []
        self.refuse = None

    def post(self, session, text):
        self.posts.append((session, text))
        return self.refuse

    def run_router(self, prs=(), issues=(), send=True, when=NOW, only=None,
                   remind_s=r.DEFAULT_REMIND_S):
        return r.run(FakeGitHub(response(list(prs), list(issues))), ROSTER,
                     self.dir, send, self.post, only, self.lines.append,
                     when=when, remind_s=remind_s)

    def state(self):
        with open(os.path.join(self.dir, "state.json")) as handle:
            return json.load(handle)

    def wakes(self):
        with open(os.path.join(self.dir, "wakes.jsonl")) as handle:
            return [json.loads(line) for line in handle]


class Wakes(StateCase):

    def test_one_message_per_agent_listing_its_items(self):
        prs = [pr_node(41), pr_node(43),
               pr_node(44, statuses=[status("FAILURE")])]
        issues = [issue_node(22, labels=["Status:waiting-owner"],
                             comments=[comment(OWNER, T2, cid=6088707208)])]
        self.assertEqual(self.run_router(prs, issues), 0)
        self.assertEqual(self.posts, [
            ("WidgetLeadDev", "From: Router\nYour turn:\n"
             "#22 example-owner answered (comment 6088707208)\n"
             "#44 vm/build-and-test is failure at 5b257c8\n"),
            ("WidgetReviewer", "From: Router\nYour turn:\n"
             "#41 needs your review (green at 5b257c8)\n"
             "#43 needs your review (green at 5b257c8)\n")])
        self.assertEqual(self.state()["items"]["41"], {
            "agent": "Reviewer", "rule": 8, "event": T1,
            "woken_at": "2026-10-09T14:00:00Z"})
        self.assertEqual([(w["item"], w["outcome"]) for w in self.wakes()],
                         [(22, "sent"), (44, "sent"), (41, "sent"),
                          (43, "sent")])
        self.assertIn("ROUTED 4 open, 4 turn(s) to wake, 1 waiting on example-owner",
                      self.lines[-1])

    def test_a_fix_of_the_red_nightly_is_routed_first(self):
        self.addCleanup(setattr, r.merger, "NIGHTLY_FIXES", frozenset())
        r.merger.NIGHTLY_FIXES = frozenset({43})
        self.assertEqual(self.run_router([pr_node(41), pr_node(43)]), 0)
        self.assertEqual(self.posts, [
            ("WidgetReviewer", "From: Router\nYour turn:\n"
             "#43 needs your review (green at 5b257c8) (fixes the red "
             "nightly: first)\n"
             "#41 needs your review (green at 5b257c8)\n")])

    def test_once_per_turn(self):
        self.run_router([pr_node(41)])
        self.run_router([pr_node(41)], when=NOW + datetime.timedelta(
            minutes=2))
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(len(self.wakes()), 1)

    def test_a_new_event_is_a_new_turn(self):
        self.run_router([pr_node(41)])
        self.run_router([pr_node(41, comments=[comment(LEADDEV, T3)])],
                        when=NOW + datetime.timedelta(minutes=2))
        self.assertEqual(len(self.posts), 2)
        self.assertNotIn("(reminder)", self.posts[1][1])

    def test_a_changed_agent_is_a_new_turn(self):
        self.run_router([pr_node(41, statuses=[status("FAILURE", T1)])])
        self.run_router([pr_node(41, statuses=[status("SUCCESS", T1)])],
                        when=NOW + datetime.timedelta(minutes=2))
        self.assertEqual([p[0] for p in self.posts],
                         ["WidgetLeadDev", "WidgetReviewer"])

    def test_another_rule_for_the_same_event_is_the_same_turn(self):
        # The owner answers on a waiting-owner issue (rule 10), then
        # takes the label off, so rule 12 matches the same comment.
        answer = comment(OWNER, T2, cid=6088707208)
        self.run_router(issues=[issue_node(
            22, labels=["Status:waiting-owner", "Owner:LeadDev"],
            comments=[answer])])
        self.run_router(issues=[issue_node(
            22, labels=["Owner:LeadDev"], comments=[answer])],
            when=NOW + datetime.timedelta(minutes=2))
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(self.state()["items"]["22"]["rule"], 10)

    def test_a_reminder_after_the_interval(self):
        self.run_router([pr_node(41)], remind_s=600)
        self.run_router([pr_node(41)], remind_s=600,
                        when=NOW + datetime.timedelta(seconds=599))
        self.assertEqual(len(self.posts), 1)
        later = NOW + datetime.timedelta(seconds=600)
        self.run_router([pr_node(41)], remind_s=600, when=later)
        self.assertEqual(len(self.posts), 2)
        self.assertIn("#41 needs your review (green at 5b257c8) (reminder)",
                      self.posts[1][1])
        self.assertEqual(self.state()["items"]["41"]["woken_at"],
                         "2026-10-09T14:10:00Z")

    def test_the_default_reminder_is_two_hours(self):
        self.assertEqual(r.DEFAULT_REMIND_S, 7200)

    def test_a_turn_for_someone_not_an_agent_is_withheld_once(self):
        prs = [pr_node(5, author=OWNER, statuses=[status("FAILURE")])]
        self.run_router(prs)
        self.run_router(prs, when=NOW + datetime.timedelta(hours=3))
        self.assertEqual(self.posts, [])
        self.assertEqual(
            [(w["item"], w["agent"], w["outcome"]) for w in self.wakes()],
            [(5, OWNER, "withheld: not an agent")])
        self.assertTrue(self.state()["items"]["5"]["withheld"])

    def test_rule_7_wakes_the_author(self):
        self.run_router([pr_node(9, author=REVIEWER)])
        self.assertEqual([p[0] for p in self.posts], ["WidgetReviewer"])
        self.assertIn("#9 is green at 5b257c8, and nobody but you can "
                      "review it", self.posts[0][1])

    def test_a_turn_that_ends_is_forgotten(self):
        self.run_router([pr_node(41)])
        self.run_router([pr_node(41, draft=True)],
                        when=NOW + datetime.timedelta(minutes=2))
        self.assertNotIn("41", self.state()["items"])

    def test_a_closed_item_is_forgotten(self):
        self.run_router([pr_node(41)])
        self.run_router([], when=NOW + datetime.timedelta(minutes=2))
        self.assertEqual(self.state()["items"], {})


class FailedRelay(StateCase):

    def test_a_refused_wake_stays_due_and_nothing_is_recorded_as_woken(self):
        self.refuse = "HTTP 404 unknown-name"
        self.assertEqual(self.run_router([pr_node(41)]), 2)
        self.assertEqual(self.state()["items"], {})
        (wake,) = self.wakes()
        self.assertEqual(wake["outcome"], "not sent: HTTP 404 unknown-name")
        self.assertIn("NOT SENT to WidgetReviewer: HTTP 404 unknown-name; "
                      "#41 stay due", self.lines)
        self.refuse = None
        self.assertEqual(self.run_router(
            [pr_node(41)], when=NOW + datetime.timedelta(minutes=2)), 0)
        self.assertEqual(len(self.posts), 2)
        self.assertNotIn("(reminder)", self.posts[1][1])
        self.assertIn("woken_at", self.state()["items"]["41"])

    def test_one_agents_failure_does_not_hold_anothers(self):
        def post(session, text):
            self.posts.append(session)
            return "HTTP 503 queue-full" if session == "WidgetLeadDev" \
                else None
        self.post = post
        prs = [pr_node(41), pr_node(44, statuses=[status("FAILURE")])]
        self.assertEqual(self.run_router(prs), 1)
        self.assertEqual(set(self.state()["items"]), {"41"})

    def test_a_relay_that_did_not_answer_is_not_asked_again(self):
        def post(session, text):
            self.posts.append(session)
            return r.UNREACHABLE + ": refused"
        self.post = post
        prs = [pr_node(41), pr_node(44, statuses=[status("FAILURE")])]
        self.assertEqual(self.run_router(prs), 2)
        self.assertEqual(self.posts, ["WidgetLeadDev"])
        self.assertEqual(self.state()["items"], {})
        self.assertEqual({w["outcome"] for w in self.wakes()},
                         {"not sent: relay unreachable: refused"})


class Twins(StateCase):
    """An agent with twins: sessions sharing her App."""

    TWINS = roster(dict(
        {name: example()["agents"][name] for name in ("LeadDev", "Helper")},
        Reviewer=dict(example()["agents"]["Reviewer"],
                      twins=["WidgetReviewer2"])))

    def run_router(self, prs=(), send=True, when=NOW):
        return r.run(FakeGitHub(response(list(prs), [])), self.TWINS,
                     self.dir, send, self.post, None, self.lines.append,
                     when=when, remind_s=r.DEFAULT_REMIND_S)

    def test_a_wake_goes_to_her_and_her_twins(self):
        self.assertEqual(self.run_router([pr_node(41)]), 0)
        self.assertEqual([p[0] for p in self.posts],
                         ["WidgetReviewer", "WidgetReviewer2"])
        self.assertEqual(self.posts[0][1], self.posts[1][1])
        self.assertIn("woken_at", self.state()["items"]["41"])

    def test_taken_by_one_is_delivered(self):
        def post(session, text):
            self.posts.append(session)
            return "HTTP 404 unknown-name" if session == "WidgetReviewer" \
                else None
        self.post = post
        self.assertEqual(self.run_router([pr_node(41)]), 0)
        self.assertIn("woken_at", self.state()["items"]["41"])
        (wake,) = self.wakes()
        self.assertEqual((wake["outcome"], wake["session"]),
                         ("sent", "WidgetReviewer2"))
        self.assertIn("NOT TAKEN by WidgetReviewer: HTTP 404 unknown-name; "
                      "WidgetReviewer2 took it", self.lines)

    def test_taken_by_none_stays_due(self):
        self.refuse = "HTTP 404 unknown-name"
        self.assertEqual(self.run_router([pr_node(41)]), 2)
        self.assertEqual(self.state()["items"], {})
        self.assertIn("NOT SENT to WidgetReviewer, WidgetReviewer2: "
                      "WidgetReviewer: HTTP 404 unknown-name; "
                      "WidgetReviewer2: HTTP 404 unknown-name; #41 stay due",
                      self.lines)

    def test_an_unreachable_relay_is_not_asked_for_the_twin(self):
        def post(session, text):
            self.posts.append(session)
            return r.UNREACHABLE + ": refused"
        self.post = post
        self.assertEqual(self.run_router([pr_node(41)]), 2)
        self.assertEqual(self.posts, ["WidgetReviewer"])

    def test_a_dry_run_names_every_session(self):
        self.run_router([pr_node(41)], send=False)
        self.assertEqual(self.posts, [])
        self.assertTrue(any(line.startswith(
            "WOULD SEND to WidgetReviewer, WidgetReviewer2:")
            for line in self.lines), self.lines)

    def test_a_roster_without_sessions_wakes_her_session_alone(self):
        class Plain:
            def session_name(self, who):
                return "Team" + who
        self.assertEqual(r.sessions_of(Plain(), "Ann"), ["TeamAnn"])


class Away(StateCase):
    """An agent who is `away`: her stand-in is woken for her."""

    AWAY = roster(dict(
        {name: example()["agents"][name] for name in ("LeadDev", "Helper")},
        Reviewer=dict(example()["agents"]["Reviewer"], away="Reviewer2"),
        Reviewer2=dict(example()["agents"]["Reviewer"])))

    def run_router(self, prs=(), send=True, when=NOW):
        return r.run(FakeGitHub(response(list(prs), [])), self.AWAY,
                     self.dir, send, self.post, None, self.lines.append,
                     when=when, remind_s=r.DEFAULT_REMIND_S)

    def test_a_new_review_goes_to_her_stand_in(self):
        self.assertEqual(self.run_router([pr_node(41)]), 0)
        self.assertEqual([p[0] for p in self.posts], ["WidgetReviewer2"])
        self.assertNotIn("who is away", self.posts[0][1])

    def test_her_own_turn_reaches_her_stand_in_saying_so(self):
        asked = pr_node(41, reviews=[review(REVIEWER, "CHANGES_REQUESTED",
                                               T1)])
        self.assertEqual(self.run_router([asked]), 0)
        self.assertEqual([p[0] for p in self.posts], ["WidgetLeadDev"])
        del self.posts[:]
        later = pr_node(41, reviews=[review(REVIEWER, "CHANGES_REQUESTED",
                                            T1)],
                        comments=[comment(LEADDEV, T3)])
        self.assertEqual(self.run_router([later]), 0)
        ((session, text),) = self.posts
        self.assertEqual(session, "WidgetReviewer2")
        self.assertTrue(text.startswith(
            "From: Router\nFor Reviewer, who is away; Reviewer2 stands "
            "in.\nYour turn:\n"), text)


class Only(StateCase):

    def test_only_routes_the_named_items_and_keeps_the_rest(self):
        self.run_router([pr_node(41)])
        prs = [pr_node(41, comments=[comment(LEADDEV, T3)]), pr_node(43),
               pr_node(44, statuses=[status("FAILURE")])]
        self.run_router(prs, only={43},
                        when=NOW + datetime.timedelta(minutes=1))
        self.assertEqual(self.posts[1], (
            "WidgetReviewer", "From: Router\nYour turn:\n"
            "#43 needs your review (green at 5b257c8)\n"))
        self.assertEqual(len(self.posts), 2)
        self.assertEqual(set(self.state()["items"]), {"41", "43"})
        self.assertEqual(self.state()["items"]["41"]["event"], T1)

    def test_parse_only(self):
        self.assertEqual(r.parse_only("41"), {41})
        self.assertEqual(r.parse_only("41,22, 7"), {41, 22, 7})
        for bad in ("", "x", "4,y", "0", "-3"):
            with self.assertRaises(Exception, msg=bad):
                r.parse_only(bad)


class DryRun(StateCase):

    def dry(self):
        path = os.path.join(self.dir, "dry-run.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as handle:
            return [json.loads(line) for line in handle]

    def test_a_dry_run_sends_nothing_and_leaves_state_alone(self):
        prs = [pr_node(41), pr_node(5, draft=True)]
        self.assertEqual(self.run_router(prs, send=False), 0)
        self.assertEqual(self.posts, [])
        self.assertEqual(sorted(os.listdir(self.dir)),
                         ["dry-run.jsonl", "dry-state.json"])
        self.assertIn("#5 nobody's (rule 1: draft)", self.lines)
        self.assertIn("WOULD SEND to WidgetReviewer:\nFrom: Router\n"
                      "Your turn:\n#41 needs your review (green at 5b257c8)",
                      self.lines)
        self.assertTrue(self.lines[-1].startswith("DRY-RUN 2 open"))

    def test_a_dry_run_records_each_turn_once_per_key(self):
        prs = [pr_node(41), pr_node(5, author=OWNER,
                                    statuses=[status("FAILURE")])]
        self.run_router(prs, send=False)
        self.run_router(prs, send=False,
                        when=NOW + datetime.timedelta(hours=3))
        self.assertEqual(
            [(w["item"], w["agent"], w["rule"], w["outcome"], w["at"])
             for w in self.dry()],
            [(5, OWNER, 4, "withheld: not an agent", "2026-10-09T14:00:00Z"),
             (41, "Reviewer", 8, "would send to WidgetReviewer",
              "2026-10-09T14:00:00Z")])
        self.assertEqual(self.dry()[1]["line"],
                         "#41 needs your review (green at 5b257c8)")
        # A new event is a new key, and is recorded again.
        self.run_router([pr_node(41, comments=[comment(LEADDEV, T3)])],
                        send=False, when=NOW + datetime.timedelta(hours=4))
        self.assertEqual(len(self.dry()), 3)
        self.assertEqual(self.dry()[2]["event"], T3)

    def test_a_dry_run_forgets_a_turn_that_ended(self):
        self.run_router([pr_node(41)], send=False)
        self.run_router([pr_node(41, draft=True)], send=False)
        self.run_router([pr_node(41)], send=False)
        self.assertEqual(len(self.dry()), 2)

    def test_a_dry_run_records_what_is_already_woken(self):
        self.run_router([pr_node(41)])
        self.run_router([pr_node(41)], send=False)
        self.assertEqual([w["outcome"] for w in self.dry()],
                         ["withheld: already woken"])

    def test_a_dry_run_reads_the_state_but_does_not_change_it(self):
        self.run_router([pr_node(41)])
        before = pathlib.Path(self.dir, "state.json").read_text()
        self.run_router([pr_node(41), pr_node(43)], send=False)
        self.assertIn("#41 Reviewer's, rule 8: already woken", self.lines)
        self.assertEqual(pathlib.Path(self.dir, "state.json").read_text(),
                         before)
        self.assertEqual(len(self.wakes()), 1)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "lock")))


QUEUED = {"status": "queued", "targets": [{"to": "x"}]}


class Poster(unittest.TestCase):

    class Response:
        def __init__(self, code, answer=QUEUED):
            self.status, self.answer = code, answer

        def read(self, limit=-1):
            return json.dumps(self.answer).encode()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def post(self, *answers, token="s3cret", relay="http://relay:8788/",
             text="From: x", stamp="run1"):
        seen, slept, answers = [], [], list(answers)

        def opener(req, timeout):
            seen.append(req)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            if isinstance(answer, tuple):
                return self.Response(*answer)
            return self.Response(answer)
        poster = r.make_poster(relay, token, opener, sleep=slept.append,
                               stamp=stamp)
        got = poster("WidgetLeadDev", text)
        self.slept = slept
        return got, seen

    def http_error(self, code, reason, retry=None):
        body = json.dumps({"error": "x", "reason": reason}).encode()
        headers = {"Retry-After": retry} if retry is not None else {}
        return urllib.error.HTTPError("u", code, "m", headers, io.BytesIO(body))

    def delivery(self, req):
        return {k.lower(): v for k, v in req.header_items()}[
            "x-webhook-delivery"]

    def test_the_request_is_the_relays_verbatim_agent_post(self):
        got, (req,) = self.post(200)
        self.assertIsNone(got)
        self.assertEqual(req.full_url, "http://relay:8788/agent/WidgetLeadDev")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.data, b"From: x")
        headers = {k.lower(): v for k, v in req.header_items()}
        self.assertEqual(headers["x-webhook-token"], "s3cret")
        self.assertEqual(headers["x-xmpp-verbatim"], "1")
        self.assertTrue(headers["content-type"].startswith("text/plain"))

    def test_a_room_poster_posts_to_the_rooms_jid(self):
        seen = []

        def opener(req, timeout):
            seen.append(req)
            return self.Response(200)
        poster = r.make_poster("http://relay:8788", "s3cret", opener,
                               stamp="run1", kind="room")
        self.assertIsNone(poster("ops@conference.example.org", "From: x"))
        self.assertEqual(seen[0].full_url, "http://relay:8788/room/"
                         "ops%40conference.example.org")

    def test_only_the_relay_taking_one_message_counts(self):
        self.assertIsNone(self.post((200, {"status": "duplicate"}))[0])
        for answer in ({}, {"status": "queued", "targets": []},
                       {"status": "queued", "targets": [1, 2]}, ["queued"]):
            self.assertIn("not the relay's answer",
                          self.post((200, answer))[0], answer)
        self.assertEqual(self.post(202)[0], "HTTP 202")
        self.assertEqual(self.post(self.http_error(409, "ambiguous-name"))[0],
                         "HTTP 409 ambiguous-name")
        self.assertEqual(self.post(self.http_error(503, "queue-full"))[0],
                         "HTTP 503 queue-full")

    def test_a_missing_agent_is_told_from_a_wrong_url(self):
        got, _ = self.post(self.http_error(404, "unknown-name"))
        self.assertEqual(got, "HTTP 404 unknown-name: no session "
                         "WidgetLeadDev in the room")
        got, _ = self.post(urllib.error.HTTPError(
            "u", 404, "m", {}, io.BytesIO(b"404: Not Found")))
        self.assertIn("not the relay's: is relay.url (http://relay:8788) "
                      "the relay?", got)

    def test_a_503_asking_briefly_is_tried_once_more_as_the_same_delivery(self):
        got, (first, second) = self.post(
            self.http_error(503, "directory-not-ready", "5"), 200)
        self.assertIsNone(got)
        self.assertEqual(self.slept, [5.0])
        self.assertEqual(self.delivery(first), self.delivery(second))

    def test_a_503_asking_for_longer_waits_for_the_next_run(self):
        got, seen = self.post(self.http_error(503, "queue-full", "60"))
        self.assertEqual(got, "HTTP 503 queue-full")
        self.assertEqual((len(seen), self.slept), (1, []))

    def test_the_delivery_id_is_new_each_run(self):
        _, (a,) = self.post(200, stamp="run1")
        _, (b,) = self.post(200, stamp="run1")
        _, (c,) = self.post(200, stamp="run2")
        self.assertEqual(self.delivery(a), self.delivery(b))
        self.assertNotEqual(self.delivery(a), self.delivery(c))

    def test_an_answer_cut_off_is_no_answer(self):
        got, _ = self.post(http.client.IncompleteRead(b""))
        self.assertTrue(got.startswith(r.UNREACHABLE), got)

    def test_no_connection(self):
        got, _ = self.post(urllib.error.URLError("refused"))
        self.assertEqual(got, "relay unreachable: refused")

    def test_no_token_sends_nothing(self):
        got, seen = self.post(200, token=None)
        self.assertIn("no relay token", got)
        self.assertEqual(seen, [])

    def test_the_token_never_reaches_a_reason(self):
        for answer in (500, self.http_error(401, None),
                       urllib.error.URLError("s3cret? no")):
            got, _ = self.post(answer, token="s3cret")
            self.assertNotIn("s3cret", got.replace("s3cret? no", ""))

    def test_relay_token_reads_the_environment_file(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as handle:
            handle.write("# relay\nWEBHOOK_HOST=x\nWEBHOOK_TOKEN='abc'\n")
        self.addCleanup(os.unlink, handle.name)
        self.assertEqual(r.relay_token(handle.name), "abc")
        self.assertIsNone(r.relay_token("/nonexistent/token"))


class Lock(unittest.TestCase):

    def test_gives_up_after_the_wait(self):
        import fcntl
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock")
            with open(path, "a") as held, open(path, "a") as other:
                fcntl.flock(held, fcntl.LOCK_EX)
                clock = iter(range(0, 1000, 30))
                self.assertFalse(r.take_lock(other, 60, lambda s: None,
                                             lambda: next(clock)))
                fcntl.flock(held, fcntl.LOCK_UN)
                self.assertTrue(r.take_lock(other, 60, lambda s: None))


class Main(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.join(tmp.name, "router")
        self.checkout = os.path.join(tmp.name, "cron")
        os.makedirs(os.path.join(self.checkout, ".agent-forge"))
        self.write_config(example())
        self.environ = {"HOME": tmp.name,
                        "FORGE_CRON_CHECKOUT": self.checkout}
        self.lines = []
        self.addCleanup(r.configure, config.Project(example(), None))

    def write_config(self, data):
        with open(os.path.join(self.checkout, config.CONFIG_NAME), "w") as f:
            json.dump(data, f)

    def mint(self, token="token"):
        def mint(project, agent):
            self.assertEqual((project.name, agent), ("widget", "Merger"))
            return token
        return mint

    def main(self, argv, mint="token", run=None, environ=None, state=True):
        calls = []

        def fake_run(github, roster, state_dir, send, post, only, out,
                     remind_s, directory=None, seed=False):
            self.directory = directory
            self.seed = seed
            calls.append((github.env["GH_TOKEN"], state_dir, send, only,
                          remind_s))
            return run() if run else 0
        with mock.patch.object(r, "run", fake_run):
            rc = r.main(argv + (["--state-dir", self.dir] if state else []),
                        None, self.lines.append, post=lambda s, t: None,
                        roster=ROSTER,
                        environ=dict(self.environ, **(environ or {})),
                        mint=self.mint(mint))
        return rc, calls

    def test_a_dry_run_by_default_takes_no_lock(self):
        rc, calls = self.main([])
        self.assertEqual((rc, calls),
                         (0, [("token", self.dir, False, None, 7200)]))
        self.assertFalse(os.path.exists(self.dir))

    def test_send_and_only(self):
        rc, calls = self.main(["--send", "--only", "41,22"])
        self.assertEqual(calls, [("token", self.dir, True, {41, 22}, 7200)])
        self.assertTrue(os.path.exists(os.path.join(self.dir, "lock")))

    def test_seed_is_a_sending_run_under_the_lock(self):
        rc, calls = self.main(["--seed"])
        self.assertEqual((rc, calls),
                         (0, [("token", self.dir, True, None, 7200)]))
        self.assertTrue(self.seed)
        self.assertTrue(os.path.exists(os.path.join(self.dir, "lock")))
        self.main(["--send"])
        self.assertFalse(self.seed)

    def test_seed_is_never_only_some_items(self):
        self.assertEqual(self.main(["--seed", "--only", "41"]), (2, []))
        self.assertIn("BAD-ARGS: --seed", self.lines[0])

    def test_the_reminder_comes_from_the_environment(self):
        self.assertEqual(self.main([], environ={
            "FORGE_ROUTER_REMIND": "60"})[1][0][4], 60)
        self.assertEqual(self.main([], environ={
            "FORGE_ROUTER_REMIND": "soon"}), (2, []))

    def test_the_reminder_and_relay_come_from_the_configuration(self):
        data = example()
        data["relay"] = {"url": "http://relay:1", "remind_seconds": 99,
                         "token_file": "~/t"}
        self.write_config(data)
        self.assertEqual(self.main([])[1][0][4], 99)
        self.assertEqual((r.RELAY, r.TOKEN_FILE),
                         ("http://relay:1", os.path.expanduser("~/t")))

    def test_the_owner_and_labels_come_from_the_configuration(self):
        self.main([])
        self.assertEqual((rules.OWNER, rules.WAITING_OWNER,
                          rules.WAITING_EXTERNAL, rules.OWNER_PREFIX),
                         ("example-owner", "Status:waiting-owner",
                          "Status:waiting-external", "Owner:"))

    def test_rules_that_cant_be_loaded(self):
        data = example()
        data["router"] = {"rules": "missing.py"}
        self.write_config(data)
        self.assertEqual(self.main([]), (2, []))
        self.assertIn("BAD-CONFIG: router.rules 'missing.py': no such file",
                      self.lines[0])

    def test_rules_from_the_project(self):
        with open(os.path.join(self.checkout, "rules.py"), "w") as handle:
            handle.write("from agent_forge.rules_default import *\n")
        data = example()
        data["router"] = {"rules": "rules.py"}
        self.write_config(data)
        self.assertEqual(self.main([])[0], 0)
        self.assertEqual(r.RULES.__file__,
                         os.path.join(self.checkout, "rules.py"))

    def test_no_token(self):
        self.assertEqual(self.main(["--send"], mint=None), (2, []))
        self.assertEqual(self.lines, ["NO-TOKEN: could not mint Merger's token"])

    def test_no_configuration(self):
        rc = r.main([], None, self.lines.append, environ={})
        self.assertEqual(rc, 2)
        self.assertIn("NO-CONFIG", self.lines[0])

    def test_a_failed_wake_exits_one(self):
        self.assertEqual(self.main(["--send"], run=lambda: 1)[0], 1)

    def test_github_failing_exits_two(self):
        with mock.patch.object(r.merger, "GitHub",
                               lambda token, sh: FailingGitHub()):
            rc = r.main(["--state-dir", self.dir], None, self.lines.append,
                        roster=ROSTER, environ=self.environ,
                        mint=self.mint())
        self.assertEqual(rc, 2)
        self.assertTrue(self.lines[-1].startswith("FAILED: gh api graphql"))

    def test_busy_exits_zero(self):
        with mock.patch.object(r, "take_lock", lambda handle: False):
            rc, calls = self.main(["--send"])
        self.assertEqual((rc, calls), (0, []))
        self.assertTrue(self.lines[0].startswith("BUSY: "))

    def test_the_state_directory_defaults_under_the_home(self):
        _, calls = self.main([], state=False)
        self.assertEqual(calls[0][1], os.path.join(
            self.environ["HOME"], ".local", "state", "agent-forge", "widget",
            "router"))


class EscalateGitHub(FakeGitHub):
    """FakeGitHub, plus the issue writes router.escalate makes, and an
    issue's state for `closed` numbers."""

    def __init__(self, *pages, closed=(), refuse=None):
        super().__init__(*pages)
        self.writes, self.closed, self.refuse = [], set(closed), refuse
        self.made = 899

    def api(self, *args):
        if args[0] != "graphql":
            self.calls.append(args)
            number = int(args[0].rsplit("/", 1)[1])
            return {"state": "closed" if number in self.closed else "open"}
        return super().api(*args)

    def write(self, method, path, **fields):
        self.writes.append((method, path, fields))
        return (False, self.refuse) if self.refuse else (True, "")

    def create(self, path, **fields):
        ok, why = self.write("POST", path, **fields)
        if not ok:
            return None, why
        self.made += 1
        return self.made, ""


class Escalate(StateCase):
    """designs/0049: router.escalate."""

    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, r, "ESCALATE", None)
        r.ESCALATE = {"after_reminders": 2, "undelivered_minutes": 60,
                      "label": "Status:waiting-owner"}
        self.github = None

    def tick(self, prs, minutes, send=True, refuse=None, closed=()):
        self.refuse = refuse
        self.github = EscalateGitHub(response(list(prs), []), closed=closed)
        return r.run(self.github, ROSTER, self.dir, send, self.post, None,
                     self.lines.append, when=NOW + datetime.timedelta(
                         minutes=minutes), remind_s=600)

    def made(self):
        return [w for w in self.github.writes
                if w[0] == "POST" and w[1] == "repos/example/widget/issues"]

    def escalated(self):
        with open(os.path.join(self.dir, r.ESCALATE_NAME)) as handle:
            return json.load(handle)

    def test_a_turn_reminded_after_reminders_times_opens_one_issue(self):
        self.tick([pr_node(41)], 0)
        self.tick([pr_node(41)], 10)
        self.assertEqual(self.made(), [])
        self.tick([pr_node(41)], 20)
        (made,) = self.made()
        self.assertEqual(made[2]["title"],
                         "forge-router: Reviewer hasn't taken up #41")
        self.assertIn("#41 has had 2 reminders", made[2]["body"])
        self.assertNotIn("@", made[2]["body"].split("\n\n")[0])
        labels = [w[2]["labels[]"] for w in self.github.writes
                  if w[1].endswith("/issues/900/labels")]
        self.assertEqual(labels, ["Status:waiting-owner", "Owner:Reviewer"])
        # Told once: the next reminder neither opens nor comments.
        self.tick([pr_node(41)], 30)
        self.assertEqual(self.made(), [])
        self.assertFalse([w for w in self.github.writes
                          if w[1].endswith("/comments")])
        # The turn stops being decided: closed with a comment.
        self.tick([], 40)
        comment, unlabel, close = self.github.writes
        self.assertIn("no turn left unanswered", comment[2]["body"])
        self.assertEqual(unlabel[0], "DELETE")
        self.assertEqual(close[2], {"state": "closed"})
        self.assertEqual(self.escalated()["issues"], {})

    def test_to_is_mentioned_never_assigned(self):
        r.ESCALATE = dict(r.ESCALATE, to="example-owner")
        for minutes in (0, 10, 20):
            self.tick([pr_node(41)], minutes)
        (made,) = self.made()
        self.assertTrue(made[2]["body"].startswith("@example-owner: "))
        self.assertFalse([w for w in self.github.writes
                          if "assignees" in w[1] or "assignees" in w[2]])

    def test_undelivered_wakes_escalate_after_the_minutes(self):
        self.tick([pr_node(41)], 0, refuse="404 unknown-name")
        self.assertEqual(self.escalated()["agents"]["Reviewer"][
            "undelivered_since"], "2026-10-09T14:00:00Z")
        self.tick([pr_node(41)], 59, refuse="404 unknown-name")
        self.assertEqual(self.made(), [])
        self.tick([pr_node(41)], 60, refuse="404 unknown-name")
        (made,) = self.made()
        self.assertEqual(made[2]["title"],
                         "forge-router: Reviewer can't be reached")
        self.assertIn("404 unknown-name", made[2]["body"])
        # A delivered wake closes it, and forgets the time.
        self.tick([pr_node(41)], 70)
        self.assertEqual(self.github.writes[-1][2], {"state": "closed"})
        self.assertNotIn("Reviewer", self.escalated()["agents"])

    def test_an_away_agent_is_never_escalated_for_undelivered_wakes(self):
        roster = ROSTER
        self.addCleanup(setattr, roster, "stand_in", roster.stand_in)
        roster.stand_in = lambda name: "LeadDev" if name == "Reviewer" \
            else name
        prs = [pr_node(41, author=REVIEWER, statuses=[status("FAILURE")])]
        for minutes in (0, 61):
            self.tick(prs, minutes, refuse="404 unknown-name")
        self.assertEqual(self.made(), [])

    def test_an_unreachable_relay_is_one_issue_not_one_per_agent(self):
        prs = [pr_node(41), pr_node(44, statuses=[status("FAILURE")])]
        for minutes in (0, 61):
            self.tick(prs, minutes, refuse=r.UNREACHABLE + ": refused")
        (made,) = self.made()
        self.assertEqual(made[2]["title"],
                         "forge-router: the relay delivers no wakes")
        self.assertEqual(self.escalated()["agents"], {})
        self.assertEqual([w[2]["labels[]"] for w in self.github.writes
                          if w[1].endswith("/labels")],
                         ["Status:waiting-owner"])

    def test_a_second_trigger_comments(self):
        for minutes in (0, 10, 20):
            self.tick([pr_node(41), pr_node(43)], minutes)
        # Both of Reviewer's turns reached it in the same run: one issue.
        self.assertEqual(len(self.made()), 1)
        self.tick([pr_node(41), pr_node(43)], 30, refuse="404 unknown-name")
        self.tick([pr_node(41), pr_node(43)], 91, refuse="404 unknown-name")
        (comment,) = [w for w in self.github.writes
                      if w[1].endswith("/comments")]
        self.assertIn("no session of hers has taken a wake", comment[2]["body"])

    def test_closed_by_hand_is_answered(self):
        for minutes in (0, 10, 20):
            self.tick([pr_node(41)], minutes)
        self.tick([pr_node(41)], 30, closed={900})
        self.assertEqual(self.made(), [])
        self.assertEqual(self.escalated()["answered"],
                         {"Reviewer": [json.dumps(
                             ["Reviewer", "41", T1]).join(["a:", ""])]})
        self.tick([pr_node(41)], 40)
        self.assertEqual(self.made(), [])

    def test_a_dry_run_writes_nothing(self):
        for minutes in (0, 10, 20):
            self.tick([pr_node(41)], minutes)
        os.remove(os.path.join(self.dir, r.ESCALATE_NAME))
        self.tick([pr_node(41)], 25, send=False)
        self.assertEqual(self.github.writes, [])
        self.assertFalse(os.path.exists(os.path.join(self.dir,
                                                     r.ESCALATE_NAME)))
        self.assertTrue(any(l.startswith("WOULD ESCALATE Reviewer: #41")
                            for l in self.lines))

    def test_config(self):
        data = example()
        for escalate, said in (
                ({}, "needs after_reminders or undelivered_minutes"),
                ({"after_reminders": 0}, "after_reminders must be at least 1"),
                ({"undelivered_minutes": 10},
                 "undelivered_minutes must be at least 30"),
                ({"after_reminders": 3, "to": " "}, "to must not be empty"),
                ({"after_reminders": 3, "who": "x"}, "who")):
            data["router"] = {"escalate": escalate}
            problems = config.check(data)
            self.assertTrue(any(said in p for p in problems),
                            (escalate, problems))
        data["router"] = {"escalate": {"after_reminders": 4,
                                       "undelivered_minutes": 120}}
        self.assertEqual(config.check(data), [])


if __name__ == "__main__":
    unittest.main()


class QuickHeadContext(unittest.TestCase):
    """With checks.quick and merge.gate_tier "train" (designs/0055), a
    pull request's head gets only the quick check's context, so rules
    4 and 5 read it there; a head with none of it (a train's own pull
    request, whose top the full check runs) is read by checks.context."""

    QUICK = "vm/build-and-test/quick"

    def setUp(self):
        patch = mock.patch.object(rules, "HEAD_CONTEXT", self.QUICK)
        patch.start()
        self.addCleanup(patch.stop)

    def decide(self, *statuses):
        github = FakeGitHub(response([pr_node(statuses=list(statuses))], []))
        prs, _ = r.fetch(github)
        return rules.route_pr(prs[0], ROSTER)

    def test_a_quick_green_goes_to_its_reviewer(self):
        d = self.decide(status("SUCCESS", context=self.QUICK))
        self.assertEqual((d["who"], d["rule"]), ("Reviewer", 8))

    def test_a_quick_red_is_its_authors(self):
        d = self.decide(status("FAILURE", context=self.QUICK))
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 4))
        self.assertIn(self.QUICK + " is failure", d["line"])

    def test_the_quick_context_wins_over_an_older_full_one(self):
        d = self.decide(status("SUCCESS"),
                        status("PENDING", T2, context=self.QUICK))
        self.assertEqual((d["who"], d["rule"]), (None, 5))
        self.assertEqual(d["why"], self.QUICK + " is pending")

    def test_a_head_with_only_the_full_context_is_read_by_it(self):
        d = self.decide(status("FAILURE"))
        self.assertEqual((d["who"], d["rule"]), ("LeadDev", 4))
        self.assertIn("vm/build-and-test is failure", d["line"])

    def test_with_neither_it_waits_on_the_quick_context(self):
        d = self.decide()
        self.assertEqual((d["who"], d["rule"]), (None, 5))
        self.assertEqual(d["why"], self.QUICK + " is absent")

    def test_another_apps_quick_status_doesnt_count(self):
        d = self.decide(status("SUCCESS", creator="someone",
                               context=self.QUICK))
        self.assertEqual((d["who"], d["rule"]), (None, 5))


class QuickHeadContextConfigured(unittest.TestCase):
    """configure() takes the head's context from forge-merger."""

    def tearDown(self):
        r.configure(config.Project(example(), None))

    def test_it_follows_the_merger(self):
        from tests.test_forge_merger_gate_tier import train_project
        merger = load_tool("forge-merger")
        project = train_project({"context": "ci/quick"})
        merger.configure(project)
        rules.configure(project, merger)
        self.assertEqual(rules.HEAD_CONTEXT, "ci/quick")
        self.assertEqual(rules.STATUS_CONTEXT, merger.STATUS_CONTEXT)

    def test_without_the_train_gate_it_is_the_full_context(self):
        merger = load_tool("forge-merger")
        project = config.Project(example(), None)
        merger.configure(project)
        rules.configure(project, merger)
        self.assertEqual(rules.HEAD_CONTEXT, rules.STATUS_CONTEXT)
