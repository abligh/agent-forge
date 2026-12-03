"""Tests for agent_forge.config."""
import json
import os
import tempfile
import unittest

from agent_forge import config
from tests.helpers import EXAMPLE, done, example


class Find(unittest.TestCase):

    def test_forge_config_names_the_file(self):
        self.assertEqual(config.find({"FORGE_CONFIG": "/a/b.json"}),
                         "/a/b.json")

    def test_project_root_names_the_checkout(self):
        self.assertEqual(config.find({"FORGE_PROJECT_ROOT": "/p"}),
                         "/p/.agent-forge/config.json")

    def test_else_the_git_checkout_around_the_working_directory(self):
        calls = []

        def run(args, cwd=None):
            calls.append((args, cwd))
            return done(args, 0, "/repo\n")
        self.assertEqual(config.find({}, cwd="/repo/sub", run=run),
                         "/repo/.agent-forge/config.json")
        self.assertEqual(calls, [(["git", "rev-parse", "--show-toplevel"],
                                  "/repo/sub")])

    def test_outside_a_checkout_says_so(self):
        with self.assertRaises(config.ConfigError) as caught:
            config.find({}, run=lambda a, cwd=None: done(a, 128))
        self.assertIn("not inside a git checkout", str(caught.exception))


class Check(unittest.TestCase):

    def problems(self, **changes):
        data = example()
        for key, value in changes.items():
            if value is None:
                del data[key]
            else:
                data[key] = value
        return config.check(data)

    def quick_problems(self, checks=None, **merge):
        """config.check with merge.gate_tier "train" and trains that
        merge as one (designs/0055), as checks.quick needs; `checks`
        replaces the checks section, and `merge` keys are set."""
        data = example()
        if checks is not None:
            data["checks"] = checks
        data["merge"]["gate_tier"] = "train"
        data["merge"]["test_ahead"]["train_merge"] = True
        data["merge"].update(merge)
        return config.check(data)

    def test_test_ahead_later_first_is_not_negative(self):
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {"later_first": 1}
        self.assertEqual(config.check(data), [])
        data["merge"]["test_ahead"] = {"later_first": -1}
        self.assertEqual(len(config.check(data)), 1)

    def test_test_ahead_wait_runs_is_at_least_1(self):
        # designs/0035 part 3: forge-merger --batch-report's limit.
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {"wait_runs": 4}
        self.assertEqual(config.check(data), [])
        data["merge"]["test_ahead"]["wait_runs"] = 0
        self.assertEqual(config.check(data), [
            "merge.test_ahead.wait_runs must be at least 1"])
        data["merge"]["test_ahead"]["wait_runs"] = "4"
        self.assertEqual(len(config.check(data)), 1)

    def test_test_ahead_search_cuts_is_1_to_8_and_not_bound_by_batch(self):
        # agent-forge #454: batches 2 x batch 16 fills depth 31, yet a
        # search may still run 3 cut points.
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {
            "depth": 31, "batch": 16, "batches": 2, "search_cuts": 3}
        self.assertEqual(config.check(data), [])
        for bad in (0, 9):
            data["merge"]["test_ahead"]["search_cuts"] = bad
            self.assertEqual(config.check(data), [
                "merge.test_ahead.search_cuts must be at least 1 and at "
                "most 8"])
        data["merge"]["test_ahead"]["search_cuts"] = "3"
        self.assertEqual(len(config.check(data)), 1)

    def test_test_ahead_bypass_search_needs_live_trains_that_merge(self):
        # designs/0060.
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {
            "trains": "live", "train_merge": True, "bypass_search": True}
        self.assertEqual(config.check(data), [])
        data["merge"]["test_ahead"]["train_merge"] = False
        self.assertEqual(config.check(data), [
            "merge.test_ahead.bypass_search needs trains \"live\" and "
            "train_merge: the bypass is a train that merges as one"])
        data["merge"]["test_ahead"].update(train_merge=True,
                                           hand_back_red_suspect=False)
        self.assertEqual(config.check(data), [
            "merge.test_ahead.bypass_search needs hand_back_red_suspect: a "
            "search it ends early hands back the one found red"])
        data["merge"]["test_ahead"] = {"bypass_search": "yes"}
        self.assertEqual(len(config.check(data)), 1)
        data["merge"]["test_ahead"] = {"bypass_search": False,
                                       "trains": "off"}
        self.assertEqual(config.check(data), [])

    def test_test_ahead_urgent_spare_needs_live_trains_and_no_kept_slot(self):
        # designs/0070: until the build check knows a spare top (step 2),
        # nothing may run it in a kept slot or before a waiting head.
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {"urgent_spare": True}
        self.assertEqual(config.check(data), [])
        data["merge"]["test_ahead"].update(trains="off")
        self.assertEqual(config.check(data), [
            "merge.test_ahead.urgent_spare needs trains \"live\": the spare "
            "train rides behind the trains"])
        step_2 = ["merge.test_ahead.urgent_spare needs train_slots 0 and "
                  "later_first below batches until the build check runs a "
                  "spare top only in a free full slot (designs/0070 step 2)"]
        data["merge"]["test_ahead"] = {"urgent_spare": True, "trains": "live",
                                       "train_slots": 1}
        self.assertEqual(config.check(data), step_2)
        data["merge"]["test_ahead"] = {"urgent_spare": True, "later_first": 2}
        self.assertEqual(config.check(data), step_2)
        data["merge"]["test_ahead"]["later_first"] = 1
        self.assertEqual(config.check(data), [])
        data["merge"]["test_ahead"] = {"urgent_spare": "yes"}
        self.assertEqual(len(config.check(data)), 1)
        data["merge"]["test_ahead"] = {"urgent_spare": False,
                                       "train_slots": 1}
        self.assertEqual(config.check(data), [])

    def test_test_ahead_window_needs_a_floor_within_batch_and_live(self):
        # designs/0056 item 4.
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {
            "depth": 7, "batch": 4, "batches": 2, "trains": "live",
            "window": {"floor": 2, "grow": 1, "shrink": 0.5}}
        self.assertEqual(config.check(data), [])
        window = data["merge"]["test_ahead"]["window"]
        window["floor"] = 5
        self.assertEqual(config.check(data), [
            "merge.test_ahead.window.floor must be at least 1 and at most "
            "batch (4)"])
        window.update(floor=1, grow=0, shrink=1)
        self.assertEqual(config.check(data), [
            "merge.test_ahead.window.grow must be at least 1",
            "merge.test_ahead.window.shrink must be above 0 and below 1"])
        data["merge"]["test_ahead"]["window"] = {"grow": 1}
        self.assertEqual(config.check(data), [
            "merge.test_ahead.window.floor is required"])
        data["merge"]["test_ahead"]["window"] = {"floor": 1, "size": 3}
        self.assertEqual(config.check(data), [
            "merge.test_ahead.window: unknown key 'size'"])
        data["merge"]["test_ahead"].update(window={"floor": 1},
                                           trains="dry-run")
        self.assertEqual(config.check(data), [
            "merge.test_ahead.window needs trains \"live\": only live "
            "trains are cut at its length"])

    def test_test_ahead_train_slots_leaves_a_slot_for_the_heads(self):
        data = example()
        data["checks"]["slots"] = 4
        for n in (0, 1, 3):
            data.setdefault("merge", {})["test_ahead"] = {"train_slots": n}
            self.assertEqual(config.check(data), [], n)
        for bad in (-1, 4, 5):
            data["merge"]["test_ahead"] = {"train_slots": bad}
            self.assertEqual(config.check(data), [
                "merge.test_ahead.train_slots must be at least 0 and less "
                "than checks.slots (4)"], bad)
        data["merge"]["test_ahead"] = {"train_slots": "1"}
        self.assertEqual(len(config.check(data)), 1)
        # checks.slots defaults to 2.
        del data["checks"]["slots"]
        data["merge"]["test_ahead"] = {"train_slots": 2}
        self.assertEqual(len(config.check(data)), 1)

    def test_test_ahead_layers_need_own_green_false_needs_stacks(self):
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {
            "layers_need_own_green": False}
        self.assertEqual(config.check(data), [
            "merge.test_ahead.layers_need_own_green false needs stacks: "
            "only a stack's layers board with their base"])
        data["merge"]["test_ahead"]["layers_need_own_green"] = True
        self.assertEqual(config.check(data), [])

    def test_test_ahead_own_green_to_board(self):
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {
            "batch": 2, "trains": "live", "own_green_to_board": False}
        self.assertEqual(config.check(data), [])
        data["merge"]["test_ahead"]["trains"] = "off"
        self.assertEqual(config.check(data), [
            "merge.test_ahead.own_green_to_board false needs trains "
            "\"live\": only a cut train is boarded"])
        data["merge"]["test_ahead"]["own_green_to_board"] = "no"
        self.assertEqual(config.check(data), [
            "merge.test_ahead.own_green_to_board must be true or false"])

    def test_test_ahead_left_top_covers_is_a_boolean(self):
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {"left_top_covers": False}
        self.assertEqual(config.check(data), [])
        data["merge"]["test_ahead"]["left_top_covers"] = "no"
        self.assertEqual(config.check(data), [
            "merge.test_ahead.left_top_covers must be true or false"])

    def test_test_ahead_spare_slots_only_is_a_boolean(self):
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {"spare_slots_only": True}
        self.assertEqual(config.check(data), [])
        data["merge"]["test_ahead"] = {"spare_slots_only": "yes"}
        self.assertEqual(len(config.check(data)), 1)

    def test_unattributed_domain_is_one_domain_or_a_list(self):
        data = example()
        data["identity"]["unattributed_domain"] = ["@a.example", "@b"]
        self.assertEqual(config.check(data), [])
        data["identity"]["unattributed_domain"] = "@a.example"
        self.assertEqual(config.check(data), [])
        for bad in (["a.example"], ["@"], ["@a b"], [3], "nope"):
            data["identity"]["unattributed_domain"] = bad
            self.assertEqual(len(config.check(data)), 1, bad)

    def test_twins_are_session_names(self):
        data = example()
        data["agents"]["LeadDev"]["twins"] = ["WidgetLeadDev2"]
        self.assertEqual(config.check(data), [])
        data["agents"]["LeadDev"]["twins"] = ["", 3]
        self.assertEqual(config.check(data),
                         ["agents.LeadDev.twins must be a list of session "
                          "names"])
        data["agents"]["LeadDev"]["twins"] = "WidgetLeadDev2"
        self.assertEqual(len(config.check(data)), 1)

    def test_areas_and_offer(self):
        data = example()
        data["agents"]["LeadDev"]["areas"] = {"paths": ["build/"],
                                              "labels": ["Area:build"]}
        data["agents"]["UIDev"]["areas"] = {}
        data["agents"]["Helper"]["offer"] = False
        data["agents"]["Helper"]["hand_over"] = False
        self.assertEqual(config.check(data), [])
        data["agents"]["LeadDev"]["areas"] = {"paths": "build/",
                                              "labels": ["", 3],
                                              "owners": []}
        data["agents"]["UIDev"]["areas"] = ["ui/"]
        data["agents"]["Helper"]["offer"] = "no"
        self.assertEqual(config.check(data), [
            "agents.LeadDev.areas.paths must be a list",
            "agents.LeadDev.areas: unknown key 'owners'",
            "agents.LeadDev.areas.labels must be a list of label names",
            "agents.UIDev.areas must be an object",
            "agents.Helper.offer must be true or false"])
        data["agents"]["LeadDev"]["areas"] = {"paths": ["", "x"]}
        data["agents"]["UIDev"]["areas"] = {}
        data["agents"]["Helper"]["offer"] = True
        self.assertEqual(config.check(data), [
            "agents.LeadDev.areas.paths must be a list of path globs"])

    def test_away_names_another_agent_who_is_here(self):
        data = example()
        data["agents"]["UIDev"]["away"] = "LeadDev"
        self.assertEqual(config.check(data), [])
        for other, problem in (
                ("UIDev", "agents.UIDev.away: 'UIDev' is not another agent"),
                ("Nobody", "agents.UIDev.away: 'Nobody' is not another "
                           "agent"),
                ("Merger", "agents.UIDev.away: 'Merger' is not another "
                           "agent")):
            data["agents"]["UIDev"]["away"] = other
            self.assertEqual(config.check(data), [problem])
        data["agents"]["UIDev"]["away"] = "LeadDev"
        data["agents"]["LeadDev"]["away"] = "Helper"
        self.assertIn("agents.UIDev.away: LeadDev is away too; a stand-in "
                      "must be here", config.check(data))

    def test_a_reviewers_stand_in_reviews(self):
        data = example()
        data["agents"]["Reviewer"]["away"] = "LeadDev"
        self.assertEqual(config.check(data),
                         ["agents.Reviewer.away: Reviewer reviews, so her "
                          "stand-in must be a reviewer"])

    def test_no_session_name_belongs_to_two_agents(self):
        data = example()
        data["agents"]["LeadDev"]["twins"] = ["WidgetUIDev"]
        (problem,) = config.check(data)
        self.assertIn("session WidgetUIDev is named more than once "
                      "(LeadDev, UIDev)", problem)

    def test_drop_env_takes_names_and_prefixes(self):
        data = example()
        data["checks"]["drop_env"] = ["A_B", "RECEIVER_*"]
        self.assertEqual(config.check(data), [])
        data["checks"]["drop_env"] = ["*", "A-B", 3, "X*Y"]
        self.assertEqual(len(config.check(data)), 4)

    def test_keep_ignored_takes_plain_paths_inside_the_worktree(self):
        data = example()
        data["checks"]["keep_ignored"] = ["web/dist", "/out/"]
        self.assertEqual(config.check(data), [])
        data["checks"]["keep_ignored"] = ["", "/", "../x", "a/*", 3]
        self.assertEqual(len(config.check(data)), 5)

    def test_host_fault_text_takes_non_empty_strings(self):
        data = example()
        data["checks"]["host_fault_text"] = ["registry returned an error"]
        self.assertEqual(config.check(data), [])
        data["checks"]["host_fault_text"] = ["", "  ", 3, None]
        problems = config.check(data)
        self.assertEqual(len(problems), 4)
        self.assertIn("checks.host_fault_text: '' is not a non-empty "
                      "string", problems)
        data["checks"]["host_fault_text"] = "registry down"
        self.assertEqual(config.check(data),
                         ["checks.host_fault_text must be a list"])

    def test_cache_fault_text_takes_lists_of_non_empty_strings(self):
        data = example()
        data["checks"]["cache_fault_text"] = [["rust-lld: error:",
                                               "undefined symbol"]]
        self.assertEqual(config.check(data), [])
        data["checks"]["cache_fault_text"] = [[], ["", "x"], "x", [3]]
        problems = config.check(data)
        self.assertEqual(len(problems), 4)
        self.assertIn("checks.cache_fault_text: [] is not a list of "
                      "non-empty strings", problems)
        data["checks"]["cache_fault_text"] = "undefined symbol"
        self.assertEqual(config.check(data),
                         ["checks.cache_fault_text must be a list"])

    def test_cache_fault_crash_takes_signals_and_patterns(self):
        data = example()
        data["checks"]["cache_fault_crash"] = {
            "signals": ["SIGSEGV", "SIGBUS"],
            "patterns": [r"FAILED (?P<crate>\S+)/\S+ "
                         r"\(killed by (?P<signal>SIG\w+)\)"]}
        self.assertEqual(config.check(data), [])
        data["checks"]["cache_fault_crash"] = {"signals": ["11"],
                                               "patterns": ["(?P<crate>x)",
                                                            "("],
                                               "match": "x"}
        problems = config.check(data)
        self.assertEqual(len(problems), 4, problems)
        self.assertIn("checks.cache_fault_crash: unknown key 'match'",
                      problems)
        self.assertIn("checks.cache_fault_crash.patterns: '(?P<crate>x)' is "
                      "not a regular expression with groups (?P<crate>...) "
                      "and (?P<signal>...)", problems)
        data["checks"]["cache_fault_crash"] = {}
        self.assertEqual(config.check(data), [
            "checks.cache_fault_crash.signals: None is not a non-empty list "
            "of signal names like \"SIGSEGV\""])
        data["checks"]["cache_fault_crash"] = ["SIGSEGV"]
        self.assertEqual(config.check(data),
                         ["checks.cache_fault_crash must be an object"])

    def test_the_example_is_good(self):
        self.assertEqual(config.check(example()), [])

    def test_required_keys(self):
        self.assertEqual(self.problems(repo=None, owner=None),
                         ["missing 'repo'", "missing 'owner'"])

    def test_a_misspelt_key_is_a_problem_not_ignored(self):
        self.assertEqual(self.problems(default_brnach="main"),
                         ["unknown key 'default_brnach'"])

    def test_comments_are_any_key_starting_with_underscore(self):
        self.assertEqual(self.problems(_note=["anything"]), [])

    def test_types(self):
        self.assertEqual(self.problems(agents=[], host=3),
                         ["'agents' must be an object",
                          "'host' must be a string"])

    def test_project_and_repo_shapes(self):
        self.assertEqual(self.problems(project="Widget App", repo="widget"), [
            "project 'Widget App' must be lower case letters, digits and "
            "hyphens", "repo 'widget' must be owner/name"])

    def test_every_problem_at_once(self):
        data = example()
        data["agents"]["LeadDev"]["app_id"] = "101"
        data["agents"]["LeadDev"]["colour"] = "blue"
        data["agents"]["UIDev"]["kind"] = "lead"
        data["agents"]["UIDev"]["reviews"] = ["web/**"]
        self.assertEqual(config.check(data), [
            "agents.LeadDev.app_id must be an integer or null",
            "agents.LeadDev: unknown key 'colour'",
            "agents.UIDev.kind must be one of developer, reviewer, collaborator",
            "agents.UIDev.reviews: only a reviewer reviews paths"])

    def test_a_collaborator_is_a_kind(self):
        data = example()
        data["agents"]["UIDev"]["kind"] = "collaborator"
        self.assertEqual(config.check(data), [])

    def test_a_bool_is_not_an_id(self):
        data = example()
        data["agents"]["LeadDev"]["app_id"] = True
        self.assertEqual(config.check(data), [
            "agents.LeadDev.app_id must be an integer or null"])

    def test_globs_are_strings(self):
        data = example()
        data["agents"]["Reviewer"]["reviews"] = ["docs/**", ""]
        self.assertEqual(config.check(data), [
            "agents.Reviewer.reviews must be a list of path globs"])

    def test_no_slug_and_no_suffix(self):
        data = example()
        del data["naming"]
        problems = config.check(data)
        self.assertIn("agents.LeadDev: no slug, and no "
                      "naming.app_slug_suffix to make one", problems)
        self.assertIn("machinery.Merger: no slug, and no "
                      "naming.app_slug_suffix to make one", problems)
        self.assertNotIn("agents.Helper: no slug, and no "
                         "naming.app_slug_suffix to make one", problems)

    def test_agent_names(self):
        data = example()
        data["agents"]["ui-dev"] = {"app_id": 1, "installation_id": 2}
        self.assertEqual(config.check(data), [
            "agents.ui-dev: an agent's name is letters and digits, "
            "starting with a letter"])

    def test_at_least_one_agent(self):
        # Without the merge section, whose stall_alert names agents.
        self.assertEqual(self.problems(agents={}, merge={}),
                         ["agents must name at least one agent"])

    def test_an_agent_is_not_also_machinery(self):
        data = example()
        data["machinery"]["LeadDev"] = {"app_id": 1, "installation_id": 2}
        self.assertEqual(config.check(data),
                         ["LeadDev is both an agent and machinery"])

    def test_host_settings_files(self):
        files = [{"from": "/etc/passwd", "to": "../x", "mode": "644"},
                 {"to": "a", "colour": "red"}]
        self.assertEqual(self.problems(host_settings={"files": files}), [
            "host_settings.files[0].from must be a relative path inside its "
            "tree",
            "host_settings.files[0].to must be a relative path inside its "
            "tree",
            'host_settings.files[0].mode must be octal, like "0644"',
            "host_settings.files[1]: unknown key 'colour'",
            "host_settings.files[1]: missing 'from'"])

    def test_queue(self):
        self.assertEqual(self.problems(queue={}), [])
        self.assertEqual(self.problems(queue={
            "queues": {"gate": {"slots": 2, "nice": 10,
                                "timeout_minutes": 90,
                                "keep_worktree": True},
                       "timing": {}},
            "state_dir": "~/q", "retain_days": 3}), [])
        self.assertEqual(self.problems(queue={
            "queues": {"Gate": {}, "gate": {"slots": 0, "nice": 20,
                                            "timeout_minutes": "9",
                                            "colour": "red"},
                       "x": []},
            "state_dir": " ", "retain_days": 0, "size": 1}), [
            "queue: unknown key 'size'",
            "queue.state_dir must not be empty",
            "queue.retain_days must be at least 1",
            "queue.queues.Gate: a queue's name is lower case letters, "
            "digits and hyphens",
            "queue.queues.gate.timeout_minutes must be an integer",
            "queue.queues.gate: unknown key 'colour'",
            "queue.queues.gate.slots must be at least 1",
            "queue.queues.gate.nice must be from 0 to 19",
            "queue.queues.x must be an object"])
        self.assertEqual(self.problems(queue=[]),
                         ["'queue' must be an object"])

    def test_stats_watch(self):
        self.assertEqual(self.problems(stats_watch={"owner": "LeadDev"}), [])
        self.assertEqual(self.problems(stats_watch={
            "owner": "LeadDev", "window_hours": 6, "baseline_days": 7,
            "label": "stats-watch", "remind_hours": 6, "min_samples": 5,
            "as": "Reviewer", "figures": {
                "check_run": {"limit": 12, "ratio": 1.5},
                "check_wait": {"limit": 20, "ratio": 2},
                "pr_turnaround": {"limit": 20, "ratio": 1.5},
                "merge_time": {"limit": 45, "ratio": 2},
                "merge_rate": {"ratio": 2}, "slots_busy": {"limit": 90},
                "main_red": {}}}), [])
        self.assertEqual(self.problems(stats_watch={
            "owner": "Merger", "window_hours": 0, "label": " ",
            "as": "Nobody", "colour": 1, "figures": {
                "check_run": {"limit": 0, "ratio": 1},
                "merge_rate": {"limit": 3, "ratio": True,
                               "owner": "Nobody"},
                "main_red": [], "speed": {}}}), [
            "stats_watch: unknown key 'colour'",
            "stats_watch.owner 'Merger' is not an agent",
            "stats_watch.as 'Nobody' is not an agent or machinery (it "
            "defaults to the Merger)",
            "stats_watch.window_hours must be at least 1",
            "stats_watch.label must not be empty",
            "stats_watch.figures.check_run.limit must be a number above 0",
            "stats_watch.figures.check_run.ratio must be more than 1",
            "stats_watch.figures.merge_rate.ratio must be a number above 0",
            "stats_watch.figures.merge_rate.owner 'Nobody' is not an agent",
            "stats_watch.figures.main_red must be an object",
            "stats_watch.figures.speed: unknown figure (one of check_run, "
            "check_wait, pr_turnaround, merge_time, merge_rate, "
            "slots_busy, main_red, nightly_red_hours, main_cpu, "
            "check_cpu_per_merge, cache_over_limit, hand_backs_per_merge, "
            "prs_per_slot, reviewer_busy, runs_per_merge, "
            "red_train_tops_per_merge, quick_run, quick_run_cpu, "
            "quick_tier_run, quick_tier_cpu)"])
        self.assertEqual(self.problems(stats_watch={}),
                         ["stats_watch: missing 'owner'"])
        self.assertEqual(self.problems(stats_watch=[]),
                         ["'stats_watch' must be an object"])

    def test_stats_watch_short_hours_and_notify(self):
        self.assertEqual(self.problems(stats_watch={
            "owner": "LeadDev", "notify": ["Reviewer", "ops@example.org"],
            "notify_rooms": ["ops@conference.example.org"],
            "figures": {"merge_rate": {"limit": 6, "short_hours": 3}}}), [])
        self.assertEqual(self.problems(stats_watch={
            "owner": "LeadDev", "window_hours": 4,
            "notify": ["Nobody", 3], "notify_rooms": ["ops", "a@b/c"],
            "figures": {"merge_rate": {"short_hours": 4},
                        "check_run": {"short_hours": 1.5},
                        "main_red": {"short_hours": 1}}}), [
            "stats_watch.notify: 'Nobody' is not an agent or an XMPP "
            "address",
            "stats_watch.notify: 3 is not an agent or an XMPP address",
            "stats_watch.notify_rooms: 'ops' is not a room's JID",
            "stats_watch.notify_rooms: 'a@b/c' is not a room's JID",
            "stats_watch.figures.merge_rate.short_hours must be a whole "
            "number of hours from 1 to under window_hours (4)",
            "stats_watch.figures.check_run.short_hours must be a whole "
            "number of hours from 1 to under window_hours (4)",
            "stats_watch.figures.main_red: unknown key 'short_hours'"])

    def test_stats_watch_takes_forge_flows_figures(self):
        self.assertEqual(self.problems(stats_watch={
            "owner": "LeadDev", "figures": {
                "hand_backs_per_merge": {"limit": 1, "ratio": 2},
                "prs_per_slot": {"limit": 2, "ratio": 1.5},
                "reviewer_busy": {"limit": 90}}}), [])
        self.assertEqual(self.problems(stats_watch={
            "owner": "LeadDev", "figures": {
                "reviewer_busy": {"ratio": 2},
                "prs_per_slot": {"limit": 0}}}), [
            "stats_watch.figures.reviewer_busy: unknown key 'ratio'",
            "stats_watch.figures.prs_per_slot.limit must be a number "
            "above 0"])

    def test_stats_watch_main_cpu_takes_a_step(self):
        def problems(rules):
            return self.problems(stats_watch={
                "owner": "LeadDev", "figures": {"main_cpu": rules}})
        self.assertEqual(problems({"step": "test", "ratio": 1.3,
                                   "limit": 3000}), [])
        self.assertEqual(problems({}), [])
        self.assertEqual(problems({"step": ""}), [
            "stats_watch.figures.main_cpu.step must be a step's name"])
        self.assertEqual(problems({"step": 3}), [
            "stats_watch.figures.main_cpu.step must be a step's name"])
        self.assertEqual(self.problems(stats_watch={
            "owner": "LeadDev", "figures": {"check_run": {"step": "x"}}}),
            ["stats_watch.figures.check_run: unknown key 'step'"])

    def test_stats_watch_quick_run_takes_a_part_of_its_step(self):
        # agent-forge #548: a part, as a step's log names it.
        def problems(rules, part_line=r"(?P<part>\w+) (?P<wall>\S+) "
                     r"(?P<cpu>\S+)"):
            extra = {"stats": {"part_line": part_line}} if part_line else {}
            return self.problems(stats_watch={
                "owner": "LeadDev", "figures": {"quick_run_cpu": rules}},
                **extra)
        self.assertEqual(problems({"step": "check", "part": "tests",
                                   "limit": 900}), [])
        at = "stats_watch.figures.quick_run_cpu"
        self.assertEqual(problems({"part": "tests"}),
                         ["%s.part needs %s.step" % (at, at)])
        self.assertEqual(problems({"step": "check", "part": ""}),
                         ["%s.part must be a part's name" % at])
        self.assertEqual(problems({"step": "check", "part": "tests"},
                                  part_line=None),
                         ["%s.part needs stats.part_line" % at])
        self.assertEqual(self.problems(stats_watch={
            "owner": "LeadDev", "figures": {"main_cpu": {
                "step": "x", "part": "y"}}}),
            ["stats_watch.figures.main_cpu: unknown key 'part'"])

    def test_nightly(self):
        data = example()
        data["router"] = {"owners": {"triage": "LeadDev"}}
        data["nightly"] = {"workflow": "ci.yaml", "job": "build-and-test"}
        self.assertEqual(config.check(data), [])
        data["nightly"] = {
            "workflow": "nightly.yml", "job": "build-and-test",
            "owners": {"test-slow": "UIDev", "vet-*": "Helper"},
            "labels": ["bug"], "retry_hours": 3, "escalate_hours": [24, 48],
            "tell_owner": "owner@example.org", "as": "Merger",
            "release_jobs": ["release"], "fixes_named": True,
            "defer_until": False}
        self.assertEqual(config.check(data), [])
        data["nightly"]["stats_figure"] = {}
        data["nightly"].update(
            workflow="ci", owners={"test-slow": "Nobody"}, labels=[""],
            release_jobs=[],
            retry_hours=0, escalate_hours=[48, 24], tell_owner=" ",
            **{"as": "Nobody"})
        self.assertEqual(config.check(data), [
            "nightly: unknown key 'stats_figure'",
            "nightly.workflow must be the workflow's file name, such as "
            "ci.yaml",
            "nightly.owners.test-slow: 'Nobody' is not an agent",
            "nightly.labels must be a list of label names",
            "nightly.release_jobs must be a non-empty list of job names",
            "nightly.retry_hours must be at least 1",
            "nightly.escalate_hours must be one or two whole numbers of "
            "hours, at least 1, rising (the developers, then the owner)",
            "nightly.tell_owner must not be empty",
            "nightly.as 'Nobody' is not an agent or machinery (it "
            "defaults to the Merger)"])
        for jobs in (["release", ""], [3], "release"):
            with self.subTest(jobs=jobs):
                data["nightly"] = {"workflow": "ci.yaml", "job": "j",
                                   "release_jobs": jobs}
                self.assertEqual(len(config.check(data)), 1)
        for key in ("fixes_named", "defer_until"):
            with self.subTest(key=key):
                data["nightly"] = {"workflow": "ci.yaml", "job": "j",
                                   key: "yes"}
                self.assertEqual(len(config.check(data)), 1)
        side = {"jobs": ["build-other"], "inputs": {"other_only": "true"},
                "issues": "^The other build went red", "title": "ci (other)"}
        data["nightly"] = {"workflow": "ci.yaml", "job": "j", "side": side}
        self.assertEqual(config.check(data), [])
        data["nightly"]["side"] = {"jobs": [], "inputs": {"x": True},
                                   "issues": "(", "title": " ", "more": 1}
        self.assertEqual(config.check(data), [
            "nightly.side.more is not a key",
            "nightly.side.jobs must be a non-empty list of job names",
            "nightly.side.inputs must be a non-empty object of the "
            "workflow's inputs, each a string",
            "nightly.side.title must be a non-empty string",
            "nightly.side.issues is not a pattern: missing ), unterminated "
            "subpattern at position 0"])
        for hours in ([], [1, 2, 3], [0], [24, 24], [True]):
            with self.subTest(hours=hours):
                data["nightly"] = {"workflow": "ci.yaml", "job": "j",
                                   "escalate_hours": hours}
                self.assertEqual(len(config.check(data)), 1)

    def test_nightly_lead_step_issues_and_announce(self):
        # designs/0051.
        data = example()
        data["router"] = {"owners": {"triage": "LeadDev"},
                          "red_first": {"everyone": True}}
        data["nightly"] = {"workflow": "ci.yaml", "job": "build-and-test",
                           "lead": "LeadDev", "step_issues": True,
                           "announce": "ops@conference.example.org"}
        self.assertEqual(config.check(data), [])
        data["nightly"] = {"workflow": "ci.yaml", "job": "build-and-test",
                           "lead": "Nobody", "announce": " ",
                           "step_issues": "yes"}
        data["router"]["red_first"] = {"everyone": 1}
        self.assertEqual(config.check(data), [
            "router.red_first.everyone must be true or false",
            "nightly.step_issues must be true or false",
            "nightly.lead 'Nobody' is not an agent",
            "nightly.announce must not be empty"])
        data["nightly"] = {"workflow": "ci.yaml", "job": "build-and-test",
                           "step_issues": True}
        data["router"]["red_first"] = {}
        self.assertEqual(config.check(data), [
            "nightly.step_issues needs nightly.lead"])
        data["nightly"] = {"workflow": "ci.yaml", "job": "build-and-test"}
        data["router"]["red_first"] = {"everyone": True}
        self.assertEqual(config.check(data), [
            "router.red_first.everyone needs nightly.step_issues"])

    def test_review_waiting_heads_needs_max_wait(self):
        self.assertEqual(self.problems(
            router={"review_waiting_heads": True}),
            ["router.review_waiting_heads needs checks.max_wait_minutes"])
        self.assertEqual(self.problems(
            router={"review_waiting_heads": "yes"}),
            ["router.review_waiting_heads must be true or false"])

    def test_nightly_needs_its_workflow_job_and_triage(self):
        self.assertEqual(self.problems(nightly={"job": " "}), [
            "nightly: missing 'workflow'",
            "nightly.job must not be empty",
            "nightly needs router.owners.triage: a failed step that "
            "`owners` doesn't name is hers"])
        self.assertEqual(self.problems(nightly=[]),
                         ["'nightly' must be an object"])

    def test_stats_watch_files_as_the_merger_by_default(self):
        data = example()
        data["stats_watch"] = {"owner": "LeadDev"}
        data["merge"]["merger"] = "Other"
        data["machinery"]["Other"] = {"app_id": 1, "installation_id": 2}
        self.assertEqual(config.check(data), [])
        del data["machinery"]["Other"]
        self.assertIn("stats_watch.as 'Other' is not an agent or machinery "
                      "(it defaults to the Merger)", config.check(data))

    def test_memory(self):
        self.assertEqual(self.problems(memory={
            "dir": "", "git_dir": 3, "labels": ["bug", ""], "limit": 0,
            "colour": "red"}), [
            "memory.git_dir must be a string",
            "memory: unknown key 'colour'",
            "memory: missing 'remote'",
            "memory.dir must not be empty",
            "memory.labels must be a list of label names",
            "memory.limit must be at least 1"])
        self.assertEqual(self.problems(memory=[]),
                         ["'memory' must be an object"])
        self.assertEqual(self.problems(memory={
            "dir": "~/m", "remote": "git@example.org:o/m.git",
            "ssh_key": "~/.ssh/m", "branch": "main", "labels": ["bug"],
            "limit": 25000, "long_line": 200}), [])

    def test_merge(self):
        self.assertEqual(self.problems(merge={
            "merger": "Nobody", "gate": [["ok"], [], "x", [1]],
            "stall_minutes": "30"}), [
            "merge.stall_minutes must be an integer",
            "merge.gate[1] must be a non-empty list of strings",
            "merge.gate[2] must be a non-empty list of strings",
            "merge.gate[3] must be a non-empty list of strings",
            "merge.merger 'Nobody' is not in machinery"])

    def test_merge_stall_alert(self):
        self.assertEqual(self.problems(merge={"stall_alert": {
            "tell": ["Reviewer", "Merger", 3], "retell_minutes": 0,
            "owner_after_minutes": "120", "title": " ",
            "labels": ["bug", ""], "colour": "red", "_note": "a comment"}}), [
            "merge.stall_alert.owner_after_minutes must be an integer",
            "merge.stall_alert: unknown key 'colour'",
            "merge.stall_alert.tell: 'Merger' is not an agent",
            "merge.stall_alert.tell: 3 is not an agent",
            "merge.stall_alert.retell_minutes must be at least 1",
            "merge.stall_alert.title must not be empty",
            "merge.stall_alert.labels must be a list of label names"])
        self.assertEqual(self.problems(merge={"stall_alert": []}),
                         ["merge.stall_alert must be an object"])
        self.assertEqual(self.problems(merge={"stall_alert": {
            "tell": "Reviewer", "labels": "bug"}}), [
            "merge.stall_alert.tell must be a list",
            "merge.stall_alert.labels must be a list"])
        self.assertEqual(self.problems(merge={"stall_alert": {}}), [])

    def test_merge_settings_of_design_0026(self):
        self.assertEqual(self.problems(merge={
            "resolve": [{"paths": ["data/table.tsv"],
                         "command": ["tools/gen-table"],
                         "check": ["tools/gen-table", "--check"]}],
            "hold_labels": ["Hold"], "blocked_by": "everywhere",
            "said_since": {"author": True, "approvals": True,
                           "quiet": ["Helper", "Merger"]},
            "update_once": True, "ci_never_started": 20,
            "queued_stall_minutes": 90, "read_as": "Helper"}), [])
        self.assertEqual(self.problems(merge={
            "resolve": [{"paths": [], "command": ["x"]},
                        {"paths": ["a"], "command": ["x"], "check": ["y"],
                         "extra": 1}, "x"],
            "hold_labels": ["ok", ""], "blocked_by": "comments",
            "said_since": {"author": "yes", "quiet": ["Nobody", 3],
                           "other": 1},
            "update_once": "yes", "ci_never_started": 0,
            "queued_stall_minutes": 0, "read_as": "Nobody"}), [
            "merge.update_once must be true or false",
            "merge.resolve[0].paths must be a non-empty list of strings",
            "merge.resolve[0]: missing 'check'",
            "merge.resolve[1]: unknown key 'extra'",
            "merge.resolve[2] must be an object",
            "merge.hold_labels must be a list of label names",
            "merge.blocked_by must be one of body, everywhere",
            "merge.said_since.author must be true or false",
            "merge.said_since: unknown key 'other'",
            "merge.said_since.quiet: 'Nobody' is not an agent or machinery",
            "merge.said_since.quiet: 3 is not an agent or machinery",
            "merge.ci_never_started must be at least 1",
            "merge.queued_stall_minutes must be at least 1",
            "merge.read_as 'Nobody' is not an agent or machinery"])

    def test_merge_stall_run_factor(self):
        self.assertEqual(self.problems(merge={"stall_run_factor": 1.5}), [])
        self.assertEqual(self.problems(merge={"stall_run_factor": 0}), [])
        self.assertEqual(self.problems(merge={"stall_run_factor": -1}),
                         ["merge.stall_run_factor must be 0 or more"])
        self.assertEqual(len(self.problems(merge={
            "stall_run_factor": "x"})), 1)

    def test_merge_resolve_union_of_design_0046(self):
        self.assertEqual(self.problems(merge={"resolve": {
            "union": ["CHANGELOG.md", "docs/*.md"],
            "regenerate": [{"paths": ["data/table.tsv"],
                            "command": ["tools/gen-table"],
                            "check": ["tools/gen-table", "--check"]}]}}), [])
        self.assertEqual(self.problems(merge={"resolve": {"union": []}}), [])
        self.assertEqual(self.problems(merge={"resolve": {
            "union": ["ok", ""], "regenerate": [{"paths": ["a"]}],
            "other": 1}}), [
            "merge.resolve: unknown key 'other'",
            "merge.resolve.union must be a list of path globs",
            "merge.resolve.regenerate[0]: missing 'command'",
            "merge.resolve.regenerate[0]: missing 'check'"])
        self.assertEqual(self.problems(merge={"resolve": {"union": "x"}}),
                         ["merge.resolve.union must be a list"])
        self.assertEqual(self.problems(merge={"resolve": "x"}),
                         ["merge.resolve must be a list or an object"])

    def test_merge_stacks(self):
        self.assertEqual(self.problems(merge={"stacks": {}}), [])
        self.assertEqual(self.problems(merge={"stacks": {"max_run": 3}}), [])
        self.assertEqual(self.problems(merge={"stacks": {
            "max_run": -1, "depth": 2}}), [
            "merge.stacks: unknown key 'depth'",
            "merge.stacks.max_run must be at least 0"])
        self.assertEqual(self.problems(merge={"stacks": {"max_run": True}}),
                         ["merge.stacks.max_run must be an integer"])
        self.assertEqual(self.problems(merge={"stacks": True}),
                         ["merge.stacks must be an object"])

    def test_merge_stacks_predict_restacked(self):
        # designs/0042: it changes only the predictions.
        self.assertEqual(self.problems(merge={"stacks": {
            "predict_restacked": True}, "test_ahead": {}}), [])
        self.assertEqual(self.problems(merge={"stacks": {
            "predict_restacked": False}}), [])
        self.assertEqual(self.problems(merge={"stacks": {
            "predict_restacked": True}}),
            ["merge.stacks.predict_restacked needs merge.test_ahead"])
        self.assertEqual(self.problems(merge={"stacks": {
            "predict_restacked": "yes"}, "test_ahead": {}}),
            ["merge.stacks.predict_restacked must be true or false"])

    def test_merge_stacks_wait_hours(self):
        for hours in (1, 72, 168):
            self.assertEqual(self.problems(merge={"stacks": {
                "wait_hours": hours}}), [])
        for hours in (0, 169):
            self.assertEqual(self.problems(merge={"stacks": {
                "wait_hours": hours}}),
                ["merge.stacks.wait_hours must be 1 to 168"])
        self.assertEqual(self.problems(merge={"stacks": {
            "wait_hours": "72"}}),
            ["merge.stacks.wait_hours must be an integer"])

    def test_merge_test_ahead(self):
        self.assertEqual(self.problems(merge={"test_ahead": {
            "depth": -1, "max_age_hours": 0, "width": 2,
            "_note": "a comment"}}), [
            "merge.test_ahead: unknown key 'width'",
            "merge.test_ahead.depth must be at least 0",
            "merge.test_ahead.max_age_hours must be at least 1"])
        self.assertEqual(self.problems(merge={"test_ahead": {
            "depth": "3", "max_age_hours": True}}), [
            "merge.test_ahead.depth must be an integer",
            "merge.test_ahead.max_age_hours must be an integer"])
        self.assertEqual(self.problems(merge={"test_ahead": 3}),
                         ["merge.test_ahead must be an object or true or "
                          "false"])
        self.assertEqual(self.problems(merge={"test_ahead": False}), [])
        self.assertEqual(self.problems(merge={"test_ahead": True}), [])
        self.assertEqual(self.problems(merge={"test_ahead": True},
                                       checks=None),
                         ["merge.test_ahead needs checks: the build check "
                          "runs the predictions"])
        self.assertEqual(self.problems(merge={"test_ahead": {}}), [])
        self.assertEqual(self.problems(merge={"test_ahead": {"depth": 0}}),
                         [])

    def test_merge_test_ahead_batches(self):
        self.assertEqual(self.problems(merge={"test_ahead": {
            "depth": 15, "batch": 8, "batches": 2}}), [])
        self.assertEqual(self.problems(merge={"test_ahead": {
            "depth": 7, "batch": 8, "batches": 2}}), [
            "merge.test_ahead.batches x batch must be at most depth + 1 (8)"])
        self.assertEqual(self.problems(merge={"test_ahead": {
            "batches": 2}}), [])   # designs/0050: batch defaults to 4
        self.assertEqual(self.problems(merge={"test_ahead": {
            "batch": 1, "batches": 2}}), [
            "merge.test_ahead.batches above 1 needs batch above 1"])
        self.assertEqual(self.problems(merge={"test_ahead": {
            "batches": 0}}), ["merge.test_ahead.batches must be at least 1"])
        self.assertEqual(self.problems(merge={"test_ahead": {
            "batches": True}}),
            ["merge.test_ahead.batches must be an integer"])

    def test_merge_designs_0044(self):
        # Rules 1 to 4 are switches, on unless set to false.
        self.assertEqual(self.problems(merge={
            "hand_back_once_per_head": False,
            "right_of_way": {"while_eligible": False},
            "test_ahead": {"fixed_order": False,
                           "hand_back_red_suspect": False}}), [])
        self.assertEqual(self.problems(merge={
            "hand_back_once_per_head": 1,
            "right_of_way": {"while_eligible": "no"},
            "test_ahead": {"fixed_order": 0}}), [
            "merge.hand_back_once_per_head must be true or false",
            "merge.test_ahead.fixed_order must be true or false",
            "merge.right_of_way.while_eligible must be true or false"])

    def test_merge_test_ahead_unstable(self):
        # designs/0044, rule 5.
        ahead = {"depth": 7, "batch": 4, "batches": 2}
        self.assertEqual(self.problems(merge={"test_ahead": dict(
            ahead, unstable_after_recuts=6)}), [])
        self.assertEqual(self.problems(merge={"test_ahead": dict(
            ahead, unstable_after_recuts=6, batches_when_unstable=2)}), [])
        self.assertEqual(self.problems(merge={"test_ahead": dict(
            ahead, unstable_after_recuts=0, batches_when_unstable=3)}), [
            "merge.test_ahead.unstable_after_recuts must be at least 1",
            "merge.test_ahead.batches_when_unstable must be at least 1 and "
            "at most batches (2)"])
        self.assertEqual(self.problems(merge={"test_ahead": dict(
            ahead, batches_when_unstable=1)}), [
            "merge.test_ahead.batches_when_unstable needs "
            "unstable_after_recuts"])

    def test_merge_test_ahead_trains(self):
        # designs/0047.
        ahead = {"depth": 7, "batch": 4, "batches": 2}
        for mode in ("dry-run", "live"):
            self.assertEqual(self.problems(merge={"test_ahead": dict(
                ahead, trains=mode)}), [])
        self.assertEqual(self.problems(merge={"test_ahead": dict(
            ahead, trains="live", trains_within="clean")}), [])
        self.assertEqual(self.problems(merge={"test_ahead": dict(
            ahead, trains="on", trains_within="any")}), [
            "merge.test_ahead.trains must be one of dry-run, live, off",
            "merge.test_ahead.trains_within must be one of files, clean"])
        self.assertEqual(self.problems(merge={"test_ahead": {
            "trains": "live", "batch": 1, "fixed_order": False}}), [
            "merge.test_ahead.trains needs batch above 1",
            "merge.test_ahead.trains keeps a train's order, so fixed_order "
            "must not be false"])
        # designs/0050: trains are the default, and "off" turns them off.
        self.assertEqual(self.problems(merge={"test_ahead": dict(
            ahead, trains_within="files")}), [])
        self.assertEqual(self.problems(merge={"test_ahead": dict(
            ahead, trains="off")}), [])
        self.assertEqual(self.problems(merge={"test_ahead": dict(
            ahead, trains="off", trains_within="files")}), [
            "merge.test_ahead.trains_within needs trains"])
        self.assertEqual(self.problems(merge={"test_ahead": dict(
            ahead, trains=1)}), [
            "merge.test_ahead.trains must be a string"])

    def test_merge_test_ahead_batch(self):
        self.assertEqual(self.problems(merge={"test_ahead": {"batch": 4}}),
                         [])
        self.assertEqual(self.problems(merge={"test_ahead": {
            "depth": 1, "batch": 2}}), [])
        self.assertEqual(self.problems(merge={"test_ahead": {
            "depth": 3, "batch": 5}}), [
            "merge.test_ahead.batch must be at least 1 and at most "
            "depth + 1 (4)"])
        self.assertEqual(self.problems(merge={"test_ahead": {
            "depth": 1, "batch": 0}}), [
            "merge.test_ahead.batch must be at least 1 and at most "
            "depth + 1 (2)"])
        self.assertEqual(self.problems(merge={"test_ahead": {
            "batch": "2"}}), ["merge.test_ahead.batch must be an integer"])

    def test_merge_test_ahead_stacks(self):
        # designs/0035: a layer joins its base's batch.
        self.assertEqual(self.problems(merge={"stacks": {}, "test_ahead": {
            "batch": 2, "stacks": True}}), [])
        need = ["merge.test_ahead.stacks needs merge.stacks and "
                "merge.test_ahead.batch above 1"]
        self.assertEqual(self.problems(merge={"test_ahead": {
            "batch": 2, "stacks": True}}), need)
        self.assertEqual(self.problems(merge={"stacks": {}, "test_ahead": {
            "batch": 1, "stacks": True}}), need)
        self.assertEqual(self.problems(merge={"stacks": {}, "test_ahead": {
            "batch": 2, "stacks": "yes"}}),
            ["merge.test_ahead.stacks must be true or false"])

    def test_merge_yield_after_hand_back(self):
        self.assertEqual(self.problems(merge={"yield_after_hand_back": 2,
                                              "yield_cap": 4}), [])
        self.assertEqual(self.problems(merge={"yield_after_hand_back": 0}),
                         ["merge.yield_after_hand_back must be at least 1"])
        self.assertEqual(self.problems(merge={"yield_after_hand_back": "2"}),
                         ["merge.yield_after_hand_back must be an integer"])
        self.assertEqual(self.problems(merge={"yield_after_hand_back": 1,
                                              "yield_cap": 0}),
                         ["merge.yield_cap must be at least 1"])
        self.assertEqual(self.problems(merge={"yield_cap": 2}),
                         ["merge.yield_cap needs "
                          "merge.yield_after_hand_back"])

    def test_merge_resolve_slots(self):
        self.assertEqual(self.problems(merge={"resolve_slots": 0}), [])
        self.assertEqual(self.problems(merge={"resolve_slots": 3}), [])
        self.assertEqual(self.problems(merge={"resolve_slots": -1}),
                         ["merge.resolve_slots must be at least 0"])
        self.assertEqual(self.problems(merge={"resolve_slots": "2"}),
                         ["merge.resolve_slots must be an integer"])

    def test_merge_resolve_slot_on(self):
        for on in ("hand-back", "push"):
            self.assertEqual(self.problems(merge={
                "resolve_slots": 2, "resolve_slot_on": on}), [])
        self.assertEqual(self.problems(merge={
            "resolve_slots": 2, "resolve_slot_on": "never"}),
            ['merge.resolve_slot_on must be "hand-back" or "push"'])
        self.assertEqual(self.problems(merge={"resolve_slot_on": "push"}),
                         ["merge.resolve_slot_on needs merge.resolve_slots"])

    def test_merge_resolve_slot_minutes(self):
        self.assertEqual(self.problems(merge={
            "resolve_slots": 2, "resolve_slot_minutes": 45}), [])
        self.assertEqual(self.problems(merge={
            "resolve_slots": 2, "resolve_slot_minutes": 0}),
            ["merge.resolve_slot_minutes must be above 0"])
        self.assertEqual(self.problems(merge={"resolve_slot_minutes": 45}),
                         ["merge.resolve_slot_minutes needs "
                          "merge.resolve_slots"])

    def test_merge_right_of_way(self):
        self.assertEqual(self.problems(merge={
            "yield_ignores_conflicts": True,
            "right_of_way": {"after_conflicts": 2, "minutes": 60}}), [])
        self.assertEqual(self.problems(merge={"right_of_way": {}}), [])
        self.assertEqual(self.problems(merge={"right_of_way": {
            "after_conflicts": 0, "minutes": "60", "width": 1}}), [
            "merge.right_of_way.minutes must be an integer",
            "merge.right_of_way: unknown key 'width'",
            "merge.right_of_way.after_conflicts must be at least 1"])
        self.assertEqual(self.problems(merge={"right_of_way": 2}),
                         ["merge.right_of_way must be an object"])
        self.assertEqual(self.problems(merge={"code_owners": True}), [])
        self.assertEqual(self.problems(merge={"code_owners": "yes"}),
                         ["merge.code_owners must be true or false"])
        self.assertEqual(self.problems(merge={"yield_ignores_conflicts": 1}),
                         ["merge.yield_ignores_conflicts must be true or false"])

    def test_merge_area_reviewers(self):
        # designs/0058.
        for value in (True, False, {}, {"ignore": [".agent-forge/**"]},
                      {"tell": False}, {"tell": True}):
            self.assertEqual(self.problems(merge={"area_reviewers": value}),
                             [], value)
        self.assertEqual(self.problems(merge={"area_reviewers": "yes"}), [
            "merge.area_reviewers must be true or false or an object"])
        self.assertEqual(self.problems(merge={"area_reviewers": {
            "ignore": ["", 3], "tell": True, "wake": 1}}), [
            "merge.area_reviewers: unknown key 'wake'",
            "merge.area_reviewers.ignore must be a list of path globs"])
        self.assertTrue(self.problems(merge={"area_reviewers": {
            "tell": "yes"}}))
        data = example()
        for entry in data["agents"].values():
            entry.pop("reviews", None)
        data["merge"] = {"area_reviewers": True}
        self.assertEqual(config.check(data), [
            "merge.area_reviewers needs a reviewer with reviews"])
        data["merge"] = {"area_reviewers": False}
        self.assertEqual(config.check(data), [])

    def test_merge_area_reviewers_general(self):
        # agent-forge #573: the example's reviewers all have reviews.
        self.assertEqual(self.problems(merge={"area_reviewers": {
            "general": True}}), [
            "merge.area_reviewers.general needs a reviewer without reviews"])
        self.assertEqual(self.problems(merge={"area_reviewers": {
            "general": False}}), [])
        self.assertTrue(self.problems(merge={"area_reviewers": {
            "general": "yes"}}))
        data = example()
        data["agents"]["Generalist"] = {"app_id": 106, "installation_id": 206,
                                        "kind": "reviewer"}
        data["merge"] = {"area_reviewers": {"general": True}}
        self.assertEqual(config.check(data), [])

    def test_merge_resolve_board_unreviewed(self):
        # designs/0056 item 3: only with live trains merged as one.
        data = example()
        data.setdefault("merge", {})["test_ahead"] = {
            "depth": 7, "batch": 4, "batches": 2, "trains": "live",
            "train_merge": True}
        data["merge"]["resolve"] = {"board_unreviewed": True}
        self.assertEqual(config.check(data), [])
        data["merge"]["resolve"] = {"board_unreviewed": False}
        self.assertEqual(config.check(data), [])
        data["merge"]["resolve"] = {"board_unreviewed": "yes"}
        self.assertEqual(config.check(data), [
            "merge.resolve.board_unreviewed must be true or false"])
        data["merge"]["resolve"] = {"board_unreviewed": True}
        data["merge"]["test_ahead"]["train_merge"] = False
        problem = ("merge.resolve.board_unreviewed needs merge.test_ahead "
                   "with trains \"live\" and train_merge: an unreviewed "
                   "resolution boards only as a train's last member")
        self.assertEqual(config.check(data), [problem])
        data["merge"]["test_ahead"] = False
        self.assertEqual(config.check(data), [problem])

    def test_merge_age_first(self):
        self.assertEqual(self.problems(merge={
            "age_first": {"after_minutes": 90}}), [])
        self.assertEqual(self.problems(merge={"age_first": {}}), [])
        self.assertEqual(self.problems(merge={"age_first": {
            "after_minutes": 0, "width": 1}}), [
            "merge.age_first: unknown key 'width'",
            "merge.age_first.after_minutes must be at least 1"])
        self.assertEqual(self.problems(merge={"age_first": 90}),
                         ["merge.age_first must be an object"])

    def test_merge_hold_conflicting(self):
        self.assertEqual(self.problems(merge={"hold_conflicting": True}), [])
        self.assertEqual(self.problems(merge={"hold_conflicting": "yes"}),
                         ["merge.hold_conflicting must be true or false"])

    def test_test_ahead_contradicts_merger_first_false(self):
        data = example()
        data["checks"]["merger_first"] = False
        self.assertEqual(config.check(data), [
            "merge.test_ahead puts the Merger's pull request first, so "
            "checks.merger_first must not be false"])
        del data["checks"]["merger_first"]
        self.assertEqual(config.check(data), [])
        del data["merge"]["test_ahead"]
        data["checks"]["merger_first"] = False
        self.assertEqual(config.check(data), [])

    def test_checks(self):
        self.assertEqual(self.problems(checks={
            "poster": "Nobody", "slots": 0, "memory_max": 16,
            "steps": [{"name": "a", "run": ["make"]}, {"run": []},
                      {"name": "b", "run": ["x"], "when": "y"}],
            "caches": {"CARGO_TARGET_DIR": "../up"}, "merger_first": 1}), [
            "checks.memory_max must be a string or null",
            "checks.merger_first must be true or false",
            "checks.slots must be at least 1",
            "checks.steps[1]: missing 'name'",
            "checks.steps[1].run must be a non-empty list of strings",
            "checks.steps[2]: unknown key 'when'",
            "checks.caches must map variables to directory names",
            "checks.poster 'Nobody' is no App in the configuration"])

    def test_depends(self):
        # designs/0005.
        self.assertEqual(self.problems(checks={
            "depends": True, "depends_minutes": 30, "tracer": "strace",
            "steps": [{"name": "a", "run": ["make"], "always": True}]}), [])
        self.assertEqual(self.problems(checks={
            "depends": "yes", "depends_minutes": 0, "tracer": "ptrace",
            "steps": [{"name": "a", "run": ["make"], "always": 1}]}), [
            "checks.depends must be true or false",
            "checks.depends_minutes must be at least 1",
            "checks.tracer must be one of preload, strace",
            "checks.steps[0].always must be true or false"])

    def test_cpu_weight(self):
        for weight in (0, 1, 1000, 10000):
            self.assertEqual(self.problems(checks={"cpu_weight": weight}),
                             [], weight)
        for weight in (-1, 10001):
            self.assertEqual(self.problems(checks={"cpu_weight": weight}),
                             ["checks.cpu_weight must be 0 (none) or 1 to "
                              "10000"])
        self.assertEqual(self.problems(checks={"cpu_weight": "high"}),
                         ["checks.cpu_weight must be an integer"])

    def test_cpu_share_and_side_by_side(self):
        # designs/0029.
        steps = [{"name": "a", "run": ["a"], "light": True},
                 {"name": "b", "run": ["b"], "after": ["a"],
                  "caches": {"CARGO_TARGET_DIR": "cargo-wasm"}},
                 {"name": "c", "run": ["c"], "alone": True, "after": ["b"]},
                 {"name": "d", "run": ["d"], "alone": True, "after": ["c"]}]
        self.assertEqual(self.problems(checks={
            "cpu_share": "step", "side_by_side": {"max_steps": 3},
            "steps": steps}), [])
        self.assertEqual(self.problems(checks={
            "cpu_share": "run", "side_by_side": {}}), [])
        self.assertEqual(self.problems(checks={
            "cpu_share": "head", "side_by_side": {"max_steps": 0,
                                                  "steps": 2}}), [
            "checks.cpu_share must be one of run, step",
            "checks.side_by_side: unknown key 'steps'",
            "checks.side_by_side.max_steps must be at least 1"])
        self.assertEqual(self.problems(checks={"steps": [
            {"name": "a", "run": ["a"], "after": "b", "light": 1,
             "caches": {"X": "a/b"}}]}), [
            "checks.steps[0].after must be a list",
            "checks.steps[0].light must be true or false",
            "checks.steps[0].caches must map variables to directory names"])

    def test_after(self):
        def steps(*entries):
            return {"steps": [dict({"run": ["x"]}, **e) for e in entries]}
        self.assertEqual(self.problems(checks=steps(
            {"name": "a", "after": ["nobody", "a"]})), [
            "checks.steps[0].after: 'nobody' is not a step's name",
            "checks.steps[0].after: a step can't wait for itself"])
        self.assertEqual(self.problems(checks=steps(
            {"name": "a", "alone": True},
            {"name": "b", "after": ["a"]})), [
            "checks.steps[1].after: 'a' is alone, so it runs after every "
            "step that isn't; 'b' would wait for ever"])
        self.assertEqual(self.problems(checks=steps(
            {"name": "a", "alone": True, "after": ["b"]},
            {"name": "b", "alone": True})), [
            "checks.steps[0].after: 'b' is alone and comes later, and "
            "alone steps run in the configured order"])
        self.assertEqual(self.problems(checks=steps(
            {"name": "a", "after": ["c"]}, {"name": "b", "after": ["a"]},
            {"name": "c", "after": ["b"]})), [
            "checks.steps: `after` makes a cycle: a -> c -> b -> a"])

    def test_warm(self):
        self.assertEqual(self.problems(checks={
            "warm": {"paths": ["Cargo.lock"], "minutes": 30}}), [])
        self.assertEqual(self.problems(checks={
            "warm": {"paths": ["Cargo.lock"]}}), [])
        self.assertEqual(self.problems(checks={
            "warm": {"paths": [], "minutes": 0, "slots": 1}}), [
            "checks.warm: unknown key 'slots'",
            "checks.warm.paths must be a non-empty list of globs",
            "checks.warm.minutes must be at least 1"])
        self.assertEqual(self.problems(checks={"warm": ["Cargo.lock"]}), [
            "checks.warm must be an object"])

    def test_fast_lane(self):
        # designs/0006.
        self.assertEqual(self.problems(checks={
            "depends": True, "fast_lane": {"max_seconds": 60}}), [])
        self.assertEqual(self.problems(checks={
            "depends": True, "fast_lane": {}}), [])
        self.assertEqual(self.problems(checks={
            "depends": True,
            "fast_lane": {"max_seconds": 0, "slots": 2}}), [
            "checks.fast_lane: unknown key 'slots'",
            "checks.fast_lane.max_seconds must be at least 1"])
        self.assertEqual(self.problems(checks={
            "depends": True, "fast_lane": {"max_seconds": True}}), [
            "checks.fast_lane.max_seconds must be an integer"])
        self.assertEqual(self.problems(checks={"fast_lane": 60}), [
            "checks.fast_lane must be an object"])

    def test_quick(self):
        # designs/0055.
        steps = [{"name": "build", "run": ["make"], "tier": "head"},
                 {"name": "test", "run": ["make", "test"], "tier": "train"},
                 {"name": "lint", "run": ["make", "lint"], "tier": "both"},
                 {"name": "docs", "run": ["make", "docs"]}]
        self.assertEqual(self.quick_problems({
            "steps": steps, "quick": {}}), [])
        self.assertEqual(self.quick_problems({
            "steps": steps, "quick": {"context": "ci/quick", "slots": 2}}),
            [])
        self.assertEqual(self.quick_problems({
            "quick": {"slots": 0, "lanes": 1}}), [
            "checks.quick: unknown key 'lanes'",
            "checks.quick.slots must be at least 1"])
        self.assertEqual(self.quick_problems({
            "quick": {"context": "vm/build-and-test"},
            "context": "vm/build-and-test"}), [
            "checks.quick.context 'vm/build-and-test' is another check's "
            "context"])
        self.assertEqual(self.quick_problems({"quick": {"context": " "}}), [
            "checks.quick.context must not be empty"])
        # designs/0069.
        self.assertEqual(self.quick_problems({
            "steps": steps, "quick": {"stop_on_red": True}}), [])
        self.assertEqual(self.quick_problems({
            "quick": {"stop_on_red": "yes"}}), [
            "checks.quick.stop_on_red must be true or false"])
        self.assertEqual(self.problems(checks={"quick": 1}), [
            "checks.quick must be an object"])

    def test_quick_needs_test_ahead(self):
        # A head gets no full run of its own: only predictions run it.
        data = example()
        data["checks"]["quick"] = {}
        data.setdefault("merge", {})["test_ahead"] = False
        data["merge"]["gate_tier"] = "train"
        self.assertEqual(config.check(data), [
            "merge.gate_tier \"train\" needs merge.test_ahead: only a "
            "train merges",
            "checks.quick needs merge.test_ahead: with it a head gets no "
            "full run of its own, so only the Merger's predictions run "
            "the full check"])

    def test_quick_with_only_train_steps_runs_nothing(self):
        self.assertEqual(self.quick_problems({"quick": {}, "steps": [
            {"name": "test", "run": ["make"], "tier": "train"}]}), [
            "checks.quick: every step's tier is \"train\", so a quick run "
            "would run nothing"])

    def test_step_tiers(self):
        self.assertEqual(self.problems(checks={"steps": [
            {"name": "a", "run": ["a"], "tier": "both"}]}), [])
        self.assertEqual(self.quick_problems({"quick": {}, "steps": [
            {"name": "a", "run": ["a"], "tier": "quick"},
            {"name": "b", "run": ["b"], "tier": 1}]}), [
            "checks.steps[0].tier must be one of head, train, both",
            "checks.steps[1].tier must be a string"])
        self.assertEqual(self.problems(checks={"steps": [
            {"name": "a", "run": ["a"], "tier": "head"}]}), [
            "checks.steps[0].tier 'head' needs checks.quick: without it "
            "every run is a full one"])

    def test_quick_is_the_first_contexts_only(self):
        data = example()
        data["checks"]["quick"] = {}
        data["merge"]["gate_tier"] = "train"
        data["merge"]["test_ahead"]["train_merge"] = True
        data["checks"]["instances"] = {"mac": {
            "context": "mac/build", "quick": {},
            "steps": [{"name": "m", "run": ["m"], "tier": "head"}]}}
        self.assertEqual(config.check(data), [
            "checks.instances.mac.quick: only checks may set it, since it "
            "belongs to the context the Merger requires",
            "checks.instances.mac.steps[0].tier 'head' needs checks.quick: "
            "without it every run is a full one"])

    def test_gate_tier(self):
        # designs/0055 step 2: "train" takes the quick check's green on
        # heads and merges only trains, so it needs all of these.
        self.assertEqual(self.quick_problems({"quick": {}}), [])
        data = example()
        data["merge"]["gate_tier"] = "head"
        self.assertEqual(config.check(data), [])
        data["merge"]["gate_tier"] = "quick"
        self.assertEqual(config.check(data), [
            "merge.gate_tier must be one of head, train"])
        data["merge"]["gate_tier"] = 1
        self.assertEqual(config.check(data), [
            "merge.gate_tier must be a string"])
        data["merge"]["gate_tier"] = "train"
        self.assertEqual(config.check(data), [
            "merge.gate_tier \"train\" needs checks.quick: it is the "
            "head's green",
            "merge.gate_tier \"train\" needs "
            "merge.test_ahead.train_merge: a train goes in as one, on its "
            "top's full check"])
        self.assertEqual(self.quick_problems(
            {"quick": {}}, own_head_green=False,
            test_ahead={"train_merge": True, "batch": 1}), [
            "merge.gate_tier \"train\" needs own_head_green: a head "
            "boards a train on its quick check's green",
            "merge.gate_tier \"train\" needs merge.test_ahead.trains "
            "\"live\"",
            "merge.gate_tier \"train\" needs merge.test_ahead.batch above "
            "1: trains merge only in batches"])

    def test_quick_needs_the_train_gate(self):
        # Answered on #424: a head with only a quick run never gets
        # checks.context, so under "head" nothing would merge.
        data = example()
        data["checks"]["quick"] = {}
        self.assertEqual(config.check(data), [
            "checks.quick needs merge.gate_tier \"train\": a head gets no "
            "full run of its own, so only a train can merge it"])

    def test_merge_only(self):
        # designs/0067.
        steps = [{"name": "build", "run": ["make"], "tier": "head"},
                 {"name": "test", "run": ["make", "test"], "tier": "train"},
                 {"name": "lint", "run": ["make", "lint"]}]
        self.assertEqual(self.quick_problems({
            "steps": steps, "quick": {},
            "merge_only": {"steps": ["build", "lint"]}}), [])
        self.assertEqual(self.quick_problems({
            "steps": steps, "quick": {},
            "merge_only": {"steps": ["test", "nope", 3, "build", "build"],
                           "skip": True}}), [
            "checks.merge_only: unknown key 'skip'",
            "checks.merge_only.steps: 'test' has tier \"train\", so a "
            "quick run never runs it",
            "checks.merge_only.steps: 'nope' is not one of checks.steps",
            "checks.merge_only.steps: 3 is not a step's name",
            "checks.merge_only.steps names a step twice"])
        self.assertEqual(self.quick_problems({
            "steps": steps, "quick": {}, "merge_only": {"steps": []}}), [
            "checks.merge_only.steps must name at least one step"])
        self.assertEqual(self.quick_problems({
            "steps": steps, "quick": {}, "merge_only": {}}), [
            "checks.merge_only.steps is required"])
        self.assertEqual(self.problems(checks={"merge_only": 1}), [
            "checks.merge_only must be an object"])

    def test_merge_only_needs_quick(self):
        self.assertEqual(self.problems(checks={
            "steps": [{"name": "build", "run": ["make"]}],
            "merge_only": {"steps": ["build"]}}), [
            "checks.merge_only needs checks.quick: a merge-only run is a "
            "quick run, and only trains' full runs stand behind it"])

    def test_merge_only_is_the_first_contexts_only(self):
        data = example()
        data["checks"]["instances"] = {"mac": {
            "context": "mac/build", "merge_only": {"steps": ["m"]},
            "steps": [{"name": "m", "run": ["m"]}]}}
        self.assertEqual(config.check(data), [
            "checks.instances.mac.merge_only: only checks may set it, "
            "since it belongs to the context the Merger requires"])

    def test_fast_lane_without_depends(self):
        # agent-forge #261: a head's chosen steps are then every step
        # that applies, scoped ones by their scope.
        for checks in ({"fast_lane": {"max_seconds": 60}},
                       {"depends": False, "fast_lane": {}}):
            self.assertEqual(self.problems(checks=checks), [])

    def test_labels_and_relay(self):
        self.assertEqual(self.problems(
            labels={"owner_prefix": 1, "other": "kept"},
            relay={"url": 2, "remind_seconds": 0}), [
            "labels.owner_prefix must be a string",
            "relay.url must be a string",
            "relay.remind_seconds must be at least 1"])

    def test_merger_next_needs_the_merger_first(self):
        # designs/0043: only a check that puts the Merger's pull request
        # first reads the label.
        self.assertEqual(self.problems(labels={"merger_next": "next"}), [])
        self.assertEqual(self.problems(labels={"merger_next": 1}), [
            "labels.merger_next must be a string"])
        data = example()
        data["labels"] = {"merger_next": "next"}
        data["checks"]["merger_first"] = False
        data["merge"]["test_ahead"] = False
        self.assertEqual(config.check(data), [
            "labels.merger_next needs checks.merger_first or "
            "merge.test_ahead"])
        # merge.test_ahead implies it.
        del data["checks"]["merger_first"]
        data["merge"]["test_ahead"] = {}
        self.assertEqual(config.check(data), [])
        # And unset, nothing is asked.
        data["merge"]["test_ahead"] = False
        data["labels"] = {}
        self.assertEqual(config.check(data), [])

    def test_router(self):
        self.assertEqual(self.problems(router={"rules": "default"}), [])
        self.assertEqual(self.problems(router={"rules": 1, "rule": "x"}), [
            "router.rules must be a string",
            "router: unknown key 'rule'"])

    def test_session_start(self):
        self.assertEqual(self.problems(session_start={
            "skip_labels": ["heartbeat"],
            "identity_command": "tools/widget-worktree-identity"}), [])
        self.assertEqual(self.problems(session_start={
            "skip_labels": [""], "identity_command": " "}), [
            "session_start.skip_labels must be a list of non-empty strings",
            "session_start.identity_command must not be empty"])

    def test_router_quiet_labels(self):
        self.assertEqual(self.problems(router={
            "quiet_labels": ["Status:venue"]}), [])
        self.assertEqual(self.problems(router={"quiet_labels": ["", 1]}), [
            "router.quiet_labels must be a list of label names"])
        self.assertEqual(self.problems(router={"quiet_labels": "x"}), [
            "router.quiet_labels must be a list"])

    def test_router_forget_minutes(self):
        for minutes in (0, 360):
            self.assertEqual(self.problems(router={
                "forget_minutes": minutes}), [])
        self.assertEqual(self.problems(router={"forget_minutes": -1}), [
            "router.forget_minutes must be at least 0"])
        self.assertEqual(self.problems(router={"forget_minutes": "6h"}), [
            "router.forget_minutes must be an integer"])

    def test_receiver(self):
        self.assertEqual(self.problems(receiver={
            "port": 0, "path": "hook", "max_body": 10 ** 8, "colour": 1,
            "secret_file": 5, "_note": "a comment"}), [
            "receiver: unknown key 'colour'",
            "receiver.secret_file must be a string",
            "receiver.port must be from 1 to 65535",
            "receiver.path must start with /",
            "receiver.max_body must be from 1 to 99999999"])
        self.assertEqual(self.problems(receiver={"port": True}),
                         ["receiver.port must be an integer"])

    def test_receiver_ticks(self):
        self.assertEqual(self.problems(receiver={"ticks": {
            "push": ["forge-merger", ["widget-pr-check", "--post"]],
            "_comment": "x",
            "release": ["forge-merger"],
            "status": "forge-merger",
            "issues": ["", [], ["tools/x"], [".x"], [1], 2]}}), [
            "receiver.ticks.release: not an event the receiver reads "
            "(issues, issue_comment, pull_request, pull_request_review, "
            "status, check_suite, push)",
            "receiver.ticks.status must be a list"] + [
            "receiver.ticks.issues[%d] must be a tool's name or a non-empty "
            "list of strings starting with one" % i for i in range(6)])

    def test_receiver_actions(self):
        self.assertEqual(self.problems(receiver={"actions": {
            "issues": ["opened", "labeled"], "_comment": "x"}}), [])
        self.assertEqual(self.problems(receiver={"actions": {
            "push": ["created"],
            "issues": [],
            "issue_comment": "created",
            "pull_request": ["opened", ""],
            "pull_request_review": [1]}}), [
            "receiver.actions.push: not an event with actions (issues, "
            "issue_comment, pull_request, pull_request_review)"] + [
            "receiver.actions.%s must be a non-empty list of action names"
            % e for e in ("issues", "issue_comment", "pull_request",
                          "pull_request_review")])
        self.assertEqual(self.problems(receiver={"actions": []}),
                         ["receiver.actions must be an object"])

    def test_receiver_route(self):
        for route in (["widget-router"], [], ["tools/r", "{items}"], [1]):
            self.assertEqual(self.problems(receiver={"route": route}), [
                "receiver.route must be a non-empty list of strings "
                "starting with a tool's name, with {items} in one"], route)
        self.assertEqual(self.problems(receiver={
            "route": ["r", "--only={items}"]}), [])

    def test_closing_keywords(self):
        self.assertEqual(self.problems(closing_keywords={
            "enforced_by": 1, "rerun": " ", "colour": "red"}), [
            "closing_keywords.enforced_by must be a string",
            "closing_keywords: unknown key 'colour'",
            "closing_keywords.rerun must not be empty"])
        self.assertEqual(self.problems(closing_keywords="CI"),
                         ["'closing_keywords' must be an object"])
        self.assertEqual(self.problems(closing_keywords={}), [])

    def test_host_keys_are_strings(self):
        self.assertEqual(
            self.problems(host_settings={"host_keys": ["a", 1]}),
            ["host_settings.host_keys must be a list of strings"])

    def test_docs_types(self):
        self.assertEqual(
            self.problems(docs={"paths": "docs", "width": "80",
                                "roles": 1, "designs_dir": None}),
            ["docs.paths must be a list", "docs.width must be an integer",
             "docs.roles must be a string",
             "docs.designs_dir must be a string"])
        self.assertEqual(self.problems(docs={"paths": ["docs", ""],
                                             "width": 0}),
                         ["docs.paths must be a list of path globs",
                          "docs.width must be at least 1"])
        self.assertEqual(self.problems(docs={"width": True}),
                         ["docs.width must be an integer"])

    def test_docs_keys_of_tools_not_here_yet_are_left_alone(self):
        self.assertEqual(self.problems(docs={"spelling": "words.txt"}), [])

    def test_not_an_object(self):
        self.assertEqual(config.check([]),
                         ["the configuration must be a JSON object"])


class TestAheadDefaults(unittest.TestCase):
    """designs/0050: testing ahead in trains is the default."""

    def ahead(self, merge=None, checks=True):
        data = {"merge": {} if merge is None else merge}
        if checks is True:
            data["checks"] = {"context": "build"}
        elif checks is not None:
            data["checks"] = checks
        return config.test_ahead(data)

    def test_with_nothing_said_it_is_trains(self):
        self.assertEqual(self.ahead(), {"depth": 7, "batch": 4,
                                        "batches": 2, "trains": "live"})

    def test_without_a_build_check_it_is_off(self):
        self.assertIsNone(self.ahead(checks=None))
        self.assertIsNone(self.ahead(checks={"merger_first": False}))

    def test_false_turns_it_off_and_true_or_empty_take_the_defaults(self):
        self.assertIsNone(self.ahead({"test_ahead": False}))
        for given in (True, {}):
            self.assertEqual(self.ahead({"test_ahead": given}),
                             {"depth": 7, "batch": 4, "batches": 2,
                              "trains": "live"})

    def test_what_is_given_wins_and_the_rest_fits_it(self):
        self.assertEqual(self.ahead({"test_ahead": {"depth": 3}}),
                         {"depth": 3, "batch": 4, "batches": 1,
                          "trains": "live"})
        self.assertEqual(self.ahead({"test_ahead": {"depth": 1}}),
                         {"depth": 1, "batch": 2, "batches": 1,
                          "trains": "live"})
        self.assertEqual(self.ahead({"test_ahead": {"batch": 8}}),
                         {"depth": 7, "batch": 8, "batches": 1,
                          "trains": "live"})
        self.assertEqual(self.ahead({"test_ahead": {
            "depth": 23, "batch": 8, "batches": 3, "trains": "dry-run"}}),
            {"depth": 23, "batch": 8, "batches": 3, "trains": "dry-run"})

    def test_no_trains_without_batches_or_order(self):
        self.assertEqual(self.ahead({"test_ahead": {"depth": 0}}),
                         {"depth": 0, "batch": 1, "batches": 1})
        self.assertEqual(self.ahead({"test_ahead": {"batch": 1}}),
                         {"depth": 7, "batch": 1, "batches": 1})
        self.assertNotIn("trains", self.ahead({"test_ahead": {
            "fixed_order": False}}))

    def test_off_keeps_batches_without_trains(self):
        self.assertEqual(self.ahead({"test_ahead": {
            "trains": "off", "trains_within": "clean"}}),
            {"depth": 7, "batch": 4, "batches": 2})

    def test_an_explicit_dict_is_not_changed(self):
        given = {"depth": 3}
        self.ahead({"test_ahead": given})
        self.assertEqual(given, {"depth": 3})

    def test_the_example_configuration_gets_trains(self):
        self.assertEqual(config.test_ahead(example()).get("trains"), "live")


class LoadReviewed(unittest.TestCase):
    """The identity tools' configuration: the cron checkout's when there
    is one, so a branch can't change who its agent is."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cron = os.path.join(self.tmp.name, "cron")
        self.branch = os.path.join(self.tmp.name, "branch")
        for root, name in ((self.cron, "widget"), (self.branch, "gadget")):
            os.makedirs(os.path.join(root, ".agent-forge"))
            data = example()
            data["project"] = name
            with open(os.path.join(root, config.CONFIG_NAME), "w") as handle:
                json.dump(data, handle)

    def test_the_cron_checkout_wins_over_the_working_directory(self):
        def run(args, cwd=None):
            return done(args, 0, self.branch + "\n")
        project = config.load_reviewed(
            {"FORGE_CRON_CHECKOUT": self.cron}, cwd=self.branch, run=run)
        self.assertEqual(project.name, "widget")

    def test_forge_config_still_names_the_file(self):
        path = os.path.join(self.branch, config.CONFIG_NAME)
        project = config.load_reviewed({"FORGE_CONFIG": path,
                                        "FORGE_CRON_CHECKOUT": self.cron})
        self.assertEqual(project.name, "gadget")

    def test_without_a_cron_checkout_it_is_found_as_usual(self):
        def run(args, cwd=None):
            return done(args, 0, self.branch + "\n")
        project = config.load_reviewed({}, cwd=self.branch, run=run)
        self.assertEqual(project.name, "gadget")

    def test_the_identity_tools_use_it(self):
        from tests.helpers import load_tool
        self.assertIs(load_tool("forge-git-credential").mint.__defaults__[0],
                      config.load_reviewed)
        self.assertIs(
            load_tool("forge-worktree-identity").main.__defaults__[2],
            config.load_reviewed)
        for name in ("forge-app-token", "forge-gh-signed"):
            path = os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "bin", name)
            with open(path) as handle:
                text = handle.read()
            self.assertIn("config.load_reviewed()", text, name)
            self.assertNotIn("config.load()", text, name)


class Load(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, ".agent-forge", "config.json")
        os.makedirs(os.path.dirname(self.path))

    def write(self, data):
        with open(self.path, "w") as handle:
            handle.write(data if isinstance(data, str) else json.dumps(data))

    def test_loads_a_good_file(self):
        self.write(example())
        project = config.load(self.path)
        self.assertEqual((project.name, project.root),
                         ("widget", self.tmp.name))

    def test_found_by_the_environment(self):
        self.write(example())
        project = config.load(environ={"FORGE_PROJECT_ROOT": self.tmp.name})
        self.assertEqual(project.path, self.path)

    def test_problems_name_the_file(self):
        data = example()
        del data["owner"]
        self.write(data)
        with self.assertRaises(config.ConfigError) as caught:
            config.load(self.path)
        self.assertEqual(caught.exception.problems, ["missing 'owner'"])
        self.assertEqual(str(caught.exception),
                         "%s: missing 'owner'" % self.path)

    def test_missing_and_unreadable(self):
        with self.assertRaises(config.ConfigError) as caught:
            config.load(self.path)
        self.assertEqual(caught.exception.problems, ["no configuration file"])
        self.write("{not json")
        with self.assertRaises(config.ConfigError) as caught:
            config.load(self.path)
        self.assertTrue(caught.exception.problems[0].startswith("unreadable"))


class ProjectQueries(unittest.TestCase):

    def setUp(self):
        self.p = config.Project(example(), str(EXAMPLE))

    def test_defaults(self):
        data = example()
        del data["default_branch"], data["host"]
        p = config.Project(data)
        self.assertEqual((p.default_branch, p.host, p.root), ("main", "", None))

    def test_slugs_from_the_suffix_unless_named(self):
        self.assertEqual(self.p.slug("LeadDev"), "leaddevwidgetagent")
        self.assertEqual(self.p.slug("Helper"), "helperbot")
        self.assertEqual(self.p.slug("Merger"), "mergerwidgetagent")
        self.assertEqual(self.p.bot_login("Helper"), "helperbot[bot]")

    def test_by_login_with_or_without_bot(self):
        self.assertEqual(self.p.by_login("leaddevwidgetagent[bot]"), "LeadDev")
        self.assertEqual(self.p.by_login("HelperBot"), "Helper")
        self.assertEqual(self.p.by_login("mergerwidgetagent"), "Merger")
        self.assertIsNone(self.p.by_login("example-owner"))

    def test_kinds(self):
        self.assertEqual(self.p.reviewers(), ["Reviewer", "UIReviewer"])
        self.assertEqual(self.p.developers(), ["LeadDev", "UIDev", "Helper"])

    def test_session_names(self):
        self.assertEqual(self.p.session_name("LeadDev"), "WidgetLeadDev")
        self.assertEqual(self.p.session_name("Helper"), "Helper")

    def test_sessions_are_hers_then_her_twins(self):
        self.assertEqual(self.p.sessions("LeadDev"), ["WidgetLeadDev"])
        data = example()
        data["agents"]["LeadDev"]["twins"] = ["WidgetLeadDev2", "Spare"]
        p = config.Project(data, None)
        self.assertEqual(p.sessions("LeadDev"),
                         ["WidgetLeadDev", "WidgetLeadDev2", "Spare"])
        self.assertEqual(p.by_session()["WidgetLeadDev2"], "LeadDev")
        self.assertEqual(p.by_session()["Helper"], "Helper")

    def test_areas_and_offered(self):
        self.assertIsNone(self.p.areas("LeadDev"))
        self.assertTrue(self.p.offered("LeadDev"))
        data = example()
        data["agents"]["LeadDev"]["areas"] = {"labels": ["Area:build"]}
        data["agents"]["LeadDev"]["offer"] = False
        data["agents"]["UIDev"]["offer"] = True
        p = config.Project(data, None)
        self.assertEqual(p.areas("LeadDev"), {"paths": [],
                                              "labels": ["Area:build"]})
        self.assertEqual((p.offered("LeadDev"), p.offered("UIDev")),
                         (False, True))

    def test_a_stand_in_works_for_an_agent_who_is_away(self):
        self.assertEqual(self.p.stand_in("LeadDev"), "LeadDev")
        data = example()
        data["agents"]["UIDev"]["away"] = "LeadDev"
        p = config.Project(data, None)
        self.assertEqual(p.stand_in("UIDev"), "LeadDev")
        # Her own sessions stay hers: forge-stats still names them.
        self.assertEqual(p.sessions("UIDev"), ["WidgetUIDev"])
        self.assertEqual(p.by_session()["WidgetUIDev"], "UIDev")

    def test_an_app_not_yet_made(self):
        self.assertTrue(self.p.exists("LeadDev"))
        self.assertFalse(self.p.exists("UIReviewer"))

    def test_key_paths(self):
        home = os.path.expanduser("~")
        self.assertEqual(self.p.key_path("LeadDev"),
                         home + "/agent-keys/widget/LeadDev.pem")
        self.assertEqual(self.p.key_path("Helper"),
                         home + "/agent-keys/widget/helper.2026.pem")
        data = example()
        del data["key_dir"]
        self.assertIsNone(config.Project(data).key_path("LeadDev"))

    def test_reviewers_for_a_path(self):
        self.assertEqual(self.p.reviewers_for("web/src/app.ts"),
                         ["UIReviewer"])
        self.assertEqual(self.p.reviewers_for("src/core/deep/x.rs"),
                         ["Reviewer"])
        self.assertEqual(self.p.reviewers_for("Cargo.lock"), [])

    def test_sections_and_dotted_get(self):
        self.assertEqual(self.p.section("checks")["poster"], "Merger")
        self.assertEqual(self.p.section("nothing"), {})
        self.assertEqual(self.p.get("agents.Reviewer.kind"), "reviewer")
        with self.assertRaises(KeyError):
            self.p.get("agents.Nobody.kind")


if __name__ == "__main__":
    unittest.main()
