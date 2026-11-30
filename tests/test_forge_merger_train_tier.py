"""Tests for checks.instances.<name>.tier "train" in forge-merger
(docs/designs/0057): a gated instance that checks the Merger's trains
rather than each head. Step 1: the Merger publishes the tops of trains
with a member in such an instance's scope (merge.train_branch), deletes
them when their trains go, and orders a new train's carriages with
those in no such scope first."""

import json
import os
import subprocess
import tempfile
import unittest

from agent_forge import config
from tests import merger_sim as ms
from tests.helpers import example
from tests.test_forge_merger import (
    GATE, T1, RepoCase, m, pr, project, run_git)


def train_tier_project(tier="train", scope=None, trains="live", **merge):
    """The example project with live trains and a gated `mac` instance
    of tier `tier`, its scope `scope` (default the paths under mac/)."""
    data = example()
    data["merge"] = dict({"gate": GATE, "own_head_green": False,
                          "test_ahead": {"depth": 5, "batch": 3,
                                         "batches": 2, "trains": trains}},
                         **merge)
    block = {"context": "vm/mac", "steps": [{"name": "t", "run": ["true"]}],
             "poster": "Merger", "gate": True,
             "pull_requests": scope or {"paths": ["mac/*"]}}
    if tier is not None:
        block["tier"] = tier
    data.setdefault("checks", {}).setdefault("instances", {})["mac"] = block
    return data


class Configuration(unittest.TestCase):

    def setUp(self):
        self.addCleanup(m.configure, project())

    def test_off_without_the_tier(self):
        m.configure(config.Project(train_tier_project(tier=None), None))
        self.assertEqual(m.TRAIN_GATED, ())
        m.configure(config.Project(train_tier_project(tier="head"), None))
        self.assertEqual(m.TRAIN_GATED, ())
        # The head gate stands, as before.
        self.assertEqual(len(m.GATED), 1)
        m.configure(config.Project(train_tier_project(), None))
        # designs/0057 §4: the train's top is gated instead.
        self.assertEqual(m.GATED, ())

    def test_a_train_tier_instance_is_read(self):
        m.configure(config.Project(train_tier_project(), None))
        self.assertEqual(m.TRAIN_GATED, (
            ("mac", "vm/mac", "mergerwidgetagent[bot]", ("mac/*",), None),))
        self.assertEqual(m.TOPS_BRANCH, "forge-train/")
        m.configure(config.Project(train_tier_project(
            train_branch="checks/train-"), None))
        self.assertEqual(m.TOPS_BRANCH, "checks/train-")

    def test_without_live_trains_there_is_nothing_to_check(self):
        m.configure(config.Project(train_tier_project(trains="off"), None))
        self.assertEqual(m.TRAIN_GATED, ())

    def test_the_check(self):
        self.assertEqual(config.check(train_tier_project()), [])
        self.assertEqual(config.check(train_tier_project(tier="head")), [])
        self.assertIn("checks.instances.mac.tier must be one of head, train",
                      config.check(train_tier_project(tier="trains")))
        data = train_tier_project()
        del data["checks"]["instances"]["mac"]["gate"]
        self.assertTrue(any("needs checks.instances.mac.gate true" in p
                            for p in config.check(data)))
        for trains in ("off", "dry-run"):
            self.assertTrue(any(
                'needs merge.test_ahead.trains "live"' in p
                for p in config.check(train_tier_project(trains=trains))))
        data = train_tier_project()
        data["checks"]["tier"] = "train"
        self.assertTrue(any(p.startswith("checks.tier: only an instance")
                            for p in config.check(data)))
        for bad in ("forge-train", "/x/", "a b/", "a..b/", "-x/", "a//b/"):
            self.assertTrue(any(
                p.startswith("merge.train_branch must") for p in
                config.check(train_tier_project(train_branch=bad))), bad)
        self.assertEqual(config.check(train_tier_project(
            train_branch="checks/train-")), [])

    def test_train_wait_minutes(self):
        data = train_tier_project()
        data["checks"]["instances"]["mac"]["train_wait_minutes"] = 30
        self.assertEqual(config.check(data), [])
        m.configure(config.Project(data, None))
        self.assertEqual(m.TRAIN_WAIT, {"mac": 30})
        m.configure(config.Project(train_tier_project(), None))
        self.assertEqual(m.TRAIN_WAIT, {"mac": 60})
        data["checks"]["instances"]["mac"]["train_wait_minutes"] = 0
        self.assertIn("checks.instances.mac.train_wait_minutes must be at "
                      "least 1", config.check(data))
        data = train_tier_project(tier="head")
        data["checks"]["instances"]["mac"]["train_wait_minutes"] = 30
        self.assertTrue(any("train_wait_minutes: only with tier" in p
                            for p in config.check(data)))
        data = train_tier_project()
        data["checks"]["train_wait_minutes"] = 30
        self.assertTrue(any(p.startswith("checks.train_wait_minutes: only "
                                         "an instance") for p in
                            config.check(data)))

    def test_the_ci_workflow_must_ignore_the_tops(self):
        root = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, root)
        flows = os.path.join(root, ".github", "workflows")
        os.makedirs(flows)
        data = train_tier_project(ci_workflow="ci")

        def said(text, name="ci.yml"):
            with open(os.path.join(flows, name), "w") as handle:
                handle.write(text)
            return config.warnings(data, root)
        self.assertEqual(said("name: ci\non:\n  push:\n    branches-ignore:"
                              "\n      - 'forge-train/**'\n"), [])
        self.assertEqual(said("name: ci\non:\n  push:\n    branches-ignore:"
                              " [gh-pages, forge-train/*]\n"), [])
        got = said("name: ci\non:\n  push:\n    branches-ignore:\n"
                   "      - gh-pages\n")
        self.assertEqual(len(got), 1)
        self.assertIn("doesn't list forge-train/ under branches-ignore", got[0])
        # Found by its name, not its file's.
        os.remove(os.path.join(flows, "ci.yml"))
        self.assertEqual(said("name: \"ci\"\non:\n  push:\n    branches-"
                              "ignore: ['forge-train/**']\n", "build.yaml"), [])
        os.remove(os.path.join(flows, "build.yaml"))
        self.assertIn("no workflow of that name", said(
            "name: other\n", "other.yml")[0])
        # Nothing to warn of without the tier, or without a workflow.
        self.assertEqual(config.warnings(train_tier_project(tier=None), root),
                         [])
        self.assertEqual(config.warnings(train_tier_project(ci_workflow=""),
                                         root), [])


class Scope(RepoCase):

    def setUp(self):
        super().setUp()
        self.addCleanup(m.configure, project())
        m.configure(config.Project(train_tier_project(
            scope={"paths": ["mac/*"], "label": "Check:mac"}), None))

    def change(self, number, name, labels=()):
        self.repo.branch("p%d" % number, self.repo.main_tip())
        if "/" in name:
            os.makedirs(os.path.join(self.repo.path, os.path.dirname(name)),
                        exist_ok=True)
        sha = self.repo.commit(name, "x\n", "#%d" % number)
        self.repo.publish_pr(number, sha)
        item = pr(number, T1, head=sha)
        item["labels"] = {"nodes": [{"name": n} for n in labels]}
        return item

    def test_a_path_or_the_label(self):
        main = self.repo.main_tip()
        scope = lambda p: m.train_scope(self.repo.path, p, main, {})
        self.assertEqual(scope(self.change(5, "mac/a.txt")), ["mac"])
        self.assertEqual(scope(self.change(6, "b.txt")), [])
        self.assertEqual(scope(self.change(7, "c.txt", ["Check:mac"])),
                         ["mac"])

    def test_the_head_gate_is_not_this_instances(self):
        # designs/0057 §4: it gates the train's top, not each head.
        main = self.repo.main_tip()
        self.assertEqual(m.gated_instances(
            self.repo.path, self.change(5, "mac/a.txt"), main, {}), [])


class OutOfScopeFirst(Scope):
    """designs/0057 §5: a new train's carriages, those in no scope
    first; the top's tree is the same."""

    def cut(self, carriages, **kw):
        prs = {p["number"]: p for c in carriages for p in c}
        return m.cut_trains(
            self.repo.path, self.repo.main_tip(), carriages, None,
            {n: p["headRefOid"] for n, p in prs.items()}, set(prs), **kw)

    def scoped(self, item):
        return bool(m.train_scope(self.repo.path, item,
                                  self.repo.main_tip(), {}))

    def test_out_of_scope_carriages_go_first(self):
        five, six = self.change(5, "mac/a.txt"), self.change(6, "b.txt")
        seven, eight = self.change(7, "mac/c.txt"), self.change(8, "d.txt")
        queue = [[five], [six], [seven], [eight]]
        plain, sizes, _ = self.cut(queue)
        self.assertEqual(m.train_lists(plain, sizes), [[5, 6, 7], [8]])
        got, sizes, events = self.cut(queue, scoped=self.scoped)
        self.assertEqual(m.train_lists(got, sizes), [[6, 5, 7], [8]])
        self.assertEqual(events[0], ("cut", "CUT 1: #6 #5 #7"))
        # The same carriages, so the same tops.
        self.assertEqual(got[2]["tree"], plain[2]["tree"])
        self.assertEqual(got[3]["tree"], plain[3]["tree"])
        # Each is predicted where it now is.
        self.assertEqual(run_git(self.repo.path, "rev-parse",
                                 got[1]["sha"] + "^"), got[0]["sha"])
        self.assertEqual([(e["train"], e["carriage"]) for e in got],
                         [(0, 6), (0, 5), (0, 7), (1, 8)])

    def test_the_carriage_acted_on_stays_first(self):
        five, six = self.change(5, "mac/a.txt"), self.change(6, "b.txt")
        seven = self.change(7, "c.txt")
        got, sizes, _ = self.cut([[five], [six], [seven]],
                                 scoped=self.scoped, acting=5)
        self.assertEqual(m.train_lists(got, sizes), [[5, 6, 7]])
        got, sizes, _ = self.cut([[six], [five], [seven]],
                                 scoped=self.scoped, acting=6)
        self.assertEqual(m.train_lists(got, sizes), [[6, 7, 5]])

    def test_an_unreviewed_one_stays_last(self):
        five, six = self.change(5, "b.txt"), self.change(6, "mac/a.txt")
        seven = self.change(7, "c.txt")
        got, sizes, _ = self.cut([[five], [six], [seven]],
                                 scoped=self.scoped, unreviewed={7})
        self.assertEqual(m.train_lists(got, sizes), [[5, 6, 7]])

    def test_a_train_already_in_order_is_left_as_cut(self):
        five, six = self.change(5, "b.txt"), self.change(6, "mac/a.txt")
        plain, _, _ = self.cut([[five], [six]])
        got, _, _ = self.cut([[five], [six]], scoped=self.scoped)
        self.assertEqual(got, plain)

    def test_kept_trains_keep_their_order(self):
        five, six = self.change(5, "mac/a.txt"), self.change(6, "b.txt")
        entries, sizes, _ = self.cut([[five], [six]])
        last = {"base": self.repo.main_tip(), "trains": True,
                "entries": entries,
                "batch": {"size": sizes[0],
                          "trees": [e["tree"] for e in entries]}}
        got, sizes, events = m.cut_trains(
            self.repo.path, self.repo.main_tip(), [[five], [six]], last,
            {5: five["headRefOid"], 6: six["headRefOid"]}, {5, 6},
            scoped=self.scoped)
        self.assertEqual(events, [])
        self.assertEqual(m.train_lists(got, sizes), [[5, 6]])

    def test_an_order_git_cannot_predict_is_not_taken(self):
        five, six = self.change(5, "mac/a.txt"), self.change(6, "b.txt")
        made, _, _ = self.cut([[five], [six]])
        lost = dict(six, headRefOid="0" * 40)
        got = m.out_of_scope_first(
            self.repo.path, self.repo.main_tip(), None, made,
            {5: five, 6: lost}, self.scoped)
        self.assertIs(got, made)


class Tops(unittest.TestCase):

    def test_trains_with_a_member_in_scope(self):
        entries = [{"pr": n, "head": "%d" % n * 40, "sha": "s%d" % n,
                    "tree": "t%d" % n} for n in (5, 6, 7, 8, 9)]
        scope = {6: ["mac"], 9: ["mac", "win"]}
        tops = m.train_tops(entries, [2, 2, 1], "b" * 40,
                            lambda n: scope.get(n, []))
        self.assertEqual(tops, [
            {"train": 0, "base": "b" * 40, "sha": "s6", "tree": "t6",
             "members": [[5, "5" * 40, []], [6, "6" * 40, ["mac"]]],
             "instances": ["mac"]},
            {"train": 2, "base": "s8", "sha": "s9", "tree": "t9",
             "members": [[9, "9" * 40, ["mac", "win"]]],
             "instances": ["mac", "win"]}])
        self.assertEqual(m.train_tops(entries, None, "b", lambda n: []), [])


class Publish(RepoCase):
    """designs/0057 §2: the tops pushed with a lease, and deleted when
    their trains go."""

    def setUp(self):
        super().setUp()
        self.addCleanup(m.configure, project())
        m.configure(config.Project(train_tier_project(), None))
        self.state = tempfile.mkdtemp(dir=self.tmp.name)
        self.lines = []
        self.calls = []
        m.REPO_SLUG = "example/widget"

    class GitHub:
        env = {"GH_TOKEN": "t"}

    def fake_run(self, argv, **kw):
        """git, with GitHub's address sent to the test's origin."""
        argv = [self.repo.origin if a == "https://github.com/example/"
                "widget.git" else a for a in argv]
        self.calls.append(argv)
        if self.refuse and "push" in argv:
            return subprocess.CompletedProcess(argv, 1, "", "! [rejected] "
                                               "stale info")
        kw.pop("env", None)
        return subprocess.run(argv, capture_output=True, text=True,
                              env=dict(os.environ, **m.ahead_env()))

    refuse = False

    def top(self, train=0, members=((5, ["mac"]),)):
        tree = run_git(self.repo.path, "rev-parse", self.approved + "^{tree}")
        return {"train": train, "base": self.repo.main_tip(),
                "sha": self.approved, "tree": tree,
                "members": [[n, "%d" % n * 40, names]
                            for n, names in members],
                "instances": sorted({i for _, names in members
                                     for i in names})}

    def publish(self, tops):
        return m.publish_tops(self.repo.path, self.state, tops,
                              self.GitHub(), self.lines.append, self.fake_run)

    def remote(self):
        got = run_git(self.repo.origin, "for-each-ref",
                      "--format=%(refname) %(objectname)",
                      "refs/heads/forge-train/")
        return dict(line.split() for line in got.splitlines())

    def test_a_top_is_pushed_once_and_deleted_when_its_train_goes(self):
        top = self.top()
        saved = self.publish([top])
        sha = saved["branches"]["forge-train/0"]["sha"]
        self.assertEqual(self.remote(), {"refs/heads/forge-train/0": sha})
        self.assertEqual(run_git(self.repo.path, "rev-parse",
                                 sha + "^{tree}"), top["tree"])
        self.assertEqual(run_git(self.repo.path, "rev-parse", sha + "^"),
                         top["base"])
        message = run_git(self.repo.path, "log", "-1", "--format=%B", sha)
        self.assertIn("forge-train/0: the Merger's train 1, #5", message)
        self.assertIn("Member: #5 %s mac" % ("5" * 40), message)
        self.assertIn("Instances: mac", message)
        self.assertIn("Base: " + top["base"], message)
        self.assertEqual(self.lines, ["TRAIN-TOPS: forge-train/0 at %s, #5"
                                      % m.short(sha)])
        with open(os.path.join(self.state, m.TOPS_FILE)) as handle:
            self.assertEqual(json.load(handle), saved)
        # The same train is the same commit: nothing is pushed again.
        self.calls.clear()
        self.assertEqual(self.publish([top]), saved)
        self.assertFalse([c for c in self.calls if "push" in c])
        # The train is gone: its branch is deleted, under the lease.
        self.publish([])
        self.assertEqual(self.remote(), {})
        push = [c for c in self.calls if "push" in c][-1]
        self.assertIn("--force-with-lease=refs/heads/forge-train/0:" + sha,
                      push)
        self.assertEqual(self.lines[-1], "TRAIN-TOPS: forge-train/0 "
                         "deleted: its train is gone")

    def test_a_new_branch_is_pushed_only_where_there_is_none(self):
        self.publish([self.top()])
        push = [c for c in self.calls if "push" in c][0]
        self.assertIn("--force-with-lease=refs/heads/forge-train/0:", push)

    def test_a_changed_train_moves_its_branch(self):
        first = self.publish([self.top()])["branches"]["forge-train/0"]
        moved = self.publish([self.top(members=((5, ["mac"]),
                                                (6, [])))])
        self.assertNotEqual(moved["branches"]["forge-train/0"]["sha"],
                            first["sha"])
        self.assertEqual(moved["branches"]["forge-train/0"]["members"],
                         [[5, "5" * 40, ["mac"]], [6, "6" * 40, []]])

    def test_a_refused_push_reads_the_branches_again(self):
        saved = self.publish([self.top()])
        sha = saved["branches"]["forge-train/0"]["sha"]
        # Somebody else's branch under the prefix is never counted ours.
        run_git(self.repo.path, "push", "-q", self.repo.origin,
                "%s:refs/heads/forge-train/notes" % self.approved)
        self.refuse = True
        got = self.publish([])
        self.assertTrue(self.lines[-1].startswith(
            "TRAIN-TOPS: push refused: ! [rejected] stale info"))
        self.assertEqual(got, {"branches": {
            "forge-train/0": saved["branches"]["forge-train/0"]},
            "published": saved["published"]})
        self.assertEqual(saved["published"], {
            saved["branches"]["forge-train/0"]["tree"]: [sha]})
        self.assertEqual(got["branches"]["forge-train/0"]["sha"], sha)


SHA = {k: k * 40 for k in "abcdef"}
TREE = {k: k.upper() * 40 for k in "pqrst"}


class GitHub:
    """Statuses by commit, and writes that succeed."""

    def __init__(self, statuses=None):
        self.statuses = statuses or {}
        self.writes = []
        self.env = {}

    def api(self, *args):
        sha = args[-1].split("/commits/")[1].split("/")[0]
        return [{"context": c, "state": st, "description": d,
                 "creator": {"login": "mergerwidgetagent[bot]"}}
                for c, st, d in self.statuses.get(sha, ())]

    def write(self, *args, **kw):
        self.writes.append(args)
        return True, ""


class Gate(unittest.TestCase):
    """§4: a member in scope merges on the instance's green on a top
    with its train's tree; §6: its red."""

    def setUp(self):
        self.addCleanup(m.configure, project())
        m.configure(config.Project(train_tier_project(
            scope={"label": "Check:mac"}), None))
        self.dir = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.dir)
        self.lines = []

    def published(self, **trees):
        with open(os.path.join(self.dir, m.TOPS_FILE), "w") as handle:
            json.dump({"branches": {}, "published": {
                TREE[t]: [SHA[x] for x in shas] for t, shas in
                trees.items()}}, handle)

    def item(self, number, sha, mac=True):
        got = pr(number, T1, head=sha)
        got["labels"] = {"nodes": [{"name": "Check:mac"}] if mac else []}
        return got

    def test_red_steps(self):
        self.assertEqual(m.red_steps("red on h in 3s: t failed (then u, v) "
                                     "(2 of 3 steps)"), {"t", "u", "v"})
        self.assertEqual(m.red_steps("red: t failed"), {"t"})
        self.assertEqual(m.red_steps("green in 3s"), set())

    def test_a_green_on_any_commit_with_the_tree(self):
        self.published(p="ab")
        hub = GitHub({SHA["b"]: [("vm/mac", "success", "green")],
                      SHA["a"]: [("vm/mac", "failure", "red: t failed")]})
        self.assertEqual(m.top_state(self.dir, hub, TREE["p"], "vm/mac",
                                     "mergerwidgetagent[bot]")[:2],
                         ("success", "green"))
        hub = GitHub({SHA["b"]: [("vm/mac", "pending", "queued")],
                      SHA["a"]: [("vm/mac", "failure", "red: t failed")]})
        self.assertEqual(m.top_state(self.dir, hub, TREE["p"], "vm/mac",
                                     "mergerwidgetagent[bot]"),
                         ("failure", "red: t failed", SHA["a"]))
        # A head's own run, asked for with the label, counts too.
        hub = GitHub({SHA["c"]: [("vm/mac", "success", "green")]})
        self.assertEqual(m.top_state(self.dir, hub, TREE["q"], "vm/mac",
                                     "mergerwidgetagent[bot]",
                                     (SHA["c"],))[0], "success")
        self.assertEqual(m.top_state(self.dir, GitHub(), TREE["q"], "vm/mac",
                                     "mergerwidgetagent[bot]"),
                         (None, "", ""))

    def test_the_train_merges_below_the_first_that_waits(self):
        self.published(p="a")
        entries = [{"pr": 5, "sha": SHA["d"], "tree": TREE["q"]},
                   {"pr": 6, "sha": SHA["e"], "tree": TREE["r"]},
                   {"pr": 7, "sha": SHA["f"], "tree": TREE["p"]}]
        members = [self.item(5, SHA["d"], mac=False), self.item(6, SHA["e"]),
                   self.item(7, SHA["f"])]
        hub = GitHub({SHA["a"]: [("vm/mac", "pending", "running")]})
        got = m.instance_ready(self.dir, "/repo", entries, members,
                               TREE["p"], "0" * 40, hub, {},
                               self.lines.append)
        self.assertEqual(([e["pr"] for e in got[0]], got[1]),
                         ([5], TREE["p"]))
        self.assertEqual(self.lines, [
            "TRAIN-INSTANCE #5..#7: its top ffffffffffff is green, and #6 is "
            "waiting for vm/mac on its train's top (pending: running); #5 "
            "merges on that green"])
        hub = GitHub({SHA["a"]: [("vm/mac", "success", "green")]})
        self.assertEqual(m.instance_ready(
            self.dir, "/repo", entries, members, TREE["p"], "0" * 40, hub,
            {}, self.lines.append), (entries, None))

    def ahead(self, members, base="0" * 40):
        """Last tick's train of `members` [(pr, head sha key, tree key,
        in scope)], and its top published as forge-train/0."""
        entries = [{"pr": n, "head": SHA[h], "sha": "%d" % n * 40,
                    "tree": TREE[t]} for n, h, t, _ in members]
        with open(os.path.join(self.dir, m.AHEAD_FILE), "w") as handle:
            json.dump({"base": base, "entries": entries}, handle)
        with open(os.path.join(self.dir, m.TOPS_FILE), "w") as handle:
            json.dump({"branches": {"forge-train/0": {
                "sha": SHA["a"], "tree": entries[-1]["tree"], "train": 0,
                "instances": ["mac"], "members": [
                    [n, SHA[h], ["mac"] if scoped else []]
                    for n, h, _, scoped in members]}},
                "published": {entries[-1]["tree"]: [SHA["a"]]}}, handle)

    def search(self, hub, prs, main_said=None):
        record = {"at": "2026-10-07T09:00:00Z", "decisions": []}
        self.record = record

        def run(argv, **kw):
            return subprocess.CompletedProcess(argv, 0, "9" * 40 + "\n", "")
        if main_said:
            hub.statuses["9" * 40] = [("vm/mac", "failure", main_said)]
        return m.instance_search(self.dir, "/repo", prs, {}, {}, "0" * 40,
                                 hub, {}, True, record, self.lines.append,
                                 run)

    def test_one_in_scope_is_the_culprit(self):
        self.ahead([(5, "b", "p", False), (6, "c", "q", True)])
        hub = GitHub({SHA["a"]: [("vm/mac", "failure", "red: t failed")]})
        prs = [self.item(5, SHA["b"], False), self.item(6, SHA["c"])]
        held, probe = self.search(hub, prs)
        self.assertEqual((sorted(held), probe), ([6], None))
        self.assertEqual([d["pr"] for d in self.record["decisions"]], [6])
        self.assertIn("It was the only pull request in that train in the "
                      "check's scope.", self.record["decisions"][0]["detail"])
        self.assertFalse(os.path.exists(os.path.join(
            self.dir, m.INSTANCE_SEARCH_FILE)))
        # #5, below it, merges on the build check's green on the top.
        with open(os.path.join(self.dir, m.INSTANCE_CLEARED_FILE)) as handle:
            self.assertEqual(json.load(handle), {"5": {
                "head": SHA["b"], "tree": TREE["p"], "top": TREE["q"]}})

    def test_several_are_searched(self):
        self.ahead([(5, "b", "p", True), (6, "c", "q", True),
                    (7, "d", "r", True)])
        hub = GitHub({SHA["a"]: [("vm/mac", "failure", "red: t failed")]})
        prs = [self.item(5, SHA["b"]), self.item(6, SHA["c"]),
               self.item(7, SHA["d"])]
        held, probe = self.search(hub, prs)
        self.assertEqual(sorted(held), [5, 6, 7])
        self.assertEqual((probe["place"], probe["tree"],
                          [x[0] for x in probe["members"]]),
                         ("s1", TREE["p"], [5]))
        # Unanswered: it waits.
        self.assertEqual(self.search(hub, prs)[1]["tree"], TREE["p"])
        # #5's prefix green: #6's next.
        with open(os.path.join(self.dir, m.TOPS_FILE)) as handle:
            tops = json.load(handle)
        tops["published"][TREE["p"]] = [SHA["e"]]
        tops["published"][TREE["q"]] = [SHA["f"]]
        with open(os.path.join(self.dir, m.TOPS_FILE), "w") as handle:
            json.dump(tops, handle)
        hub.statuses[SHA["e"]] = [("vm/mac", "success", "green")]
        held, probe = self.search(hub, prs)
        self.assertEqual(probe["tree"], TREE["q"])
        hub.statuses[SHA["f"]] = [("vm/mac", "failure", "red: t failed")]
        held, probe = self.search(hub, prs)
        self.assertEqual((held, probe), ({6: m.INSTANCE_RED_REASON
                                          % "vm/mac"}, None))
        self.assertIn("SUSPECT-RED #6: vm/mac red with it", self.lines[-2])
        self.assertIn("the search ends on #6; #5, #7 back in the queue",
                      self.lines[-1])

    def test_a_suspect_that_moves_ends_the_search(self):
        self.ahead([(5, "b", "p", True), (6, "c", "q", True)])
        hub = GitHub({SHA["a"]: [("vm/mac", "failure", "red: t failed")]})
        self.search(hub, [self.item(5, SHA["b"]), self.item(6, SHA["c"])])
        held, probe = self.search(hub, [self.item(5, SHA["e"]),
                                        self.item(6, SHA["c"])])
        self.assertEqual((held, probe), ({}, None))
        self.assertIn("#5 moved, so the search ends", self.lines[-1])

    def test_an_inherited_red_holds_and_hands_back_nobody(self):
        self.ahead([(5, "b", "p", True), (6, "c", "q", True)])
        hub = GitHub({SHA["a"]: [("vm/mac", "failure", "red: t failed")]})
        prs = [self.item(5, SHA["b"]), self.item(6, SHA["c"])]
        held, probe = self.search(hub, prs, main_said="red: t failed")
        self.assertEqual((sorted(held), probe), ([5, 6], None))
        self.assertEqual(self.record["decisions"], [])
        self.assertIn("as main is (red: t failed); #5, #6 held, and nobody "
                      "handed back", self.lines[-1])
        # Still red so: still held. Fixed: back in the queue.
        self.assertEqual(sorted(self.search(hub, prs)[0]), [5, 6])
        hub.statuses["9" * 40] = [("vm/mac", "success", "green")]
        self.assertEqual(self.search(hub, prs), ({}, None))
        self.assertIn("no longer red the same way on main", self.lines[-1])

    def test_another_red_on_main_is_not_inherited(self):
        self.ahead([(5, "b", "p", True), (6, "c", "q", True)])
        hub = GitHub({SHA["a"]: [("vm/mac", "failure", "red: t failed")]})
        prs = [self.item(5, SHA["b"]), self.item(6, SHA["c"])]
        held, probe = self.search(hub, prs, main_said="red: u failed")
        self.assertEqual(probe["tree"], TREE["p"])

    def test_the_build_checks_search_goes_first(self):
        self.ahead([(5, "b", "p", True)])
        open(os.path.join(self.dir, m.SUSPECTS_FILE), "w").close()
        hub = GitHub({SHA["a"]: [("vm/mac", "failure", "red: t failed")]})
        self.assertEqual(self.search(hub, [self.item(5, SHA["b"])]),
                         ({}, None))


class Simulated(unittest.TestCase):
    """The simulated morning: the instance runs the published tops,
    every rule holds (rule 7: nothing in its scope merges without its
    green on a train it was in), and the tops come and go with their
    trains."""

    def run_day(self, tier, scenario=None, **check):
        merger = ms.load_merger()
        merger.configure(ms.project(tier=tier))
        with tempfile.TemporaryDirectory() as root:
            sim = ms.Sim(merger, root, scenario or ms.day(),
                         mac_tier=tier or "head", **check)
            got = sim.run(300)
            mac_runs = sim.check.mac_top_runs
            left = ms.Git(sim.world.origin)(
                "for-each-ref", "refs/heads/forge-train/")
        self.mac_runs = mac_runs
        return got, left

    def test_the_tops_are_published_and_cleared(self):
        got, left = self.run_day("train")
        self.assertEqual(got.broken, [])
        self.assertEqual(got.merged, 15)
        pushed = [l for l in got.lines if "TRAIN-TOPS: forge-train/" in l]
        self.assertTrue(any(" at " in l for l in pushed), got.lines)
        self.assertTrue(any("deleted" in l for l in pushed), got.lines)
        self.assertFalse(any("refused" in l for l in got.lines))
        self.assertEqual(left, "")

    def test_a_slow_instance_holds_its_train_not_the_day(self):
        # Without the gate on the top (§4) #21 and #5 merge with the
        # instance's runs unfinished (rule 7); without keeping the first
        # train as cut (`instance_fold`), later trains fold into it and
        # its top's run never finishes.
        got, left = self.run_day("train", mac_minutes=40)
        self.assertEqual(got.broken, [])
        self.assertEqual(got.merged, 15)
        self.assertEqual(left, "")

    def test_one_in_scope_member_red_is_the_culprit(self):
        red = (30, None, False, False, False, True, None, False, (), None,
               True)
        got, left = self.run_day("train", ms.day() + [(25, "open", red)])
        self.assertEqual(got.broken, [])
        self.assertEqual(got.merged, 15)
        self.assertTrue(any("#30, the only one in its scope, is the "
                            "culprit" in l for l in got.lines), got.lines)
        self.assertTrue(any(" SUSPECT-RED #30: vm/mac red with it" in l
                            for l in got.lines))
        self.assertFalse(any("forge-train/s" in l for l in got.lines))

    def test_a_search_finds_the_culprit(self):
        red = (31, None, False, False, False, True, None, False, (), None,
               True)
        got, left = self.run_day("train", ms.day() + [
            (25, "open", (30, None, True)), (25, "open", red)])
        self.assertEqual(got.broken, [])
        # #30, cleared by the search, merges; #31 is handed back.
        self.assertEqual(got.merged, 16)
        said = [l[6:] for l in got.lines if "INSTANCE-" in l
                or "SUSPECT-RED" in l or "forge-train/s1" in l]
        self.assertEqual([l.split(":")[0] for l in said], [
            "INSTANCE-RED vm/mac", "TRAIN-TOPS", "INSTANCE-SEARCH vm/mac",
            "SUSPECT-RED #31", "INSTANCE-SEARCH vm/mac", "TRAIN-TOPS"])
        self.assertIn("its 2 pull requests in its scope, #30, #31, are the "
                      "suspects", said[0])
        self.assertIn("green through #30, red through #31", said[2])
        self.assertEqual(left, "")

    def test_a_dead_instance_holds_only_its_own_scope(self):
        merger = ms.load_merger()
        merger.configure(ms.project(tier="train"))
        with tempfile.TemporaryDirectory() as root:
            sim = ms.Sim(merger, root, ms.day(), mac_tier="train",
                         mac_slots=0)
            got = sim.run(300, whole=True)
            open_now = sorted(n for n, p in sim.world.prs.items()
                              if p["state"] == "OPEN")
        self.assertEqual(got.broken, [])
        # Every pull request but the instance's and the red one.
        self.assertEqual(open_now, [5, 10, 21, 22])
        late = [l for l in got.lines if " INSTANCE-LATE " in l]
        self.assertEqual(len(late), 1, late)
        self.assertIn("in 60 minutes; #5, #21, #22 held, and the rest goes "
                      "on without them", late[0])

    def test_they_board_again_once_it_answers(self):
        merger = ms.load_merger()
        merger.configure(ms.project(tier="train"))
        with tempfile.TemporaryDirectory() as root:
            sim = ms.Sim(merger, root, ms.day(), mac_tier="train",
                         mac_slots=0)

            def revive():
                if sim.world.now >= ms.START + __import__(
                        "datetime").timedelta(minutes=150):
                    sim.check.mac_slots = 1
                    # It runs the default branch when it comes back.
                    tip = sim.world.main()
                    if tip not in sim.check.posted:
                        sim.check.post(tip, "success", "green", ms.GATED)
            sim.each_minute.append(revive)
            got = sim.run(400, whole=True)
            open_now = sorted(n for n, p in sim.world.prs.items()
                              if p["state"] == "OPEN")
        self.assertEqual(got.broken, [])
        self.assertEqual(open_now, [10])
        self.assertTrue(any("INSTANCE-LATE vm/mac: it has answered since; "
                            "#5, #21, #22 back in the queue" in l
                            for l in got.lines), got.lines)

    def test_without_the_tier_nothing_is_published(self):
        got, left = self.run_day(None)
        self.assertFalse(any("TRAIN-TOPS" in l for l in got.lines))
        self.assertEqual(left, "")


if __name__ == "__main__":
    unittest.main()
