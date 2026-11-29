"""Tests for checks.instances.<name>.tier "train" in forge-pr-check
(docs/designs/0057, step 2): an instance that checks the Merger's
trains runs the tops the Merger publishes for it, the first train's
first, then the default branch, then the later trains', then the heads
that carry its label. A top's verdict is its tree's: a top pushed again
with the same tree is given it without a run, and a run of a tree no
top has any more is stopped."""

import datetime
import json
import os
import subprocess
import tempfile
import unittest

from agent_forge import config
from tests import test_forge_pr_check as base
from tests.test_forge_pr_check import T0, StateCase, pc
from tests.test_forge_pr_check_instances import MAC_STEPS, with_mac

SCOPE = {"paths": ["desktop/mac/*"], "label": "Check:mac"}
TREE_A, TREE_B = "1" * 40, "2" * 40


def train_mac(**block):
    data = with_mac(gate=True, tier="train", pull_requests=SCOPE, **block)
    data["merge"]["test_ahead"] = {"batch": 2, "trains": "live",
                                   "retry_red": True}
    assert config.check(data) == [], config.check(data)
    return data


def git(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    got = subprocess.run(["git", "-C", cwd] + list(args), env=env,
                         capture_output=True, text=True)
    if got.returncode != 0:
        raise AssertionError("git %s: %s" % (" ".join(args), got.stderr))
    return got.stdout.strip()


def message(place, members, instances):
    """A top's message as forge-merger writes it (`top_message`)."""
    lines = ["forge-train/%s: the Merger's train" % place, "",
             "Base: " + "0" * 40]
    lines += ["Member: #%d %s%s" % (n, "%d" % n * 40, "".join(
        " " + i for i in on)) for n, on in members]
    lines.append("Instances: " + " ".join(instances))
    return "\n".join(lines) + "\n"


class Configure(unittest.TestCase):

    def tearDown(self):
        pc.configure(config.Project(base.example(), None))

    def test_off_by_default(self):
        pc.configure(config.Project(with_mac(), None), "mac")
        self.assertEqual(pc.TIER, "head")
        self.assertIs(pc.RETRY_RED, False)

    def test_a_train_tier(self):
        pc.configure(config.Project(train_mac(), None), "mac")
        self.assertEqual(pc.TIER, "train")
        self.assertEqual(pc.TOPS_BRANCH, "forge-train/")
        # It runs a top's red steps again, as the build check does a
        # prediction's (designs/0057 §6).
        self.assertIs(pc.RETRY_RED, True)
        # The first instance is untouched.
        pc.configure(config.Project(train_mac(), None))
        self.assertEqual(pc.TIER, "head")

    def test_the_mergers_message_is_read(self):
        from tests.test_forge_merger import m
        text = m.top_message({
            "train": 1, "base": "0" * 40, "members": [
                [5, "5" * 40, []], [6, "6" * 40, ["mac", "win"]]],
            "instances": ["mac", "win"]})
        self.assertEqual(pc.parse_top(text), (
            [(5, "5" * 40, []), (6, "6" * 40, ["mac", "win"])],
            ["mac", "win"]))


class FetchTops(unittest.TestCase):
    """The tops, from GitHub's branches into the cron checkout."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(pc.configure, config.Project(base.example(), None))
        pc.configure(config.Project(train_mac(), None), "mac")
        root = self.tmp.name
        self.origin = os.path.join(root, "origin.git")
        self.checkout = os.path.join(root, "checkout")
        git(root, "init", "-q", "--bare", "-b", "main", self.origin)
        git(root, "init", "-q", "-b", "main", self.checkout)
        git(self.checkout, "remote", "add", "origin", self.origin)
        with open(os.path.join(self.checkout, "f"), "w") as handle:
            handle.write("f\n")
        git(self.checkout, "add", "f")
        git(self.checkout, "commit", "-q", "-m", "base")
        git(self.checkout, "push", "-q", "origin", "main")
        self.tree = git(self.checkout, "rev-parse", "HEAD^{tree}")

    def publish(self, place, members, instances=("mac",)):
        sha = git(self.checkout, "commit-tree", self.tree, "-p", "HEAD",
                  "-m", message(place, members, instances))
        git(self.checkout, "push", "-q", "origin",
            "%s:refs/heads/forge-train/%s" % (sha, place))
        return sha

    def test_ordered_and_only_this_instances(self):
        one = self.publish("1", [(8, ["mac"])])
        zero = self.publish("0", [(5, []), (6, ["mac"])])
        search = self.publish("s1", [(7, ["mac"])])
        self.publish("2", [(9, ["win"])], ("win",))
        git(self.checkout, "push", "-q", "origin",
            "HEAD:refs/heads/forge-train/notes")
        got = pc.fetch_tops(self.checkout)
        self.assertEqual([(t["place"], t["sha"], t["rank"], t["pr"])
                          for t in got],
                         [("0", zero, 0, 6), ("s1", search, 0, 7),
                          ("1", one, 1, 8)])
        self.assertEqual({t["tree"] for t in got}, {self.tree})
        # A top the Merger deleted goes from the checkout too.
        git(self.checkout, "push", "-q", "origin",
            ":refs/heads/forge-train/0")
        self.assertEqual([t["place"] for t in pc.fetch_tops(self.checkout)],
                         ["s1", "1"])

    def test_none_when_github_cant_be_read(self):
        git(self.checkout, "remote", "set-url", "origin",
            os.path.join(self.tmp.name, "nowhere"))
        self.assertIsNone(pc.fetch_tops(self.checkout))


def tops(*rows):
    return [{"sha": sha, "tree": tree, "place": place, "rank": rank,
             "pr": pr, "search": place.startswith("s")}
            for sha, tree, place, rank, pr in rows]


class Order(StateCase):
    """designs/0057 §3: the first train's top, the default branch, the
    later trains', then labelled heads."""

    def setUp(self):
        super().setUp()
        self.addCleanup(pc.configure, config.Project(base.example(), None))
        pc.configure(config.Project(train_mac(main="newest"), None), "mac")
        self.tops = tops((base.SHA_A, TREE_A, "0", 0, 5),
                         (base.SHA_B, TREE_B, "1", 1, 6))

    def state_with(self, main=True, head=True, results=None):
        waiting = {}
        if main:
            waiting["d" * 40] = {"pr": 0, "main": True, "since": pc.iso(T0)}
        if head:
            waiting["e" * 40] = {"pr": 9, "since": pc.iso(
                T0 - datetime.timedelta(hours=1))}
        return {"waiting": waiting, "results": results or {}, "refused": {}}

    def verdict(self, tree, ok=True):
        return {"tree": tree, "ok": ok, "failed": [] if ok else ["t"],
                "host": pc.socket.gethostname(), "steps": pc.steps_digest(),
                "finished": pc.iso(T0 - datetime.timedelta(minutes=5)),
                "pr": 5}

    def order(self, state, busy=(), trees=()):
        pick = pc.next_head(state, set(busy), when=T0)
        return pc.train_order(state, self.tops, set(busy), T0, pick, trees)

    def test_the_first_trains_top_goes_first(self):
        self.assertEqual(self.order(self.state_with()), ((base.SHA_A, 5),
                                                         None))

    def test_then_the_default_branch(self):
        self.assertEqual(self.order(self.state_with(), busy={base.SHA_A}),
                         (None, ("d" * 40, 0)))
        # main "every" puts the default branch behind heads in next_head;
        # here it goes before them all the same.
        pc.configure(config.Project(train_mac(main="every"), None), "mac")
        self.assertEqual(self.order(self.state_with(), busy={base.SHA_A}),
                         (None, ("d" * 40, 0)))

    def test_then_a_later_trains_top_then_a_head(self):
        state = self.state_with(main=False)
        self.assertEqual(self.order(state, busy={base.SHA_A}),
                         ((base.SHA_B, 6), None))
        self.assertEqual(self.order(state, busy={base.SHA_A, base.SHA_B}),
                         (None, ("e" * 40, 9)))

    def test_a_tree_with_a_verdict_or_running_is_not_run(self):
        state = self.state_with(main=False, head=False,
                                results={"f" * 40: self.verdict(TREE_A,
                                                                ok=False)})
        self.assertEqual(self.order(state), ((base.SHA_B, 6), None))
        state = self.state_with(main=False, head=False)
        self.assertEqual(self.order(state, trees={TREE_A}),
                         ((base.SHA_B, 6), None))
        state["ahead_started"] = {base.SHA_A: pc.iso(T0)}
        self.assertEqual(self.order(state), ((base.SHA_B, 6), None))

    def test_a_search_prefix_goes_with_the_first_train(self):
        self.tops = tops(("c" * 40, TREE_B, "s1", 0, 7))
        self.assertEqual(self.order(self.state_with()), (("c" * 40, 7),
                                                         None))


class PostTops(Order):
    """A top pushed again with a tree judged here is given its verdict."""

    def test_green_and_red_are_posted_by_tree(self):
        self.write_state(self.state_with(main=False, head=False, results={
            "f" * 40: dict(self.verdict(TREE_A), top=True),
            "9" * 40: self.verdict(TREE_B, ok=False)}))
        posts = []
        pc.post_tops(self.state_dir, self.tops, set(), T0,
                     lambda *a, **k: posts.append(a) or True,
                     self.lines.append)
        self.assertEqual([(p[0], p[1]) for p in posts],
                         [(base.SHA_A, "success"), (base.SHA_B, "failure")])
        self.assertIn("tree tested as ffffffffff (the Merger's train top 0)",
                      posts[0][2])
        self.assertIn("t failed", posts[1][2])
        results = self.state()["results"]
        self.assertTrue(results[base.SHA_A]["top"])
        self.assertIs(results[base.SHA_B]["posted"], True)
        self.assertTrue(any("TOP-MATCHED mac #5 aaaaaaaaaa: forge-train/0, its "
                            "tree green as ffffffffff" in l
                            for l in self.lines))
        # Once: it has a verdict of its own now.
        posts.clear()
        pc.post_tops(self.state_dir, self.tops, set(), T0,
                     lambda *a, **k: posts.append(a) or True)
        self.assertEqual(posts, [])

    def test_a_running_or_unjudged_top_is_left(self):
        self.write_state(self.state_with(main=False, head=False, results={
            "f" * 40: self.verdict(TREE_A)}))
        posts = []
        pc.post_tops(self.state_dir, self.tops, {base.SHA_A}, T0,
                     lambda *a, **k: posts.append(a) or True)
        self.assertEqual(posts, [])


class Heads(StateCase):
    """A head is run only for the label: the paths scope the trains."""

    def setUp(self):
        super().setUp()
        self.addCleanup(pc.configure, config.Project(base.example(), None))
        pc.configure(config.Project(train_mac(), None), "mac")

    def tick(self, heads, holder=None, tops_out="", trees=None):
        rows = "".join("%d\t%s\t%s\tfalse\t\t%s\n" % (pr, sha, base.REPO,
                                                       json.dumps(labels))
                       for pr, sha, labels in heads)
        listing = "".join("refs/agent-forge-tops/%s %s %s\n" % (place, sha,
                                                                 tree)
                          for place, sha, tree in tops_out)
        bodies = {sha: message(place, [(pr, ["mac"])], ["mac"])
                  for place, sha, tree, pr in
                  ((p, s, t, 5 + k) for k, (p, s, t) in enumerate(tops_out))}

        def body(args):
            return base.done(args, 0, bodies.get(args[-1], ""))

        def tree(args):
            return base.done(args, 0, (trees or {}).get(
                args[-1].split("^")[0], ""))
        self.run = base.FakeRun(
            (base.is_pulls, base.done([], 0, rows)),
            (lambda a: "for-each-ref" in a, base.done([], 0, listing)),
            (lambda a: "log" in a and "--format=%B" in a, body),
            (lambda a: "rev-parse" in a and a[-1].endswith("^{tree}"), tree))
        self.spawned = []
        self.stopped = []
        if holder:
            held = pc.try_lock(pc.lock_path(self.state_dir, 1), holder)
            self.addCleanup(held.close)
        return pc.tick(self.state_dir, "tok", self.run,
                       lambda *a, **k: self.spawned.append((a, k)),
                       self.lines.append, when=T0, slots=1,
                       checkout="/checkout",
                       stop=lambda pid: self.stopped.append(pid) or True)

    def test_paths_alone_run_no_head(self):
        self.tick([(7, base.SHA_A, []), (8, base.SHA_B, ["Check:mac"])])
        self.assertEqual(sorted(self.state()["waiting"]), [base.SHA_B])
        self.assertFalse(any("/files?" in a for c in self.run.calls
                             for a in c["args"]))

    def test_the_first_trains_top_starts_before_a_labelled_head(self):
        self.tick([(8, base.SHA_B, ["Check:mac"])],
                  tops_out=[("0", base.SHA_C, TREE_A)])
        self.assertEqual(self.spawned[0][0][1:3], (base.SHA_C, 5))
        # A prediction's run, which posts: forge-pr-check's worker posts
        # on a top under tier "train".
        self.assertIs(self.spawned[0][0][6], True)
        self.assertIn("STARTED-TOP #5 cccccccccc, the Merger's train top "
                      "forge-train/0; 1 waiting", self.lines)
        fetch = [c["args"] for c in self.run.calls if "fetch" in c["args"]]
        self.assertEqual(fetch, [[
            "git", "-C", "/checkout", "fetch", "-q", "--prune", "origin",
            "+refs/heads/forge-train/*:refs/agent-forge-tops/*"]])

    def test_a_run_whose_tree_no_top_has_is_stopped(self):
        line = "#5 %s %s pid=4242 ahead top" % ("d" * 40, pc.iso(T0))
        self.tick([], holder=line, tops_out=[("0", base.SHA_C, TREE_A)],
                  trees={"d" * 40: TREE_B, base.SHA_C: TREE_A})
        self.assertEqual(self.stopped, [4242])
        self.assertTrue(any(" STOPPED-TOP mac #5 dddddddddd: no train's "
                            "top has its tree" in l for l in self.lines),
                        self.lines)

    def test_one_re_cut_to_the_same_tree_runs_on(self):
        line = "#5 %s %s pid=4242 ahead top" % ("d" * 40, pc.iso(T0))
        self.tick([], holder=line, tops_out=[("0", base.SHA_C, TREE_A)],
                  trees={"d" * 40: TREE_A})
        self.assertEqual(self.stopped, [])


class Worker(StateCase):
    """A top's run is a prediction's, posted on the top."""

    def setUp(self):
        super().setUp()
        self.addCleanup(pc.configure, config.Project(base.example(), None))
        self.posts = []

    def work(self, data):
        pc.configure(config.Project(data, None), "mac")
        run = base.FakeRun((lambda a: a[-1].endswith("^{tree}"),
                            base.done([], 0, TREE_A + "\n")))
        os.makedirs(os.path.join(self.state_dir, "wt", ".git"),
                    exist_ok=True)
        clock = iter([T0, T0 + datetime.timedelta(minutes=10)])
        got = pc.worker("/repo", self.state_dir, base.SHA_C, 5, run,
                        self.lines.append, lambda: next(clock),
                        lambda sha, state, text, context=None:
                        self.posts.append((sha, state)) or True,
                        ahead=True)
        self.assertEqual(got, 0)
        # Checked out from the object store the fetch filled: no fetch.
        self.assertFalse(any("fetch" in c["args"] for c in run.calls))
        return self.state()["results"][base.SHA_C]

    def test_it_is_posted_and_kept_by_tree(self):
        record = self.work(train_mac())
        self.assertEqual((record["ahead"], record["top"], record["tree"]),
                         (True, True, TREE_A))
        self.assertEqual(self.posts, [(base.SHA_C, "pending"),
                                      (base.SHA_C, "success")])

    def test_the_default_branch_after_its_train_is_matched_to_the_top(self):
        # designs/0057 §3: once a train merges whole, the default branch
        # has its top's tree, which the instance has judged already.
        pc.configure(config.Project(train_mac(main="newest"), None), "mac")
        self.write_state({"waiting": {}, "refused": {}, "results": {
            "f" * 40: {"tree": TREE_A, "ok": True, "failed": [], "top": True,
                       "ahead": True, "pr": 5, "seconds": 300,
                       "host": pc.socket.gethostname(),
                       "steps": pc.steps_digest(),
                       "finished": pc.iso(T0 - datetime.timedelta(
                           minutes=5))}}})
        run = base.FakeRun((lambda a: a[-1].endswith("^{tree}"),
                            base.done([], 0, TREE_A + "\n")))
        os.makedirs(os.path.join(self.state_dir, "wt", ".git"),
                    exist_ok=True)
        clock = iter([T0, T0 + datetime.timedelta(minutes=1)])
        pc.worker("/repo", self.state_dir, base.SHA_A, 0, run,
                  self.lines.append, lambda: next(clock),
                  lambda sha, state, text, context=None:
                  self.posts.append((sha, state, text)) or True, main=True)
        self.assertEqual([p[:2] for p in self.posts],
                         [(base.SHA_A, "success")])
        self.assertIn("tree tested as ffffffffff", self.posts[0][2])
        self.assertFalse(any(c["args"][0] == "make" for c in run.calls))

    def test_under_the_head_tier_a_prediction_is_posted_nowhere(self):
        record = self.work(with_mac())
        self.assertNotIn("top", record)
        self.assertEqual(self.posts, [])


if __name__ == "__main__":
    unittest.main()
