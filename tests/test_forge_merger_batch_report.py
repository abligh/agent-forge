"""Tests for forge-merger's batch record and report (designs/0035 part
3): batches.jsonl, one line per batch as it ends, and --batch-report,
which fits the red rate to those lines and simulates each batch size."""

import datetime
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from tests import test_forge_merger as tfm

m = tfm.m
NOW = datetime.datetime(2026, 10, 8, 12, 0, tzinfo=datetime.timezone.utc)


def ahead(members, trees, searching=False, later=()):
    """An ahead.json with `members` predicted, the batch their trees."""
    said = {"entries": [{"pr": n, "tree": t} for n, t in
                        zip(list(members) + [n for b in later for n in b[0]],
                            list(trees) + [t for b in later for t in b[1]])],
            "batch": {"size": len(members), "trees": list(trees)}}
    if searching:
        said["batch"]["suspects"] = True
    if later:
        said["later"] = [{"size": len(b[0]), "trees": list(b[1])}
                         for b in later]
    return said


def merged(*numbers):
    return [{"action": "MERGE", "pr": n, "result": "done"} for n in numbers]


class TrackBatch(unittest.TestCase):
    """track_batch, tick by tick."""

    def setUp(self):
        self.verdicts = {}
        self.flaky = set()
        self.track = {}
        self.open = {1, 2, 3, 4, 5, 6, 7, 8}

    def step(self, said, decisions=(), main_red=False, at="t"):
        self.track, done = m.track_batch(
            json.loads(json.dumps(self.track)), said, list(decisions),
            self.open, self.verdicts.get, main_red,
            lambda tree: tree in self.flaky, at)
        for d in decisions:
            if d.get("result") == "done":
                self.open.discard(d["pr"])
        return done

    def test_a_green_batch_ends_when_its_last_member_merges(self):
        said = ahead([1, 2, 3], ["a", "b", "c"])
        self.assertEqual(self.step(said), [])
        self.assertIsNone(self.track["open"])
        self.verdicts["c"] = True
        # The tick its top is green merges the first: the batch is the
        # one the last tick saw, all three.
        self.assertEqual(self.step(ahead([2, 3], ["b", "c"]), merged(1)),
                         [])
        self.assertEqual(self.track["open"]["members"], [1, 2, 3])
        self.assertEqual(self.step(ahead([3], ["c"]), merged(2)), [])
        done = self.step(ahead([4], ["d"]), merged(3), at="t3")
        self.assertEqual(done, [{
            "at": "t3", "started": "t", "size": 3, "members": [1, 2, 3],
            "top": "c", "green": True, "merged": 3, "runs": 1,
            "handed_back": [], "left": [], "main_red": False,
            "flake": False}])
        self.assertEqual(self.track["closed"], ["c"])
        # Written once.
        self.assertEqual(self.step(ahead([4], ["d"])), [])

    def test_a_train_that_merges_as_one_ends_that_tick(self):
        self.step(ahead([1, 2], ["a", "b"]))
        self.verdicts["b"] = True
        # A train's merge predicts nothing: ahead.json is the last one.
        done = self.step(ahead([1, 2], ["a", "b"]), merged(1, 2))
        self.assertEqual([(d["size"], d["merged"], d["runs"]) for d in done],
                         [(2, 2, 1)])

    def test_a_red_batchs_search_counts_its_runs(self):
        self.step(ahead([1, 2, 3, 4], ["a", "b", "c", "d"]))
        self.verdicts["d"] = False
        # Red: the search checks #1..#2.
        self.assertEqual(self.step(ahead([1, 2], ["a", "b"], True,
                                         [([3, 4], ["c", "d"])])), [])
        self.assertFalse(self.track["open"]["green"])
        self.verdicts["b"] = True
        self.assertEqual(self.step(ahead([3], ["c"], True,
                                         [([4], ["d"])]), merged(1)), [])
        self.verdicts["c"] = True
        self.assertEqual(self.step(ahead([4], ["d"], True), merged(2, 3)),
                         [])
        # #4 is red on its own: handed back, and the search ends.
        done = self.step(ahead([5, 6], ["e", "f"]), [
            {"action": "HAND-BACK", "pr": 4, "result": "done"}],
            main_red=True)
        self.assertEqual([(d["size"], d["green"], d["merged"], d["runs"],
                           d["handed_back"], d["main_red"], d["flake"])
                          for d in done],
                         [(4, False, 3, 3, [4], True, False)])

    def test_a_red_top_whose_members_all_merge_was_a_flake(self):
        self.step(ahead([1, 2], ["a", "b"]))
        self.verdicts["b"] = False
        self.step(ahead([1], ["a"], True))
        self.verdicts["a"] = True
        done = self.step(ahead([3], ["c"]), merged(1, 2))
        self.assertEqual([(d["green"], d["merged"], d["flake"])
                          for d in done], [(False, 2, True)])

    def test_a_flaky_run_marks_the_batch(self):
        self.step(ahead([1, 2], ["a", "b"]))
        self.verdicts["b"] = True
        self.flaky.add("b")
        done = self.step(ahead([3], ["c"]), merged(1, 2))
        self.assertTrue(done[0]["flake"])

    def test_a_member_that_leaves_ends_the_batch(self):
        self.step(ahead([1, 2, 3], ["a", "b", "c"]))
        self.verdicts["c"] = True
        self.step(ahead([1, 2, 3], ["a", "b", "c"]))
        # #2 is pushed to: the batch is cut again with #4.
        self.open.discard(2)
        done = self.step(ahead([1, 3, 4], ["a", "x", "y"]))
        self.assertEqual([(d["merged"], d["left"]) for d in done],
                         [(0, [1, 2, 3])])

    def test_nothing_is_followed_before_a_top_has_a_verdict(self):
        for _ in range(3):
            self.assertEqual(self.step(ahead([1, 2], ["a", "b"])), [])
        self.assertIsNone(self.track["open"])
        self.assertEqual(self.step({}), [])


class Fit(unittest.TestCase):

    def test_the_maximum_likelihood_red_rate(self):
        # 90 of 100 batches of 4 green: (1 - q)^4 = 0.9.
        q = m.fit_red_rate([(4, True)] * 90 + [(4, False)] * 10)
        self.assertAlmostEqual(q, 1 - 0.9 ** 0.25, places=4)
        # Mixed sizes: the q at which the likelihood's slope is zero.
        q = m.fit_red_rate([(2, True), (2, False), (8, True), (8, False)])
        slope = sum(-n / (1 - q) if g else
                    n * (1 - q) ** (n - 1) / (1 - (1 - q) ** n)
                    for n, g in [(2, True), (2, False), (8, True),
                                 (8, False)])
        self.assertAlmostEqual(slope, 0, places=3)

    def test_none_red_is_zero_and_none_at_all_is_none(self):
        self.assertEqual(m.fit_red_rate([(4, True)]), 0.0)
        self.assertIsNone(m.fit_red_rate([]))
        self.assertGreater(m.fit_red_rate([(4, False)]), 0.99)

    def test_red_main_and_flaky_batches_are_left_out(self):
        lines = [{"size": 4, "green": True}, {"size": 4, "green": False,
                                               "main_red": True},
                 {"size": 4, "green": False, "flake": True},
                 {"size": "4", "green": True}]
        counted, red, flaky = m.counted_batches(lines)
        self.assertEqual((len(counted), len(red), len(flaky)), (1, 1, 1))


class Simulate(unittest.TestCase):

    def test_the_designs_figures(self):
        # designs/0035 part 3's table, at 2% and 10%: within a few
        # hundredths in runs per pull request.
        for q, size, runs in ((0.02, 4, 0.30), (0.02, 8, 0.20),
                              (0.10, 4, 0.49), (0.10, 16, 0.52)):
            got = m.simulate_batches(q, size, prs=20000)
            self.assertAlmostEqual(got["runs_per_pr"], runs, delta=0.03,
                                   msg=(q, size))

    def test_no_reds_is_one_run_per_batch(self):
        got = m.simulate_batches(0.0, 4, prs=400)
        self.assertEqual(got, {"runs_per_pr": 0.25, "wait_mean": 1.0,
                               "wait_p90": 1, "in_mean": 1.0})

    def test_every_red_is_found_and_handed_back(self):
        # Every pull request red: each batch of 2 takes its top, then
        # its first alone (red, handed back); the second goes first in
        # the next batch.
        got = m.simulate_batches(1.0, 2, prs=1000)
        self.assertGreater(got["runs_per_pr"], 1)
        self.assertGreaterEqual(got["wait_p90"], 2)

    def test_more_cut_points_wait_less(self):
        one = m.simulate_batches(0.1, 16, cuts=1, prs=20000)
        three = m.simulate_batches(0.1, 16, cuts=3, prs=20000)
        self.assertLess(three["wait_mean"], one["wait_mean"])

    def test_the_best_size_is_cheapest_within_the_wait(self):
        figures = {4: {"runs_per_pr": 0.3, "wait_p90": 1},
                   8: {"runs_per_pr": 0.2, "wait_p90": 4},
                   16: {"runs_per_pr": 0.15, "wait_p90": 7}}
        self.assertEqual(m.best_size(figures, 6), 8)
        self.assertEqual(m.best_size(figures, 7), 16)
        self.assertIsNone(m.best_size(figures, 0))


class Report(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        m.configure(tfm.project(test_ahead={"batch": 4}))
        self.addCleanup(m.configure, tfm.project())

    def write(self, lines):
        with open(os.path.join(self.dir, m.BATCHES_FILE), "w") as handle:
            for line in lines:
                handle.write(json.dumps(line) + "\n")

    def report(self, hours=24):
        lines = []
        self.assertEqual(m.batch_report(self.dir, NOW, hours, lines.append,
                                        prs=2000), 0)
        return lines

    def test_the_report(self):
        old = {"at": "2026-10-07T11:00:00Z", "size": 4, "green": False}
        new = [{"at": "2026-10-08T%02d:00:00Z" % h, "size": 4,
                "green": h % 10 != 0} for h in range(10)]
        self.write([old] + new + [
            {"at": "2026-10-08T11:00:00Z", "size": 4, "green": False,
             "main_red": True}])
        lines = self.report()
        self.assertEqual(lines[0], "BATCH-REPORT: 11 batches ended in the "
                         "last 24 hours; 10 counted, 1 left out while main "
                         "was red, 0 with a flaky run")
        self.assertIn("  tried 4: 10 batches, 9 green", lines)
        self.assertIn("Red rate per pull request (maximum likelihood): 2.6%",
                      lines)
        rows = [l for l in lines if l.startswith("| ") and l[2].isdigit()]
        self.assertEqual([int(r.split()[1]) for r in rows],
                         list(m.REPORT_SIZES))
        self.assertTrue(lines[-1].startswith("Best size: "), lines[-1])
        self.assertTrue(lines[-1].endswith(
            "within 6 runs); merge.test_ahead.batch is 4."), lines[-1])

    def test_the_configured_size_is_simulated_too(self):
        m.configure(tfm.project(test_ahead={"batch": 7, "depth": 7,
                                            "wait_runs": 2}))
        self.write([{"at": "2026-10-08T10:00:00Z", "size": 7,
                     "green": True}])
        lines = self.report()
        self.assertIn("| 7 | 0.14 | 1.0 (1) | 1.00 |", lines)
        self.assertIn("within 2 runs", lines[-1])

    def test_nothing_to_fit(self):
        lines = self.report()
        self.assertEqual(lines[-1], "No batch to fit the red rate to; "
                         "nothing to simulate.")


class BatchesTick(tfm.RepoCase):
    """A live tick appends each batch that ended to batches.jsonl."""

    item = tfm.Decide.item
    tick = tfm.Tick.tick
    other_pr = tfm.Tick.other_pr

    def setUp(self):
        super().setUp()
        self.advance_main()
        self.head = self.repo.merge("origin/main")
        self.repo.publish_pr(5, self.head)
        m.configure(tfm.project(test_ahead={"batch": 2,
                                            "train_merge": True}))
        self.addCleanup(m.configure, tfm.project())

    def lines(self):
        try:
            with open(os.path.join(self.state, m.BATCHES_FILE)) as handle:
                return [json.loads(l) for l in handle]
        except FileNotFoundError:
            return []

    def test_a_green_train_is_written_when_it_merges(self):
        prs = [self.item(), self.other_pr()]
        self.tick(prs, conclusions=(None,), live=True)
        self.assertEqual(self.lines(), [])
        top = m.load_json(os.path.join(self.state, m.AHEAD_FILE),
                          None)["entries"][1]
        origin = self.repo.origin

        def run(args, cwd=None, env=None):
            if "push" in args:
                args = [origin if a.startswith("https://github.com/")
                        else a for a in args]
            return tfm.tools_run()(args, cwd, env)
        with mock.patch.object(m, "RESOLVE_IDENTITY", ("Merger", "m@x")), \
                mock.patch.object(m, "CI_WORKFLOW", ""):
            _, said = self.tick(
                prs, conclusions=(None,), live=True, minutes=1, run=run,
                check_state={"results": {top["sha"]: {
                    "tree": top["tree"], "ok": True}}},
                extra={tfm.SLUG + "/pulls/5": {"merged": True},
                       tfm.SLUG + "/pulls/6": {"merged": True}})
        lines = self.lines()
        self.assertEqual([(l["members"], l["size"], l["green"], l["merged"],
                           l["runs"], l["handed_back"]) for l in lines],
                         [([5, 6], 2, True, 2, 1, [])])
        self.assertEqual(lines[0]["at"], "2026-10-07T12:01:00Z")
        self.assertIn("BATCH-DONE #5..#6: 2 tried, top green, 2 merged in "
                      "1 run", said)

    def test_a_dry_run_writes_none(self):
        prs = [self.item(), self.other_pr()]
        self.tick(prs, conclusions=(None,), live=False)
        self.assertFalse(os.path.exists(os.path.join(
            self.state, m.BATCH_TRACK_FILE)))


class Main(unittest.TestCase):

    def test_batch_report_reads_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = tfm.Repo(tmp)
            config_dir = os.path.join(repo.path, ".agent-forge")
            os.makedirs(config_dir, exist_ok=True)
            data = tfm.example()
            data["merge"] = {"test_ahead": {"batch": 4}}
            with open(os.path.join(config_dir, "config.json"), "w") as f:
                json.dump(data, f)
            state = os.path.join(tmp, "state")
            os.makedirs(state)
            lines = []
            minted = []
            code = m.main(["--batch-report", "--checkout", repo.path,
                           "--state-dir", state, "--hours", "6"],
                          out=lines.append, environ={},
                          mint=lambda *a: minted.append(a))
            self.assertEqual(code, 0)
            self.assertEqual(minted, [])
            self.assertTrue(lines[0].startswith("BATCH-REPORT: 0 batches "
                                                "ended in the last 6 hours"))
            self.assertEqual(os.listdir(state), [])
            lines = []
            self.assertEqual(m.main(["--batch-report", "--checkout",
                                     repo.path, "--state-dir", state,
                                     "--hours", "0"], out=lines.append,
                                    environ={}), 2)
            self.assertEqual(lines, ["BAD-HOURS: --hours must be above 0"])
        m.configure(tfm.project())


if __name__ == "__main__":
    unittest.main()
