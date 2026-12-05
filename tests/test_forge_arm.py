"""Tests for bin/forge-arm, with GitHub faked."""
import datetime
import json
import os
import tempfile
import unittest

from agent_forge import config
from tests.helpers import EXAMPLE, example, load_tool

tool = load_tool("forge-arm")
SHA = "a" * 40
NEW = "b" * 40
LABEL = "Review:armed"
LOGIN = "reviewerwidgetagent[bot]"
ARMED_A = ("Not-a-review. Armed at %s: approval follows when the checks "
           "are green." % SHA)
T0 = datetime.datetime(2026, 10, 9, 12, 0, 0, tzinfo=datetime.timezone.utc)


class FakeGitHub:
    """One repository's pull requests, labels, statuses and reviews."""

    def __init__(self):
        self.pulls = {7: {"state": "open", "sha": SHA, "labels": set()}}
        self.statuses = {}
        self.calls = []
        self.fail = None
        self.push_on_label = None
        self.comments = {7: []}
        self.order = []

    def __call__(self, url, token, scheme="Bearer", method="GET", body=None):
        path = url.split("api.github.com", 1)[1]
        self.calls.append((method, path, body))
        if self.fail and self.fail in path:
            return 502, {}
        base = "/repos/example/widget"
        if path.startswith(base + "/issues/") and "/comments" in path:
            pr = int(path.split("/issues/")[1].split("/")[0])
            if method == "POST":
                self.order.append("comment")
                self.comments[pr].append({"user": {"login": LOGIN},
                                          "body": body["body"],
                                          "created_at": "2026-10-09T12:00:00Z",
                                          "updated_at": "2026-10-09T12:00:00Z"})
                return 201, {"id": len(self.comments[pr])}
            page = int(path.rsplit("page=", 1)[1])
            return 200, self.comments[pr] if page == 1 else []
        if method == "GET" and path.startswith(base + "/pulls/"):
            pr = self.pulls.get(int(path.rsplit("/", 1)[1]))
            if pr is None:
                return 404, {}
            return 200, {"state": pr["state"], "head": {"sha": pr["sha"]},
                         "labels": [{"name": n} for n in pr["labels"]]}
        if method == "POST" and path.endswith("/labels"):
            pr = int(path.split("/issues/")[1].split("/")[0])
            self.order.append("label")
            self.pulls[pr]["labels"].update(body["labels"])
            if self.push_on_label:
                self.pulls[pr]["sha"] = self.push_on_label
            return 200, []
        if method == "DELETE" and "/labels/" in path:
            pr = int(path.split("/issues/")[1].split("/")[0])
            name = path.rsplit("/labels/", 1)[1]
            if name not in self.pulls[pr]["labels"]:
                return 404, {}
            self.pulls[pr]["labels"].discard(name)
            return 200, []
        if method == "GET" and "/commits/" in path:
            sha = path.split("/commits/")[1].split("/")[0]
            return 200, {"statuses": [{"context": c, "state": s} for c, s in
                                      self.statuses.get(sha, {}).items()]}
        if method == "POST" and path.endswith("/reviews"):
            return 200, {"id": 1}
        return 404, {}

    def did(self, method, fragment):
        return [c for c in self.calls if c[0] == method and fragment in c[1]]


def project(labels=True):
    data = example()
    if labels:
        data.setdefault("labels", {})["armed"] = LABEL
    return config.Project(data, str(EXAMPLE))


class Case(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.environ = {"FORGE_AGENT": "Reviewer", "GH_TOKEN": "t",
                        "FORGE_STATE_DIR": self._tmp.name, "HOME":
                        self._tmp.name}
        self.gh = FakeGitHub()
        self.project = project()

    def run_tool(self, *argv, project=None):
        self.out, self.err = [], []
        return tool.main(list(argv), self.out.append, self.err.append,
                         self.gh, lambda environ=None: project or self.project,
                         self.environ, lambda: T0)

    def records(self):
        path = os.path.join(self._tmp.name, "widget", "arm", "Reviewer.json")
        if not os.path.exists(path):
            return {}
        with open(path) as handle:
            return json.load(handle)

    def arm(self, *extra):
        return self.run_tool("7", SHA, "--body", "Reads right.", *extra)


class Arming(Case):

    def test_it_puts_the_label_on_and_records_the_approval(self):
        self.assertEqual(self.arm("--also", "vm/mac"), 0)
        self.assertEqual(self.gh.pulls[7]["labels"], {LABEL})
        self.assertEqual(self.records(), {"7": {
            "sha": SHA, "body": "Reads right.", "also": ["vm/mac"],
            "armed": "2026-10-09T12:00:00Z", "bound": True}})
        self.assertEqual(self.out, ["ARMED #7 aaaaaaaaaa"])

    def test_the_armed_at_comment_goes_before_the_label(self):
        # designs/0072: the label is never on without its record.
        self.arm()
        self.assertEqual(self.gh.order, ["comment", "label"])
        self.assertEqual([c["body"] for c in self.gh.comments[7]], [ARMED_A])

    def test_arming_the_same_head_again_posts_no_second_comment(self):
        self.arm()
        self.arm()
        self.assertEqual(len(self.gh.comments[7]), 1)

    def test_another_agents_comment_doesnt_bind_this_one(self):
        self.gh.comments[7].append({"user": {"login": "someone[bot]"},
                                    "body": ARMED_A, "created_at": "x",
                                    "updated_at": "x"})
        self.arm()
        self.assertEqual(len(self.gh.comments[7]), 2)

    def test_an_edited_comment_is_posted_again(self):
        # forge-pr-check counts only a comment never edited.
        self.arm()
        self.gh.comments[7][0]["updated_at"] = "2026-10-09T12:30:00Z"
        self.arm()
        self.assertEqual(len(self.gh.comments[7]), 2)

    def test_the_comment_names_the_given_head_after_a_push(self):
        self.gh.push_on_label = NEW
        self.assertEqual(self.arm(), 1)
        self.assertEqual([c["body"] for c in self.gh.comments[7]], [ARMED_A])

    def test_a_failure_posting_the_comment_puts_no_label_on(self):
        self.gh.fail = "/comments"
        self.assertEqual(self.arm(), 2)
        self.assertEqual(self.gh.pulls[7]["labels"], set())

    def test_a_label_already_on_is_put_on_afresh(self):
        # Its labeled event must be newer than the head (agent-forge #665).
        self.gh.pulls[7]["labels"].add(LABEL)
        self.arm()
        self.assertEqual(len(self.gh.did("DELETE", "/labels/")), 1)
        self.assertEqual(len(self.gh.did("POST", "/labels")), 1)
        self.assertEqual(self.gh.pulls[7]["labels"], {LABEL})

    def test_a_head_that_isnt_sha_is_refused(self):
        self.gh.pulls[7]["sha"] = NEW
        self.assertEqual(self.arm(), 1)
        self.assertEqual(self.gh.pulls[7]["labels"], set())
        self.assertEqual(self.records(), {})

    def test_a_push_while_the_label_goes_on_is_refused(self):
        # The head is read again after labelling (agent-forge #732).
        self.gh.push_on_label = NEW
        self.assertEqual(self.arm(), 1)
        self.assertEqual(self.gh.pulls[7]["labels"], set())
        self.assertEqual(self.records(), {})
        self.assertIn("moved to bbbbbbbbbb", self.out[0])

    def test_a_failed_label_removal_after_a_push_is_loud(self):
        self.gh.push_on_label = NEW
        self.gh.fail = "/labels/"
        self.assertEqual(self.arm(), 2)
        self.assertIn("on a head nobody read", self.err[0])
        self.assertEqual(self.records(), {})

    def test_a_closed_pull_request_is_refused(self):
        self.gh.pulls[7]["state"] = "closed"
        self.assertEqual(self.arm(), 1)
        self.assertEqual(self.records(), {})

    def test_the_body_can_come_from_a_file(self):
        path = os.path.join(self._tmp.name, "body.md")
        with open(path, "w") as handle:
            handle.write("From a file.\n")
        self.run_tool("7", SHA, "--body-file", path)
        self.assertEqual(self.records()["7"]["body"], "From a file.\n")

    def test_arming_again_replaces_the_record(self):
        self.arm()
        self.run_tool("7", SHA, "--body", "Second read.")
        self.assertEqual(self.records()["7"]["body"], "Second read.")

    def test_bad_arguments_and_setup_exit_2(self):
        self.assertEqual(self.run_tool("7", "abc"), 2)
        self.assertEqual(self.run_tool("7"), 2)
        self.assertEqual(self.run_tool("--check"), 2)
        self.assertEqual(self.run_tool("--tick", "--list"), 2)
        self.assertEqual(self.run_tool("7", SHA, project=project(False)), 2)
        del self.environ["FORGE_AGENT"]
        self.assertEqual(self.arm(), 2)

    def test_a_github_failure_exits_2(self):
        self.gh.fail = "/pulls/7"
        self.assertEqual(self.arm(), 2)


class Ticking(Case):

    def setUp(self):
        super().setUp()
        self.arm("--also", "vm/mac")
        self.gh.calls.clear()

    def green(self, *contexts):
        self.gh.statuses[SHA] = {c: "success" for c in contexts}

    def test_it_waits_while_a_check_is_pending(self):
        self.green("vm/build-and-test")
        self.assertEqual(self.run_tool("--tick"), 0)
        self.assertEqual(self.gh.did("POST", "/reviews"), [])
        self.assertIn("7", self.records())
        self.assertEqual(self.out, [])

    def test_it_approves_when_every_check_is_green(self):
        self.green("vm/build-and-test", "vm/mac")
        self.run_tool("--tick")
        posted = self.gh.did("POST", "/reviews")
        self.assertEqual(posted[0][2], {"commit_id": SHA, "event": "APPROVE",
                                        "body": "Reads right."})
        self.assertEqual(self.gh.pulls[7]["labels"], set())
        self.assertEqual(self.records(), {})
        self.assertEqual(self.out, ["APPROVED #7 aaaaaaaaaa"])

    def test_a_red_check_disarms_without_approving(self):
        self.gh.statuses[SHA] = {"vm/build-and-test": "success",
                                 "vm/mac": "failure"}
        self.run_tool("--tick")
        self.assertEqual(self.gh.did("POST", "/reviews"), [])
        self.assertEqual(self.gh.pulls[7]["labels"], set())
        self.assertEqual(self.records(), {})
        self.assertEqual(self.out, ["RED #7 aaaaaaaaaa: vm/mac; disarmed"])

    def test_a_moved_head_disarms_without_approving(self):
        self.gh.pulls[7]["sha"] = NEW
        self.green("vm/build-and-test", "vm/mac")
        self.run_tool("--tick")
        self.assertEqual(self.gh.did("POST", "/reviews"), [])
        self.assertEqual(self.gh.pulls[7]["labels"], set())
        self.assertEqual(self.out, [
            "MOVED #7 aaaaaaaaaa: the head is now bbbbbbbbbb; disarmed"])

    def test_a_closed_pull_request_is_dropped(self):
        self.gh.pulls[7]["state"] = "closed"
        self.run_tool("--tick")
        self.assertEqual(self.records(), {})
        self.assertEqual(self.out, ["GONE #7 aaaaaaaaaa: closed"])

    def test_a_missing_label_is_put_back(self):
        self.gh.pulls[7]["labels"].clear()
        self.run_tool("--tick")
        self.assertEqual(self.gh.pulls[7]["labels"], {LABEL})
        self.assertEqual(self.out, [
            "RELABELLED #7 aaaaaaaaaa: Review:armed was missing"])
        self.assertIn("7", self.records())

    def test_a_record_armed_before_the_comment_is_bound(self):
        # designs/0072's migration: an older record has no comment.
        path = os.path.join(self._tmp.name, "widget", "arm", "Reviewer.json")
        records = self.records()
        del records["7"]["bound"]
        with open(path, "w") as handle:
            json.dump(records, handle)
        self.gh.comments[7].clear()
        self.gh.pulls[7]["labels"].clear()
        self.gh.order.clear()
        self.run_tool("--tick")
        self.assertEqual(self.gh.order, ["comment", "label"])
        self.assertEqual(self.out, [
            "BOUND #7 aaaaaaaaaa: Armed at comment posted",
            "RELABELLED #7 aaaaaaaaaa: Review:armed was missing"])
        self.assertTrue(self.records()["7"]["bound"])
        self.run_tool("--tick")
        self.assertEqual(len(self.gh.comments[7]), 1)

    def test_a_bound_record_reads_no_comments_on_a_tick(self):
        self.run_tool("--tick")
        self.assertEqual(self.gh.did("GET", "/comments"), [])

    def test_a_failure_keeps_the_record(self):
        self.gh.fail = "/commits/"
        self.assertEqual(self.run_tool("--tick"), 2)
        self.assertIn("7", self.records())


class Listing(Case):

    def test_it_lists_each_record_with_its_label(self):
        self.arm()
        self.assertEqual(self.run_tool("--list", "--check"), 0)
        self.assertEqual(self.out, [
            "#7 aaaaaaaaaa armed 2026-10-09T12:00:00Z: open, head "
            "unchanged, labelled"])

    def test_check_exits_1_on_drift(self):
        self.arm()
        self.gh.pulls[7]["labels"].clear()
        self.assertEqual(self.run_tool("--list"), 0)
        self.assertEqual(self.run_tool("--list", "--check"), 1)
        self.assertIn("NOT labelled", self.out[0])
        self.gh.pulls[7]["labels"].add(LABEL)
        self.gh.pulls[7]["sha"] = NEW
        self.assertEqual(self.run_tool("--list", "--check"), 1)
        self.assertIn("head now bbbbbbbbbb", self.out[0])


if __name__ == "__main__":
    unittest.main()
