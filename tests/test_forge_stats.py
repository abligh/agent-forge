"""Tests for bin/forge-stats: figures from verdicts.log, merger.jsonl and
GitHub's approvals."""
import datetime
import json
import os
import tempfile
import unittest

from tests.helpers import EXAMPLE, load_tool

tool = load_tool("forge-stats")
T = tool.parse_time
SINCE, UNTIL = T("2026-10-12T00:00Z"), T("2026-10-12T02:00Z")

VERDICTS = [
    "2026-10-11T23:59:00Z VERDICT #1 aaaaaaaaaa: green waited=9s ran=99s",
    "2026-10-12T00:10:00Z VERDICT #2 bbbbbbbbbb: green waited=60s ran=300s",
    "2026-10-12T00:20:00Z VERDICT AHEAD #3 cccccccccc: red(test) "
    "waited=0s ran=120s",
    "2026-10-12T00:30:00Z MAIN-GREEN main dddddddddd: green waited=600s "
    "ran=240s",
    "2026-10-12T00:40:00Z VERDICT #4 eeeeeeeeee: red(conflict) conflicts "
    "with main at ffffffffff: a.txt",
    "2026-10-12T00:50:00Z MATCHED #5 1111111111: its tree tested green",
    "2026-10-12T01:00:00Z VERDICT #6 2222222222: red(vet) waited=30s "
    "ran=60s",
    "2026-10-12T01:10:00Z CACHE-PRUNED slot 2: freed 1 bytes",
]


def tick(at, queue, *decisions):
    return {"at": at, "queue": queue, "decisions": list(decisions)}


RECORDS = [
    tick("2026-10-11T23:50:00Z", [7]),
    tick("2026-10-12T00:05:00Z", [7, 8]),
    tick("2026-10-12T00:15:00Z", [7, 8],
         {"action": "MERGE", "pr": 7, "head": "a", "result": "done"}),
    tick("2026-10-12T00:16:00Z", [8],
         {"action": "HAND-BACK", "pr": 8, "head": "b",
          "reason": "it conflicts with main, so it can't be updated"}),
    tick("2026-10-12T00:17:00Z", [8],
         {"action": "HAND-BACK", "pr": 8, "head": "b",
          "reason": "it conflicts with main, so it can't be updated"}),
    tick("2026-10-12T00:18:00Z", []),
    tick("2026-10-12T01:00:00Z", [8]),
    tick("2026-10-12T01:30:00Z", [8],
         {"action": "MERGE", "pr": 8, "head": "c", "result": "done"}),
    tick("2026-10-12T03:00:00Z", [9],
         {"action": "MERGE", "pr": 9, "head": "d", "result": "done"}),
]


class Check(unittest.TestCase):

    def setUp(self):
        self.got = tool.check_stats(VERDICTS, SINCE, UNTIL, 2)

    def test_runs_by_kind_in_the_window(self):
        self.assertEqual(self.got["runs"], {"pull request": 2,
                                            "prediction": 1, "main": 1,
                                            "conflict": 1})
        self.assertEqual(self.got["red"], {"prediction": 1,
                                           "pull request": 2})
        self.assertEqual(self.got["matched"], 1)

    def test_waits_runs_and_busy_slots(self):
        self.assertEqual(self.got["ran"]["n"], 4)
        self.assertEqual(self.got["ran"]["max"], 300)
        self.assertEqual(self.got["waited"]["max"], 600)
        self.assertEqual(self.got["pull_request_seen_to_verdict"]["max"], 360)
        self.assertEqual(self.got["busy_seconds"], 720)

    def test_predictions_used_and_not(self):
        lines = VERDICTS + [
            "2026-10-12T01:20:00Z VERDICT AHEAD #8 3333333333: green "
            "waited=0s ran=200s",
            "2026-10-12T01:30:00Z MATCHED #8 4444444444: its tree tested "
            "green as the Merger's prediction for #8 3333333333; not run "
            "again"]
        got = tool.check_stats(lines, SINCE, UNTIL, 2)["predictions"]
        self.assertEqual(got, {"run": 2, "used": 1, "seconds": 320,
                               "unused_seconds": 120})
        self.assertEqual(self.got["busy_share"], round(720 / 14400, 3))

    def test_a_batch_top_whose_green_covered_merges_was_used(self):
        # agent-forge #281: a COVERED line names the batch's top
        # prediction, which the batch's merges used.
        lines = VERDICTS + [
            "2026-10-12T01:20:00Z VERDICT AHEAD #9 5555555555: green "
            "waited=0s ran=200s",
            "2026-10-12T01:30:00Z COVERED #7 6666666666: the top of the "
            "Merger's batch #7..#9 tested green as 5555555555; not run"]
        got = tool.check_stats(lines, SINCE, UNTIL, 2)["predictions"]
        self.assertEqual(got, {"run": 2, "used": 1, "seconds": 320,
                               "unused_seconds": 120})

    def test_a_train_merged_on_its_top_s_green_used_it(self):
        # agent-forge #691: a train merges on its top's green with no
        # COVERED line; batches.jsonl names the top tree, and the
        # check's state.json maps that tree to the prediction's run.
        lines = VERDICTS + [
            "2026-10-12T01:20:00Z VERDICT AHEAD #9 5555555555: green "
            "waited=0s ran=200s tier=full"]
        batches = [
            json.dumps({"members": [7, 9], "top": "tree9", "green": True,
                        "merged": 2}),
            json.dumps({"members": [3], "top": "tree3", "green": False,
                        "merged": 0}),
            "not json"]
        results = {
            "5555555555aaaa": {"ahead": True, "ok": True, "tree": "tree9",
                               "pr": 9},
            "cccccccccc0000": {"ahead": True, "ok": False, "tree": "tree3",
                               "pr": 3},
            "7777777777bbbb": {"ok": True, "tree": "tree9", "pr": 9,
                               "tier": "quick"}}
        used = tool.train_used(batches, results)
        self.assertEqual(used, {("9", "5555555555")})
        got = tool.check_stats(lines, SINCE, UNTIL, 2, used=used)
        self.assertEqual(got["predictions"], {
            "run": 2, "used": 1, "seconds": 320, "unused_seconds": 120})
        self.assertEqual(tool.check_stats(lines, SINCE, UNTIL, 2)
                         ["predictions"]["used"], 0)

    def test_a_tier_note_need_not_end_the_line(self):
        # agent-forge #691: a `place=` note may follow `tier=`; the run
        # still counts in its tier.
        lines = [
            "2026-10-12T00:10:00Z VERDICT #2 bbbbbbbbbb: green waited=60s "
            "ran=1800s tier=quick place=66995s",
            "2026-10-12T00:20:00Z VERDICT #4 4444444444: red(vet) "
            "waited=30s ran=1800s tier=quick",
            "2026-10-12T00:40:00Z VERDICT AHEAD #5 5555555555: green "
            "waited=10s ran=3600s merger_weight tier=full"]
        got = tool.check_stats(lines, SINCE, UNTIL, 2, 1)["tiers"]
        self.assertEqual((got["quick"]["runs"], got["quick"]["seconds"]),
                         (2, 3600))
        # Each tier over its own slots: quick 3,600 s over 1 slot for 2 h,
        # full 3,600 s over 2 slots.
        self.assertEqual(got["quick"]["busy_share"], 0.5)
        self.assertEqual(got["full"]["busy_share"], 0.25)
        text = "\n".join(tool.tiers_text(got))
        self.assertIn("quick runs: 2, 1 red; 1.0 slot-hours (50% of its "
                      "slots)", text)
        self.assertIn("full runs: 1, 0 red; 1.0 slot-hours (25% of its "
                      "slots)", text)

    def test_retried_and_spent_predictions(self):
        # agent-forge #281: retry_red's and stop_spent's lines.
        lines = VERDICTS + [
            "2026-10-12T01:20:00Z RETRIED AHEAD #8 3333333333: test red; "
            "run once more on the same tree: green, so the red was a flake "
            "and the run is green",
            "2026-10-12T01:25:00Z RETRIED AHEAD #9 4444444444: vet red; "
            "run once more on the same tree: red again; the red stands",
            "2026-10-12T03:00:00Z RETRIED AHEAD #9 5555555555: vet red; "
            "run once more on the same tree: red again; the red stands",
            "2026-10-12T01:30:00Z STOPPED-SPENT #7 6666666666: the Merger "
            "no longer predicts its tree; stopped the run in /w (pid 9), "
            "since 2026-10-12T01:20:00Z"]
        got = tool.check_stats(lines, SINCE, UNTIL, 2)
        self.assertEqual(got["retried"], {"run": 2, "green": 1})
        self.assertEqual(got["stopped_spent"], 1)
        self.assertEqual(got["runs"], self.got["runs"])
        self.assertEqual(self.got["retried"], {"run": 0, "green": 0})
        self.assertEqual(self.got["stopped_spent"], 0)
        # A line from before agent-forge #706 says nothing of seconds.
        self.assertIsNone(got["stopped_lost"])

    def test_seconds_lost_to_stopped_train_tops(self):
        # agent-forge #706: the seconds each stopped top had run, by day
        # and cause; a run that could not be stopped lost nothing.
        lines = VERDICTS + [
            "2026-10-12T01:30:00Z STOPPED-SPENT #7 6666666666: the Merger "
            "no longer predicts its tree; stopping the run in slot 1 (pid "
            "9), since 2026-10-12T01:20:00Z; ran=600s cause=push:#6 "
            "train=4",
            "2026-10-12T01:40:00Z STOPPED-TOP #8 7777777777: no train's "
            "top has its tree any more; stopping the run in slot 2 (pid "
            "10), since 2026-10-12T01:39:00Z; ran=60s cause=main-moved:"
            "abcdef0123 train=2",
            "2026-10-12T01:45:00Z STOPPED-SPENT #9 8888888888: the Merger "
            "no longer predicts its tree; could not stop the run in slot 1 "
            "(pid 11), since 2026-10-12T01:20:00Z; ran=1500s "
            "cause=unknown",
            "2026-10-12T01:50:00Z STOPPED-SPENT #9 9999999999: the Merger "
            "no longer predicts its tree; stopping the run in slot 1 (pid "
            "12), since 2026-10-12T01:49:00Z; ran=60s cause=push:#9 "
            "train=3"]
        got = tool.check_stats(lines, SINCE, UNTIL, 2)
        self.assertEqual(got["stopped_spent"], 3)
        self.assertEqual(got["stopped_lost"], {
            "stops": 3, "seconds": 720,
            "by_day": {"2026-10-12": {"stops": 3, "seconds": 720}},
            "by_cause": {"push": 660, "main-moved": 60}})


class Helpers(unittest.TestCase):
    """agent-forge #703: a helper host's runs, which the home host writes
    to its verdicts.log with ` host=<helper>`, and its slots."""

    LINES = [
        "2026-10-12T00:10:00Z VERDICT #2 bbbbbbbbbb: green waited=60s "
        "ran=1800s tier=quick",
        "2026-10-12T00:20:00Z VERDICT #4 4444444444: red(vet) waited=600s "
        "ran=1800s tier=quick host=helper-a",
        "2026-10-12T00:25:00Z VERDICT #5 5555555555: red(merge) conflicts "
        "with main at ffffffffff: a.txt tier=quick host=helper-a",
        "2026-10-12T00:30:00Z RECORD #4 4444444444 from helper-a: red",
        "2026-10-12T00:40:00Z VERDICT AHEAD #6 6666666666: green "
        "waited=10s ran=3600s tier=full"]

    def setUp(self):
        self.got = tool.check_stats(self.LINES, SINCE, UNTIL, 2, 1, (),
                                    {"helper-a": 3})

    def test_helper_runs_count_once_as_runs(self):
        self.assertEqual(self.got["runs"], {"pull request": 2,
                                            "prediction": 1, "conflict": 1})
        self.assertEqual(self.got["red"], {"pull request": 2})
        self.assertEqual(self.got["ran"]["n"], 3)
        self.assertEqual(self.got["waited"]["max"], 600)

    def test_helper_slots_add_to_the_capacity_and_the_quick_tier(self):
        # 7,200 s over 2 full + 1 quick + 3 helper slots for 2 h.
        self.assertEqual(self.got["busy_share"], round(7200 / 43200, 3))
        # The quick tier: 3,600 s over 1 + 3 slots.
        self.assertEqual(self.got["tiers"]["quick"]["busy_share"], 0.125)
        self.assertEqual(self.got["tiers"]["full"]["busy_share"], 0.25)

    def test_each_host_apart(self):
        hosts = self.got["hosts"]
        self.assertEqual(sorted(hosts), ["helper-a", "here"])
        self.assertEqual((hosts["helper-a"]["runs"], hosts["helper-a"]["red"],
                          hosts["helper-a"]["conflict"],
                          hosts["helper-a"]["slots"]), (1, 1, 1, 3))
        self.assertEqual((hosts["here"]["runs"], hosts["here"]["slots"]),
                         (2, 3))
        self.assertEqual(hosts["helper-a"]["busy_share"], round(
            1800 / (3 * 7200), 3))
        text = "\n".join(tool.hosts_text(hosts))
        self.assertIn("    here: 2 runs, 0 red; 1.5 slot-hours (25% of its "
                      "3 slots)", text)
        self.assertIn("    helper-a: 1 run, 1 red, 1 red at once for a "
                      "conflict; 0.5 slot-hours (8% of its 3 slots)", text)
        self.assertLess(text.index("here:"), text.index("helper-a:"))

    def test_without_helpers_nothing_changes(self):
        got = tool.check_stats(VERDICTS, SINCE, UNTIL, 2)
        self.assertIsNone(got["hosts"])
        self.assertIsNone(got["helper_slots"])
        self.assertEqual(tool.hosts_text(None), [])

    def test_a_helper_line_seen_with_no_helpers_configured(self):
        # A helper since taken out of checks.helpers: still counted, by
        # its name, with no slots of its own.
        got = tool.check_stats(self.LINES, SINCE, UNTIL, 2, 1)
        self.assertEqual(got["hosts"]["helper-a"]["slots"], None)
        self.assertIsNone(got["hosts"]["helper-a"]["busy_share"])

    def test_helper_slots_from_the_configuration(self):
        checks = {"helpers": {"hosts": {"helper-a": {"slots": 5},
                                        "helper-b": {}}}}
        self.assertEqual(tool.helper_slots(checks, 2),
                         {"helper-a": 5, "helper-b": 2})
        self.assertEqual(tool.helper_slots({}, 2), {})
        self.assertEqual(tool.helper_slots({"helpers": {}}, 2), {})

    def test_without_a_quick_tier_helper_slots_are_full_ones(self):
        lines = ["2026-10-12T00:20:00Z VERDICT #4 4444444444: green "
                 "waited=6s ran=3600s tier=full host=helper-a"]
        got = tool.check_stats(lines, SINCE, UNTIL, 2, 0, (),
                               {"helper-a": 2})
        self.assertEqual(got["tiers"]["full"]["busy_share"], 0.125)

    def test_cpu_of_helpers_records(self):
        results = {
            "a": {"finished": "2026-10-12T00:30:00Z",
                  "step_cpu": {"test": 100.0}},
            "b": {"finished": "2026-10-12T00:40:00Z", "helper": "helper-a",
                  "step_cpu": {"test": 300.0}}}
        self.assertEqual(tool.all_cpu_stats(results, SINCE, UNTIL), {
            "seconds": 400.0, "runs": 2,
            "helpers": {"helper-a": {"seconds": 300.0, "runs": 1}}})


class MainCpu(unittest.TestCase):
    """designs/0024, third amendment: the default branch's CPU."""

    RESULTS = {
        "a": {"main": True, "finished": "2026-10-12T00:30:00Z",
              "step_cpu": {"test": 100.0, "vet": 10.0}},
        "b": {"main": True, "finished": "2026-10-12T01:30:00Z",
              "step_cpu": {"test": 300.0, "vet": 20.0}},
        "c": {"main": True, "finished": "2026-10-12T01:40:00Z",
              "step_cpu": {"test": 200.0}},
        # Not the default branch, outside the window, or no step_cpu.
        "d": {"main": False, "finished": "2026-10-12T01:00:00Z",
              "step_cpu": {"test": 9000.0}},
        "e": {"main": True, "finished": "2026-10-11T23:00:00Z",
              "step_cpu": {"test": 9000.0}},
        "f": {"main": True, "finished": "2026-10-12T01:00:00Z"},
        "g": {"main": True, "step_cpu": {"test": 9000.0}},
    }

    def test_each_run_s_total_and_each_step(self):
        got = tool.main_cpu_stats(self.RESULTS, SINCE, UNTIL)
        self.assertEqual(got["total"]["n"], 3)
        self.assertEqual(got["total"]["median"], 200.0)
        self.assertEqual(got["total"]["max"], 320.0)
        self.assertEqual(got["steps"]["test"]["median"], 200.0)
        self.assertEqual(got["steps"]["test"]["n"], 3)
        self.assertEqual(got["steps"]["vet"]["n"], 2)

    def test_none_is_empty(self):
        got = tool.main_cpu_stats({}, SINCE, UNTIL)
        self.assertEqual((got["total"]["n"], got["steps"]), (0, {}))
        self.assertIn("none in the window", tool.cpu_text(got))

    def test_the_report_line(self):
        got = tool.cpu_text(tool.main_cpu_stats(self.RESULTS, SINCE, UNTIL))
        self.assertEqual(got, "  default branch's runs, CPU: median 200 s, "
                         "p90 320 s (3); heaviest steps by median: "
                         "test 200 s, vet 10 s")


    def test_every_run_s_cpu(self):
        # Every kind of run in the window with step_cpu: a, b, c and d
        # (agent-forge #394); e is outside it, f and g lack a field.
        self.assertEqual(tool.all_cpu_stats(self.RESULTS, SINCE, UNTIL),
                         {"seconds": 9630.0, "runs": 4})
        self.assertEqual(tool.all_cpu_stats({}, SINCE, UNTIL),
                         {"seconds": 0.0, "runs": 0})
        self.assertEqual(tool.all_cpu_stats({"x": {
            "finished": "2026-10-12T00:30:00Z",
            "step_cpu": {"a": True, "b": "7", "c": 5}}}, SINCE, UNTIL),
            {"seconds": 5.0, "runs": 1})


class Scoped(unittest.TestCase):
    # designs/0048: the scoped steps' time, from each verdict's
    # scoped_seconds.

    RESULTS = {
        "a": {"finished": "2026-10-12T01:00:00Z", "scoped_seconds": 600},
        "b": {"finished": "2026-10-12T01:30:00Z", "scoped_seconds": 1200},
        # None ran, outside the window, or no time.
        "c": {"finished": "2026-10-12T01:30:00Z", "scoped_seconds": 0},
        "d": {"finished": "2026-10-11T23:00:00Z", "scoped_seconds": 900},
        "e": {"finished": "2026-10-12T01:30:00Z"},
    }

    def test_the_runs_that_ran_one(self):
        got = tool.scoped_stats(self.RESULTS, SINCE, UNTIL)
        self.assertEqual((got["runs"]["n"], got["seconds"]), (2, 1800))

    def test_the_report_line(self):
        got = tool.scoped_text(tool.scoped_stats(self.RESULTS, SINCE, UNTIL))
        self.assertEqual(got, "  scoped steps: ran on 2 runs, 0.5 "
                         "slot-hours; per run median 600 s, p90 1200 s")

    def test_no_line_when_none_ran(self):
        self.assertIsNone(tool.scoped_text(tool.scoped_stats({}, SINCE,
                                                             UNTIL)))


class RedSteps(unittest.TestCase):
    # agent-forge #687: where red runs went red, from each verdict's
    # red_at.

    RESULTS = {
        "a": {"finished": "2026-10-12T01:00:00Z", "ok": False,
              "tier": "quick",
              "red_at": {"step": "clippy", "before": 100, "after": 500}},
        "b": {"finished": "2026-10-12T01:10:00Z", "ok": False,
              "tier": "quick",
              "red_at": {"step": "clippy", "before": 120, "after": 520}},
        "c": {"finished": "2026-10-12T01:20:00Z", "ok": False,
              "tier": "quick",
              "red_at": {"step": "tests", "before": 600, "after": 10}},
        "d": {"finished": "2026-10-12T01:20:00Z", "ok": False,
              "red_at": {"step": "tests", "before": 900, "after": 0}},
        # Green, outside the window, or saying nothing.
        "e": {"finished": "2026-10-12T01:20:00Z", "ok": True,
              "tier": "quick"},
        "f": {"finished": "2026-10-11T23:00:00Z", "ok": False,
              "tier": "quick",
              "red_at": {"step": "tests", "before": 1, "after": 1}},
        "g": {"finished": "2026-10-12T01:20:00Z", "ok": False,
              "tier": "quick"},
    }

    def test_by_tier_and_step(self):
        got = tool.red_steps_stats(self.RESULTS, SINCE, UNTIL)
        self.assertEqual(sorted(got), ["full", "quick"])
        quick = got["quick"]
        self.assertEqual(quick["runs"], 3)
        self.assertEqual(list(quick["steps"]), ["clippy", "tests"])
        self.assertEqual(quick["steps"]["clippy"]["runs"], 2)
        self.assertEqual(got["full"]["steps"]["tests"]["before"]["median"],
                         900)

    def test_the_report_lines(self):
        lines = tool.red_steps_text(
            tool.red_steps_stats(self.RESULTS, SINCE, UNTIL))
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith(
            "  quick reds' first failed step: 3 runs, failed median "))
        self.assertIn("clippy 2 (median ", lines[0])
        self.assertTrue(lines[1].startswith("  full reds' "))

    def test_none_when_no_red_run_says(self):
        self.assertIsNone(tool.red_steps_stats({}, SINCE, UNTIL))
        self.assertEqual(tool.red_steps_text(None), [])


class UnitsSelected(unittest.TestCase):
    # designs/0065 step 3: the share of test units `forge-units select
    # --why` chose, from the line it leaves in a step's log.

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def log(self, run, step, *lines, gz=False):
        import gzip
        folder = os.path.join(self.dir.name, "logs", run)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, step + ".log")
        text = "".join(line + "\n" for line in lines)
        if gz:
            with gzip.open(path + ".gz", "wt") as handle:
                handle.write(text)
        else:
            with open(path, "w") as handle:
                handle.write(text)

    def run_(self, run, at="2026-10-12T01:00:00Z", steps=("tools",)):
        return {"finished": at, "logs": "logs/" + run,
                "step_seconds": {s: 60 for s in steps}}

    def stats(self, results):
        return tool.units_selected_stats(results, SINCE, UNTIL,
                                         self.dir.name)

    def test_heads_count_and_trains_do_not(self):
        self.log("a", "tools", "x: x.py", "selected 10 of 100 (10%)")
        self.log("b", "tools", "selected 30 of 100 (30%)", gz=True)
        self.log("c", "tools", "ran everything")   # a train
        got = self.stats({"a": self.run_("a"), "b": self.run_("b"),
                          "c": self.run_("c")})
        self.assertEqual((got["runs"], got["all"], got["selected"],
                          got["of"]), (2, 0, 40, 200))
        self.assertEqual((got["share"]["median"], got["share"]["max"]),
                         (10.0, 30.0))

    def test_a_head_that_selects_everything_is_100(self):
        self.log("a", "tools", "selected 5 of 100 (5%)")
        self.log("b", "tools", "selected all: README.md is in everything")
        got = self.stats({"a": self.run_("a"), "b": self.run_("b")})
        self.assertEqual((got["runs"], got["all"], got["selected"],
                          got["of"]), (2, 1, 5, 100))
        self.assertEqual(sorted([got["share"]["median"],
                                 got["share"]["max"]]), [5.0, 100.0])

    def test_steps_add_up_and_a_steps_last_line_counts(self):
        self.log("a", "tools", "selected 9 of 10 (90%)",
                 "selected 1 of 10 (10%)")
        self.log("a", "lib", "selected 3 of 30 (10%)")
        got = self.stats({"a": self.run_("a", steps=("tools", "lib"))})
        self.assertEqual((got["selected"], got["of"],
                          got["share"]["median"]), (4, 40, 10.0))

    def test_outside_the_window_or_without_a_log_is_left_out(self):
        self.log("a", "tools", "selected 1 of 10 (10%)")
        got = self.stats({
            "a": self.run_("a", at="2026-10-11T23:00:00Z"),
            "b": self.run_("b"),
            "c": {"finished": "2026-10-12T01:00:00Z", "logs": "../a",
                  "step_seconds": {"tools": 1}},
            "d": {"logs": "logs/a"}})
        self.assertEqual(got["runs"], 0)
        self.assertIsNone(tool.units_selected_text(got))

    def test_a_log_still_being_written_is_unread(self):
        # agent-forge #715: a live run's .log.gz is empty or cut short.
        import gzip
        self.log("a", "tools", "selected 10 of 100 (10%)")
        folder = os.path.join(self.dir.name, "logs")
        for run, data in (("b", b""),
                          ("c", gzip.compress(b"selected 3 of 9\n")[:-12]),
                          ("d", b"not gzip at all")):
            os.makedirs(os.path.join(folder, run))
            with open(os.path.join(folder, run, "tools.log.gz"),
                      "wb") as handle:
                handle.write(data)
        got = self.stats({r: self.run_(r) for r in "abcd"})
        self.assertEqual((got["runs"], got["selected"], got["of"]),
                         (1, 10, 100))

    def test_the_report_line(self):
        self.log("a", "tools", "selected 10 of 100 (10%)")
        self.log("b", "tools", "selected 30 of 100 (30%)")
        self.log("c", "tools", "selected all: no merge base")
        got = tool.units_selected_text(self.stats({
            "a": self.run_("a"), "b": self.run_("b"), "c": self.run_("c")}))
        self.assertEqual(got, "  test units selected: 40 of 200 on 2 "
                         "(20%), all on 1; per run median 30%, p90 100%")


class Queue(unittest.TestCase):

    def setUp(self):
        self.got = tool.queue_stats(RECORDS, SINCE, UNTIL)

    def test_merges_in_the_window_from_when_each_last_joined(self):
        self.assertEqual(self.got["merged"], [7, 8])
        # #7 joined at 23:50 (before the window), #8 again at 01:00.
        self.assertEqual(self.got["queue_to_merge"]["n"], 2)
        self.assertEqual(self.got["queue_to_merge"]["median"], 25 * 60)
        self.assertEqual(self.got["queue_to_merge"]["max"], 30 * 60)
        self.assertEqual(self.got["per_hour"], {"2026-10-12T00": 1,
                                                "2026-10-12T01": 1})

    def test_a_hand_back_is_counted_once_per_head_and_cause(self):
        self.assertEqual(self.got["hand_backs"], {"conflict": 1})

    def test_the_approved_pull_requests_that_waited_in_the_window(self):
        # #7 and #8 were queued in the window; #9 only after it.
        self.assertEqual(self.got["waiting"], 2)
        self.assertEqual(tool.queue_stats(RECORDS[:1], SINCE, UNTIL)
                         ["waiting"], 0)

    def test_how_long_the_queue_held_approved_work(self):
        # From the window's start: #7 queued (held since 23:50) to the
        # empty tick at 00:18, 18 min; #8 from 01:00 to the window's
        # end, 60 min, the last tick in it still holding #8.
        self.assertEqual(self.got["held_seconds"], 78 * 60)
        self.assertEqual(tool.queue_stats(
            [tick("2026-10-12T00:10:00Z", [])], SINCE, UNTIL)
            ["held_seconds"], 0)
        # A Merger that stops ticking while work waits held it to the
        # window's end: a stalled queue is not an idle one.
        self.assertEqual(tool.queue_stats(
            [tick("2026-10-12T01:30:00Z", [8])], SINCE, UNTIL)
            ["held_seconds"], 30 * 60)

    def test_causes(self):
        self.assertEqual(tool.cause_of("vm/x is failure: red"), "red")
        self.assertEqual(tool.cause_of("abc, after the approval, is not "
                                       "a merge"), "approval")
        self.assertEqual(tool.cause_of("forge-closing-keywords exited 1"),
                         "closing keywords")
        self.assertEqual(tool.cause_of("something new"), "other")


class Approvals(unittest.TestCase):

    def call(self, url, token, scheme=None, method=None, body=None):
        self.queries.append(body["query"])
        return 200, {"data": {"repository": {
            "p7": {"number": 7, "author": {"login": "leaddevwidgetagent[bot]"},
                   "mergedAt": "2026-10-12T00:15:00Z",
                   "reviews": {"nodes": [
                       {"submittedAt": "2026-10-11T23:00:00Z"},
                       {"submittedAt": "2026-10-12T00:05:00Z"},
                       {"submittedAt": "2026-10-12T00:20:00Z"}]}},
            "p8": {"number": 8, "author": {"login": "leaddevwidgetagent[bot]"},
                   "mergedAt": "2026-10-12T01:30:00Z",
                   "reviews": {"nodes": [
                       {"submittedAt": "2026-10-12T01:00:00Z"}]}}}}}

    def test_the_latest_approval_before_the_merge(self):
        self.queries = []
        got = tool.fetch_merged("tok", "example/widget", [8, 7, 7],
                                call=self.call)
        self.assertEqual(len(self.queries), 1)
        self.assertEqual(got[7]["approved"], T("2026-10-12T00:05:00Z"))
        approval, authors = tool.author_stats(got, SINCE, UNTIL,
                                              lambda login: "LeadDev")
        self.assertEqual(approval["max"], 30 * 60)
        self.assertEqual(authors["LeadDev"]["merges"], 2)
        self.assertEqual(authors["LeadDev"]
                         ["hours_with_approved_work_waiting"], 0.7)

    def test_a_refusal_is_an_error(self):
        with self.assertRaises(RuntimeError):
            tool.fetch_merged("tok", "o/r", [1],
                              call=lambda *a, **k: (401, {"message": "no"}))


class Idle(unittest.TestCase):

    LINES = [json.dumps(l) for l in (
        {"at": "2026-10-12T00:10:00Z", "name": "WidgetLeadDev",
         "status": "idle", "since": "2026-10-12T00:00:00Z"},
        {"at": "2026-10-12T00:20:00Z", "name": "WidgetLeadDev",
         "status": "busy", "since": None},
        {"at": "2026-10-12T01:00:00Z", "name": "WidgetLeadDev",
         "status": "idle", "since": "2026-10-12T01:00:00Z"})] + ["junk"]

    def test_idle_from_since_to_the_next_change_or_the_end(self):
        spans = tool.idle_spans(self.LINES, UNTIL)
        self.assertEqual(spans["WidgetLeadDev"], [
            (SINCE, T("2026-10-12T00:20Z")),
            (T("2026-10-12T01:00Z"), UNTIL)])

    def test_idle_while_approved_work_waits(self):
        merged = {7: {"author": "x", "merged": T("2026-10-12T01:30Z"),
                      "approved": T("2026-10-12T00:10Z")}}
        idle = {"LeadDev": tool.idle_spans(self.LINES,
                                           UNTIL)["WidgetLeadDev"]}
        _, authors = tool.author_stats(merged, SINCE, UNTIL,
                                       lambda login: "LeadDev", idle)
        # Waiting 00:10-01:30; idle 00:10-00:20 and 01:00-01:30.
        self.assertEqual(authors["LeadDev"]
                         ["hours_idle_with_approved_work_waiting"], 0.7)


class Spans(unittest.TestCase):

    def test_overlaps_count_once_and_are_clipped(self):
        h = datetime.timedelta(hours=1)
        spans = [(SINCE - h, SINCE + h / 2), (SINCE + h / 4, SINCE + h),
                 (SINCE + h * 3 / 2, UNTIL + h)]
        self.assertEqual(tool.union_seconds(spans, SINCE, UNTIL), 5400)


def job(start, end, status="completed", attempt=1, name="test",
        labels=("ubuntu-latest",)):
    return {"status": status, "started_at": start, "completed_at": end,
            "run_attempt": attempt, "name": name, "labels": list(labels)}


class JobMinutes(unittest.TestCase):
    """GitHub bills each job's run time rounded up to a whole minute."""

    def test_an_exact_minute_is_one(self):
        self.assertEqual(tool.job_minutes(
            job("2026-10-12T00:00:00Z", "2026-10-12T00:01:00Z")), 1)

    def test_a_second_over_rounds_up(self):
        self.assertEqual(tool.job_minutes(
            job("2026-10-12T00:00:00Z", "2026-10-12T00:01:01Z")), 2)
        self.assertEqual(tool.job_minutes(
            job("2026-10-12T00:00:00Z", "2026-10-12T00:00:01Z")), 1)

    def test_a_job_that_never_started_is_zero(self):
        self.assertEqual(tool.job_minutes(
            job(None, "2026-10-12T00:01:00Z")), 0)
        # A skipped job: started and completed in the same instant.
        self.assertEqual(tool.job_minutes(
            job("2026-10-12T00:00:00Z", "2026-10-12T00:00:00Z")), 0)

    def test_a_job_that_ends_before_it_begins_is_zero(self):
        self.assertEqual(tool.job_minutes(
            job("2026-10-12T00:02:00Z", "2026-10-12T00:00:30Z")), 0)

    def test_a_job_still_running_is_none(self):
        self.assertIsNone(tool.job_minutes(
            job("2026-10-12T00:00:00Z", None, status="in_progress")))
        self.assertIsNone(tool.job_minutes(
            job(None, None, status="queued")))


RUNS = [
    {"id": 1, "name": "ci", "event": "pull_request", "conclusion": "success",
     "triggering_actor": {"login": "leaddevwidgetagent[bot]"}},
    {"id": 2, "name": "ci", "event": "push", "conclusion": "cancelled",
     "actor": {"login": "someone"}},
    {"id": 3, "name": "docs", "event": "schedule", "conclusion": None},
]
JOBS = {
    1: [job("2026-10-12T00:00:00Z", "2026-10-12T00:04:30Z"),
        job("2026-10-12T00:00:00Z", "2026-10-12T00:01:00Z", name="lint"),
        job("2026-10-12T00:10:00Z", "2026-10-12T00:12:00Z", attempt=2)],
    2: [job("2026-10-12T00:00:00Z", "2026-10-12T00:00:10Z"),
        job("2026-10-12T00:00:00Z", "2026-10-12T00:30:00Z",
            labels=("self-hosted", "linux"))],
    3: [job("2026-10-12T00:00:00Z", None, status="in_progress")],
}


class Actions(unittest.TestCase):

    def setUp(self):
        self.got = tool.actions_stats(RUNS, JOBS)

    def test_totals(self):
        self.assertEqual((self.got["runs"], self.got["jobs"],
                          self.got["minutes"], self.got["still_running"],
                          self.got["self_hosted"]), (3, 4, 9, 1, 1))

    def test_breakdowns(self):
        by = self.got["by"]
        self.assertEqual(by["workflow"], {"ci": 9})
        self.assertEqual(by["job"], {"ci / test": 8, "ci / lint": 1})
        self.assertEqual(by["event"], {"pull_request": 8, "push": 1})
        self.assertEqual(by["conclusion"], {"success": 8, "cancelled": 1})
        self.assertEqual(by["attempt"], {"first": 7, "rerun": 2})
        # The triggering actor, else the run's actor.
        self.assertEqual(by["triggered_by"],
                         {"leaddevwidgetagent[bot]": 8, "someone": 1})

    def test_by_runner_os_and_weighted(self):
        jobs = {1: [job("2026-10-12T00:00:00Z", "2026-10-12T00:03:00Z",
                        labels=("macos-14",)),
                    job("2026-10-12T00:00:00Z", "2026-10-12T00:02:00Z",
                        labels=("Windows-latest",)),
                    job("2026-10-12T00:00:00Z", "2026-10-12T00:01:00Z")]}
        got = tool.actions_stats(RUNS[:1], jobs)
        self.assertEqual(got["by"]["runner_os"],
                         {"macOS": 3, "Windows": 2, "Linux": 1})
        self.assertEqual(got["minutes"], 6)
        self.assertEqual(got["weighted"], 3 * 10 + 2 * 2 + 1)

    def test_a_public_repository_has_no_weighted_total(self):
        got = tool.actions_stats(RUNS, JOBS, private=False)
        self.assertIsNone(got["weighted"])
        self.assertNotIn("weighted", "\n".join(tool.actions_text(got)))

    def test_the_multipliers_are_githubs(self):
        self.assertEqual(tool.RUNNER_MULTIPLIERS,
                         {"Linux": 1, "Windows": 2, "macOS": 10})

    def test_a_run_without_jobs_counts_as_a_run(self):
        got = tool.actions_stats(RUNS[:1], {})
        self.assertEqual((got["runs"], got["jobs"], got["minutes"]),
                         (1, 0, 0))

    def test_the_text(self):
        text = "\n".join(tool.actions_text(self.got, top=1))
        self.assertIn("9 min in 4 jobs of 3 runs; 1 still running, left "
                      "out; 1 self-hosted, not billed", text)
        self.assertIn("by job: ci / test 8; 1 more", text)
        self.assertIn("by attempt: first 7; 1 more", text)
        self.assertIn("by runner OS: Linux 9", text)
        self.assertIn("weighted for a private repository's billing "
                      "(Windows x2, macOS x10): 9 min", text)


class FakeActions:
    """GitHub's runs and jobs endpoints over `runs` (each with `created`)
    and `jobs` ({run id: [job]}), paging at `per_page`."""

    def __init__(self, runs, jobs, per_page=100, refuse=None, private=True):
        self.runs, self.jobs, self.per_page = runs, jobs, per_page
        self.refuse, self.urls, self.private = refuse, [], private

    def __call__(self, url, token, scheme=None, method=None, body=None):
        import urllib.parse
        self.urls.append(url)
        parsed = urllib.parse.urlparse(url)
        if parsed.path.endswith("/graphql"):
            # Approval to merge: the merged pull requests are not asked of.
            return 200, {"data": {"repository": {"none": None}}}
        if parsed.path.count("/") == 3:
            if self.refuse == "repo":
                return 404, {"message": "Not Found"}
            return 200, {"private": self.private}
        query = dict(urllib.parse.parse_qsl(parsed.query))
        page = int(query["page"])
        if self.refuse and self.refuse in parsed.path:
            return 403, {"message": "no"}
        if parsed.path.endswith("/jobs"):
            self.assertion = query.get("filter")
            items = self.jobs.get(int(parsed.path.split("/")[-2]), [])
            key = "jobs"
        else:
            lo, hi = query["created"].split("..")
            items = [r for r in self.runs if lo <= r["created"] <= hi]
            key = "workflow_runs"
            # GitHub answers no more than 1000 runs to one filtered query.
            total, items = len(items), items[:1000]
            start = (page - 1) * 100
            return 200, {"total_count": total,
                         key: items[start:start + 100]}
        start = (page - 1) * 100
        return 200, {"total_count": len(items),
                     key: items[start:start + 100]}


def runs_at(n, start=SINCE, every=datetime.timedelta(seconds=5)):
    return [{"id": i, "name": "ci",
             "created": tool.iso(start + every * i)} for i in range(n)]


class Fetch(unittest.TestCase):

    def test_runs_are_paged(self):
        fake = FakeActions(runs_at(250), {})
        got = tool.fetch_runs("tok", "example/widget", SINCE, UNTIL, fake)
        self.assertEqual(len(got), 250)
        self.assertEqual(len(fake.urls), 3)
        self.assertIn("created=2026-10-12T00:00:00Z..2026-10-12T01:59:59Z",
                      fake.urls[0])

    def test_a_window_at_the_cap_is_split(self):
        fake = FakeActions(runs_at(1200), {})
        got = tool.fetch_runs("tok", "example/widget", SINCE, UNTIL, fake)
        self.assertEqual(sorted(r["id"] for r in got), list(range(1200)))

    def test_a_window_of_exactly_the_cap_is_split(self):
        fake = FakeActions(runs_at(1000), {})
        got = tool.fetch_runs("tok", "example/widget", SINCE, UNTIL, fake)
        self.assertEqual(len(got), 1000)
        self.assertNotIn("page=11", " ".join(fake.urls))

    def test_the_window_end_is_left_out(self):
        fake = FakeActions([{"id": 1, "created": tool.iso(UNTIL)}], {})
        self.assertEqual(tool.fetch_runs("tok", "o/r", SINCE, UNTIL, fake),
                         [])

    def test_jobs_of_every_attempt_are_paged(self):
        fake = FakeActions([], {7: [job(None, None)] * 130})
        got = tool.fetch_jobs("tok", "example/widget", 7, fake)
        self.assertEqual(len(got), 130)
        self.assertEqual(fake.assertion, "all")

    def test_whether_the_repository_is_private(self):
        self.assertTrue(tool.fetch_private("tok", "o/r", FakeActions([], {})))
        self.assertFalse(tool.fetch_private(
            "tok", "o/r", FakeActions([], {}, private=False)))
        with self.assertRaises(RuntimeError):
            tool.fetch_private("tok", "o/r",
                               FakeActions([], {}, refuse="repo"))

    def test_a_refusal_is_an_error(self):
        with self.assertRaises(RuntimeError):
            tool.fetch_runs("tok", "o/r", SINCE, UNTIL,
                            FakeActions([], {}, refuse="/runs"))
        with self.assertRaises(RuntimeError):
            tool.fetch_jobs("tok", "o/r", 7,
                            FakeActions([], {}, refuse="/jobs"))


class Main(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.env = {"FORGE_CONFIG": str(EXAMPLE),
                    "FORGE_STATE_DIR": self.dir.name, "HOME": self.dir.name}
        self.out = []

    def write(self):
        root = os.path.join(self.dir.name, "widget")
        os.makedirs(os.path.join(root, "pr-check"))
        os.makedirs(os.path.join(root, "merger"))
        with open(os.path.join(root, "pr-check", "verdicts.log"), "w") as f:
            f.write("\n".join(VERDICTS) + "\n")
        with open(os.path.join(root, "merger", "merger.jsonl"), "w") as f:
            f.write("".join(json.dumps(r) + "\n" for r in RECORDS))

    def main(self, *argv):
        return tool.main(["--since", "2026-10-12T00:00Z", "--until",
                          "2026-10-12T02:00Z"] + list(argv),
                         self.out.append, self.env)

    def test_the_report_with_a_helper(self):
        # agent-forge #703: its runs and slots, and each host apart.
        self.write()
        data = json.loads(EXAMPLE.read_text())
        data["checks"]["helpers"] = {"hosts": {"helper-a": {"slots": 2}}}
        path = os.path.join(self.dir.name, "config.json")
        with open(path, "w") as handle:
            json.dump(data, handle)
        self.env["FORGE_CONFIG"] = path
        with open(os.path.join(self.dir.name, "widget", "pr-check",
                               "verdicts.log"), "a") as handle:
            handle.write("2026-10-12T01:20:00Z VERDICT #9 9999999999: green "
                         "waited=5s ran=720s host=helper-a\n")
        self.assertEqual(self.main("--no-github"), 0)
        text = self.out[0]
        self.assertIn("runs: 5 (main 1, prediction 1, pull request 3)", text)
        self.assertIn("slots busy: 5% of 4 slots (2 on helpers)", text)
        self.assertIn("    helper-a: 1 run, 0 red; 0.2 slot-hours (5% of "
                      "its 2 slots)", text)

    def test_the_report_with_seconds_lost_to_stopped_tops(self):
        # agent-forge #706: the day's total, to compare before and after.
        self.write()
        with open(os.path.join(self.dir.name, "widget", "pr-check",
                               "verdicts.log"), "a") as handle:
            handle.write("2026-10-12T01:30:00Z STOPPED-SPENT #7 6666666666: "
                         "the Merger no longer predicts its tree; stopping "
                         "the run in slot 1 (pid 9), since "
                         "2026-10-12T01:00:00Z; ran=1800s cause=left:#6 "
                         "train=4\n")
        self.assertEqual(self.main("--no-github"), 0)
        self.assertIn("train tops stopped as their trains changed: 1, 0.5 "
                      "slot-hours lost (left 0.5 h)", self.out[0])
        self.assertIn("    2026-10-12: 1 stopped, 1800 s lost", self.out[0])

    def test_no_records_is_2(self):
        self.assertEqual(self.main("--no-github"), 2)
        self.assertIn("NO-RECORDS", self.out[0])

    def test_the_report(self):
        self.write()
        self.assertEqual(self.main("--no-github"), 0)
        text = self.out[0]
        self.assertIn("widget, 2026-10-12T00:00Z to 2026-10-12T02:00Z", text)
        self.assertIn("runs: 4 (main 1, prediction 1, pull request 2)", text)
        self.assertIn("slots busy: 5% of 2 slots", text)
        self.assertIn("merges: 2 (1.0 an hour; 1.5 an hour over the 1.3 h "
                      "the queue held work)", text)
        self.assertIn("hand-backs: conflict 1", text)
        self.assertNotIn("Approval to merge", text)

    def test_nightly_red_hours_from_forge_nightlys_state(self):
        self.write()
        data = json.loads(EXAMPLE.read_text())
        data["router"] = {"owners": {"triage": "LeadDev"}}
        data["nightly"] = {"workflow": "ci.yaml", "job": "build"}
        path = os.path.join(self.dir.name, "config.json")
        with open(path, "w") as handle:
            json.dump(data, handle)
        self.env["FORGE_CONFIG"] = path
        self.main("--no-github", "--json")
        self.assertEqual(json.loads(self.out[-1])["nightly"],
                         {"red_hours": None})
        os.makedirs(os.path.join(self.dir.name, "widget", "nightly"))
        state = os.path.join(self.dir.name, "widget", "nightly",
                             "nightly.json")
        with open(state, "w") as handle:
            json.dump({"newest": "red",
                       "red_since": "2026-10-11T14:30:00Z"}, handle)
        self.main("--no-github", "--json")
        self.assertEqual(json.loads(self.out[-1])["nightly"],
                         {"red_hours": 11.5})
        self.main("--no-github")
        self.assertIn("Nightly\n  red for 11.5 h since the last green one "
                      "ended", self.out[-1])
        with open(state, "w") as handle:
            json.dump({"newest": "green"}, handle)
        self.main("--no-github")
        self.assertIn("Nightly\n  green", self.out[-1])

    def test_no_nightly_without_the_section(self):
        self.write()
        self.main("--no-github", "--json")
        self.assertIsNone(json.loads(self.out[-1])["nightly"])
        self.main("--no-github")
        self.assertNotIn("Nightly", self.out[-1])

    def fake(self):
        runs = [dict(r, created="2026-10-12T00:30:00Z") for r in RUNS]
        return FakeActions(runs, JOBS)

    def test_actions(self):
        self.write()
        self.assertEqual(tool.main(
            ["--since", "2026-10-12T00:00Z", "--until", "2026-10-12T02:00Z",
             "--actions"], self.out.append, self.env, call=self.fake(),
            token="tok"), 0)
        self.assertIn("9 min in 4 jobs of 3 runs", self.out[0])
        self.assertIn("by workflow: ci 9", self.out[0])

    def test_a_public_repository_reports_no_weighted_total(self):
        runs = [dict(r, created="2026-10-12T00:30:00Z") for r in RUNS]
        self.assertEqual(tool.main(
            ["--since", "2026-10-12T00:00Z", "--until", "2026-10-12T02:00Z",
             "--actions", "--json"], self.out.append, self.env,
            call=FakeActions(runs, JOBS, private=False), token="tok"), 0)
        got = json.loads(self.out[0])["actions"]
        self.assertEqual((got["minutes"], got["weighted"]), (9, None))

    def test_actions_needs_no_local_records(self):
        self.assertEqual(tool.main(
            ["--since", "2026-10-12T00:00Z", "--until", "2026-10-12T02:00Z",
             "--actions", "--json"], self.out.append, self.env,
            call=self.fake(), token="tok"), 0)
        self.assertEqual(json.loads(self.out[0])["actions"]["minutes"], 9)

    def test_no_github_leaves_actions_out(self):
        self.write()
        fake = self.fake()
        self.assertEqual(tool.main(
            ["--since", "2026-10-12T00:00Z", "--until", "2026-10-12T02:00Z",
             "--no-github", "--actions"], self.out.append, self.env,
            call=fake, token="tok"), 0)
        self.assertNotIn("Actions", self.out[0])
        self.assertEqual(fake.urls, [])

    def test_without_the_flag_actions_are_not_fetched(self):
        self.write()
        fake = FakeActions([], {})
        self.assertEqual(tool.main(
            ["--since", "2026-10-12T00:00Z", "--until", "2026-10-12T02:00Z",
             "--json"], self.out.append, self.env, call=fake, token="tok"), 0)
        self.assertIsNone(json.loads(self.out[0])["actions"])
        self.assertFalse(any("/actions/" in u for u in fake.urls))

    def test_json_has_the_default_branch_s_cpu(self):
        self.write()
        with open(os.path.join(self.dir.name, "widget", "pr-check",
                               "state.json"), "w") as f:
            json.dump({"results": MainCpu.RESULTS}, f)
        self.assertEqual(self.main("--no-github", "--json"), 0)
        got = json.loads(self.out[0])["check"]["main_cpu"]
        self.assertEqual(got["steps"]["test"]["median"], 200.0)
        self.out.clear()
        self.assertEqual(self.main("--no-github"), 0)
        self.assertIn("default branch's runs, CPU: median 200 s",
                      self.out[0])

    def test_a_train_s_prediction_counts_as_used(self):
        # agent-forge #691, end to end: batches.jsonl and state.json.
        self.write()
        root = os.path.join(self.dir.name, "widget")
        with open(os.path.join(root, "pr-check", "verdicts.log"), "a") as f:
            f.write("2026-10-12T01:20:00Z VERDICT AHEAD #9 5555555555: "
                    "green waited=0s ran=200s\n")
        with open(os.path.join(root, "merger", "batches.jsonl"), "w") as f:
            f.write(json.dumps({"members": [7, 9], "top": "tree9",
                                "green": True, "merged": 2}) + "\n")
        with open(os.path.join(root, "pr-check", "state.json"), "w") as f:
            json.dump({"results": {"5555555555aaaa": {
                "ahead": True, "ok": True, "tree": "tree9", "pr": 9}}}, f)
        self.assertEqual(self.main("--no-github", "--json"), 0)
        got = json.loads(self.out[0])["check"]["predictions"]
        self.assertEqual((got["run"], got["used"]), (2, 1))
        self.out.clear()
        self.assertEqual(self.main("--no-github"), 0)
        self.assertIn("predictions: 2 run, 1 used (by a later head, a batch "
                      "or a train)", self.out[0])

    def test_json(self):
        self.write()
        self.assertEqual(self.main("--no-github", "--json"), 0)
        got = json.loads(self.out[0])
        self.assertEqual(got["queue"]["merged"], [7, 8])
        self.assertEqual(got["queue"]["waiting"], 2)
        self.assertEqual(got["since"], "2026-10-12T00:00Z")


if __name__ == "__main__":
    unittest.main()
