"""A project's configuration: `.agent-forge/config.json` in its repository.

Everything project-specific lives there, and nothing in agent-forge
names a project. Tools find the file from the checkout they run in,
never from their own location, so one installed copy serves every
project on a host:

    FORGE_CONFIG        the file itself, if set
    FORGE_PROJECT_ROOT  else the project's checkout, if set
    git rev-parse --show-toplevel, from the working directory, else

`load()` checks the whole file and reports every problem at once, so a
mistake is found at the first run rather than when some rarely taken
path reads the key. Unknown keys are mistakes too: a misspelt key
would otherwise be silently ignored. Keys starting with `_` are
comments. docs/config.md describes each key.
"""

import fnmatch
import json
import math
import os
import re

from agent_forge import proc, untimed

CONFIG_DIR = ".agent-forge"
CONFIG_NAME = os.path.join(CONFIG_DIR, "config.json")
KINDS = ("developer", "reviewer", "collaborator")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
REPO_RE = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
AGENT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")

# key: (type or tuple of types, required)
TOP = {
    "project": (str, True),
    "repo": (str, True),
    "owner": (str, True),
    "agents": (dict, True),
    "default_branch": (str, False),
    "key_dir": (str, False),
    "naming": (dict, False),
    "machinery": (dict, False),
    "host": (str, False),
    "labels": (dict, False),
    "checks": (dict, False),
    "docs": (dict, False),
    "relay": (dict, False),
    "router": (dict, False),
    "identity": (dict, False),
    "host_settings": (dict, False),
    "merge": (dict, False),
    "receiver": (dict, False),
    "closing_keywords": (dict, False),
    "memory": (dict, False),
    "quiet": (dict, False),
    "queue": (dict, False),
    "stats_watch": (dict, False),
    "stats": (dict, False),
    "nightly": (dict, False),
    "session_start": (dict, False),
    "units": (dict, False),
}
NAMING = {"app_slug_suffix": str, "session_prefix": str}
APP = {"app_id": (int, type(None)), "installation_id": (int, type(None)),
       "slug": str, "key": str}
AGENT = dict(APP, session_name=str, twins=list, kind=str, reviews=list,
             away=str, areas=dict, offer=bool, hand_over=bool)
# An agent's areas (designs/0030): what is hers, for a rules module.
AREAS = {"paths": list, "labels": list}
IDENTITY = {"unattributed_domain": (str, list), "unattributed_name": str}
HOST_SETTINGS = {"files": list, "host_keys": list, "crontabs": dict}
# forge-memory-sync, -check and -trim (agent_forge/memory.py).
SESSION_START = {"skip_labels": list, "identity_command": str}
MEMORY = {"dir": str, "remote": str, "git_dir": str, "seed_dir": str,
          "ssh_key": str, "branch": str, "labels": list, "limit": int,
          "long_line": int}
# forge-quiet and what honours a hold (agent_forge/quiet.py).
QUIET = {"dir": str, "max_minutes": int, "settle": list,
         "settle_minutes": int, "untimed": dict}
# What a hold does to the work forge-untimed runs (designs/0020).
QUIET_UNTIMED = {"enabled": bool, "default_on_hold": str, "slice": str}
# forge-queue (designs/0023): named queues of slow jobs.
QUEUE = {"queues": dict, "state_dir": str, "retain_days": int}
QUEUE_ENTRY = {"slots": int, "nice": int, "timeout_minutes": int,
               "keep_worktree": bool}
# A queue's name starts its tickets and names its directory.
QUEUE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# forge-stats-watch (designs/0024): a watch on forge-stats' figures.
STATS_WATCH = {"owner": str, "window_hours": int, "baseline_days": int,
               "figures": dict, "label": str, "remind_hours": int,
               "min_samples": int, "as": str, "notify": list,
               "notify_rooms": list}
# Each watched figure, and the rules it takes: `limit`, `ratio` and
# `short_hours` (a shorter window judged as well, designs/0024 fourth
# amendment).
STATS_WATCH_FIGURES = {
    "check_run": ("limit", "ratio", "short_hours"),
    "check_wait": ("limit", "ratio", "short_hours"),
    "pr_turnaround": ("limit", "ratio", "short_hours"),
    "merge_time": ("limit", "ratio", "short_hours"),
    "merge_rate": ("limit", "ratio", "short_hours"),
    "slots_busy": ("limit", "short_hours"),
    "main_red": (),
    "nightly_red_hours": ("limit",),
    "main_cpu": ("limit", "ratio", "step", "short_hours"),
    "check_cpu_per_merge": ("limit", "ratio", "short_hours"),
    # forge-pr-check's CACHE-OVER-LIMIT lines (designs/0024, fifth
    # amendment): any slot over is out of line.
    "cache_over_limit": (),
    # From forge-flow (designs/0045).
    "hand_backs_per_merge": ("limit", "ratio", "short_hours"),
    "prs_per_slot": ("limit", "ratio", "short_hours"),
    "reviewer_busy": ("limit", "short_hours"),
    "runs_per_merge": ("limit", "ratio", "short_hours"),
    # designs/0055, step 3: forge-stats' red predictions over merges.
    "red_train_tops_per_merge": ("limit", "ratio", "short_hours"),
    "quick_run": ("limit", "ratio", "step", "part", "short_hours"),
    "quick_run_cpu": ("limit", "ratio", "step", "part", "short_hours"),
    # The whole quick tier, beside a quick_run(_cpu) counting one step.
    "quick_tier_run": ("limit", "ratio", "short_hours"),
    "quick_tier_cpu": ("limit", "ratio", "short_hours")}
# forge-nightly (designs/0028): a red nightly is a red main.
NIGHTLY = {"workflow": str, "job": str, "owners": dict, "labels": list,
           "retry_hours": int, "escalate_hours": list, "as": str,
           "tell_owner": str, "release_jobs": list, "fixes_named": bool,
           "defer_until": bool,
           # designs/0051.
           "lead": str, "step_issues": bool, "announce": str,
           # Side jobs run again alone once a red one's issue closes.
           "side": dict}
# A workflow is named by its file, which is read for its inputs.
WORKFLOW_FILE_RE = re.compile(r"^[A-Za-z0-9._-]+\.ya?ml$")
MERGE = {"merger": str, "ci_workflow": str, "gate": list,
         "stall_minutes": int, "stall_alert": dict,
         "test_ahead": (dict, bool),
         "hold_conflicting": bool, "main_conflicts": bool, "yield_after_hand_back": int,
         "yield_cap": int, "yield_ignores_conflicts": bool,
         "right_of_way": dict, "code_owners": bool,
         "early_conflicts": bool, "stacks": dict, "resolve": (list, dict),
         "hold_labels": list, "only_labels": list, "blocked_by": str, "said_since": dict,
         "update_once": bool, "ci_never_started": int,
         "queued_stall_minutes": int, "read_as": str, "age_first": dict,
         "hand_back_once_per_head": bool, "own_head_green": bool,
         "stall_run_factor": (int, float), "resolve_slots": int,
         "resolve_slot_minutes": (int, float), "resolve_slot_on": str,
         "mode": str, "code_owner_ask": dict, "code_owner_sequence": bool,
         "approval": str, "gate_tier": str,
         "area_reviewers": (bool, dict), "train_branch": str}
# merge.train_branch (designs/0057): the prefix the Merger pushes the
# tops of trains to, for the instances that check trains, when it isn't
# DEFAULT_TOPS_BRANCH. A branch name's characters, ending in "/" or "-"
# so that the train's place reads apart from it.
DEFAULT_TOPS_BRANCH = "forge-train/"
TOPS_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*[/-]$")
# checks.instances.<name>.tier (designs/0057): what a gated instance
# checks, and so gates: each pull request's head, or the Merger's
# trains' tops.
INSTANCE_TIERS = ("head", "train")
# designs/0057 §7: checks.instances.<name>.train_wait_minutes's default.
DEFAULT_TRAIN_WAIT = 60
# merge.gate_tier (designs/0055): which tier's green gates a merge.
# "head" is the head's own checks.context, as before; "train" takes
# checks.quick's context on the head and merges only trains.
GATE_TIERS = ("head", "train")
# merge.area_reviewers (designs/0058).
AREA_REVIEWERS = {"ignore": list, "tell": bool, "general": bool}
# merge.code_owner_ask (agent-forge #153).
CODE_OWNER_ASK = {"labels": list, "title": str}
RESOLVE_RULE = {"paths": list, "command": list, "check": list}
# merge.resolve as an object: designs/0026's rules as `regenerate`,
# designs/0046's `union` globs, and designs/0056's `board_unreviewed`.
RESOLVE = {"regenerate": list, "union": list, "board_unreviewed": bool}
SAID_SINCE = {"author": bool, "approvals": bool, "quiet": list}
BLOCKED_BY = ("body", "everywhere")
RIGHT_OF_WAY = {"after_conflicts": int, "minutes": int, "while_eligible": bool}
AGE_FIRST = {"after_minutes": int}
STACKS = {"max_run": int, "wait_hours": int, "predict_restacked": bool}
TEST_AHEAD = {"depth": int, "max_age_hours": int, "spare_slots_only": bool,
              "batch": int, "stacks": bool, "batches": int,
              "fixed_order": bool, "hand_back_red_suspect": bool,
              "rerun_red_suspect": bool,
              "unstable_after_recuts": int, "batches_when_unstable": int,
              "trains": str, "trains_within": str, "stop_spent": bool,
              "green_batch_first": bool, "retry_red": bool,
              "stop_on_red": bool,
              "tell_boarded": bool, "later_first": int,
              "train_merge": bool, "train_branch": str,
              "train_slots": int, "layers_need_own_green": bool,
              "own_green_to_board": bool, "left_top_covers": bool,
              "search_cuts": int, "window": dict,
              "bypass_search": bool, "wait_runs": int,
              "urgent_spare": bool,
              "blocked_by": bool}
TRAINS = ("dry-run", "live", "off")
# agent-forge #454: the most prefixes a red batch's search runs at once.
MOST_SEARCH_CUTS = 8
# designs/0056 item 4: merge.test_ahead.window's keys and their kinds.
WINDOW = {"floor": int, "grow": int, "shrink": (int, float)}
# designs/0050: what testing ahead is when the project says nothing.
# Trains of up to 4, two in flight, predicted 7 deep; batches x batch
# is then depth + 1.
DEFAULT_AHEAD_DEPTH = 7
# forge-pr-check's checks.slots when the project gives none.
DEFAULT_CHECK_SLOTS = 2
DEFAULT_AHEAD_BATCH = 4
DEFAULT_AHEAD_BATCHES = 2
DEFAULT_TRAINS = "live"
TRAINS_WITHIN = ("files", "clean")
STALL_ALERT = {"tell": list, "retell_minutes": int,
               "owner_after_minutes": int, "title": str, "labels": list}
# checks is shared with tools not here yet, so only these keys are
# checked.
CHECKS = {"context": str, "poster": str, "steps": list, "caches": dict,
          "slots": int, "memory_max": (str, type(None)), "step_timeout_minutes": int,
          "merger_first": bool, "depends": bool, "depends_minutes": int,
          "tracer": str, "cpu_weight": int, "cpu_quota": (int, str, type(None)),
          "fast_lane": dict,
          "merge_default": bool, "cache_limit": str,
          "cache_prune_minutes": int, "results_max": str,
          "reuse": dict,
          "fresh": dict, "first_authors": list, "max_wait_minutes": int,
          "main": str, "main_red_issue": dict, "drop_env": list,
          "keep_ignored": list, "red_comment": bool, "instances": dict,
          "host_fault_text": list, "cache_fault_text": list,
          "cache_fault_crash": dict,
          "step_alert": dict, "cpu_share": str,
          "side_by_side": dict, "merger_cpu_weight": int,
          "main_cpu_weight": int,
          "docker_slices": dict, "pull_requests": dict, "warm": dict,
          "approved_first": bool, "scoped_minutes": int,
          "gate": bool, "flake_issue": dict, "order": str, "quick": dict,
          "main_paths": bool, "reviewed_heads": (bool, dict),
          "tier": str, "train_wait_minutes": int, "helpers": dict,
          "merge_only": dict, "lower_layers_first": bool,
          "write_refused_alert": dict, "publish_results": dict}
# checks.publish_results (designs/0071): which of a red run's result
# files are published, as globs relative to its results directory, and
# the caps on a run's and on one file's bytes.
PUBLISH_RESULTS = {"files": list, "max_bytes": str, "file_max_bytes": str}
# checks.helpers (designs/0066): helper hosts that run heads from the
# home host's queue. `hosts` maps a hostname to its own resources.
HELPERS = {"lease_minutes": int, "renew_minutes": int, "toolchain": list,
           "hosts": dict}
HELPER_HOST = {"slots": int, "caches": dict, "cache_limit": str,
               "memory_max": (str, type(None)), "drain": bool}
DEFAULT_LEASE_MINUTES = 20
DEFAULT_RENEW_MINUTES = 8
# checks.flake_issue (agent-forge #287): an issue for each step a
# prediction's retry (merge.test_ahead.retry_red) turned green.
FLAKE_ISSUE = {"labels": list, "owner": str}
# checks.docker_slices (designs/0031): the slices each step's
# containers go in, the next merge's run's and every other's.
DOCKER_SLICES = {"front": str, "other": str}
# checks.instances.<name>.pull_requests (designs/0034): which pull
# requests' heads an instance runs.
PULL_REQUESTS = {"paths": list, "label": str}
# checks.instances.<name>.reviewed_heads (designs/0064): an instance runs
# a head only once its pull request is released; `true` is `{}`.
REVIEWED_HEADS = {"early_label": str}
# checks.cpu_share (designs/0029): when a step's CHECK_CPUS is taken.
CPU_SHARES = ("run", "step")
# checks.order (designs/0052).
CHECK_ORDERS = ("age", "merge")
# checks.side_by_side (designs/0029): a run's steps side by side.
SIDE_BY_SIDE = {"max_steps": int}
# checks.step_alert (designs/0019): an issue when a step gets slower.
STEP_ALERT = {"growth": (int, float), "min_seconds": int, "window_days": int,
              "min_runs": int, "labels": list, "owner": str}
# checks.write_refused_alert (agent-forge #707): whom the build check
# messages when GitHub goes on refusing its writes.
WRITE_REFUSED_ALERT = {"tell": list, "after_minutes": int,
                       "retell_minutes": int}
# checks.instances (designs/0021): more instances of the check, each on
# its own host with its own context and steps. A block's keys come from
# the block alone (OWN), from the block or else `checks` (INHERITED),
# from the block alone and never inherited, because they describe the
# first host's tracer (BLOCK_ONLY), or from `checks` alone, because they
# belong to the context the Merger requires (CHECKS_ONLY).
def cache_fault_crash_problems(block, where):
    """What is wrong with a `cache_fault_crash` block (agent-forge #688):
    `signals` a non-empty list of signal names (`SIGSEGV`), `patterns`
    regular expressions with named groups `crate` and `signal`."""
    problems = []
    for key in block:
        if key not in ("signals", "patterns"):
            problems.append("%s: unknown key %r" % (where, key))
    signals = block.get("signals")
    if not (isinstance(signals, list) and signals and all(
            isinstance(s, str) and re.fullmatch(r"SIG[A-Z0-9]+", s)
            for s in signals)):
        problems.append("%s.signals: %r is not a non-empty list of signal "
                        "names like \"SIGSEGV\"" % (where, signals))
    patterns = block.get("patterns", [])
    if not isinstance(patterns, list):
        problems.append("%s.patterns: %r is not a list" % (where, patterns))
        patterns = []
    for pattern in patterns:
        try:
            groups = re.compile(pattern).groupindex \
                if isinstance(pattern, str) else None
        except re.error:
            groups = None
        if groups is None or not {"crate", "signal"} <= set(groups):
            problems.append("%s.patterns: %r is not a regular expression "
                            "with groups (?P<crate>...) and (?P<signal>...)"
                            % (where, pattern))
    return problems


INSTANCE_OWN = ("host", "context", "steps", "poster")
INSTANCE_INHERITED = ("slots", "memory_max", "cpu_weight", "cpu_quota",
                      "step_timeout_minutes", "caches", "cache_limit",
                      "cache_prune_minutes", "results_max",
                      "keep_ignored", "drop_env", "merge_default",
                      "red_comment", "max_wait_minutes", "host_fault_text",
                      "cache_fault_text", "cache_fault_crash",
                      "step_alert", "cpu_share",
                      "side_by_side", "warm", "approved_first", "order",
                      "write_refused_alert")
INSTANCE_BLOCK_ONLY = ("depends", "tracer", "depends_minutes", "fast_lane",
                       "reuse", "fresh", "main", "main_red_issue",
                       "publish_results")
INSTANCE_CHECKS_ONLY = ("first_authors", "merger_first",
                        "merger_cpu_weight", "main_cpu_weight",
                        "docker_slices", "flake_issue", "quick",
                        "merge_only", "lower_layers_first")
# And from the block alone, never `checks`: a context the Merger requires
# can't leave heads unrun (designs/0034). `gate`: the Merger also waits
# for the instance's context on the pull requests it applies to.
# `main_paths`: the default branch's heads are scoped by
# pull_requests.paths too, so a head that changes none of them since
# the last one run is given that one's verdict instead of a run.
# `reviewed_heads` (designs/0064): a head is run only once its pull
# request is approved by a reviewer agent, armed, or asked for early.
# `tier` (designs/0057): "train" checks the Merger's trains' tops, and
# gates the train, not each head.
INSTANCE_ONLY = ("pull_requests", "gate", "main_paths", "reviewed_heads",
                 "tier", "train_wait_minutes")
# An instance's host's own exclusive lock, which agents sharing the
# machine take with `mkdir` (agent-forge issue 54): {dir, wait_minutes}.
# Instance-only, and checked here rather than as a `checks` key.
INSTANCE_LOCK = {"dir": str, "wait_minutes": int}
# An instance's name names its state directory and its log lines.
INSTANCE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# checks.drop_env: a variable's name, or a prefix ending in `*`.
DROP_ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\*?$")
# checks.main: which default-branch heads are run (designs/0011).
# `newest` (designs/0034): every head too, but the newest goes first at
# once, before any pull request's.
MAIN_MODES = ("needed", "every", "newest")
MAIN_RED_ISSUE = {"label": str, "labels": list, "title": str}
# checks.cache_limit, checks.results_max: a size in systemd's style, at
# least one byte.
SIZE_RE = re.compile(r"^[1-9][0-9]*[KMGT]?$")
# checks.fast_lane: a slot for heads whose chosen steps are cheap.
FAST_LANE = {"max_seconds": int}
# checks.quick (designs/0055): a quick check on every pull request's
# head, its own context and slots, and whether a quick run stops at its
# first red step (designs/0069); checks.steps[].tier says which runs run
# each step.
QUICK = {"context": str, "slots": int, "stop_on_red": bool}
# checks.merge_only (designs/0067): the steps a clean merge of the
# default branch onto a green head runs.
MERGE_ONLY = {"steps": list}
STEP_TIERS = ("head", "train", "both")
# checks.warm: an idle slot builds the default branch's head again when
# its caches were built at a head older by changes to these paths.
WARM = {"paths": list, "minutes": int}
# checks.reuse: a step's green verdict reused for unchanged inputs.
REUSE = {"max_age_days": int, "trace_matched_main": bool,
         "chain_writes_only": bool, "dirs_by_names": bool,
         "match_main_unrecorded": bool, "trace_stale_only": bool}
# checks.fresh: records from every run, and heads that wait for one.
FRESH = {"wait_minutes": int}
STEP = {"name": str, "run": list, "only_if": str, "always": bool,
        "version": list, "reads_base": bool, "outputs": list,
        "after": list, "alone": bool, "light": bool, "caches": dict,
        "pull_requests": dict, "env_file": str, "timeout_minutes": int,
        "tier": str}
# checks.tracer's values (docs/designs/0005).
TRACERS = ("preload", "strace")
# Shared with tools not here yet: only these keys are checked.
LABELS = {"owner_prefix": str, "status_prefix": str,
          "waiting_on_owner": str, "waiting_external": str, "urgent": str,
          "rerun": str, "armed": str, "keep_trains": str, "bug": str,
          "merger_next": str}
RELAY = {"url": str, "token_file": str, "remind_seconds": int, "room": str}
# forge-router's own: every key is checked.
ROUTER = {"rules": str, "idle_offer": dict, "merge_notice": dict,
          "stuck": dict, "owners": dict, "unreviewed": dict,
          "forget_minutes": int, "quiet_labels": list, "red_first": dict,
          "nightly_wake": dict, "issue_blocked_by": str, "escalate": dict,
          "stale_blocker": bool, "review_waiting_heads": bool,
          "busy_backlog": dict}
# router.busy_backlog (agent-forge #580).
BUSY_BACKLOG = {"untouched_hours": int, "per_day": int}
# router.escalate (designs/0049).
ESCALATE = {"after_reminders": int, "undelivered_minutes": int,
            "label": str, "to": str}
# Where an issue's `Blocked-by:` lines may be (agent_forge/rules_default.py).
ISSUE_BLOCKED_BY = ("body", "agents")
IDLE_OFFER = {"idle_minutes": int, "shell_minutes": int, "report_to": str,
              "hand_over_above": int, "retell_minutes": int}
# The shortest `router.idle_offer.retell_minutes`: a re-told offer is a
# nudge, and one every few minutes is noise the agent learns to ignore.
MIN_RETELL_MINUTES = 30
MERGE_NOTICE = {"window_minutes": int, "skip_label": str, "to": str}
# Whom `router.merge_notice.to` tells of a merge.
MERGE_NOTICE_TO = ("author", "owner_label")
STUCK = {"retarget": bool, "self_blocked": bool, "draft_hours": int}
OWNERS = {"triage": str}
UNREVIEWED = {"ignore": list, "depth2": list}
# designs/0039: its keys, each a number checked by `_check_red_first`.
RED_FIRST = ("fallback_hours", "everyone")
# designs/0040: the label marking an issue as waiting for a nightly check.
NIGHTLY_WAKE = {"label": str}
RECEIVER = {"address": str, "port": int, "path": str, "secret_file": str,
            "max_body": int, "ticks": dict, "actions": dict,
            "route": list, "run_timeout": int,
            # forge-receiver-sweep's (#729).
            "hook_id": int, "sweep_pages": int, "sweep_as": str}
# The webhook events forge-receiver reads; `receiver.ticks` keys are
# these. bin/forge-receiver says when each one gives a tool work.
RECEIVER_EVENTS = ("issues", "issue_comment", "pull_request",
                   "pull_request_review", "status", "check_suite", "push")
# The events that name an item and carry an action; `receiver.actions`
# keys are these.
RECEIVER_ACTION_EVENTS = ("issues", "issue_comment", "pull_request",
                          "pull_request_review")
# The receiver reads at most eight digits of Content-Length.
RECEIVER_MAX_BODY = 99999999
CLOSING_KEYWORDS = {"enforced_by": str, "rerun": str}
HOST_FILE = {"from": str, "to": str, "mode": str, "json": bool}
# docs is shared by several tools, some not here yet, so only the keys
# known are checked; another is left to its tool.
DOCS = {"paths": list, "width": int, "roles": str, "designs_dir": str}
MODE_RE = re.compile(r"^0[0-7]{3}$")


class ConfigError(Exception):
    """The configuration can't be found or isn't valid. `problems` lists
    every one found."""

    def __init__(self, problems, path=None):
        self.problems = list(problems)
        self.path = path
        where = "%s: " % path if path else ""
        super().__init__(where + "; ".join(self.problems))


def find(environ=None, cwd=None, run=proc.sh):
    """The configuration file's path, by the order in the module doc."""
    environ = os.environ if environ is None else environ
    if environ.get("FORGE_CONFIG"):
        return os.path.abspath(os.path.expanduser(environ["FORGE_CONFIG"]))
    root = environ.get("FORGE_PROJECT_ROOT")
    if not root:
        got = run(["git", "rev-parse", "--show-toplevel"], cwd=cwd)
        root = (got.stdout or "").strip()
        if got.returncode != 0 or not root:
            raise ConfigError(["not inside a git checkout, and neither "
                               "FORGE_CONFIG nor FORGE_PROJECT_ROOT is set"])
    return os.path.join(os.path.abspath(os.path.expanduser(root)),
                        CONFIG_NAME)


def load_reviewed(environ=None, cwd=None, run=proc.sh):
    """The configuration the tools that say who an agent is should trust:
    $FORGE_CONFIG if set, else the cron checkout's
    ($FORGE_CRON_CHECKOUT, kept at the default branch), else the one
    `find` finds. Set FORGE_CRON_CHECKOUT in a host's sessions and an
    agent's branch can't change the roster its own App token, push
    credential and signature are judged by. Tools that check the
    branch itself, such as the documentation checks, use `load`."""
    environ = os.environ if environ is None else environ
    checkout = environ.get("FORGE_CRON_CHECKOUT")
    if checkout and not environ.get("FORGE_CONFIG"):
        return load(os.path.join(os.path.abspath(
            os.path.expanduser(checkout)), CONFIG_NAME))
    return load(environ=environ, cwd=cwd, run=run)


def load(path=None, environ=None, cwd=None, run=proc.sh):
    """The checked Project at `path`, or found by `find`."""
    path = path or find(environ, cwd, run)
    try:
        with open(path) as handle:
            data = json.load(handle)
    except FileNotFoundError:
        raise ConfigError(["no configuration file"], path) from None
    except (OSError, ValueError) as err:
        raise ConfigError(["unreadable: %s" % err], path) from None
    problems = check(data)
    if problems:
        raise ConfigError(problems, path)
    return Project(data, path)


def _is(value, kinds):
    kinds = kinds if isinstance(kinds, tuple) else (kinds,)
    # bool is an int to Python, never to a configuration.
    if isinstance(value, bool) and bool not in kinds:
        return False
    return isinstance(value, kinds)


def _type_name(kinds):
    kinds = kinds if isinstance(kinds, tuple) else (kinds,)
    names = {str: "a string", int: "an integer", float: "a number",
             bool: "true or false", dict: "an object", list: "a list",
             type(None): "null"}
    return " or ".join(names[k] for k in kinds)


def _fields(where, entry, allowed, problems):
    """Check `entry`'s keys and types against `allowed`."""
    if not isinstance(entry, dict):
        problems.append("%s must be an object" % where)
        return False
    for key, value in entry.items():
        if key.startswith("_"):
            continue
        if key not in allowed:
            problems.append("%s: unknown key %r" % (where, key))
        elif not _is(value, allowed[key]):
            problems.append("%s.%s must be %s"
                            % (where, key, _type_name(allowed[key])))
    return True


def _check_session_start(section, problems):
    """session_start.skip_labels: labels whose items the restart brief
    leaves out, each a non-empty string; identity_command: what the
    brief tells an unstamped worktree to run, not empty."""
    if not _fields("session_start", section, SESSION_START, problems):
        return
    skip = section.get("skip_labels")
    if isinstance(skip, list) and not all(
            isinstance(l, str) and l for l in skip):
        problems.append("session_start.skip_labels must be a list of "
                        "non-empty strings")
    command = section.get("identity_command")
    if isinstance(command, str) and not command.strip():
        problems.append("session_start.identity_command must not be empty")


def _check_identity(ident, problems):
    """identity.unattributed_domain: one "@domain", or a list of them."""
    if not isinstance(ident, dict):
        return
    domains = ident.get("unattributed_domain")
    if isinstance(domains, str):
        domains = [domains]
    if isinstance(domains, list):
        for d in domains:
            if not (isinstance(d, str) and d.startswith("@") and len(d) > 1
                    and not any(c.isspace() for c in d)):
                problems.append("identity.unattributed_domain: %r is not an "
                                "email domain such as \"@host.example.org\""
                                % (d,))


def _check_memory(memory, present, problems):
    """The `memory` section: where the agents' memories are shared."""
    if not _fields("memory", memory, MEMORY, problems) or not present:
        return
    for key in ("dir", "remote"):
        if key not in memory:
            problems.append("memory: missing %r" % key)
    for key in ("dir", "remote", "git_dir", "seed_dir", "ssh_key", "branch"):
        if isinstance(memory.get(key), str) and not memory[key].strip():
            problems.append("memory.%s must not be empty" % key)
    if isinstance(memory.get("labels"), list) and not all(
            isinstance(x, str) and x for x in memory["labels"]):
        problems.append("memory.labels must be a list of label names")
    for key in ("limit", "long_line"):
        if _is(memory.get(key), int) and memory[key] < 1:
            problems.append("memory.%s must be at least 1" % key)


def _check_quiet(quiet, present, problems):
    """The `quiet` section: where a shared host's holds are."""
    if not _fields("quiet", quiet, QUIET, problems) or not present:
        return
    if not isinstance(quiet.get("dir"), str) or not quiet["dir"].strip():
        problems.append("quiet: missing 'dir'")
    if _is(quiet.get("max_minutes"), int) and quiet["max_minutes"] < 1:
        problems.append("quiet.max_minutes must be at least 1")
    settle = quiet.get("settle")
    if settle is not None and not (
            settle and all(isinstance(a, str) and a for a in settle)):
        problems.append("quiet.settle must be a non-empty list of strings")
    if _is(quiet.get("settle_minutes"), int) and quiet["settle_minutes"] < 1:
        problems.append("quiet.settle_minutes must be at least 1")
    if "untimed" in quiet:
        _check_quiet_untimed(quiet["untimed"], problems)


def _check_quiet_untimed(entry, problems):
    """`quiet.untimed`: what a hold does to forge-untimed's scopes."""
    if not _fields("quiet.untimed", entry, QUIET_UNTIMED, problems):
        return
    mode = entry.get("default_on_hold")
    if isinstance(mode, str) and mode not in untimed.MODES:
        problems.append("quiet.untimed.default_on_hold must be one of %s"
                        % ", ".join(untimed.MODES))
    name = entry.get("slice")
    if isinstance(name, str) and not untimed.SLICE_RE.match(name):
        problems.append("quiet.untimed.slice must be a systemd slice's "
                        "name, ending .slice")


def _check_queue(queue, problems):
    """The `queue` section: forge-queue's queues."""
    if not _fields("queue", queue, QUEUE, problems):
        return
    if isinstance(queue.get("state_dir"), str) and \
            not queue["state_dir"].strip():
        problems.append("queue.state_dir must not be empty")
    if _is(queue.get("retain_days"), int) and queue["retain_days"] < 1:
        problems.append("queue.retain_days must be at least 1")
    for name, entry in (queue.get("queues") or {}).items():
        where = "queue.queues.%s" % name
        if not QUEUE_NAME_RE.match(name):
            problems.append("%s: a queue's name is lower case letters, "
                            "digits and hyphens" % where)
        if not _fields(where, entry, QUEUE_ENTRY, problems):
            continue
        for key in ("slots", "timeout_minutes"):
            if _is(entry.get(key), int) and entry[key] < 1:
                problems.append("%s.%s must be at least 1" % (where, key))
        if _is(entry.get("nice"), int) and not 0 <= entry["nice"] <= 19:
            problems.append("%s.nice must be from 0 to 19" % where)


# forge-stats (agent-forge #548): `part_line` reads a step's own part
# lines from its logs, a regex with named groups part, wall and cpu.
STATS = {"part_line": str}
# designs/0065: each named table of test units, for forge-units.
UNITS = {"table": str, "glob": str, "trace_ignore": list}


def _check_stats(stats, problems):
    """The `stats` section: how forge-stats reads a step's parts."""
    if not _fields("stats", stats, STATS, problems):
        return
    pattern = stats.get("part_line")
    if not isinstance(pattern, str):
        return
    try:
        compiled = re.compile(pattern)
    except re.error as error:
        problems.append("stats.part_line is not a regular expression: %s"
                        % error)
        return
    missing = [g for g in ("part", "wall", "cpu")
               if g not in compiled.groupindex]
    if missing:
        problems.append("stats.part_line needs the named groups part, "
                        "wall and cpu (missing: %s)" % ", ".join(missing))


def _check_units(units, problems):
    """The `units` section (designs/0065): each name a table of test
    units, its path and the glob that finds the units, both required;
    `trace_ignore`, if present, a list of non-empty globs."""
    if not isinstance(units, dict):
        problems.append("units must be an object")
        return
    for name, entry in units.items():
        where = "units.%s" % name
        if not _fields(where, entry, UNITS, problems):
            continue
        for key in ("table", "glob"):
            if key not in entry:
                problems.append("%s: missing %r" % (where, key))
            elif isinstance(entry[key], str) and not entry[key]:
                problems.append("%s.%s must not be empty" % (where, key))
        ignore = entry.get("trace_ignore")
        if isinstance(ignore, list) and not all(
                isinstance(g, str) and g for g in ignore):
            problems.append("%s.trace_ignore must be a list of globs"
                            % where)


def _check_stats_watch(watch, data, problems):
    """The `stats_watch` section: forge-stats-watch's figures, and the
    agent its issues are for."""
    where = "stats_watch"
    if not _fields(where, watch, STATS_WATCH, problems):
        return
    owner = watch.get("owner")
    if owner is None:
        problems.append("%s: missing 'owner'" % where)
    elif isinstance(owner, str) and owner not in data["agents"]:
        problems.append("%s.owner %r is not an agent" % (where, owner))
    name = watch.get("as")
    if name is None:
        name = data.get("merge", {}).get("merger", "Merger")
    if isinstance(name, str) and name not in data["agents"] \
            and name not in data.get("machinery", {}):
        problems.append("%s.as %r is not an agent or machinery (it "
                        "defaults to the Merger)" % (where, name))
    for key in ("window_hours", "baseline_days", "remind_hours",
                "min_samples"):
        if _is(watch.get(key), int) and watch[key] < 1:
            problems.append("%s.%s must be at least 1" % (where, key))
    if isinstance(watch.get("label"), str) and not watch["label"].strip():
        problems.append("%s.label must not be empty" % where)
    for to in watch.get("notify") or [] \
            if isinstance(watch.get("notify"), list) else []:
        if not isinstance(to, str) or not to.strip() or (
                to not in data["agents"] and "@" not in to):
            problems.append("%s.notify: %r is not an agent or an XMPP "
                            "address" % (where, to))
    for room in watch.get("notify_rooms") or [] \
            if isinstance(watch.get("notify_rooms"), list) else []:
        if not isinstance(room, str) or "@" not in room or "/" in room:
            problems.append("%s.notify_rooms: %r is not a room's JID"
                            % (where, room))
    hours = watch.get("window_hours")
    hours = hours if _is(hours, int) else 6
    for figure, rules in (watch.get("figures") or {}).items():
        at = "%s.figures.%s" % (where, figure)
        if figure not in STATS_WATCH_FIGURES:
            problems.append("%s: unknown figure (one of %s)"
                            % (at, ", ".join(STATS_WATCH_FIGURES)))
            continue
        if not isinstance(rules, dict):
            problems.append("%s must be an object" % at)
            continue
        for key, value in rules.items():
            if key.startswith("_"):
                continue
            if key == "owner":
                if not isinstance(value, str) or value not in data["agents"]:
                    problems.append("%s.owner %r is not an agent"
                                    % (at, value))
                continue
            if key not in STATS_WATCH_FIGURES[figure]:
                problems.append("%s: unknown key %r" % (at, key))
            elif key == "step":
                if not isinstance(value, str) or not value.strip():
                    problems.append("%s.step must be a step's name" % at)
            elif key == "part":
                # agent-forge #548: one part of `step`, as its log's
                # part lines name it (stats.part_line).
                if not isinstance(value, str) or not value.strip():
                    problems.append("%s.part must be a part's name" % at)
                elif "step" not in rules:
                    problems.append("%s.part needs %s.step" % (at, at))
                elif not (data.get("stats") or {}).get("part_line"):
                    problems.append("%s.part needs stats.part_line" % at)
            elif key == "short_hours":
                if not _is(value, int) or not 1 <= value < hours:
                    problems.append("%s.short_hours must be a whole number "
                                    "of hours from 1 to under window_hours "
                                    "(%d)" % (at, hours))
            elif not _is(value, (int, float)) or value <= 0:
                problems.append("%s.%s must be a number above 0"
                                % (at, key))
            elif key == "ratio" and value <= 1:
                problems.append("%s.ratio must be more than 1" % at)


def _check_nightly(nightly, data, problems):
    """The `nightly` section: forge-nightly's workflow and job, who owns
    which of its steps, and when it retries and escalates."""
    where = "nightly"
    if not _fields(where, nightly, NIGHTLY, problems):
        return
    for key in ("workflow", "job"):
        if key not in nightly:
            problems.append("%s: missing %r" % (where, key))
        elif isinstance(nightly[key], str) and not nightly[key].strip():
            problems.append("%s.%s must not be empty" % (where, key))
    if isinstance(nightly.get("workflow"), str) and nightly["workflow"] \
            and not WORKFLOW_FILE_RE.match(nightly["workflow"]):
        problems.append("%s.workflow must be the workflow's file name, "
                        "such as ci.yaml" % where)
    if not isinstance(data.get("router", {}).get("owners", {}).get(
            "triage"), str):
        problems.append("%s needs router.owners.triage: a failed step "
                        "that `owners` doesn't name is hers" % where)
    for pattern, agent in (nightly.get("owners") or {}).items():
        if pattern.startswith("_"):
            continue
        if not isinstance(agent, str) or agent not in data["agents"]:
            problems.append("%s.owners.%s: %r is not an agent"
                            % (where, pattern, agent))
    labels = nightly.get("labels")
    if isinstance(labels, list) and not all(
            isinstance(l, str) and l.strip() for l in labels):
        problems.append("%s.labels must be a list of label names" % where)
    jobs = nightly.get("release_jobs")
    if isinstance(jobs, list) and not (jobs and all(
            isinstance(j, str) and j.strip() for j in jobs)):
        problems.append("%s.release_jobs must be a non-empty list of job "
                        "names" % where)
    if _is(nightly.get("retry_hours"), int) and nightly["retry_hours"] < 1:
        problems.append("%s.retry_hours must be at least 1" % where)
    hours = nightly.get("escalate_hours")
    if isinstance(hours, list) and not (
            1 <= len(hours) <= 2
            and all(_is(h, int) and h >= 1 for h in hours)
            and hours == sorted(set(hours))):
        problems.append("%s.escalate_hours must be one or two whole "
                        "numbers of hours, at least 1, rising (the "
                        "developers, then the owner)" % where)
    if isinstance(nightly.get("tell_owner"), str) \
            and not nightly["tell_owner"].strip():
        problems.append("%s.tell_owner must not be empty" % where)
    # designs/0051: one lead, an issue per step, a notice in a room.
    lead = nightly.get("lead")
    if isinstance(lead, str) and lead not in data["agents"]:
        problems.append("%s.lead %r is not an agent" % (where, lead))
    if nightly.get("step_issues") is True and lead is None:
        problems.append("%s.step_issues needs %s.lead" % (where, where))
    if isinstance(nightly.get("announce"), str) \
            and not nightly["announce"].strip():
        problems.append("%s.announce must not be empty" % where)
    side = nightly.get("side")
    if isinstance(side, dict):
        for key in side:
            if key not in ("jobs", "inputs", "issues", "title"):
                problems.append("%s.side.%s is not a key" % (where, key))
        jobs = side.get("jobs")
        if not (isinstance(jobs, list) and jobs and all(
                isinstance(j, str) and j.strip() for j in jobs)):
            problems.append("%s.side.jobs must be a non-empty list of job "
                            "names" % where)
        inputs = side.get("inputs")
        if not (isinstance(inputs, dict) and inputs and all(
                isinstance(k, str) and isinstance(v, str)
                for k, v in inputs.items())):
            problems.append("%s.side.inputs must be a non-empty object of "
                            "the workflow's inputs, each a string" % where)
        for key in ("issues", "title"):
            if not (isinstance(side.get(key), str) and side[key].strip()):
                problems.append("%s.side.%s must be a non-empty string"
                                % (where, key))
        if isinstance(side.get("issues"), str):
            try:
                re.compile(side["issues"])
            except re.error as error:
                problems.append("%s.side.issues is not a pattern: %s"
                                % (where, error))
    name = nightly.get("as")
    if name is None:
        name = data.get("merge", {}).get("merger", "Merger")
    if isinstance(name, str) and name not in data["agents"] \
            and name not in data.get("machinery", {}):
        problems.append("%s.as %r is not an agent or machinery (it "
                        "defaults to the Merger)" % (where, name))


def check(data):
    """Every problem with `data`, a parsed configuration; [] if none."""
    problems = []
    if not isinstance(data, dict):
        return ["the configuration must be a JSON object"]
    for key, (kinds, required) in TOP.items():
        if key not in data:
            if required:
                problems.append("missing %r" % key)
        elif not _is(data[key], kinds):
            problems.append("%r must be %s" % (key, _type_name(kinds)))
    for key in data:
        if not key.startswith("_") and key not in TOP:
            problems.append("unknown key %r" % key)
    if problems:
        return problems
    if not NAME_RE.match(data["project"]):
        problems.append("project %r must be lower case letters, digits and "
                        "hyphens" % data["project"])
    if not REPO_RE.match(data["repo"]):
        problems.append("repo %r must be owner/name" % data["repo"])
    _fields("naming", data.get("naming", {}), NAMING, problems)
    _fields("identity", data.get("identity", {}), IDENTITY, problems)
    _check_identity(data.get("identity", {}), problems)
    router = data.get("router", {})
    if _fields("router", router, ROUTER, problems):
        if isinstance(router.get("idle_offer"), dict):
            _check_idle_offer(router["idle_offer"], data["agents"],
                              problems)
        if isinstance(router.get("merge_notice"), dict):
            _check_merge_notice(router["merge_notice"], problems)
        if isinstance(router.get("busy_backlog"), dict):
            _check_busy_backlog(router["busy_backlog"], problems)
        if isinstance(router.get("stuck"), dict):
            _check_stuck(router["stuck"], problems)
        if isinstance(router.get("owners"), dict):
            _check_owners(router["owners"], data["agents"], problems)
        if isinstance(router.get("unreviewed"), dict):
            _check_unreviewed(router["unreviewed"], router, problems)
        if isinstance(router.get("red_first"), dict):
            _check_red_first(router["red_first"], problems)
            if router["red_first"].get("everyone") is True and not (
                    data.get("nightly") or {}).get("step_issues") is True:
                problems.append("router.red_first.everyone needs "
                                "nightly.step_issues")
        if router.get("review_waiting_heads") is True and not isinstance(
                (data.get("checks") or {}).get("max_wait_minutes"), int):
            problems.append("router.review_waiting_heads needs "
                            "checks.max_wait_minutes")
        if isinstance(router.get("nightly_wake"), dict):
            _check_nightly_wake(router["nightly_wake"], "nightly" in data,
                                problems)
        if isinstance(router.get("escalate"), dict):
            _check_escalate(router["escalate"], problems)
        if isinstance(router.get("issue_blocked_by"), str) and \
                router["issue_blocked_by"] not in ISSUE_BLOCKED_BY:
            problems.append("router.issue_blocked_by must be one of %s"
                            % ", ".join(ISSUE_BLOCKED_BY))
        if _is(router.get("forget_minutes"), int) and \
                router["forget_minutes"] < 0:
            problems.append("router.forget_minutes must be at least 0")
        if isinstance(router.get("quiet_labels"), list) and not all(
                isinstance(l, str) and l for l in router["quiet_labels"]):
            problems.append("router.quiet_labels must be a list of label "
                            "names")
    merge = data.get("merge", {})
    if _fields("merge", merge, MERGE, problems):
        for i, argv in enumerate(merge.get("gate", [])):
            if not (isinstance(argv, list) and argv
                    and all(isinstance(a, str) for a in argv)):
                problems.append("merge.gate[%d] must be a non-empty list of "
                                "strings" % i)
        if isinstance(merge.get("mode"), str) and \
                merge["mode"] not in ("auto", "manual"):
            problems.append("merge.mode must be auto or manual")
        if isinstance(merge.get("approval"), str):
            if merge["approval"] not in ("reviewer", "green"):
                problems.append("merge.approval must be reviewer or green")
            elif merge["approval"] == "green" \
                    and merge.get("own_head_green") is False:
                problems.append("merge.approval green needs own_head_green")
        _check_gate_tier(data, problems)
        if isinstance(merge.get("train_branch"), str) and (
                not TOPS_BRANCH_RE.match(merge["train_branch"])
                or ".." in merge["train_branch"]
                or "//" in merge["train_branch"]):
            problems.append("merge.train_branch must be a branch name's "
                            "start ending in / or -, such as %s"
                            % DEFAULT_TOPS_BRANCH)
        name = merge.get("merger")
        if isinstance(name, str) and name not in data.get("machinery", {}):
            problems.append("merge.merger %r is not in machinery" % name)
        if isinstance(merge.get("stall_alert"), dict):
            _check_stall_alert(merge["stall_alert"], data["agents"], problems)
        if isinstance(merge.get("code_owner_ask"), dict):
            _check_code_owner_ask(merge, problems)
        if merge.get("area_reviewers") not in (None, False):
            _check_area_reviewers(merge, data, problems)
        if merge.get("code_owner_sequence") is True and \
                merge.get("code_owners") is not True:
            problems.append("merge.code_owner_sequence needs "
                            "merge.code_owners")
        if merge.get("test_ahead") is True and not isinstance(
                data.get("checks"), dict):
            problems.append("merge.test_ahead needs checks: the build "
                            "check runs the predictions")
        if isinstance(merge.get("test_ahead"), dict):
            given = merge["test_ahead"]
            _fields("merge.test_ahead", given, TEST_AHEAD, problems)
            if given.get("trains") == "off" and "trains_within" in given:
                problems.append("merge.test_ahead.trains_within needs "
                                "trains")
            # designs/0050: what applies is checked, defaults included.
            ahead = test_ahead(data)
            _check_test_ahead(ahead, data.get("checks"), problems)
            if ahead.get("stacks") is True and (
                    "stacks" not in merge
                    or not _is(ahead.get("batch"), int)
                    or ahead["batch"] < 2):
                # designs/0035: a layer joins its base's batch, so there
                # must be stacks and batches.
                problems.append("merge.test_ahead.stacks needs merge.stacks "
                                "and merge.test_ahead.batch above 1")
            if ahead.get("blocked_by") is True and (
                    not _is(ahead.get("batch"), int) or ahead["batch"] < 2):
                # designs/0035, first amendment: it joins its blocker's
                # batch, so there must be batches.
                problems.append("merge.test_ahead.blocked_by needs "
                                "merge.test_ahead.batch above 1")
        for key in ("yield_after_hand_back", "yield_cap"):
            if _is(merge.get(key), int) and merge[key] < 1:
                problems.append("merge.%s must be at least 1" % key)
        if "yield_cap" in merge and "yield_after_hand_back" not in merge:
            problems.append("merge.yield_cap needs merge.yield_after_hand_back")
        if _is(merge.get("resolve_slots"), int) and merge["resolve_slots"] < 0:
            # 0 is no limit (designs/0012, amendment of 2026-11-12).
            problems.append("merge.resolve_slots must be at least 0")
        if _is(merge.get("resolve_slot_minutes"), (int, float)) \
                and merge["resolve_slot_minutes"] <= 0:
            problems.append("merge.resolve_slot_minutes must be above 0")
        if merge.get("resolve_slot_on") not in (None, "hand-back", "push"):
            problems.append('merge.resolve_slot_on must be "hand-back" or '
                            '"push"')
        if "resolve_slot_on" in merge and not merge.get("resolve_slots"):
            problems.append("merge.resolve_slot_on needs merge.resolve_slots")
        if "resolve_slot_minutes" in merge and not merge.get("resolve_slots"):
            problems.append("merge.resolve_slot_minutes needs "
                            "merge.resolve_slots")
        if isinstance(merge.get("right_of_way"), dict):
            row = merge["right_of_way"]
            _fields("merge.right_of_way", row, RIGHT_OF_WAY, problems)
            for key in RIGHT_OF_WAY:
                if _is(row.get(key), int) and row[key] < 1:
                    problems.append("merge.right_of_way.%s must be at least 1"
                                    % key)
        if isinstance(merge.get("age_first"), dict):
            age = merge["age_first"]
            _fields("merge.age_first", age, AGE_FIRST, problems)
            if _is(age.get("after_minutes"), int) and age["after_minutes"] < 1:
                problems.append("merge.age_first.after_minutes must be at "
                                "least 1")
        if isinstance(merge.get("stacks"), dict):
            stacks = merge["stacks"]
            _fields("merge.stacks", stacks, STACKS, problems)
            if _is(stacks.get("max_run"), int) and stacks["max_run"] < 0:
                problems.append("merge.stacks.max_run must be at least 0")
            if _is(stacks.get("wait_hours"), int) and \
                    not 1 <= stacks["wait_hours"] <= 168:
                problems.append("merge.stacks.wait_hours must be 1 to 168")
            if stacks.get("predict_restacked") is True and \
                    "test_ahead" not in merge:
                # designs/0042: it changes only the predictions.
                problems.append("merge.stacks.predict_restacked needs "
                                "merge.test_ahead")
        _check_merge_0026(merge, data, problems)
    for name, allowed in (("labels", LABELS), ("relay", RELAY)):
        section = data.get(name, {})
        for key, kinds in allowed.items():
            if key in section and not _is(section[key], kinds):
                problems.append("%s.%s must be %s"
                                % (name, key, _type_name(kinds)))
    labels = data.get("labels", {})
    if isinstance(labels, dict) and labels.get("merger_next") \
            and not _merger_first_on(data):
        # designs/0043: only a check that puts the Merger's pull request
        # first reads it.
        problems.append("labels.merger_next needs checks.merger_first "
                        "or merge.test_ahead")
    if _is(data.get("relay", {}).get("remind_seconds"), int) and \
            data["relay"]["remind_seconds"] < 1:
        problems.append("relay.remind_seconds must be at least 1")
    checks = data.get("checks", {})
    _check_checks(checks, data, problems)
    if isinstance(checks.get("instances"), dict):
        _check_instances(checks["instances"], data, problems)
    _check_receiver(data.get("receiver", {}), problems)
    receiver = data.get("receiver")
    sweep_as = receiver.get("sweep_as") if isinstance(receiver, dict) \
        else None
    if isinstance(sweep_as, str) and sweep_as not in data.get("machinery",
                                                              {}):
        problems.append("receiver.sweep_as %r is not in machinery"
                        % sweep_as)
    closing = data.get("closing_keywords", {})
    if _fields("closing_keywords", closing, CLOSING_KEYWORDS, problems):
        for key in CLOSING_KEYWORDS:
            if isinstance(closing.get(key), str) and not closing[key].strip():
                problems.append("closing_keywords.%s must not be empty" % key)
    settings = data.get("host_settings", {})
    if _fields("host_settings", settings, HOST_SETTINGS, problems):
        for i, entry in enumerate(settings.get("files", [])):
            where = "host_settings.files[%d]" % i
            if not _fields(where, entry, HOST_FILE, problems):
                continue
            for key in ("from", "to"):
                if key not in entry:
                    problems.append("%s: missing %r" % (where, key))
                elif entry[key].startswith("/") or ".." in entry[key].split("/"):
                    problems.append("%s.%s must be a relative path inside "
                                    "its tree" % (where, key))
            if "mode" in entry and not MODE_RE.match(entry["mode"]):
                problems.append("%s.mode must be octal, like \"0644\""
                                % where)
        for host, rel in settings.get("crontabs", {}).items():
            where = "host_settings.crontabs[%r]" % host
            if not host or "." in host:
                problems.append("%s: a host is its short name, with no dot"
                                % where)
            if not isinstance(rel, str) or not rel or rel.startswith("/") \
                    or ".." in rel.split("/"):
                problems.append("%s must be a relative path inside its tree"
                                % where)
        if not all(isinstance(k, str) for k in settings.get("host_keys", [])):
            problems.append("host_settings.host_keys must be a list of "
                            "strings")
    _check_memory(data.get("memory", {}), "memory" in data, problems)
    if "session_start" in data:
        _check_session_start(data["session_start"], problems)
    _check_quiet(data.get("quiet", {}), "quiet" in data, problems)
    _check_queue(data.get("queue", {}), problems)
    if "stats_watch" in data:
        _check_stats_watch(data["stats_watch"], data, problems)
    if "stats" in data:
        _check_stats(data["stats"], problems)
    if "nightly" in data:
        _check_nightly(data["nightly"], data, problems)
    if "units" in data:
        _check_units(data["units"], problems)
    docs = data.get("docs", {})
    for key, kinds in DOCS.items():
        if key in docs and not _is(docs[key], kinds):
            problems.append("docs.%s must be %s" % (key, _type_name(kinds)))
    if isinstance(docs.get("paths"), list) and \
            not all(isinstance(p, str) and p for p in docs["paths"]):
        problems.append("docs.paths must be a list of path globs")
    if _is(docs.get("width"), int) and docs["width"] < 1:
        problems.append("docs.width must be at least 1")
    suffix = data.get("naming", {}).get("app_slug_suffix")
    if not data["agents"]:
        problems.append("agents must name at least one agent")
    for name, entry in data["agents"].items():
        where = "agents.%s" % name
        if not AGENT_RE.match(name):
            problems.append("%s: an agent's name is letters and digits, "
                            "starting with a letter" % where)
        if not _fields(where, entry, AGENT, problems):
            continue
        kind = entry.get("kind", "developer")
        if kind not in KINDS:
            problems.append("%s.kind must be one of %s"
                            % (where, ", ".join(KINDS)))
        if "reviews" in entry:
            if kind != "reviewer":
                problems.append("%s.reviews: only a reviewer reviews paths"
                                % where)
            elif not all(isinstance(g, str) and g for g in entry["reviews"]):
                problems.append("%s.reviews must be a list of path globs"
                                % where)
        if "twins" in entry and not all(isinstance(s, str) and s
                                        for s in entry["twins"]):
            problems.append("%s.twins must be a list of session names"
                            % where)
        if isinstance(entry.get("areas"), dict) and _fields(
                where + ".areas", entry["areas"], AREAS, problems):
            for key, what in (("paths", "path globs"),
                              ("labels", "label names")):
                values = entry["areas"].get(key)
                if isinstance(values, list) and not all(
                        isinstance(v, str) and v for v in values):
                    problems.append("%s.areas.%s must be a list of %s"
                                    % (where, key, what))
        if "slug" not in entry and not suffix:
            problems.append("%s: no slug, and no naming.app_slug_suffix to "
                            "make one" % where)
    prefix = data.get("naming", {}).get("session_prefix", "")
    holders = {}
    for name, entry in data["agents"].items():
        if not isinstance(entry, dict):
            continue
        twins = entry.get("twins", [])
        for session in [entry.get("session_name") or prefix + name] \
                + (twins if isinstance(twins, list) else []):
            if isinstance(session, str):
                holders.setdefault(session, []).append(name)
    for session in sorted(holders):
        if len(holders[session]) > 1:
            problems.append("session %s is named more than once (%s): "
                            "the relay wakes a name only when one session "
                            "holds it" % (session,
                                          ", ".join(holders[session])))
    for name, entry in data["agents"].items():
        away = entry.get("away") if isinstance(entry, dict) else None
        if not isinstance(away, str):
            continue
        where = "agents.%s.away" % name
        other = data["agents"].get(away)
        if away == name or not isinstance(other, dict):
            problems.append("%s: %r is not another agent" % (where, away))
        elif other.get("away"):
            problems.append("%s: %s is away too; a stand-in must be here"
                            % (where, away))
        elif entry.get("kind", "developer") == "reviewer" \
                and other.get("kind", "developer") != "reviewer":
            problems.append("%s: %s reviews, so her stand-in must be a "
                            "reviewer" % (where, name))
    for name, entry in data.get("machinery", {}).items():
        where = "machinery.%s" % name
        if _fields(where, entry, APP, problems) and "slug" not in entry \
                and not suffix:
            problems.append("%s: no slug, and no naming.app_slug_suffix to "
                            "make one" % where)
    clash = set(data["agents"]) & set(data.get("machinery", {}))
    for name in sorted(clash):
        problems.append("%s is both an agent and machinery" % name)
    return problems


def _argv(value):
    """Whether `value` is a non-empty list of strings whose first names a
    tool as forge-cron-run takes one: a bare name, no path."""
    return (isinstance(value, list) and value
            and all(isinstance(a, str) and a for a in value)
            and "/" not in value[0] and not value[0].startswith("."))


def _strings(value):
    """Whether `value` is a non-empty list of non-empty strings."""
    return (isinstance(value, list) and bool(value)
            and all(isinstance(x, str) and x.strip() for x in value))


def _check_board_unreviewed(data, problems):
    """merge.resolve.board_unreviewed (designs/0056 item 3): a
    resolution boards as its train's last member, and the members ahead
    of it go in as one train on its top's green, so it needs live trains
    merged as one."""
    ahead = test_ahead(data)
    if ahead is None or ahead.get("trains") != "live" \
            or ahead.get("train_merge") is not True:
        problems.append("merge.resolve.board_unreviewed needs "
                        "merge.test_ahead with trains \"live\" and "
                        "train_merge: an unreviewed resolution boards only "
                        "as a train's last member")


def _check_merge_0026(merge, data, problems):
    """The `merge` settings of designs/0026."""
    names = set(data.get("agents") or {}) | set(data.get("machinery") or {})
    rules = merge.get("resolve")
    if isinstance(rules, dict):
        _fields("merge.resolve", rules, RESOLVE, problems)
        globs = rules.get("union")
        if isinstance(globs, list) and not all(
                isinstance(g, str) and g.strip() for g in globs):
            problems.append("merge.resolve.union must be a list of path "
                            "globs")
        if rules.get("board_unreviewed") is True:
            _check_board_unreviewed(data, problems)
        rules = rules.get("regenerate")
        where_rules = "merge.resolve.regenerate"
    else:
        where_rules = "merge.resolve"
    if isinstance(rules, list):
        for i, rule in enumerate(rules):
            where = "%s[%d]" % (where_rules, i)
            if not _fields(where, rule, RESOLVE_RULE, problems):
                continue
            for key in RESOLVE_RULE:
                if key not in rule:
                    problems.append("%s: missing %r" % (where, key))
                elif not _strings(rule[key]):
                    problems.append("%s.%s must be a non-empty list of "
                                    "strings" % (where, key))
    labels = merge.get("hold_labels")
    if isinstance(labels, list) and not all(
            isinstance(l, str) and l.strip() for l in labels):
        problems.append("merge.hold_labels must be a list of label names")
    labels = merge.get("only_labels")
    if isinstance(labels, list) and not all(
            isinstance(l, str) and l.strip() for l in labels):
        problems.append("merge.only_labels must be a list of label names")
    if isinstance(merge.get("blocked_by"), str) and \
            merge["blocked_by"] not in BLOCKED_BY:
        problems.append("merge.blocked_by must be one of %s"
                        % ", ".join(BLOCKED_BY))
    said = merge.get("said_since")
    if isinstance(said, dict):
        _fields("merge.said_since", said, SAID_SINCE, problems)
        if isinstance(said.get("quiet"), list):
            for name in said["quiet"]:
                if not isinstance(name, str) or name not in names:
                    problems.append("merge.said_since.quiet: %r is not an "
                                    "agent or machinery" % (name,))
    for key in ("ci_never_started", "queued_stall_minutes"):
        if _is(merge.get(key), int) and merge[key] < 1:
            problems.append("merge.%s must be at least 1" % key)
    factor = merge.get("stall_run_factor")
    if _is(factor, (int, float)) and not (math.isfinite(factor)
                                          and factor >= 0):
        problems.append("merge.stall_run_factor must be 0 or more")
    if isinstance(merge.get("read_as"), str) and merge["read_as"] not in names:
        problems.append("merge.read_as %r is not an agent or machinery"
                        % merge["read_as"])


def _check_stall_alert(alert, agents, problems):
    """merge.stall_alert: whom the Merger tells of a stalled queue, and
    how its issue looks. Only agents can be told: the relay reaches
    sessions, and machinery has none."""
    where = "merge.stall_alert"
    _fields(where, alert, STALL_ALERT, problems)
    tell = alert.get("tell")
    if isinstance(tell, list):
        for name in tell:
            if not isinstance(name, str) or name not in agents:
                problems.append("%s.tell: %r is not an agent" % (where, name))
    for key in ("retell_minutes", "owner_after_minutes"):
        if _is(alert.get(key), int) and alert[key] < 1:
            problems.append("%s.%s must be at least 1" % (where, key))
    if isinstance(alert.get("title"), str) and not alert["title"].strip():
        problems.append("%s.title must not be empty" % where)
    labels = alert.get("labels")
    if isinstance(labels, list) and not all(
            isinstance(l, str) and l.strip() for l in labels):
        problems.append("%s.labels must be a list of label names" % where)


def _check_escalate(escalate, problems):
    """router.escalate (designs/0049)."""
    where = "router.escalate"
    if not _fields(where, escalate, ESCALATE, problems):
        return
    if "after_reminders" not in escalate and \
            "undelivered_minutes" not in escalate:
        problems.append("%s needs after_reminders or undelivered_minutes"
                        % where)
    for key, low in (("after_reminders", 1), ("undelivered_minutes", 30)):
        if _is(escalate.get(key), int) and escalate[key] < low:
            problems.append("%s.%s must be at least %d" % (where, key, low))
    for key in ("label", "to"):
        if isinstance(escalate.get(key), str) and not escalate[key].strip():
            problems.append("%s.%s must not be empty" % (where, key))


def _check_area_reviewers(merge, data, problems):
    """merge.area_reviewers (designs/0058): the Merger holds a pull
    request for the reviewers whose `reviews` globs match its paths, so
    one of them must have some."""
    where = "merge.area_reviewers"
    setting = merge["area_reviewers"]
    if isinstance(setting, dict):
        _fields(where, setting, AREA_REVIEWERS, problems)
        ignore = setting.get("ignore")
        if isinstance(ignore, list) and not all(
                isinstance(g, str) and g.strip() for g in ignore):
            problems.append("%s.ignore must be a list of path globs" % where)
    agents = data.get("agents") or {}
    if not any(isinstance(e, dict) and e.get("kind") == "reviewer"
               and e.get("reviews") for e in agents.values()):
        problems.append("%s needs a reviewer with reviews" % where)
    if isinstance(setting, dict) and setting.get("general") is True and \
            not any(isinstance(e, dict) and e.get("kind") == "reviewer"
                    and not e.get("reviews") for e in agents.values()):
        problems.append("%s.general needs a reviewer without reviews"
                        % where)


def _check_code_owner_ask(merge, problems):
    """merge.code_owner_ask (agent-forge #153): the issue the Merger
    opens for a pull request it holds for a code owner."""
    where = "merge.code_owner_ask"
    ask = merge["code_owner_ask"]
    _fields(where, ask, CODE_OWNER_ASK, problems)
    if merge.get("code_owners") is not True:
        problems.append("%s needs merge.code_owners" % where)
    if isinstance(ask.get("title"), str) and "{pr}" not in ask["title"]:
        problems.append("%s.title must name the pull request: {pr}" % where)
    labels = ask.get("labels")
    if isinstance(labels, list) and not all(
            isinstance(l, str) and l.strip() for l in labels):
        problems.append("%s.labels must be a list of label names" % where)


def _check_step_alert(alert, data, problems, where):
    """checks.step_alert (designs/0019)."""
    if not _fields(where, alert, STEP_ALERT, problems):
        return
    growth = alert.get("growth")
    if _is(growth, (int, float)) and not isinstance(growth, bool) \
            and growth <= 1:
        problems.append("%s.growth must be above 1" % where)
    for key, low in (("min_seconds", 0), ("min_runs", 1)):
        if isinstance(alert.get(key), int) and alert[key] < low:
            problems.append("%s.%s must be at least %d" % (where, key, low))
    # The verdicts it reads are kept 21 days, and one is the recent day.
    days = alert.get("window_days")
    if isinstance(days, int) and not 1 <= days <= 20:
        problems.append("%s.window_days must be 1 to 20" % where)
    if isinstance(alert.get("labels"), list) and not all(
            isinstance(label, str) and label for label in alert["labels"]):
        problems.append("%s.labels must be label names" % where)
    owner = alert.get("owner")
    if isinstance(owner, str) and owner not in data.get("agents", {}):
        problems.append("%s.owner %r is not an agent" % (where, owner))


def _check_write_refused_alert(alert, data, problems, where):
    """checks.write_refused_alert (agent-forge #707): only agents can be
    told, as with merge.stall_alert, and at least one must be."""
    if not _fields(where, alert, WRITE_REFUSED_ALERT, problems):
        return
    tell = alert.get("tell")
    if not tell:
        problems.append("%s.tell must name at least one agent" % where)
    elif isinstance(tell, list):
        for name in tell:
            if not isinstance(name, str) or name not in (
                    data.get("agents") or {}):
                problems.append("%s.tell: %r is not an agent" % (where, name))
    for key in ("after_minutes", "retell_minutes"):
        if _is(alert.get(key), int) and alert[key] < 1:
            problems.append("%s.%s must be at least 1" % (where, key))


def _check_flake_issue(flake, data, problems, where):
    """checks.flake_issue (agent-forge #287): its labels are label
    names, its owner an agent, and it needs merge.test_ahead.retry_red,
    without which no step is ever run again."""
    if not _fields(where, flake, FLAKE_ISSUE, problems):
        return
    if isinstance(flake.get("labels"), list) and not all(
            isinstance(label, str) and label for label in flake["labels"]):
        problems.append("%s.labels must be label names" % where)
    owner = flake.get("owner")
    if isinstance(owner, str) and owner not in data.get("agents", {}):
        problems.append("%s.owner %r is not an agent" % (where, owner))
    ahead = test_ahead(data) or {}
    if ahead.get("retry_red") is not True:
        problems.append("%s needs merge.test_ahead.retry_red: without it "
                        "no step is run again, so none can flake" % where)


def _check_publish_results(block, problems, where):
    """checks.publish_results (designs/0071): a list of relative globs
    that can't leave the results directory, and sizes."""
    if not _fields(where, block, PUBLISH_RESULTS, problems):
        return
    files = block.get("files")
    if not isinstance(files, list) or not files:
        problems.append("%s.files must be a list of one glob or more" % where)
        files = files if isinstance(files, list) else []
    for glob in files:
        if not isinstance(glob, str) or not glob:
            problems.append("%s.files: %r is not a glob" % (where, glob))
        elif glob.startswith("/") or ".." in glob.split("/"):
            problems.append("%s.files: %r must be relative to the results "
                            "directory, without .." % (where, glob))
    for key in ("max_bytes", "file_max_bytes"):
        if isinstance(block.get(key), str) and not SIZE_RE.match(block[key]):
            problems.append("%s.%s must be a size such as 20M "
                            "(K, M, G or T)" % (where, key))


def _check_checks(checks, data, problems, where="checks"):
    """The `checks` section, or a block of `checks.instances`, whose
    problems then name it as `where`."""
    for key, kinds in CHECKS.items():
        if key in checks and not _is(checks[key], kinds):
            problems.append("%s.%s must be %s" % (where, key, _type_name(kinds)))
    for key in ("slots", "step_timeout_minutes", "depends_minutes",
                "max_wait_minutes", "scoped_minutes"):
        if _is(checks.get(key), int) and checks[key] < 1:
            problems.append("%s.%s must be at least 1" % (where, key))
    if _is(checks.get("cpu_weight"), int) \
            and not 0 <= checks["cpu_weight"] <= 10000:
        problems.append("%s.cpu_weight must be 0 (none) or 1 to 10000" % where)
    if _is(checks.get("cache_prune_minutes"), int) \
            and checks["cache_prune_minutes"] < 0:
        problems.append("%s.cache_prune_minutes must be 0 (after every run) "
                        "or more" % where)
    quota = checks.get("cpu_quota")
    if (_is(quota, int) and quota < 1) or (
            isinstance(quota, str) and quota != "share"):
        problems.append("%s.cpu_quota must be a number of CPUs (1 or more), "
                        "\"share\" or null" % where)
    if _is(checks.get("merger_cpu_weight"), int):
        floor = checks["cpu_weight"] if _is(checks.get("cpu_weight"), int) \
            else 1000
        if not max(1, floor) <= checks["merger_cpu_weight"] <= 10000:
            problems.append("%s.merger_cpu_weight must be at least "
                            "cpu_weight (%d) and at most 10000"
                            % (where, max(1, floor)))
    if _is(checks.get("main_cpu_weight"), int):
        floor = checks["cpu_weight"] if _is(checks.get("cpu_weight"), int) \
            else 1000
        if not max(1, floor) <= checks["main_cpu_weight"] <= 10000:
            problems.append("%s.main_cpu_weight must be at least "
                            "cpu_weight (%d) and at most 10000"
                            % (where, max(1, floor)))
    if isinstance(checks.get("docker_slices"), dict):
        slices = checks["docker_slices"]
        _fields(where + ".docker_slices", slices, DOCKER_SLICES, problems)
        for key in DOCKER_SLICES:
            if not isinstance(slices.get(key), str) \
                    or not slices[key].endswith(".slice"):
                problems.append("%s.docker_slices.%s must name a slice "
                                "(\"<name>.slice\")" % (where, key))
    if isinstance(checks.get("fast_lane"), dict):
        _check_fast_lane(checks, problems, where)
    if isinstance(checks.get("quick"), dict) and where == "checks":
        _check_quick(checks, data, problems)
    if isinstance(checks.get("merge_only"), dict) and where == "checks":
        _check_merge_only(checks, problems)
    if isinstance(checks.get("helpers"), dict) and where == "checks":
        _check_helpers(checks["helpers"], data, problems)
    if isinstance(checks.get("warm"), dict):
        _check_warm(checks, problems, where)
    if isinstance(checks.get("reuse"), dict):
        _check_reuse(checks, problems, where)
    if isinstance(checks.get("fresh"), dict):
        _check_fresh(checks, problems, where)
    if isinstance(checks.get("main"), str) \
            and checks["main"] not in MAIN_MODES:
        problems.append("%s.main must be one of %s"
                        % (where, ", ".join(MAIN_MODES)))
    if isinstance(checks.get("main_red_issue"), dict):
        _fields(where + ".main_red_issue", checks["main_red_issue"],
                MAIN_RED_ISSUE, problems)
        if checks.get("main", "needed") not in ("every", "newest") \
                and not checks.get("depends"):
            problems.append("%s.main_red_issue needs %s.main \"every\" or "
                            "\"newest\" (or %s.depends): otherwise the "
                            "default branch is never checked"
                            % (where, where, where))
    if isinstance(checks.get("pull_requests"), dict):
        if where == "checks":
            problems.append("checks.pull_requests: only an instance may set "
                            "it, since the Merger requires checks.context "
                            "on every head")
        else:
            _check_pull_requests(checks["pull_requests"], problems,
                                 where + ".pull_requests")
    if checks.get("main_paths") is True:
        if where == "checks":
            problems.append("checks.main_paths: only an instance may set "
                            "it, since the Merger's context checks every "
                            "default-branch head it needs")
        elif not (checks.get("pull_requests") or {}).get("paths"):
            problems.append("%s.main_paths needs %s.pull_requests.paths: "
                            "they are what a default-branch head must "
                            "change to be run" % (where, where))
        elif checks.get("main", "needed") not in ("every", "newest"):
            problems.append("%s.main_paths needs %s.main \"every\" or "
                            "\"newest\": otherwise default-branch heads "
                            "are run only when a record needs them"
                            % (where, where))
    if "gate" in checks and where == "checks":
        problems.append("checks.gate: only an instance may set it; the "
                        "Merger always requires checks.context")
    if "tier" in checks or "train_wait_minutes" in checks:
        _check_instance_tier(checks, data, problems, where)
    if checks.get("reviewed_heads", False) is not False:
        _check_reviewed_heads(checks["reviewed_heads"], data, problems,
                              where)
    if isinstance(checks.get("step_alert"), dict):
        _check_step_alert(checks["step_alert"], data, problems,
                          where + ".step_alert")
    if isinstance(checks.get("write_refused_alert"), dict):
        _check_write_refused_alert(checks["write_refused_alert"], data,
                                   problems, where + ".write_refused_alert")
    if isinstance(checks.get("flake_issue"), dict):
        _check_flake_issue(checks["flake_issue"], data, problems,
                           where + ".flake_issue")
    if isinstance(checks.get("keep_ignored"), list):
        for path in checks["keep_ignored"]:
            if not (isinstance(path, str) and path.strip("/")
                    and ".." not in path.split("/")
                    and not any(c in path for c in "*?[!\\")):
                problems.append("%s.keep_ignored: %r is not a path "
                                "inside the worktree" % (where, path))
    if isinstance(checks.get("drop_env"), list):
        for entry in checks["drop_env"]:
            if not isinstance(entry, str) or not DROP_ENV_RE.match(entry):
                problems.append("%s.drop_env: %r is not a variable's "
                                "name or a prefix ending in *" % (where, entry))
    if isinstance(checks.get("host_fault_text"), list):
        for text in checks["host_fault_text"]:
            if not isinstance(text, str) or not text.strip():
                problems.append("%s.host_fault_text: %r is not a non-empty "
                                "string" % (where, text))
    if isinstance(checks.get("cache_fault_text"), list):
        for entry in checks["cache_fault_text"]:
            if not (isinstance(entry, list) and entry and all(
                    isinstance(text, str) and text.strip()
                    for text in entry)):
                problems.append("%s.cache_fault_text: %r is not a list of "
                                "non-empty strings" % (where, entry))
    if isinstance(checks.get("cache_fault_crash"), dict):
        problems += cache_fault_crash_problems(
            checks["cache_fault_crash"], where + ".cache_fault_crash")
    if isinstance(checks.get("first_authors"), list):
        agents = data.get("agents", {})
        for name in checks["first_authors"]:
            if not isinstance(name, str) or name not in agents:
                problems.append("%s.first_authors: %r is not an agent"
                                % (where, name))
    if isinstance(checks.get("cache_limit"), str) \
            and not SIZE_RE.match(checks["cache_limit"]):
        problems.append("%s.cache_limit must be a size such as 40G "
                        "(K, M, G or T)" % where)
    if isinstance(checks.get("results_max"), str) \
            and not SIZE_RE.match(checks["results_max"]):
        problems.append("%s.results_max must be a size such as 64M "
                        "(K, M, G or T)" % where)
    if isinstance(checks.get("publish_results"), dict):
        _check_publish_results(checks["publish_results"], problems,
                               where + ".publish_results")
    if isinstance(checks.get("tracer"), str) \
            and checks["tracer"] not in TRACERS:
        problems.append("%s.tracer must be one of %s"
                        % (where, ", ".join(TRACERS)))
    if isinstance(checks.get("steps"), list):
        for i, step in enumerate(checks["steps"]):
            at = "%s.steps[%d]" % (where, i)
            if not _fields(at, step, STEP, problems):
                continue
            if "name" not in step:
                problems.append("%s: missing 'name'" % at)
            if _is(step.get("timeout_minutes"), int) and \
                    step["timeout_minutes"] < 1:
                problems.append("%s.timeout_minutes must be at least 1" % at)
            if isinstance(step.get("tier"), str):
                # designs/0055
                if step["tier"] not in STEP_TIERS:
                    problems.append("%s.tier must be one of %s"
                                    % (at, ", ".join(STEP_TIERS)))
                elif step["tier"] != "both" and not (
                        where == "checks"
                        and isinstance(checks.get("quick"), dict)):
                    problems.append("%s.tier %r needs checks.quick: "
                                    "without it every run is a full one"
                                    % (at, step["tier"]))
            run = step.get("run")
            if not (isinstance(run, list) and run
                    and all(isinstance(a, str) for a in run)):
                problems.append("%s.run must be a non-empty list of strings"
                                % at)
            version = step.get("version")
            if "version" in step and not (
                    isinstance(version, list) and version
                    and all(isinstance(a, str) for a in version)):
                problems.append("%s.version must be a non-empty list of "
                                "strings" % at)
            for path in step.get("outputs", []) \
                    if isinstance(step.get("outputs"), list) else ():
                if not (isinstance(path, str) and path.strip("/")
                        and ".." not in path.split("/")
                        and not any(c in path for c in "*?[!\\")):
                    problems.append("%s.outputs: %r is not a path inside "
                                    "the worktree" % (at, path))
            if isinstance(step.get("pull_requests"), dict):
                # designs/0048: a scoped step.
                if where != "checks":
                    problems.append("%s.pull_requests: only checks' own "
                                    "steps may set it; the instance's "
                                    "pull_requests scopes all of its steps"
                                    % at)
                else:
                    _check_pull_requests(step["pull_requests"], problems,
                                         at + ".pull_requests")
            env_file = step.get("env_file")
            if isinstance(env_file, str) and not os.path.isabs(
                    os.path.expanduser(env_file)):
                problems.append("%s.env_file must be an absolute path or "
                                "start with ~" % at)
            if isinstance(step.get("caches"), dict) and not all(
                    isinstance(v, str) and v and "/" not in v
                    for v in step["caches"].values()):
                problems.append("%s.caches must map variables to directory "
                                "names" % at)
        _check_after(checks["steps"], problems, where)
        _check_scoped_after(checks["steps"], problems, where)
    if isinstance(checks.get("caches"), dict) and not all(
            isinstance(v, str) and v and "/" not in v
            for v in checks["caches"].values()):
        problems.append("%s.caches must map variables to directory names" % where)
    if isinstance(checks.get("cpu_share"), str) \
            and checks["cpu_share"] not in CPU_SHARES:
        problems.append("%s.cpu_share must be one of %s"
                        % (where, ", ".join(CPU_SHARES)))
    if isinstance(checks.get("order"), str) \
            and checks["order"] not in CHECK_ORDERS:
        problems.append("%s.order must be one of %s"
                        % (where, ", ".join(CHECK_ORDERS)))
    if isinstance(checks.get("side_by_side"), dict):
        block = checks["side_by_side"]
        if _fields(where + ".side_by_side", block, SIDE_BY_SIDE, problems) \
                and _is(block.get("max_steps"), int) and block["max_steps"] < 1:
            problems.append("%s.side_by_side.max_steps must be at least 1"
                            % where)
    poster = checks.get("poster")
    if isinstance(poster, str) and poster not in data.get("machinery", {}) \
            and poster not in data.get("agents", {}):
        problems.append("%s.poster %r is no App in the configuration"
                        % (where, poster))


def _check_after(steps, problems, where):
    """Each step's `after` (designs/0029): names of other steps, a
    step that isn't `alone` never waiting for one that is (it would
    wait for ever, since `alone` steps run last), an `alone` step
    waiting only for steps that aren't, or for `alone` steps before it
    (they run in the configured order), and no cycle."""
    entries = [s for s in steps if isinstance(s, dict)
               and isinstance(s.get("name"), str)]
    names = [s["name"] for s in entries]
    alone = {s["name"] for s in entries if s.get("alone") is True}
    waits = {}
    for i, step in enumerate(entries):
        after = step.get("after")
        if not isinstance(after, list):
            continue
        at = "%s.steps[%d].after" % (where, steps.index(step))
        good = []
        for other in after:
            if not isinstance(other, str) or other not in names:
                problems.append("%s: %r is not a step's name" % (at, other))
            elif other == step["name"]:
                problems.append("%s: a step can't wait for itself" % at)
            elif other in alone and step["name"] not in alone:
                problems.append("%s: %r is alone, so it runs after every "
                                "step that isn't; %r would wait for ever"
                                % (at, other, step["name"]))
            elif other in alone and names.index(other) > i:
                problems.append("%s: %r is alone and comes later, and alone "
                                "steps run in the configured order"
                                % (at, other))
            else:
                good.append(other)
        waits[step["name"]] = good
    # A cycle in what's left: a step reached again from itself.
    state = {}

    def visit(name, path):
        if state.get(name) == "done":
            return
        if state.get(name) == "on":
            cycle = path[path.index(name):] + [name]
            problems.append("%s.steps: `after` makes a cycle: %s"
                            % (where, " -> ".join(cycle)))
            return
        state[name] = "on"
        for other in waits.get(name, ()):
            visit(other, path + [name])
        state[name] = "done"
    for name in names:
        visit(name, [])


def _check_scoped_after(steps, problems, where):
    """designs/0048: a step that isn't scoped can't wait (`after`) for one
    that is, since scoped steps run after all the others."""
    scoped = {s["name"] for s in steps if isinstance(s, dict)
              and isinstance(s.get("name"), str)
              and isinstance(s.get("pull_requests"), dict)}
    for i, step in enumerate(steps):
        if not isinstance(step, dict) or step.get("name") in scoped \
                or not isinstance(step.get("after"), list):
            continue
        for other in step["after"]:
            if other in scoped:
                problems.append("%s.steps[%d].after: %r is scoped, so it "
                                "runs after every step that isn't"
                                % (where, i, other))


def _check_reviewed_heads(setting, data, problems, where):
    """checks.instances.<name>.reviewed_heads (designs/0064): true, or
    an object with an optional `early_label`; only in an instance's
    block, and only where a reviewer agent can release a head."""
    at = where + ".reviewed_heads"
    if where == "checks":
        problems.append("checks.reviewed_heads: only an instance may set "
                        "it, since the Merger requires checks.context on "
                        "every head, and the reviewers read it")
        return
    if isinstance(setting, dict):
        _fields(at, setting, REVIEWED_HEADS, problems)
        label = setting.get("early_label")
        if isinstance(label, str) and not label.strip():
            problems.append("%s.early_label must not be empty" % at)
    if (data.get("merge") or {}).get("approval") == "green":
        problems.append("%s: merge.approval is \"green\", so no reviewer "
                        "approves a head to release it" % at)
    agents = data.get("agents") or {}
    if not any(isinstance(e, dict) and e.get("kind") == "reviewer"
               for e in agents.values()):
        problems.append("%s needs an agent of kind reviewer, to release "
                        "a head" % at)


def warnings(data, root=None):
    """What `forge-config check` warns of in `data`, a configuration
    with no problems: settings that work but likely not as meant.
    `root`, the checkout's top, lets the CI workflow be read."""
    said = []
    merge = data.get("merge") or {}
    trains = sorted(name for name, block in ((data.get("checks") or {}).get(
        "instances") or {}).items() if isinstance(block, dict)
        and block.get("tier") == "train")
    workflow = merge.get("ci_workflow", "ci")
    if trains and workflow and root is not None:
        prefix = merge.get("train_branch", DEFAULT_TOPS_BRANCH)
        text = _workflow_text(root, workflow)
        if text is None:
            said.append("merge.ci_workflow %r: no workflow of that name in "
                        ".github/workflows, so it can't be checked that it "
                        "ignores %s, which the Merger pushes train tops to "
                        "for checks.instances.%s (designs/0057)"
                        % (workflow, prefix, trains[0]))
        elif not _ignores(text, prefix):
            said.append("merge.ci_workflow %r doesn't list %s under "
                        "branches-ignore: it would run on every train top "
                        "the Merger pushes for checks.instances.%s "
                        "(designs/0057)" % (workflow, prefix, trains[0]))
    labels = data.get("labels") or {}
    for name, block in sorted(((data.get("checks") or {}).get(
            "instances") or {}).items()):
        if isinstance(block, dict) \
                and block.get("reviewed_heads", False) is not False \
                and not labels.get("armed"):
            said.append("checks.instances.%s.reviewed_heads without "
                        "labels.armed: only an approval releases a head, "
                        "so its run starts later" % name)
    return said


def _workflow_text(root, name):
    """The text of the workflow in `root`/.github/workflows named `name`
    (its top-level `name:`, or else its file's stem), or None."""
    where = os.path.join(root, ".github", "workflows")
    try:
        files = sorted(f for f in os.listdir(where)
                       if f.endswith((".yml", ".yaml")))
    except OSError:
        return None
    stem = None
    for f in files:
        try:
            with open(os.path.join(where, f)) as handle:
                text = handle.read()
        except OSError:
            continue
        said = re.search(r"^name:\s*(.+?)\s*$", text, re.M)
        if said and said.group(1).strip("\"'") == name:
            return text
        if os.path.splitext(f)[0] == name:
            stem = text
    return stem


def _ignores(text, prefix):
    """Whether a workflow's `text` lists `prefix` (as itself or with a
    glob after it) in a `branches-ignore:` list. Read as lines, not as
    YAML: a list inline (`[a, b]`) or one item a line below the key."""
    lines = text.splitlines()
    for k, line in enumerate(lines):
        key = re.match(r"^(\s*)branches-ignore:\s*(.*)$", line)
        if not key:
            continue
        items = []
        if key.group(2).startswith("["):
            items = key.group(2).strip("[] ").split(",")
        else:
            for below in lines[k + 1:]:
                item = re.match(r"^\s*-\s*(.+?)\s*$", below)
                if not item:
                    break
                items.append(item.group(1))
        for item in items:
            item = item.strip().strip("\"'")
            if item.startswith(prefix) and not item[len(prefix):].strip(
                    "*"):
                return True
    return False


def _check_pull_requests(scope, problems, where):
    """A block's pull_requests (designs/0034): `paths`, globs, and
    `label`, a label's name; at least one of them, or no head would
    ever run."""
    _fields(where, scope, PULL_REQUESTS, problems)
    if isinstance(scope.get("paths"), list) and not all(
            isinstance(g, str) and g.strip() for g in scope["paths"]):
        problems.append("%s.paths: each must be a non-empty string" % where)
    if isinstance(scope.get("label"), str) and not scope["label"].strip():
        problems.append("%s.label must not be empty" % where)
    if not scope.get("paths") and not scope.get("label"):
        problems.append("%s needs paths or a label: otherwise no pull "
                        "request is run" % where)


def _check_instances(instances, data, problems):
    """checks.instances (designs/0021): each block is a `checks` section
    of its own, with `context` and `steps` required, `host` a string,
    the Merger's keys refused and any key that isn't a check's refused
    too, so that a typo can't pass silently."""
    for name, block in instances.items():
        where = "checks.instances.%s" % name
        if not INSTANCE_NAME_RE.match(name):
            problems.append("%s: an instance's name is lower-case letters, "
                            "digits and hyphens" % where)
        if not isinstance(block, dict):
            problems.append("%s must be an object" % where)
            continue
        for key in block:
            if key.startswith("_"):
                continue
            if key in INSTANCE_CHECKS_ONLY:
                problems.append("%s.%s: only checks may set it, since it "
                                "belongs to the context the Merger requires"
                                % (where, key))
            elif key not in INSTANCE_OWN + INSTANCE_INHERITED \
                    + INSTANCE_BLOCK_ONLY + INSTANCE_ONLY + ("lock",):
                problems.append("%s: unknown key %r" % (where, key))
        if "lock" in block:
            lock = block["lock"]
            if _fields(where + ".lock", lock, INSTANCE_LOCK, problems):
                if not lock.get("dir"):
                    problems.append("%s.lock: missing 'dir'" % where)
                if _is(lock.get("wait_minutes"), int) \
                        and lock["wait_minutes"] < 1:
                    problems.append("%s.lock.wait_minutes must be at least 1"
                                    % where)
        for key in ("context", "steps"):
            if key not in block:
                problems.append("%s: missing %r" % (where, key))
        if "host" in block and not isinstance(block["host"], str):
            problems.append("%s.host must be a string" % where)
        own = {k: v for k, v in block.items()
               if k in INSTANCE_OWN + INSTANCE_INHERITED + INSTANCE_BLOCK_ONLY
               + INSTANCE_ONLY and k != "host"}
        _check_checks(own, data, problems, where)


def gated_instances(data):
    """[(name, context, poster, pull_requests)] of the instances whose
    block sets `gate: true`, by name: the contexts the Merger requires
    besides checks.context, on the pull requests each applies to.
    `poster` is the agent or App name whose statuses count (the block's,
    else checks.poster, else None for the Merger's own); `pull_requests`
    the block's scope, or None for every pull request."""
    checks = data.get("checks", {})
    got = []
    for name, block in sorted((checks.get("instances") or {}).items()):
        if not isinstance(block, dict) or block.get("gate") is not True:
            continue
        got.append((name, block.get("context"),
                    block.get("poster", checks.get("poster")),
                    block.get("pull_requests")))
    return got


def instance_checks(data, name):
    """The `checks` section that instance `name` runs with, and its
    host: the block's own keys, then what it inherits from `checks`,
    with poster and host falling back to checks.poster and the
    top-level host. The tracer's keys and the Merger's keys aren't
    inherited. KeyError, listing the names, for an unknown instance."""
    checks = data.get("checks", {})
    instances = checks.get("instances", {})
    if name not in instances:
        raise KeyError("no checks.instances.%s (instances: %s)"
                       % (name, ", ".join(sorted(instances)) or "none"))
    block = instances[name]
    section = {k: checks[k] for k in INSTANCE_INHERITED if k in checks}
    if "poster" in checks:
        section["poster"] = checks["poster"]
    section.update({k: v for k, v in block.items()
                    if k != "host" and not k.startswith("_")})
    return section, block.get("host", data.get("host", ""))


def _merger_first_on(data):
    """Whether the build check puts the Merger's pull request first:
    checks.merger_first, or merge.test_ahead, which implies it."""
    checks = data.get("checks")
    if isinstance(checks, dict) and checks.get("merger_first") is True:
        return True
    return test_ahead(data) is not None


def test_ahead(data):
    """merge.test_ahead as it applies (designs/0050), or None when off.

    Testing ahead in trains is the default: with no `test_ahead` key it
    is on whenever the project has a `checks` section (the build check
    that runs predictions) whose `merger_first` isn't false. `false`
    turns it off. Within it, whatever the project leaves out takes the
    default: `depth` 7, `batch` 4 (at most depth + 1), `batches` as many
    as fit up to 2, and `trains` "live" when batch is above 1 ("off"
    otherwise). `"trains": "off"` keeps batches without trains."""
    merge = data.get("merge") or {}
    if not isinstance(merge, dict):
        return None
    ahead = merge.get("test_ahead")
    if ahead is False:
        return None
    if ahead is None or ahead is True:
        checks = data.get("checks")
        if ahead is None and (not isinstance(checks, dict)
                              or checks.get("merger_first") is False):
            return None
        ahead = {}
    if not isinstance(ahead, dict):
        return None
    out = dict(ahead)
    depth = out.setdefault("depth", DEFAULT_AHEAD_DEPTH)
    if not _is(depth, int) or depth < 0:
        return out
    batch = out.setdefault("batch", min(DEFAULT_AHEAD_BATCH, depth + 1))
    if not _is(batch, int) or not 1 <= batch <= depth + 1:
        return out
    if "batches" not in out:
        out["batches"] = (max(1, min(DEFAULT_AHEAD_BATCHES,
                                     (depth + 1) // batch))
                          if batch > 1 else 1)
    if "trains" not in out:
        out["trains"] = (DEFAULT_TRAINS
                         if batch > 1 and out.get("fixed_order") is not False
                         else "off")
    if out["trains"] == "off":
        del out["trains"]
        out.pop("trains_within", None)
    return out


def _check_window(ahead, problems, where):
    """merge.test_ahead.window (designs/0056 item 4): a train's length
    follows what survives, between `floor` and `batch`, growing by
    `grow` when a train merges whole and multiplied by `shrink` when a
    started train loses a member or its top is red."""
    window, at = ahead["window"], where + ".window"
    _fields(at, window, WINDOW, problems)
    batch = ahead["batch"] if _is(ahead.get("batch"), int) else 1
    if "floor" not in window:
        problems.append("%s.floor is required" % at)
    elif _is(window["floor"], int) and not 1 <= window["floor"] <= batch:
        problems.append("%s.floor must be at least 1 and at most batch "
                        "(%d)" % (at, batch))
    if _is(window.get("grow"), int) and window["grow"] < 1:
        problems.append("%s.grow must be at least 1" % at)
    if _is(window.get("shrink"), (int, float)) and \
            not 0 < window["shrink"] < 1:
        problems.append("%s.shrink must be above 0 and below 1" % at)
    if ahead.get("trains") != "live":
        problems.append("%s needs trains \"live\": only live trains are "
                        "cut at its length" % at)


def _check_test_ahead(ahead, checks, problems):
    """merge.test_ahead: how far ahead the Merger predicts, and how long
    the build check reuses a green verdict for another commit with its
    tree. Testing ahead puts the Merger's pull request first, so
    `checks.merger_first: false` contradicts it."""
    where = "merge.test_ahead"
    if _is(ahead.get("depth"), int) and ahead["depth"] < 0:
        problems.append("%s.depth must be at least 0" % where)
    if _is(ahead.get("max_age_hours"), int) and ahead["max_age_hours"] < 1:
        problems.append("%s.max_age_hours must be at least 1" % where)
    if _is(ahead.get("batch"), int):
        # designs/0032: one run covers the first `batch` predictions,
        # so there must be that many.
        depth = ahead["depth"] if _is(ahead.get("depth"), int) \
            else DEFAULT_AHEAD_DEPTH
        if not 1 <= ahead["batch"] <= depth + 1:
            problems.append("%s.batch must be at least 1 and at most "
                            "depth + 1 (%d)" % (where, depth + 1))
    if _is(ahead.get("batches"), int):
        # designs/0035 part 2: up to `batches` batches of up to `batch`
        # each are predicted end to end.
        depth = ahead["depth"] if _is(ahead.get("depth"), int) \
            else DEFAULT_AHEAD_DEPTH
        batch = ahead["batch"] if _is(ahead.get("batch"), int) else 1
        if ahead["batches"] < 1:
            problems.append("%s.batches must be at least 1" % where)
        elif ahead["batches"] > 1 and batch < 2:
            problems.append("%s.batches above 1 needs batch above 1" % where)
        elif ahead["batches"] * batch > depth + 1:
            problems.append("%s.batches x batch must be at most depth + 1 "
                            "(%d)" % (where, depth + 1))
    if _is(ahead.get("search_cuts"), int) and \
            not 1 <= ahead["search_cuts"] <= MOST_SEARCH_CUTS:
        # agent-forge #454: prefixes a search runs at once, in spare
        # slots; not bound by batches x batch.
        problems.append("%s.search_cuts must be at least 1 and at most %d"
                        % (where, MOST_SEARCH_CUTS))
    if isinstance(ahead.get("window"), dict):
        _check_window(ahead, problems, where)
    if ahead.get("bypass_search") is True:
        # designs/0060: the bypass train is a train that merges as one,
        # and the search it ends early hands its culprit back.
        if ahead.get("trains") != "live" \
                or ahead.get("train_merge") is not True:
            problems.append("%s.bypass_search needs trains \"live\" and "
                            "train_merge: the bypass is a train that "
                            "merges as one" % where)
        if ahead.get("hand_back_red_suspect") is False:
            problems.append("%s.bypass_search needs hand_back_red_suspect: "
                            "a search it ends early hands back the one "
                            "found red" % where)
    if ahead.get("urgent_spare") is True:
        # designs/0070: a spare train rides behind live trains (`ahead`
        # is as it applies, defaults included).
        if ahead.get("trains") != "live":
            problems.append("%s.urgent_spare needs trains \"live\": the "
                            "spare train rides behind the trains" % where)
    if _is(ahead.get("later_first"), int) and ahead["later_first"] < 0:
        problems.append("%s.later_first must be at least 0" % where)
    if _is(ahead.get("wait_runs"), int) and ahead["wait_runs"] < 1:
        # designs/0035 part 3: forge-merger --batch-report's limit.
        problems.append("%s.wait_runs must be at least 1" % where)
    if ahead.get("layers_need_own_green") is False \
            and ahead.get("stacks") is not True:
        problems.append("%s.layers_need_own_green false needs stacks: only "
                        "a stack's layers board with their base" % where)
    if ahead.get("own_green_to_board") is False \
            and ahead.get("trains") != "live":
        problems.append("%s.own_green_to_board false needs trains \"live\": "
                        "only a cut train is boarded" % where)
    if _is(ahead.get("train_slots"), int):
        # Amendment of 2026-11-12: slots only the Merger's predictions
        # may use; at least one must be left for the heads' own runs.
        slots = checks.get("slots") if isinstance(checks, dict) else None
        slots = slots if _is(slots, int) else DEFAULT_CHECK_SLOTS
        if not 0 <= ahead["train_slots"] < slots:
            problems.append("%s.train_slots must be at least 0 and less "
                            "than checks.slots (%d)" % (where, slots))
    if _is(ahead.get("unstable_after_recuts"), int) and \
            ahead["unstable_after_recuts"] < 1:
        problems.append("%s.unstable_after_recuts must be at least 1" % where)
    if "batches_when_unstable" in ahead:
        # designs/0044, rule 5: fewer batches while re-cuts are frequent.
        batches = ahead["batches"] if _is(ahead.get("batches"), int) else 1
        if "unstable_after_recuts" not in ahead:
            problems.append("%s.batches_when_unstable needs "
                            "unstable_after_recuts" % where)
        elif _is(ahead["batches_when_unstable"], int) and \
                not 1 <= ahead["batches_when_unstable"] <= batches:
            problems.append("%s.batches_when_unstable must be at least 1 "
                            "and at most batches (%d)" % (where, batches))
    if _is(ahead.get("trains"), str):
        # designs/0047: trains are batches cut once, so they need batches
        # and keep their order.
        if ahead["trains"] not in TRAINS:
            problems.append("%s.trains must be one of %s"
                            % (where, ", ".join(TRAINS)))
        if not _is(ahead.get("batch"), int) or ahead["batch"] < 2:
            problems.append("%s.trains needs batch above 1" % where)
        if ahead.get("fixed_order") is False:
            problems.append("%s.trains keeps a train's order, so "
                            "fixed_order must not be false" % where)
    if _is(ahead.get("trains_within"), str):
        if ahead["trains_within"] not in TRAINS_WITHIN:
            problems.append("%s.trains_within must be one of %s"
                            % (where, ", ".join(TRAINS_WITHIN)))
        if "trains" not in ahead:
            problems.append("%s.trains_within needs trains" % where)
    if isinstance(checks, dict) and checks.get("merger_first") is False:
        problems.append("%s puts the Merger's pull request first, so "
                        "checks.merger_first must not be false" % where)


def _check_fast_lane(checks, problems, section="checks"):
    """checks.fast_lane: a slot of its own for heads whose chosen steps
    have taken at most max_seconds here. Without `depends` a head's
    chosen steps are every step that applies, scoped steps by their
    scope (agent-forge #261)."""
    where = section + ".fast_lane"
    lane = checks["fast_lane"]
    _fields(where, lane, FAST_LANE, problems)
    if _is(lane.get("max_seconds"), int) and lane["max_seconds"] < 1:
        problems.append("%s.max_seconds must be at least 1" % where)


def _check_helpers(helpers, data, problems):
    """checks.helpers (designs/0066): the lease and its renewal, the
    toolchain commands, and each helper host's block, whose keys are
    the same as `checks`' own. A helper can't be the home host, and a
    lease must outlast its renewal, or every claim would lapse between
    two renewals."""
    where = "checks.helpers"
    if not _fields(where, helpers, HELPERS, problems):
        return
    for key in ("lease_minutes", "renew_minutes"):
        if _is(helpers.get(key), int) and helpers[key] < 1:
            problems.append("%s.%s must be at least 1" % (where, key))
    lease, renew = helper_lease(helpers)
    if _is(lease, int) and _is(renew, int) and 1 <= renew and lease <= renew:
        problems.append("%s.lease_minutes (%d) must be more than "
                        "renew_minutes (%d)" % (where, lease, renew))
    if isinstance(helpers.get("toolchain"), list):
        for i, argv in enumerate(helpers["toolchain"]):
            if not (isinstance(argv, list) and argv and all(
                    isinstance(a, str) and a for a in argv)):
                problems.append("%s.toolchain[%d] must be a command, a "
                                "list of non-empty strings" % (where, i))
    home = data.get("host", "")
    for name, block in sorted((helpers.get("hosts") or {}).items()
                              if isinstance(helpers.get("hosts"), dict)
                              else ()):
        at = "%s.hosts.%s" % (where, name)
        if not name.strip() or name != name.strip():
            problems.append("%s: a helper is named by its hostname" % at)
        if name == home:
            problems.append("%s: the home host (host) can't be its own "
                            "helper" % at)
        if not _fields(at, block, HELPER_HOST, problems):
            continue
        own = {k: v for k, v in block.items() if k != "drain"}
        _check_checks(own, data, problems, at)


def helper_lease(helpers):
    """(lease_minutes, renew_minutes) of checks.helpers, with the
    defaults (designs/0066)."""
    helpers = helpers if isinstance(helpers, dict) else {}
    return (helpers.get("lease_minutes", DEFAULT_LEASE_MINUTES),
            helpers.get("renew_minutes", DEFAULT_RENEW_MINUTES))


def _check_quick(checks, data, problems):
    """checks.quick (designs/0055): the quick check's context and slots.
    Its heads get no full run of their own, only the Merger's
    predictions do, so it needs merge.test_ahead; and its context must
    be a context of its own."""
    quick = checks["quick"]
    _fields("checks.quick", quick, QUICK, problems)
    if _is(quick.get("slots"), int) and quick["slots"] < 1:
        problems.append("checks.quick.slots must be at least 1")
    context = quick.get("context")
    if isinstance(context, str):
        others = [checks.get("context")] + [
            b.get("context") for b in (checks.get("instances") or {}).values()
            if isinstance(b, dict)]
        if not context.strip():
            problems.append("checks.quick.context must not be empty")
        elif context in others:
            problems.append("checks.quick.context %r is another check's "
                            "context" % context)
    if test_ahead(data) is None:
        problems.append("checks.quick needs merge.test_ahead: with it a "
                        "head gets no full run of its own, so only the "
                        "Merger's predictions run the full check")
    steps = checks.get("steps")
    if isinstance(steps, list) and steps and all(
            isinstance(s, dict) and s.get("tier") == "train" for s in steps):
        problems.append("checks.quick: every step's tier is \"train\", so "
                        "a quick run would run nothing")


def _check_merge_only(checks, problems):
    """checks.merge_only (designs/0067): `steps`, a list naming steps of
    checks.steps that a quick run runs (tier "head" or "both"). It needs
    checks.quick, since a merge-only run is a quick run, and trains run
    the full check after it."""
    merge_only = checks["merge_only"]
    _fields("checks.merge_only", merge_only, MERGE_ONLY, problems)
    if "steps" not in merge_only:
        problems.append("checks.merge_only.steps is required")
    if not isinstance(checks.get("quick"), dict):
        problems.append("checks.merge_only needs checks.quick: a merge-only "
                        "run is a quick run, and only trains' full runs "
                        "stand behind it")
    names = merge_only.get("steps")
    if not isinstance(names, list):
        return
    if not names:
        problems.append("checks.merge_only.steps must name at least one "
                        "step")
    steps = {s.get("name"): s for s in checks.get("steps") or ()
             if isinstance(s, dict)}
    for name in names:
        if not isinstance(name, str):
            problems.append("checks.merge_only.steps: %r is not a step's "
                            "name" % (name,))
        elif name not in steps:
            problems.append("checks.merge_only.steps: %r is not one of "
                            "checks.steps" % name)
        elif steps[name].get("tier") == "train":
            problems.append("checks.merge_only.steps: %r has tier \"train\", "
                            "so a quick run never runs it" % name)
    if len(set(n for n in names if isinstance(n, str))) != len(names):
        problems.append("checks.merge_only.steps names a step twice")


def _check_instance_tier(block, data, problems, where):
    """checks.instances.<name>.tier (designs/0057): "head", the default,
    or "train", which checks the Merger's trains' tops and gates the
    train rather than each head in scope. "train" needs `gate: true`
    and live trains: without the gate it would gate nothing, and
    without trains there is no top to check."""
    tier = block.get("tier", "head")
    if where == "checks":
        problems.append("checks.%s: only an instance may set it; the "
                        "build check itself runs heads and trains alike"
                        % ("tier" if "tier" in block
                           else "train_wait_minutes"))
        return
    wait = block.get("train_wait_minutes")
    if "train_wait_minutes" in block and tier != "train":
        problems.append("%s.train_wait_minutes: only with tier \"train\": "
                        "how long a train waits for the instance" % where)
    elif _is(wait, int) and wait < 1:
        problems.append("%s.train_wait_minutes must be at least 1" % where)
    if not isinstance(tier, str):
        return
    if tier not in INSTANCE_TIERS:
        problems.append("%s.tier must be one of %s"
                        % (where, ", ".join(INSTANCE_TIERS)))
        return
    if tier != "train":
        return
    if block.get("gate") is not True:
        problems.append("%s.tier \"train\" needs %s.gate true: the "
                        "instance's verdict on a train's top is what "
                        "the train waits for" % (where, where))
    ahead = test_ahead(data)
    if ahead is None or ahead.get("trains") != "live":
        problems.append("%s.tier \"train\" needs merge.test_ahead.trains "
                        "\"live\": the instance checks the trains' tops"
                        % where)


def _check_gate_tier(data, problems):
    """merge.gate_tier (designs/0055): "train" merges only trains, on
    the full check's green on the train's top, and takes the quick
    check's green on a head where the head's full green was needed.
    So it needs the quick check, the head's own green, and trains that
    merge as one. The quick check needs it in turn: its heads get no
    full run of their own, so under "head" nothing would ever merge."""
    merge = data.get("merge") or {}
    checks = data.get("checks") if isinstance(data.get("checks"),
                                              dict) else {}
    tier = merge.get("gate_tier", "head")
    if not isinstance(tier, str):
        return
    if tier not in GATE_TIERS:
        problems.append("merge.gate_tier must be one of %s"
                        % ", ".join(GATE_TIERS))
        return
    quick = checks.get("quick")
    if tier != "train":
        if isinstance(quick, dict):
            problems.append("checks.quick needs merge.gate_tier \"train\": "
                            "a head gets no full run of its own, so only a "
                            "train can merge it")
        return
    if quick is None:
        problems.append("merge.gate_tier \"train\" needs checks.quick: "
                        "it is the head's green")
    if merge.get("own_head_green") is False:
        problems.append("merge.gate_tier \"train\" needs own_head_green: a "
                        "head boards a train on its quick check's green")
    ahead = test_ahead(data)
    if ahead is None:
        problems.append("merge.gate_tier \"train\" needs merge.test_ahead: "
                        "only a train merges")
        return
    if ahead.get("train_merge") is not True:
        problems.append("merge.gate_tier \"train\" needs "
                        "merge.test_ahead.train_merge: a train goes in as "
                        "one, on its top's full check")
    if ahead.get("trains") != "live":
        problems.append("merge.gate_tier \"train\" needs "
                        "merge.test_ahead.trains \"live\"")
    batch = ahead.get("batch")
    if _is(batch, int) and batch < 2:
        problems.append("merge.gate_tier \"train\" needs "
                        "merge.test_ahead.batch above 1: trains merge only "
                        "in batches")


def _check_warm(checks, problems, section="checks"):
    """checks.warm: which paths changed on the default branch make an
    idle slot build its head again, and how often a slot may."""
    where = section + ".warm"
    warm = checks["warm"]
    _fields(where, warm, WARM, problems)
    paths = warm.get("paths")
    if not (isinstance(paths, list) and paths and all(
            isinstance(p, str) and p.strip() for p in paths)):
        problems.append("%s.paths must be a non-empty list of globs" % where)
    if _is(warm.get("minutes"), int) and warm["minutes"] < 1:
        problems.append("%s.minutes must be at least 1" % where)


def _check_fresh(checks, problems, section="checks"):
    """checks.fresh (designs/0010): dependency records from every green
    run, and how long a head waits for a fresh one. Records are what
    `depends` writes, so it needs it."""
    where = section + ".fresh"
    fresh = checks["fresh"]
    _fields(where, fresh, FRESH, problems)
    if _is(fresh.get("wait_minutes"), int) and fresh["wait_minutes"] < 1:
        problems.append("%s.wait_minutes must be at least 1" % where)
    if checks.get("depends") is not True:
        problems.append("%s needs %s.depends: it keeps the dependency "
                        "records depends writes fresh" % (where, section))


def _check_reuse(checks, problems, section="checks"):
    """checks.reuse (designs/0009): how old a step's green verdict may
    be to stand for unchanged inputs. The inputs are read from the
    dependency record, so it needs `depends`. Its switches
    (designs/0018) are booleans; `trace_matched_main` needs `main`
    "every", the only mode that matches a default-branch head, and
    `match_main_unrecorded` (designs/0036) and `trace_stale_only`
    (designs/0059) need `trace_matched_main`."""
    where = section + ".reuse"
    reuse = checks["reuse"]
    _fields(where, reuse, REUSE, problems)
    if _is(reuse.get("max_age_days"), int) and reuse["max_age_days"] < 1:
        problems.append("%s.max_age_days must be at least 1" % where)
    if checks.get("depends") is not True:
        problems.append("%s needs %s.depends: a step's inputs are "
                        "what its dependency record says it read" % (where, section))
    if reuse.get("trace_matched_main") is True \
            and checks.get("main", "needed") != "every":
        problems.append("%s.trace_matched_main needs %s.main \"every\": "
                        "only then is a default-branch head matched"
                        % (where, section))
    if reuse.get("match_main_unrecorded") is True \
            and reuse.get("trace_matched_main") is not True:
        problems.append("%s.match_main_unrecorded needs "
                        "%s.trace_matched_main: it is what traces a "
                        "matched head when the records need it"
                        % (where, where))
    if reuse.get("trace_stale_only") is True \
            and reuse.get("trace_matched_main") is not True:
        problems.append("%s.trace_stale_only needs %s.trace_matched_main: "
                        "it narrows the run that traces a matched head"
                        % (where, where))


def _check_idle_offer(offer, agents, problems):
    """router.idle_offer: how long an agent is idle before it is offered
    its next item, and who is told of a developer with none."""
    where = "router.idle_offer"
    _fields(where, offer, IDLE_OFFER, problems)
    for key in ("idle_minutes", "shell_minutes"):
        if _is(offer.get(key), int) and offer[key] < 1:
            problems.append("%s.%s must be at least 1" % (where, key))
    if _is(offer.get("retell_minutes"), int) and \
            offer["retell_minutes"] < MIN_RETELL_MINUTES:
        problems.append("%s.retell_minutes must be at least %d"
                        % (where, MIN_RETELL_MINUTES))
    if _is(offer.get("hand_over_above"), int) and \
            offer["hand_over_above"] < 0:
        problems.append("%s.hand_over_above must be at least 0" % where)
    if isinstance(offer.get("report_to"), str) and \
            offer["report_to"] not in agents:
        problems.append("%s.report_to: %r is not an agent"
                        % (where, offer["report_to"]))


def _check_merge_notice(notice, problems):
    """router.merge_notice: how far back a run looks for merges to tell
    their authors of."""
    where = "router.merge_notice"
    _fields(where, notice, MERGE_NOTICE, problems)
    if isinstance(notice.get("to"), str) and \
            notice["to"] not in MERGE_NOTICE_TO:
        problems.append("%s.to must be one of %s"
                        % (where, ", ".join(MERGE_NOTICE_TO)))
    if isinstance(notice.get("skip_label"), str) and \
            not notice["skip_label"]:
        problems.append("%s.skip_label must not be empty" % where)
    if _is(notice.get("window_minutes"), int) and \
            notice["window_minutes"] < 1:
        problems.append("%s.window_minutes must be at least 1" % where)


def _check_busy_backlog(busy, problems):
    """router.busy_backlog: how long an agent's issue goes untouched
    before she is reminded of it, and at most how often a day."""
    where = "router.busy_backlog"
    _fields(where, busy, BUSY_BACKLOG, problems)
    for key in BUSY_BACKLOG:
        if _is(busy.get(key), int) and busy[key] < 1:
            problems.append("%s.%s must be at least 1" % (where, key))


def _check_stuck(stuck, problems):
    """router.stuck: which of the default rules' stuck pull request
    rules are on, and how long a draft sits before it is asked about."""
    where = "router.stuck"
    _fields(where, stuck, STUCK, problems)
    if _is(stuck.get("draft_hours"), int) and stuck["draft_hours"] < 1:
        problems.append("%s.draft_hours must be at least 1" % where)


def _check_owners(owners, agents, problems):
    """router.owners (designs/0008): who is asked to label an issue
    nobody owns."""
    where = "router.owners"
    _fields(where, owners, OWNERS, problems)
    if isinstance(owners.get("triage"), str) and \
            owners["triage"] not in agents:
        problems.append("%s.triage: %r is not an agent"
                        % (where, owners["triage"]))


def _check_red_first(red, problems):
    """router.red_first (designs/0039): how long a red-build issue may
    go untouched before an idle developer is offered it."""
    where = "router.red_first"
    for key, value in red.items():
        if key.startswith("_"):
            continue
        if key not in RED_FIRST:
            problems.append("%s: unknown key %r" % (where, key))
        elif key == "everyone":
            if not _is(value, bool):
                problems.append("%s.everyone must be true or false" % where)
        elif not _is(value, (int, float)) or not math.isfinite(value) \
                or value <= 0:
            problems.append("%s.%s must be a number above 0"
                            % (where, key))


def _check_nightly_wake(wake, nightly, problems):
    """router.nightly_wake (designs/0040): the label marking an issue as
    waiting for a nightly check. It reads forge-nightly's state, so it
    needs the `nightly` section."""
    where = "router.nightly_wake"
    _fields(where, wake, NIGHTLY_WAKE, problems)
    if "label" not in wake:
        problems.append("%s: missing 'label'" % where)
    elif isinstance(wake["label"], str) and not wake["label"].strip():
        problems.append("%s.label must not be empty" % where)
    if not nightly:
        problems.append("%s needs the nightly section" % where)


def _check_unreviewed(gaps, router, problems):
    """router.unreviewed (designs/0027): which paths no reviewer need
    cover, and which directories' areas go two segments deep. Its
    issues are the triage owner's, so it needs one."""
    where = "router.unreviewed"
    _fields(where, gaps, UNREVIEWED, problems)
    for key in ("ignore", "depth2"):
        values = gaps.get(key)
        for value in values if isinstance(values, list) else []:
            if not isinstance(value, str) or not value:
                problems.append("%s.%s: each must be a non-empty string"
                                % (where, key))
                break
            if key == "depth2" and "/" in value:
                problems.append("%s.depth2: %r must be a top-level "
                                "directory, with no /" % (where, value))
    owners = router.get("owners")
    if not isinstance(owners, dict) or not owners.get("triage"):
        problems.append("%s needs router.owners.triage: its issues are "
                        "the triage owner's" % where)


def _check_receiver(receiver, problems):
    if not _fields("receiver", receiver, RECEIVER, problems):
        return
    port = receiver.get("port")
    if _is(port, int) and not 1 <= port <= 65535:
        problems.append("receiver.port must be from 1 to 65535")
    path = receiver.get("path")
    if isinstance(path, str) and not path.startswith("/"):
        problems.append("receiver.path must start with /")
    cap = receiver.get("max_body")
    if _is(cap, int) and not 1 <= cap <= RECEIVER_MAX_BODY:
        problems.append("receiver.max_body must be from 1 to %d"
                        % RECEIVER_MAX_BODY)
    run_timeout = receiver.get("run_timeout")
    if _is(run_timeout, int) and run_timeout < 1:
        problems.append("receiver.run_timeout must be at least 1")
    for key in ("hook_id", "sweep_pages"):
        value = receiver.get(key)
        if _is(value, int) and value < 1:
            problems.append("receiver.%s must be at least 1" % key)
    for event, tools in receiver.get("ticks", {}).items():
        where = "receiver.ticks.%s" % event
        if event.startswith("_"):
            continue
        if event not in RECEIVER_EVENTS:
            problems.append("%s: not an event the receiver reads (%s)"
                            % (where, ", ".join(RECEIVER_EVENTS)))
            continue
        if not isinstance(tools, list):
            problems.append("%s must be a list" % where)
            continue
        for i, tool in enumerate(tools):
            if not (_argv([tool]) if isinstance(tool, str) else _argv(tool)):
                problems.append("%s[%d] must be a tool's name or a non-empty "
                                "list of strings starting with one"
                                % (where, i))
    actions_by_event = receiver.get("actions", {})
    if not isinstance(actions_by_event, dict):
        actions_by_event = {}
    for event, actions in actions_by_event.items():
        where = "receiver.actions.%s" % event
        if event.startswith("_"):
            continue
        if event not in RECEIVER_ACTION_EVENTS:
            problems.append("%s: not an event with actions (%s)"
                            % (where, ", ".join(RECEIVER_ACTION_EVENTS)))
            continue
        if not (isinstance(actions, list) and actions and all(
                isinstance(a, str) and a for a in actions)):
            problems.append("%s must be a non-empty list of action names"
                            % where)
    route = receiver.get("route")
    if isinstance(route, list) and not (
            _argv(route) and any("{items}" in a for a in route)):
        problems.append("receiver.route must be a non-empty list of strings "
                        "starting with a tool's name, with {items} in one")


class Project:
    """A checked configuration, with what tools ask of it."""

    def __init__(self, data, path=None):
        self.data = data
        self.path = path
        self.name = data["project"]
        self.repo = data["repo"]
        self.owner = data["owner"]
        self.default_branch = data.get("default_branch", "main")
        self.host = data.get("host", "")
        self.agents = data["agents"]
        self.machinery = data.get("machinery", {})
        naming = data.get("naming", {})
        self._suffix = naming.get("app_slug_suffix", "")
        self._prefix = naming.get("session_prefix", "")

    @property
    def root(self):
        """The project's checkout, where the file was found there."""
        if self.path and self.path.endswith(os.sep + CONFIG_NAME):
            return self.path[:-len(os.sep + CONFIG_NAME)]
        return None

    def section(self, key):
        """A section (labels, checks, docs, relay, router), or {}."""
        return self.data.get(key, {})

    def app(self, name):
        """The agent's or machinery App's entry; KeyError if neither."""
        if name in self.agents:
            return self.agents[name]
        return self.machinery[name]

    def slug(self, name):
        """The App's slug, lower case, as GitHub stores it."""
        entry = self.app(name)
        return (entry.get("slug") or name + self._suffix).lower()

    def bot_login(self, name):
        """The App's login as REST reports it."""
        return self.slug(name) + "[bot]"

    def by_login(self, login):
        """The agent or machinery name whose App has `login`, with or
        without GitHub's "[bot]" suffix, or None."""
        login = login[:-len("[bot]")] if login.endswith("[bot]") else login
        for name in list(self.agents) + list(self.machinery):
            if self.slug(name) == login.lower():
                return name
        return None

    def kind(self, name):
        return self.agents[name].get("kind", "developer")

    def areas(self, name):
        """The agent's `areas`, {"paths": [globs], "labels": [names]},
        each filled in, or None for an agent without them."""
        areas = self.agents.get(name, {}).get("areas")
        if not isinstance(areas, dict):
            return None
        return {"paths": list(areas.get("paths") or []),
                "labels": list(areas.get("labels") or [])}

    def offered(self, name):
        """Whether the agent may be offered idle work: not when her
        entry says `"offer": false`."""
        return self.agents.get(name, {}).get("offer") is not False

    def handed_over(self, name):
        """Whether rule 16 may ask for one of the agent's unstarted
        issues to be handed to someone else: not when her entry says
        `"hand_over": false`."""
        return self.agents.get(name, {}).get("hand_over") is not False

    def reviewers(self):
        """Reviewer agents, in the configuration's order."""
        return [n for n in self.agents if self.kind(n) == "reviewer"]

    def developers(self):
        return [n for n in self.agents if self.kind(n) == "developer"]

    def session_name(self, name):
        """The name the agent's session is woken by."""
        return self.agents[name].get("session_name") or self._prefix + name

    def sessions(self, name):
        """Every session that works as the agent: hers, then her twins'
        (sessions that share her App, such as one on a second host or
        account), in the configuration's order."""
        return [self.session_name(name)] \
            + list(self.agents[name].get("twins", []))

    def stand_in(self, name):
        """The agent who works for `name`: her `away` stand-in, else
        herself."""
        return self.agents.get(name, {}).get("away") or name

    def by_session(self):
        """{session name: agent} for every agent's sessions, twins
        included."""
        return {s: a for a in self.agents for s in self.sessions(a)}

    def exists(self, name):
        """Whether the App and its installation exist: null ids mean an
        App not yet made, which no tool may mint for."""
        entry = self.app(name)
        return entry.get("app_id") is not None \
            and entry.get("installation_id") is not None

    def key_path(self, name):
        """Where the App's private key is, or None with no key_dir."""
        key_dir = self.data.get("key_dir")
        if not key_dir:
            return None
        return os.path.join(os.path.expanduser(key_dir),
                            self.app(name).get("key") or name + ".pem")

    def reviewers_for(self, path):
        """The reviewers whose globs match `path`, in order."""
        return [n for n in self.reviewers()
                if any(fnmatch.fnmatchcase(path, g)
                       for g in self.agents[n].get("reviews", []))]

    def get(self, dotted):
        """A value by dotted path ("agents.Reviewer.kind"); KeyError if
        absent."""
        value = self.data
        for part in dotted.split("."):
            if not isinstance(value, dict) or part not in value:
                raise KeyError(dotted)
            value = value[part]
        return value
