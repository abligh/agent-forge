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

    def test_the_head_gate_reads_the_same_scope(self):
        main = self.repo.main_tip()
        self.assertEqual(m.gated_instances(
            self.repo.path, self.change(5, "mac/a.txt"), main, {}),
            [("vm/mac", "mergerwidgetagent[bot]")])
        self.assertEqual(m.gated_instances(
            self.repo.path, self.change(6, "b.txt"), main, {}), [])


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
            "forge-train/0": saved["branches"]["forge-train/0"]}})
        self.assertEqual(got["branches"]["forge-train/0"]["sha"], sha)


class Simulated(unittest.TestCase):
    """Step 1 over the simulated morning: the head gate still holds, so
    nothing merges otherwise, every rule holds, and the tops come and
    go with their trains."""

    def run_day(self, tier):
        merger = ms.load_merger()
        merger.configure(ms.project(tier=tier))
        with tempfile.TemporaryDirectory() as root:
            sim = ms.Sim(merger, root, ms.day())
            got = sim.run(300)
            left = ms.Git(sim.world.origin)(
                "for-each-ref", "refs/heads/forge-train/")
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

    def test_without_the_tier_nothing_is_published(self):
        got, left = self.run_day(None)
        self.assertFalse(any("TRAIN-TOPS" in l for l in got.lines))
        self.assertEqual(left, "")


if __name__ == "__main__":
    unittest.main()
