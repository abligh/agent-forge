# Configuration

A project describes itself to agent-forge in one file,
`.agent-forge/config.json`, in its own repository. It is the only
project-specific input: the tools read everything else from GitHub and
git. [`examples/config.json`](../examples/config.json) is a complete
example, and `forge-config check` checks a file.

## Finding it

A tool reads, in order:

1. `$FORGE_CONFIG`, the file itself;
2. `.agent-forge/config.json` under `$FORGE_PROJECT_ROOT`;
3. `.agent-forge/config.json` at the top of the git checkout around the
   working directory.

So one installed copy of agent-forge serves every project on a host:
a scheduled job runs from that project's checkout.

The tools that say who an agent is (`forge-app-token`,
`forge-git-credential`, `forge-worktree-identity`, `forge-gh-signed`)
and `forge-session-start` read `.agent-forge/config.json` under
`$FORGE_CRON_CHECKOUT` before step 2, when it is set. Set it in a
host's agent sessions (the `env` of Claude Code's settings), and an
agent's branch can't change the roster its own App token, push
credential and signature are judged by: they come from the checkout
kept at the default branch. The documentation checks still read the
branch's own file.

## Checking

The whole file is checked when it is loaded, and every problem is
reported at once. A key agent-forge doesn't know is a problem, not
something to ignore, since it is usually a misspelling. Any key that
starts with `_` is a comment, at any level.

## Keys

| Key | Required | What it is |
| --- | --- | --- |
| `project` | yes | A short name, lower case letters, digits and hyphens. It names the state directory. |
| `repo` | yes | `owner/name` on GitHub. |
| `owner` | yes | The human's GitHub login: who approves designs and decisions. |
| `agents` | yes | Each agent, by name; see below. |
| `default_branch` | no | Default `main`. |
| `host` | no | The host the build check runs on, as statuses name it. |
| `key_dir` | no | Where the Apps' private keys are, `~` allowed. |
| `naming` | no | `app_slug_suffix` and `session_prefix`; see below. |
| `machinery` | no | Apps that act for scheduled tools rather than agents, such as the Merger's; each entry as an agent's App fields. |
| `identity` | no | The host's unconfigured git identity, which no commit may carry: `unattributed_domain` (an email domain such as `@host.example.org`, or a list of them; default `$FORGE_UNATTRIBUTED_DOMAIN`, comma-separated, else the host's own names: its fully qualified name, its `hostname`, and each leading run of their labels such as `@host` and `@host.example`, so a configuration need not name its hosts) and `unattributed_name`. |
| `merge` | no | How `forge-merger` merges: `merger`, the machinery App that acts (default `Merger`); `ci_workflow`, the Actions workflow every head must pass (default `ci`; `""` for none); `gate`, tools that must exit 0 before a merge (one that exits 3 refuses only for now, as `forge-closing-keywords` does while GitHub's `closingIssuesReferences` lags a body edit: the pull request is held, untold, and the tool asked again; refused a third time, its description is saved again unchanged, which makes GitHub recompute the field, and only a refusal after that is handed back, once), each an argument list with `{pr}`, `{base}`, `{head}` and `{title}` (the pull request's title, as one argument: never through a shell) filled in and an argument that is exactly `{below}` replaced by the number of a stack's merged layer below (left out when there is none, so `["forge-closing-keywords", "--pr", "{pr}", "--below", "{below}"]` leaves a restacked layer's lower commits out; see `bin/forge-closing-keywords`), a `forge-` name run from the installation and anything else from the cron checkout (default `[["forge-commit-identity", "{base}..{head}"]]`); `stall_minutes`, how long a head may wait on its checks, or have a write refused, before the tick reports it stalled (default 30; a head GitHub goes on refusing because the head it expected didn't match is then handed back to its author and the queue moves past it; a run of `ci_workflow` GitHub still has unfinished, its jobs too, this long after it started is re-run once per head, and if it still hasn't finished this long after that, the pull request is handed back and the queue moves past it: `bin/forge-merger`); `stall_alert`, whom a stall is told to (default none: a stall is only printed; see below); `test_ahead`, whether the next pull requests are tested ahead, in trains (default on whenever there is a `checks` section whose `merger_first` isn't `false`; `false` turns it off; see below); `hold_conflicting`, whether a pull request that conflicts with one ahead of it in the queue waits for it rather than being handed back after every merge (default `false`; see below); `main_conflicts`, whether the author of an open pull request on the default branch whose head no longer merges with it is told so, once per head, when it isn't a candidate (default `false`; see below); `yield_after_hand_back`, how many places a pull request handed back lately lets others go ahead of it, per hand-back (default none: nobody yields; see below), `yield_cap`, the most hand-backs counted (default 3), and `yield_ignores_conflicts`, whether a conflict with `main` is left out of that count (default `false`); `right_of_way`, whether a pull request overtaken again and again holds back what conflicts with it (default none: nobody has it; see below); `age_first`, whether a pull request that has waited long goes first (default none; see below); `code_owners`, whether a pull request that changes a path CODEOWNERS assigns waits for an owner's approval (default `false`; see below), `code_owner_ask`, the issue that tells the owner (default none; see below), and `code_owner_sequence`, whether pull requests changing the same owned lines are asked one at a time (default `false`; see below); `area_reviewers`, whether a pull request that changes a path a reviewer's `reviews` globs match waits for a reviewer of that area (default `false`; see below); `early_conflicts`, whether a candidate behind the front that conflicts with the default branch is handed back at once (default `false`; see below); `resolve_slots`, how many pull requests may be back with their authors for a conflict with the default branch at once, the others held untold until a slot frees (default 0, no limit; see below), and `resolve_slot_minutes`, after which a slot held with no push runs out (default none; see below), and `resolve_slot_on`, `"push"` to tell every conflict at once and give the slots to resolutions pushed ([designs/0053](designs/0053-a-resolve-slot-is-for-a-push-ready-to-check.md); default `"hand-back"`; see below); `stacks`, whether a stack of pull requests is merged as a unit (default none: a pull request not based on the default branch is held; see below). Designs/0026 adds `resolve` (and designs/0046 its `union`), `hold_labels`, `only_labels`, `blocked_by`, `said_since`, `update_once`, `ci_never_started`, `queued_stall_minutes` and `read_as`, each off by default (see below). `hand_back_once_per_head`, whether a hand-back is said once per approval and head whatever its reason (default `true`; see below). `own_head_green`, whether a pull request waits for `checks.context` to pass before it is a candidate at all (default `true`; see below). `mode`, `"manual"` for a project that merges by hand (default `"auto"`; see below). `approval`, what counts as a pull request's approval: `"reviewer"`, a reviewer agent's (default), or `"green"`, for a project with no second reviewer: the head approves itself, dated by its commit, so it merges once `checks.context` is green on it, and anything said after the push by anyone but its author holds it as a remark after an approval would (needs `own_head_green`; the router then counts such a green pull request the Merger's, rule 6). `stall_run_factor`, how many times the build check's recent median run a wait may last before it is a stall, `stall_minutes` being the floor (default 1.5; `0` for `stall_minutes` alone; see below). `gate_tier`, which tier's green gates a merge ([designs/0055](designs/0055-a-quick-check-on-heads-the-full-check-on-trains.md), step 2): `"head"`, `checks.context` on the head (default), or `"train"`, the quick check on heads and only trains merging (see "`merge.gate_tier`" below). `train_branch`, the prefix the Merger pushes trains' tops to for a gated instance with `tier` `"train"` ([designs/0057](designs/0057-a-second-instance-checks-trains-not-heads.md); default `"forge-train/"`, which must end in `/` or `-`; not `test_ahead.train_branch`, a merged train's own branch; see "`tier`" under `checks.instances`). The required status is `checks.context`, counted only when `checks.poster`'s App (default the merger) posted it. |
| `host_settings` | no | What every agent host carries, installed by `forge-host-settings`: `files`, each `{"from": path in the project, "to": path under the home directory, "mode": "0644", "json": true when compared as JSON}`; `host_keys`, keys a JSON file's host may set for itself; and `crontabs`, each host's crontab by its short name, `{"<host>": path in the project}`. A host installs only its own entry, and a host with none keeps its crontab. Run from a host's crontab, `forge-host-settings --apply` installs whatever has changed on the default branch, so keep these files code-owned. |
| `memory` | no | Where the agents' memories are shared between hosts, for `forge-memory-sync`, `forge-memory-check` and `forge-memory-trim` ([memory-sync.md](memory-sync.md)): `dir`, the memory directory sessions load (`~/.claude/projects/<slug>/memory`), and `remote`, the repository that carries it, both required; `git_dir`, its git directory, outside it (default `~/.<project>-memory.git`); `seed_dir`, where `--seed` keeps a host's file it replaced (default `~/.<project>-memory-seed`); `ssh_key`, a key used for `remote` alone, such as a deploy key (default none: git's own setup); `branch` (default `main`); `labels`, the labels of the issue a stopped sync is reported on (default none); `limit`, the bytes of `MEMORY.md` the harness loads (default 24985), and `long_line`, the bytes past which one index line is reported (default 200). Paths may start `~`. On a host, `FORGE_MEMORY_DIR`, `FORGE_MEMORY_REMOTE`, `FORGE_MEMORY_GIT_DIR`, `FORGE_MEMORY_SEED_DIR` and `FORGE_MEMORY_SSH_KEY` override them, and `FORGE_MEMORY_HOST` names the host (default its short name). |
| `quiet` | no | Quiet holds on a shared host, for `forge-quiet` and what honours them (agent_forge/quiet.py): `dir`, the directory holds are kept in, one file per holder, `~` allowed (required in the section; `$FORGE_QUIET_DIR` overrides it for `forge-quiet` and `forge-pr-check`, for a host where it can't exist, such as a Mac's), and `max_minutes`, the longest hold (default 120); `settle`, a command (an argument list) `forge-quiet hold` runs once the hold is written, again every 30 seconds until it exits 0, for heavy work that started before the hold and that the hold can't stop, such as a deploy already building (default none; a `forge-` name runs from the installation, a relative path from the configuration's checkout, with `FORGE_QUIET_HOLDER`, `FORGE_QUIET_MINUTES`, `FORGE_QUIET_UNTIL` and `FORGE_QUIET_DIR` set), and `settle_minutes`, how long it is given (default 30); `untimed`, what a hold does to the work agents run through `forge-untimed` ([designs/0020](designs/0020-freeze-untimed-work-during-a-quiet-hold.md)): `untimed.enabled` (default false: `forge-quiet` touches no scope, though `forge-untimed` still runs work in scopes and waits for holds), with which `forge-quiet hold` freezes, waits for or stops each scope by its mode, other than the holder's, and release, a timer at the hold's end, `status` and each `forge-pr-check` tick thaw them once no hold is live; `untimed.default_on_hold`, the mode for `forge-untimed` without `--on-hold`, `freeze`, `finish` or `stop` (default `freeze`); and `untimed.slice`, the systemd slice the scopes run in and holds look in (default `forge-untimed.slice`). Exit 1 means busy; any other failure is an error, and three in a row end the wait. The hold is renewed while it settles and taken again for its full minutes once settled, so settling doesn't spend it. It is read on whichever host a tool runs, so a host without the directory is never held. While a hold is live there, `forge-pr-check` starts no run. |
| `queue` | no | Queues of slow work, for `forge-queue` ([designs/0023](designs/0023-a-queue-that-tells-you-when-your-job-is-done.md)); inert until present, and nothing can be submitted without it: `queues`, the queues by name (lower case letters, digits and hyphens), each with `slots`, how many of its jobs run at once (default 1), `nice` (0 to 19, default 10), `timeout_minutes`, after which a job is stopped (default 120), and `keep_worktree`, whether the frozen worktree a job ran in is kept after it ends (default `false`); `state_dir`, where tickets, logs and frozen worktrees live (default `~/.local/state/agent-forge/queue`, `~` allowed); and `retain_days`, after which an ended ticket and its log are removed (default 7). A job's agent is told it ended through the `relay` section, at her session names from `agents` and `twins`, and an undelivered message is tried again every `relay.remind_seconds`. |
| `stats_watch` | no | What `forge-stats-watch` watches of `forge-stats`' figures, and whom it tells ([designs/0024](designs/0024-a-watch-on-how-fast-work-lands.md)); inert until present: `owner`, the agent its issues are for, one of `agents` (required); `window_hours`, the window judged (default 6), against the `baseline_days` before it (default 7); `figures`, the figures watched, each with its rules, and a figure left out is not watched: `check_run` (the build check's run time, median), `check_wait` (the wait for a slot, p90), `pr_turnaround` (a pull-request head's wait and run, median) and `merge_time` (joined the queue to merged, median), each out of line over `limit` minutes or over `ratio` times the baseline; `merge_rate` (merges an hour while the queue held an approved pull request), under `limit`, or under the baseline over `ratio`, judged only when approved pull requests waited and the queue held one for an hour or more; `slots_busy`, over `limit` percent; `main_red`, `{}`, any red build check of the default branch; `nightly_red_hours`, the hours since the last green nightly ended (`forge-nightly`), over `limit` hours, or any above 0 without one; and `main_cpu`, a default-branch run's CPU seconds, median, over all its steps or, with `step` (a step's name), that step's, over `limit` CPU seconds or over `ratio` times the baseline (designs/0024, third amendment); `cache_over_limit`, `{}`, any build-check slot that ended a prune still over `checks.cache_limit` (designs/0024, fifth amendment); `check_cpu_per_merge`, the CPU seconds of every build-check run that finished in the window over the pull requests merged, over `limit` CPU seconds or over `ratio` times the baseline, and `runs_per_merge` (from `forge-flow`), build-check runs started over merges, over `limit` or over `ratio` times the baseline, each judged from `min_samples` merges (designs/0024, sixth amendment); and, from `forge-flow` ([designs/0045](designs/0045-a-page-that-says-why-merging-is-slow.md)), `hand_backs_per_merge` (hand-backs told per merge), over `limit` or over `ratio` times the baseline, `prs_per_slot` (pull requests merged per green run they rested on), under `limit`, or under the baseline over `ratio`, and `reviewer_busy` (the busiest reviewer's share of the window busy, in percent), over `limit`; and `red_train_tops_per_merge`, the Merger's predictions (a train's or batch's top) whose run went red over the merges, over `limit` or over `ratio` times the baseline, judged from `min_samples` merges: with `checks.quick` each is a red the quick check let through, and when it climbs a step belongs in the "both" tier ([designs/0055](designs/0055-a-quick-check-on-heads-the-full-check-on-trains.md), step 3). `limit` is a number above 0 and `ratio` one above 1, each optional; any figure may also name its own `owner`, one of `agents`, whose its issue is instead of the watch's `owner`, and any but `main_red` and `nightly_red_hours` may take `short_hours`, a whole number of hours under `window_hours`: it is also judged over that last stretch, against the same baseline, and is out of line when either window is (designs/0024, fourth amendment). Also `min_samples`, below which a figure (or a baseline, for `ratio`) is not judged (default 5; for `merge_rate`, the approved pull requests that waited); `label`, the label of its issues (default `stats-watch`), each also labelled `<labels.owner_prefix><owner>`; `remind_hours`, how often an open issue is commented on while its figure stays out (default 6); `as`, the agent or machinery App it files as (default `merge.merger`, else `Merger`); `notify`, agents (each sent to her sessions, or her stand-in's) and XMPP addresses, and `notify_rooms`, rooms' JIDs, each told of every issue it opens through the `relay` (default none; one the relay doesn't take is tried again at the next run). An issue closes once its figure has been in line for a whole window. |
| `stats` | no | How `forge-stats` reads a step's parts (agent-forge #548): `part_line`, a regular expression with the named groups `part`, `wall` and `cpu`, matched against each line of a quick run's step logs. Each match is one part of that step, its wall and CPU seconds, and `quick_cpu.steps_parts` and `steps_parts_wall` give each part's spread. A part a log says twice counts its last line. With none set, no log is read. |
| `units` | no | Tables of test units for `forge-units` ([designs/0065](designs/0065-a-head-runs-the-test-units-its-changes-reach.md)), by name; see below. Inert until present. |
| `nightly` | no | What `forge-nightly` watches: a nightly workflow whose red run is treated as a red main ([designs/0028](designs/0028-a-red-nightly-is-a-red-main.md)); inert until present: `workflow`, the workflow's file name (such as `ci.yaml`, read for a `first` input), and `job`, the job that decides it (a matrix's `job (...)` too), both required; `owners`, a failed step's owner, by its name or a glob over names, each one of `agents`, with any other step `router.owners.triage`'s, which is required; `labels`, the issue's labels besides `<labels.owner_prefix><owner>` for each owner of a failed step (default none); `retry_hours`, how long after a red run ended it is run again when no fix has merged (default 3); `escalate_hours`, one or two rising whole numbers of hours after the issue opened at which every developer agent, then the owner, is messaged (default `[24, 48]`); `tell_owner`, where the relay reaches the owner, a name it resolves or a JID (default `owner`); `release_jobs`, the jobs that publish the nightly's builds (such as `["release"]`; a matrix's `job (...)` too), a non-empty list of job names: a run in which each of them ran and succeeded published its builds, red or green, and is kept as `published` for `router.nightly_wake`, a red one with what was red, `red`, each failed job with its failed steps (at most 6; agent-forge #241), which rule 22's wake names (default none: only a green run counts as published); `as`, the agent or machinery App it files and dispatches as, which needs Actions write (default `merge.merger`, else `Merger`); `fixes_named`, `true` to count as a fix also a pull request that names the issue (`#N` or its URL, with or without a keyword, in its title, body or commits) or closes an issue linked with it (named by `#N` in a comment not written by forge-nightly, or whose own text names it), for the early rerun and for going first ([designs/0048](designs/0048-nightly-steps-run-on-the-pull-requests-that-can-break-them.md) §4; default `false`, closing it only); and `defer_until`, `true` to end each dispatch comment with a `Defer-until:` line at the run's expected end, its dispatch plus the median length of the last five completed runs rounded up to the quarter hour, kept as `dispatched.until`: until then, or until a red run ends, router rules 20 and 21 hold the issue (§5; default `false`). [designs/0051](designs/0051-a-red-nightly-has-one-lead-and-an-issue-per-step.md), each off until set: `lead`, one of `agents`, who owns getting the nightly green: the issue carries `labels` and her Owner label alone, a later red run adds none, and the issue and escalations name her; `step_issues`, `true` (needs `lead`) to open an issue per failed step, labelled `labels` and the step's owner's Owner label (`owners`' agent, else the lead), commented on at each later red run, closed when a later run shows the step succeeding and all at the first green run, listed in nightly.json as `steps` for the router (default `false`); and `announce`, a name or a room's JID (with `@`) the relay resolves, sent one notice when the issue opens and one when it closes green, retried each tick for an hour. `side`, off until set: jobs beside `job` that a workflow input runs alone, run again once a red one's fix is in: `jobs`, a non-empty list of their names; `inputs`, the dispatch's inputs that run them alone, each a string (such as `{"other_only": "true"}`); `title`, the `run-name` the workflow gives such a run, which is then not the nightly's; and `issues`, a pattern over the titles of the issues that report them red. The newest run in which one of them ran decides whether they are red, and while they are, an issue matching `issues` that closed as completed after that run started dispatches them alone, once a red run. While its issue is open, the pull requests that fix it are treated as if they carried `labels.urgent`. |
| `receiver` | no | How `forge-receiver` takes GitHub's webhook deliveries: `address` and `port` it listens on (default `127.0.0.1`, 8789), `path` (default `/hook`), `secret_file`, the webhook's secret, mode 0600 (default `~/.config/agent-forge/<project>/receiver-secret`), and `max_body`, the largest body in bytes (default 1048576); `ticks`, which tools each event runs, by GitHub event name (`issues`, `issue_comment`, `pull_request`, `pull_request_review`, `status`, `check_suite`, `push`), each tool a name or an argument list, a `forge-` name run from the installation and anything else from the cron checkout (default none; `bin/forge-receiver` says when each event counts); `actions`, by event (`issues`, `issue_comment`, `pull_request`, `pull_request_review`), the only actions that give that event's `ticks` work, on top of those rules and never changing what is routed (default none: the rules alone decide; e.g. `{"issues": ["opened", "reopened", "labeled", "unlabeled"]}` keeps an issue's edits from ticking a triage tool); `route`, the router's argument list with `{items}` filled in as `N[,N]`, run for the items events name, and for a closed or merged item also the open items whose body has a `Blocked-by:` line naming it (default none: nothing is routed); `run_timeout`, the seconds a tick or the router may run before it is stopped (default 600); and for `forge-receiver-sweep`, `hook_id`, the webhook's ID (default: the repository's one hook whose URL ends in `path`), `sweep_pages`, the most pages of 100 deliveries a run reads (default 10), and `sweep_as`, the `machinery` App it acts as (default `$GH_TOKEN`). A leading `~` in any argument of `ticks` or `route` is the home directory. The receiver keeps the delivery IDs it has seen in its state directory, and exits 0 when the configuration or its own installation changes, for the service manager to restart it (`Restart=always`). |
| `docs` | no | The project's documentation, as the tools that read it see it; see below. |
| `session_start` | no | What `forge-session-start`'s restart brief lists: `skip_labels`, labels whose open items it leaves out of the agent's listing, such as heartbeat issues a cron job keeps under an owner, which are machinery rather than work (default none: every item is listed). Each is a non-empty string. The brief says how many items it left out. `identity_command`, the command the brief tells an unstamped worktree to run before `<YourName>` (default `forge-worktree-identity`), for a project that wraps it under its own name or path; not empty. |
| `checks` | no | The build check, `forge-pr-check`; see below. |
| `labels` | no | The labels tools read: `owner_prefix` (default `Owner:`; `Owner:<Name>` says whose an item is), `status_prefix` (default `Status:`), `waiting_on_owner` (default `Status:waiting-owner`: the owner's turn), `waiting_external` (default `Status:waiting-external`: nobody's) and `urgent` (default none: off), a label that puts a pull request first: its waiting head is checked before every other pull request's (before `first_authors` and `max_wait_minutes`; a head that failed to prepare still goes behind, and the default branch's traced run still goes first when due), and the Merger takes it before every other candidate but the one a run is in flight for and, with `merge.test_ahead`, those already predicted. Several urgent ones go oldest first. A label anyone with triage access can set, so it is for a person to use sparingly, not agents. On an issue it is the owner's alone ([designs/0054](designs/0054-urgent-issues-and-bugs-go-first.md)): the default router rules count it only when `owner` was the last to put it on, and then route the issue before everything else and offer it first to its idle owner; each sending run puts the label on every open pull request that closes such an issue (as the Merger's App, which needs `issues: write`), so the build check and the Merger take that fix first too. `bug` (default none: off), the label of a bug, such as `bug`: the default router rules route an item carrying it, and a pull request that closes an open issue carrying it, after a red nightly's fixes and before the rest, and offer such issues to an idle owner in that order (designs/0054). `rerun` (default none: off), a label that runs a red head once more ([designs/0022](designs/0022-run-a-red-head-again.md)): on a posting tick, `forge-pr-check` moves the head's red verdict into `reruns` in its state (with who put the label on, from the pull request's events, and when), queues the head as if new, takes the label off, logs `RERUN #<pr> <sha>: was red(<steps>); queued by <login>` and posts pending. The second verdict stands and its description says `(run again after red(<steps>))`. A pull request's green head is run again too, once, the same way, so that a flake in the Merger's batch can be lifted ([designs/0044](designs/0044-a-quieter-merger-and-batches-that-keep-their-order.md), amendment): that run is forced, neither matched nor covered and reusing no step, since its tree is green here already, posts pending as `queued again after a green, by <login>`, and its verdict says `(run again after green)`. On a head already run again, the label comes off with a comment saying so; on a pending or unrun head, or the default branch's green head, it just comes off. On a `reviewed_heads` instance's head carried from an earlier green (`UPDATED`), it drops the carry (agent-forge #735): the head is queued in its usual place, logs `RERUN #<pr> <sha>: carried from <base>, never run here; queued by <login>`, posts pending as `queued to run here, not carried, by <login>` and the label comes off. That run is the head's first, so it doesn't use up its one run again. On a head given up on after `MAX_ERRORS` failures to prepare it or host faults, it clears those counts so the head is tried again in its place, logs `RERUN #<pr> <sha>: given up after <why>; queued again by <login>` and posts pending; that doesn't use up the head's one run again. Anyone with triage access can set it; once per head bounds what it costs. The poster's App needs `issues: write`. The default branch's red head, which has no pull request, is run again the same way, once, by the label on the open `checks.main_red_issue` issue; the label comes off the issue. Each instance (`checks.instances`) acts on it too, for its own context: while another of the project's contexts is red on the head, a head red here is run again but the label stays on, for the instance whose red that is, and one with nothing of its own to run again is left alone; an instance never takes the label off a head it has no red for. So one label runs every red context on the head again. `armed` (default none: off), a label a reviewer agent puts on a pull request it has reviewed and will approve once its check is green (an approval "armed"), and takes off when the approval posts or the head changes: with `checks.approved_first`, `forge-pr-check` counts it as approved, so the reviewed pull request's head is checked before unreviewed ones'. It only orders; the Merger still needs the approval itself. [forge-arm](tools/forge-arm.md) keeps a reviewer's label and its armed approval in one record: it puts the label on, posts the approval when the checks are green, and takes the label off then, or when the head moves or goes red. It counts, here and for `reviewed_heads`, only when the label was last put on after the build check first saw the head (agent-forge #665): a label left on from an earlier head, by a reviewer whose waiter died or that forgot, is no review of the new one. The head's arrival is the tick `forge-pr-check` first saw it open, recorded for every open head in `armed.json` in the state directory, and never a time the head's author sets, such as its commit's committer date, which an author could backdate to make an old label cover new code. The label's time is its last `labeled` event, and it counts only if a reviewer agent (`agents`, kind `reviewer`) or the project's `owner` put it on: an author whose App can label its own pull request can't arm it, and such a label is logged `ARMED-NOT-REVIEWER #<pr> <sha>` once. The owner's label orders a head, but on a `reviewed_heads` instance it releases nothing, as the owner's approval doesn't. A head already open when that record began has no arrival and counts as stale, so after an upgrade each armed pull request's reviewer puts the label on again, once. A stale label is logged `ARMED-STALE #<pr> <sha>` once per head; nothing takes it off, so the reviewer puts it on again (or approves). A label put on within a tick of a push, before the check first saw the head, reads as stale too; that errs the safe way. Each answer is kept per head in `armed.json`: a fresh one while the pull request is open, a stale one, or one GitHub couldn't give (counted as not armed), asked again after 5 minutes, at most 30 in a tick. `keep_trains` (default none: off), a label for a pull request whose merge should not cut the trains again, such as a pin or a configuration change, typically merged by a person bypassing the queue (amendment of 2026-11-12, tenth). It doesn't let the Merger merge it ahead of a train being built; with `urgent` too, it heads the next train: while the default branch has moved since the trains were cut only by merges of pull requests carrying it (looked up once per commit and kept in `keep.json` in the Merger's state directory; at most 10 such commits), and the last train's top still merges with the default branch cleanly, `forge-merger` keeps the trains predicted on their base, so their runs go on and `forge-pr-check` stops none of them as spent. `ahead.json` then says `base`, the trains' base, and `main`, the default branch's tip, and the log says `TRAIN-KEPT` once. A green train merges its tested chain with one more commit on top, a merge of the default branch, given that it merges cleanly (else the members merge on their own, as when GitHub refuses a train); the tree that goes in is then the tested one plus only the labelled commits, unbuilt together. The trains behind a train merged so stay on its chain. The chain and the default branch then often have the same tree but not the same history (the train landed as its own pull request), so a head that has merged the default branch since shares an old merge base with the chain: while the trees are the same, such a head is predicted onto the chain from the merge base it has with the default branch's tip, which gives the tree its merge onto the tip gives, rather than conflicting and leaving its train (agent-forge #677). A red train's search is kept the same way (agent-forge #444): its suspects stay predicted on that base, so its runs go on, and the log says `SEARCH-KEPT` once; its green members merge as a kept train does. A train whose members all carry the label, such as an urgent one, keeps them the same way when it merges, though its own pull request doesn't carry it (agent-forge #452). While the search runs, its suspects are predicted first, ahead even of the pull request the Merger is waiting on; one that isn't a suspect, predicted first, ended the search unsaid, and it started again the next tick, so the batch changed every tick (agent-forge #452). So a bypass merge of a pull request carrying the label never stops or restarts the Merger's work. Any other commit, or a conflict (`TRAIN-KEEP`), cuts every train again, as before. A label for a person to use, like `urgent`. `merger_next` (default none: off), a label the Merger keeps on the pull request it waits on ([designs/0043](designs/0043-tell-every-check-instance-which-pull-request-is-first.md)): each live tick puts it on the pull request its `next.json` names, if that lacks it, and takes it off every other open pull request carrying it (off all of them when `next.json` names none, or when the tick merged the one it names); a dry run changes none, and a tick whose front hasn't changed makes no calls. `forge-pr-check`, with no fresh `next.json` (an instance in `checks.instances`, which has none on its host, or a stopped Merger's stale one), takes the one open pull request carrying it, if exactly one does, as the Merger's and runs its head first, as `checks.merger_first` does. It needs `checks.merger_first` or `merge.test_ahead`. A stopped Merger leaves the label where it was, so that pull request keeps going first on other hosts until it is taken off; each change of front is two label events, so a project whose workflows run on `labeled` should filter it. The Merger's App needs `issues: write`. |
| `relay` | no | Where `forge-router` posts wakes, `forge-merger` its stall messages (`merge.stall_alert`), `forge-pr-check` its refused-write messages (`checks.write_refused_alert`), `forge-queue` its end-of-job messages and `forge-stats-watch` its `notify` messages: `url`, the xmpp-webhook-relay's base (default `http://127.0.0.1:8788`), `token_file`, its environment file holding `WEBHOOK_TOKEN` (default `~/.config/xmpp-webhook-relay/token`), `remind_seconds`, how long before a turn is woken again (default 7200), and `room`, the room the agents share. |
| `router` | no | How `forge-router` decides whose turn an item is: `rules`, the rules module (default `"default"`, the rules in `agent_forge/rules_default.py`), or a Python file in the project's own repository, by its path from the root, read from the cron checkout so it is reviewed there. docs/router.md is what a rules module provides. `idle_offer` turns on the default rules' idle offer, `merge_notice` their merge notice, `stuck` their rules for stuck pull requests, `owners` their reading of whose an issue is, `unreviewed` their issue for paths no reviewer covers, `red_first` their putting red builds first, and `nightly_wake` their waking issues that wait for a nightly when one goes green (all below). `forget_minutes`, the engine's, is how long a turn no run decides is kept before it is forgotten (default 0: at once; below). `quiet_labels` lists labels that make an item nobody's turn under every default rule (below). `issue_blocked_by` says where an issue's `Blocked-by:` lines may be (default `"body"`; below). `stale_blocker` turns on rule 26, which asks whether a `Blocked-by:` line on an open issue is stale once a pull request for it has merged (default off; below). `review_waiting_heads` turns on rule 27, which gives an unreviewed head's reviewer the turn once its check has been pending `checks.max_wait_minutes` (default off; below). `escalate` tells a person when an agent can't be reached (default none: off; below). `busy_backlog` turns on rule 28, which reminds an agent of her own issues she hasn't touched for a while, whatever her presence (default none: off; below). Every key is checked. |
| `closing_keywords` | no | How `forge-closing-keywords` words a refusal: `enforced_by`, what refuses a pull request it fails (default `the Merger`), and `rerun`, how to run it again once GitHub's `closingIssuesReferences` catches up with a body edit (default `run the check again (the Merger does, within a few minutes)`). A project that runs it in CI names its workflow and `gh run rerun --failed <run>`. The issues it judges are `repo`'s, and its default range starts at `default_branch`. The Merger runs it as a gate: `["forge-closing-keywords", "--pr", "{pr}", "--include-subject"]`. |

### An agent

The key is the agent's name: letters and digits, starting with a
letter.

| Field | What it is |
| --- | --- |
| `app_id`, `installation_id` | The agent's GitHub App and its installation on `repo`. `null` while the App doesn't exist yet: no tool mints a token for it. |
| `slug` | The App's slug, where it isn't the name followed by `naming.app_slug_suffix`, lower case. |
| `key` | The private key's file in `key_dir`, where it isn't `<name>.pem`. |
| `session_name` | The name the agent's session is woken by, where it isn't `naming.session_prefix` followed by the name. |
| `twins` | More sessions that work as the agent, by session name: twins sharing her App, such as sessions on a second host or a second account. Wakes and the Merger's messages go to each of them as well as to her, and are delivered when any one takes them. An idle offer goes out when any of them is idle. No session name may belong to two agents, since the relay only wakes a name one session holds. |
| `away` | Another agent who stands in while she is away: every turn of hers (as owner, author, reviewer, triager or idle-report recipient) wakes the stand-in's sessions instead, saying whose it is, and so do the Merger's messages. A reviewer who is away is left out of the choice of reviewer and her stand-in, who must be a reviewer, reviews her globs too. She is never offered idle work. The stand-in must be here herself (not `away`). Her sessions stay hers in statistics. Use it to move a whole agent's work for a while, such as when one account or host is out of action; removing it hands the work back. Labels and authorship don't change, so the stand-in's own comments don't count as hers: for a long absence, relabel the items. |
| `kind` | `developer` (the default), `reviewer` or `collaborator`. A reviewer's approval is what the Merger merges on. A collaborator is a developer who works on the project only when given something, such as an agent whose main work is elsewhere: she is offered her own `Owner:` issues when idle (rule 15) like any developer, but never reported to `idle_offer.report_to` for having nothing to do. |
| `reviews` | A reviewer's path globs (`fnmatch`, so `*` crosses `/`): which pull requests are theirs to review. Reviewers with the same globs share them: each pull request goes to one of them by its number, so a second reviewer for an area halves the first's load. |
| `areas` | What is hers, for a project's own rules module to offer her work by area: `{"paths": [globs], "labels": [names]}`, each a list of non-empty strings, either left out. An item is in her area when its title or body names one of her paths, or it has one of her labels. A module reads it as `roster.areas(name)` (None without it). The default rules don't use it, and it doesn't choose a reviewer: `reviews` does. |
| `offer` | `false`: she is never offered idle work. The default rules' rule 15 skips her and rule 16 never reports her idle, as for a reviewer. A module reads it as `roster.offered(name)`. Default `true`. |
| `hand_over` | `false`: her issues are hers alone. Rule 16's report never asks for one of them to be handed to an idle developer (`idle_offer.hand_over_above`), however many she hasn't started, as for work one person gives her. A module reads it as `roster.handed_over(name)`. Default `true`. |

### `docs`

| Key | Default | What it is |
| --- | --- | --- |
| `paths` | `["*.md", "docs"]` | What `forge-doc-format`, `forge-doc-width` and `forge-doc-links` check when given no paths: globs relative to the checkout's top (`**` crosses directories), each a Markdown file or a directory searched for `*.md`. A glob that matches nothing is skipped, but matching no Markdown at all is an error. |
| `width` | `80` | The widest a prose line may be, for `forge-doc-width`. |
| `roles` | `docs/roles.md` | The roles file `forge-session-start` takes each agent's brief from. |
| `designs_dir` | `designs` | Where designs are, for `forge-approval-scope`. |

Only these keys are checked; the section may hold others, for tools
not here yet.

### `units`

Each key names a table of test units, for `forge-units`
([its page](tools/forge-units.md)). Each entry:

| Key | Default | What it is |
| --- | --- | --- |
| `table` | (required) | The table's path from the checkout's top. |
| `glob` | (required) | The units, a glob from the top whose `*` crosses `/`, such as `tools/test_*.py`. |
| `trace_ignore` | `["__pycache__/", "target/"]` | Paths the nightly trace ignores: what a unit writes inside the repository and reads back. |

```json
"units": {"tools": {"table": "tools/units.txt",
                    "glob": "tools/test_*.py"}}
```

### `naming`

| Key | Default | What it is |
| --- | --- | --- |
| `app_slug_suffix` | none | What follows an agent's name, lower case, in its GitHub App's slug: with `widgetagent`, `LeadDev`'s App is `leaddevwidgetagent`. An agent's `slug` overrides it, and an agent with neither is a problem. The identity tools use the slug for the bot's login and commit address (`<slug>[bot]`). |
| `session_prefix` | `""` | What comes before an agent's name in the session name the router wakes: with `Widget`, `LeadDev` is woken as `WidgetLeadDev`. An agent's `session_name` overrides it. Use it when one relay serves several projects, so their sessions' names don't collide. |

### What every step gets

Besides the host's environment (less `GH_TOKEN`, `GITHUB_TOKEN`,
every `FORGE_` setting and whatever `drop_env` names) and its build
caches, each step gets:

| Variable | What it is |
| --- | --- |
| `CHECK_RESULTS` | An empty directory of the step's own, for results such as per-shard timings: `results/<head>/<step>` in the state directory, kept as long as the verdict, which names it (`results`). More than 10 MB from one step and none of it is kept (`RESULTS-DROPPED` in `verdicts.log`). |
| `CHECK_CPUS` | The run's share of the CPUs: those the check may run on, divided by the slots (the fast lane and the quick slots too) holding a run when it starts, itself included; never less than the CPUs divided by `slots` (plus one with `fast_lane`, and plus `quick.slots`), and at least 1. A run keeps its share to the end. A test runner sizes its processes or threads from it, so slots running at once fit the host. |

A value the host already sets wins.

### What `depends` records and passes on

A green traced run of the default branch's head writes
`depends/<tree>.json` in the build check's state directory:
`{"tree", "commit", "steps", "at", "tracer", "reads": {step: [path]},
"dirs": {step: [directory]}, "writes": {step: [path]}}`, paths relative
to the worktree, `.` for its top. `reads` is every path the step
opened, executed or looked for (found or not), less `.git` and build
caches; `dirs` is each read path's directory and each read path that
is a directory. `writes`, the step's write set (designs/0018), is every
path it opened to write or create, and every directory, link or rename
target it created; a record from before write sets has none. Records
are kept 14 days, and the newest always.

A pull request's steps that run with a record get two variables, so a
project's own test runner can narrow further:

| Variable | What it is |
| --- | --- |
| `CHECK_BASE` | The merge base the head was compared with; for a merge-only head, its first parent. |
| `CHECK_DEPENDS` | The record's path. |

Neither is set when every step runs because nothing could be selected:
such a step must test everything.

### The fast lane

With `fast_lane`, each tick works out, in the cron checkout, the steps
each waiting pull request's head would run, as the worker would
(fetching the head there first if it isn't), and keeps the answer with
the head. A step's cost is the median of its last 20 runs on this host,
from the verdicts (`step_seconds`, each step's seconds); a step with
fewer than 5 runs has no cost. A head is cheap when every step it would
run has a cost and they add up to at most `max_seconds`. A head whose
steps can't be worked out yet (no record, a fetch or diff that fails)
is not cheap, and waits in the ordinary queue.

Without `depends` nothing is traced, so a run takes every step that
applies (`only_if`), and a scoped step (`pull_requests`, designs/0048)
only when the head's changed paths or labels take it in. The estimate
is that, worked out the same way. A head that would run a scoped step
is never cheap, as with `depends`, so a project gets a lane only when
its unscoped steps are light: documentation-only heads, say, when the
heavy steps are scoped to the code (agent-forge #261). The lane run
itself chooses its steps as any slot does; the estimate only decides
which slot takes the head.

The lane is one more slot, `worker-lane.lock`, with its own worktree
(`wt-lane`) and build caches (`<directory>-lane`), and the same memory
limit and CPU weight. It runs only cheap heads, oldest first. An
ordinary slot takes a cheap head only when no other head waits.
`worker.log` names the lane (`=== ... fast lane ===`). A lane run whose
steps take more than three times `max_seconds` is not stopped, but
logged as `SLOW-LANE` with each step's time. What is posted is the same
as for any run.

### Pruning the build caches

The caches `caches` names only grow: a build tool such as Cargo keeps
every test executable it has ever linked, one per change of its
inputs, and never removes them. With `cache_limit`, each run prunes its
slot's caches as it finishes, while it still holds the slot:

1. executables (no extension) directly in a `deps` directory, older
   than a day, that the default branch's last green run in the slot
   didn't write (written between its start and end; 3 hours from its
   start when no end was recorded), each with its split debug info
   (`<name>.*.dwo`); any `.dwo` older than a day whose unit has
   nothing left in the directory but its `.d`; and any `.o` there
   older than a day that run didn't write, a Mac's split debug info.
   Then, while a `deps` directory holds more than a million entries,
   `.dwo` files oldest first, those no incremental session links to
   before those one does, until it is under: ext4's directory index
   fills at about three million names, and every write there then
   fails with "No space left on device" on a disk with room. Only a
   debugger or a backtrace's line numbers read split debug info, so
   no build misses one;
2. directories directly in an `incremental` directory with nothing in
   them touched for 7 days;
3. then, until the slot's caches hold at most `cache_limit`, whole
   directories directly in an `incremental` directory, each aged by its
   newest file, oldest first. Only while they hold more than one and a
   half times `cache_limit` does it go on to whole directories directly
   in a cache (a build profile such as `debug`, or a target with its
   profiles), since each of those is a cold build. Between the limit
   and that, the run logs `CACHE-OVER-LIMIT` with how much is over.

Pass 3 never removes a single file. A build tool trusts what it
recorded about the files it wrote, so a file missing from a directory
it still uses can break the build: removing the oldest files one by one
hollowed out Cargo's incremental sessions, and rustc crashed. A missing
directory only makes it build that part afresh, so pruning costs time,
never a wrong verdict.

A prune walks every file in the slot's caches, and the slot waits for
it: on one project, 7 million files, about two and a half minutes after
every run, nearly a fifth of the check's time. So a slot whose last
prune was less than `cache_prune_minutes` ago (60), and left its caches
at most three quarters of `cache_limit`, skips the prune after a run.
Near the limit it prunes after every run, as `0` always does. Each
slot's last prune, when and what it left, is kept in `state.json`'s
`cache_pruned`.

### Warming a slot's caches

Each slot keeps its own caches, and they are only as new as the last
run in that slot built them. When the default branch changes something
most of the tree depends on (a lock file, a core library), every later
run in a slot whose caches were last built at an older head builds that
change again, whatever its pull request touches. With `warm`, an idle
tick builds the default branch's head again in such a slot, so the next
pull request in it starts from caches at the head:

- only when no head is waiting to start, and never in the last free
  slot, which stays for a pull request that turns up meanwhile;
- only once the head has a green verdict of its own;
- in a slot whose last green default-branch run was at another head,
  when the paths changed between the two match a glob in `warm.paths`
  (`fnmatch`, whose `*` also matches `/`), or when that head can't be
  known (a slot never built, or a head git doesn't have);
- at most once per head in a slot, and once every `warm.minutes` (60).

The run is the default branch's full run, never matched or reused,
untraced, and posted nowhere. Its outcome is kept in `state.json`'s
`warm` by slot, not as the head's verdict, so a red one changes nothing
but the log. The tick logs `SLOT-WARM slot <n> <head>: cache at
<head>, main changed <paths>`, the run `WARM-GREEN` or `WARM-RED`.
Every run's verdict names its slot (`slot`), and a green default-branch
run records the head it built the slot's caches at (`cache_main_sha`).

Links are never followed, so nothing outside the caches is touched.
What went is logged in `verdicts.log` as `CACHE-PRUNED`, with the bytes
freed and left and the entries in the slot's largest `deps` directory.

### Checking the merge with the default branch

With `merge_default`, the worker merges a pull request's head with the
default branch's tip, as the cron checkout last fetched it, and runs
the steps on that merge. So the steps, which come from the default
branch, and the files they run on are of one snapshot: a change to the
steps can't break heads based before it. The merge is a local commit,
never pushed, with both as parents and a fixed identity and date, so
the same inputs give the same commit. A head that already contains the
tip is checked as itself.

The verdict is the head's, posted on the head as without it, and also
records the tip (`base`) and the merge (`merged`). Its `tree` is the
merge's, so with `merge.test_ahead` the head the Merger's update makes
is posted green unrun, while the tip hasn't moved. With `depends`, the
steps are chosen against the tip, which is `CHECK_BASE`. The
description says `with <branch> at <sha>`, and `(itself red here)`
when it is red and the tip's own run here was red too.

A head that conflicts with the tip runs nothing. It is recorded red
(`failed` is `merge`, `conflicts` the paths) and posted as `conflicts
with <branch> at <sha>`, with the first few paths; its author must
merge the default branch either way. The Merger's predictions and the
default branch's own heads are checked as they are.

### Reusing a step's verdict

With `reuse` (and `depends`), each step a pull request's head would
run gets an input digest, from the dependency record its steps were
chosen by:

* each path the step read, at the tree checked (the merge, with
  `merge_default`): its mode and blob, or that it is absent;
* the names in each directory it listed;
* `CHECK_BASE`'s tree, unless the step's entry says
  `"reads_base": false`. Whether a step reads the variable can't be
  traced, so a step is assumed to read it, and is reused only against
  the same tip of the default branch, until it says it doesn't;
* its entry in `steps`;
* its `version` command's output, when it has one: a command, run in
  the worktree with the step's environment, that prints the versions
  of what the step uses from outside the tree, such as a compiler, a
  runtime or system libraries;
* when it read a path the tree doesn't have, the digests of every
  earlier step, since such a path is another step's output (the
  worktree is cleaned first) and which step wrote it isn't recorded.
  With `chain_writes_only`, see below.

Three switches, each off by default since each changes which steps
run, make reuse work for a project whose records went stale or whose
digests all chain to the base (designs/0018). Turn on all three
together, after one traced default-branch run with a release that
records write sets:

* **`trace_matched_main`** (with `main: "every"`): a default-branch
  head that would be matched (`MAIN-GREEN … matched`) first asks which
  steps lack a record, or have a stale one, at its tree, as `fresh`
  does; with `chain_writes_only`, a step whose record has no write set
  counts too. If any do, it runs traced instead (`MAIN-TRACE` in
  `verdicts.log`), at most once every `depends_minutes` in each slot.
* **`match_main_unrecorded`** (with `trace_matched_main`): without it,
  a default-branch head is matched only once its tree has a record,
  and a prediction writes none, so every merge is run in full. With
  it, the head is matched though its tree has no record, and
  `trace_matched_main` decides whether it runs traced instead, at most
  once every `depends_minutes` on the whole host (designs/0036).
* **`trace_stale_only`** (with `trace_matched_main`): the traced run of
  a default-branch head runs only the steps whose records are stale or
  missing, each in full, and composes the tree's record from their new
  reads and the standing records of the rest, as a `fresh` run does.
  `MAIN-TRACE` ends "only those run". Where no record answers at all,
  every step still runs (designs/0059).
* **`chain_writes_only`**: a path the tree doesn't have chains only the
  digests of the earlier steps that wrote it: it is in a step's write
  set or its `outputs`, beneath one of them, or a directory with one
  beneath it. Any other such path is just absent. Until the record has
  a write set for every earlier step, the step chains every earlier
  step's digest, as without the switch. A step's `outputs`
  (`["web/node_modules"]`) declare what it leaves behind out of the
  tracer's sight, such as through a statically linked program.
* **`dirs_by_names`**: a directory read with a file read beneath it
  counts its entry names, not its tree, so a change beneath it that
  the step never read doesn't stop the reuse. A directory with no file
  read beneath it keeps its tree: that is the only evidence of what
  the step read there.

A step is reused, not run, when the newest verdict here (this host,
these steps) with the same digest ran it green, or reused it, at most
`max_age_days` ago. The verdict records it under `reused`, pointing at
the run that ran it, and the description names the first:
`green on <host>: test as #458 at 3193656, same inputs`. These always
run: a step marked `always`, one the record doesn't know, one whose
`version` command fails, one that read another step's output when an
earlier step has no digest, and one whose newest verdict is red (a
timeout or an unclean exit included). The default branch's own runs
never reuse, and since they get no `CHECK_BASE`, nothing reuses them
unless the step says `"reads_base": false`.

### Keeping the records fresh

Without `fresh`, only the default branch's traced runs write records,
so everything the default branch changed since its last one counts as
changed for every pull request. With `fresh` (and `depends`):

* **Every green run writes a record** for the tree it checked (the
  merge, with `merge_default`), marked `"source": "run"`, its `from`
  saying where each step's paths came from. A step it ran gives what
  its trace read; a step it skipped gives the paths of the record it
  was chosen from, which still hold. A step that doesn't say
  `"reads_base": false` gives nothing, since one given `CHECK_BASE`
  may narrow its run, so the record lacks it. Such a record never
  replaces the default branch's own record for its tree. Each step
  keeps at most its newest 20 records.
* **Each step is chosen from its own record:** the first in which
  nothing the step read or listed changed between that record's tree
  and the base's, from the base's tree's records and then the newest
  20 others. That holds whether or not the record's commit is an
  ancestor: a merge checked with `merge_default` never is. A step no
  record answers for is stale and runs; the verdict's `selection`
  lists it under `stale`. `CHECK_DEPENDS` is then the records chosen,
  as one file (`depends/.selection-<slot>.json`, with `from`).
* **The default branch's head is traced only when it needs to be:**
  when a step is stale at its tree, or no record has it. It goes first
  while a waiting head runs a step only because it is stale (but not
  before the Merger's head when that has no stale step: the traced run
  would only delay the merge), and otherwise once it has waited
  `depends_minutes`, as before. While a head waits on it like that,
  the Merger's predictions (`merge.test_ahead`) don't go before it.
* **A head that would run a step only because it is stale waits**
  (`HELD` in the tick's output, `held` in `state.json`) while the
  default branch's head waits for its traced run or is running it, for
  at most `wait_minutes` from when the head was first seen; then it
  runs as now. Heads are estimated again whenever the tip or the
  records change, so a held head is chosen again once a fresh record is
  written, and goes to the fast lane if that is then cheap. The
  Merger's head and a cheap head never wait. Without `merge_default`,
  only a head whose merge base is the tip waits, since only then can
  the tip's record help it.

### `merge.stall_alert`

Without it, a stalled queue is a `STALLED` line in the Merger's log and
exit status 2. With it, the Merger also opens an issue for the stall,
messages agents through the XMPP relay (the `relay` section's `url` and
`token_file`, as `forge-router` posts; `$FORGE_ROUTER_RELAY` overrides
the url), and closes the issue, saying how, when the stall ends. A
`--dry-run` tick never opens, labels or closes an issue, or sends a
message.

| Key | Default | What it is |
| --- | --- | --- |
| `tell` | `[]` | The agents messaged, by name, at their session names. Only agents: the relay reaches sessions. `[]` opens the issue and messages nobody. |
| `retell_minutes` | `60` | How often the message is sent again while the stall lasts. A message no agent took is tried again on the next tick. |
| `owner_after_minutes` | `120` | When the issue gets `labels.waiting_on_owner`, counted from when the wait began, like `stall_minutes`. The label comes off when the stall ends. |
| `title` | `forge-merger: the queue is stalled on #{pr}` | The issue's title, `{pr}` the stalled pull request's number. |
| `labels` | `[]` | Labels the issue is opened with, such as an `Owner:` label so `forge-router` knows whose it is. A label GitHub refuses is tried again on the next tick. |

A new head, or another pull request first in the queue, is a new stall
with its own issue. `stall-alert.json` in the Merger's state directory
holds the open issue. Removing `stall_alert` stops the alerts but leaves
an issue already open for a person to close.

### `merge.test_ahead`

Under branch protection that requires a pull request to be up to date
with the default branch before it merges, the Merger takes one pull
request at a time: it updates it, waits for the build check, merges,
and only then starts on the next. The queue can drain no faster than
one merge per check run plus the Merger's ticks around it.
`test_ahead` keeps that rule and removes the wait. While the queue's
first pull request is being checked, the Merger works out the commit
each of the next few will have once those ahead of it merge, and the
build check tests those commits in its free slots. When the queue
reaches one of them, GitHub's update makes a commit whose tree has
already been tested green, the build check posts green on it at once,
and the Merger merges it on its next tick.

**It is on by default, in trains** ([designs/0050](designs/0050-trains-are-the-default.md)).
With no `test_ahead` key it is on whenever the project has a `checks`
section (the build check that runs the predictions) whose
`merger_first` isn't false, as if it said `{"depth": 7, "batch": 4,
"batches": 2, "trains": "live"}`. `false` turns it off; `true` or `{}`
turns it on with the defaults where it would otherwise be off. An
object takes the defaults for whatever it leaves out, fitted to what it
gives: `batch` is 4, or `depth` + 1 if that is less; `batches` is as
many as fit up to 2; `trains` is `"live"` while `batch` is above 1 and
`fixed_order` isn't false. `"trains": "off"` keeps batches without
trains. `forge-config check` checks what applies, defaults included.

| Key | Default | What it is |
| --- | --- | --- |
| `depth` | `7` | How many pull requests behind the one the Merger acts on are predicted, so `depth` + 1 commits in all. Deeper keeps more slots busy, but tests further into a queue that new approvals reorder. |
| `max_age_hours` | `24` | How long a green verdict counts for another commit with the same tree, on the same host with the same steps. The steps' digest can't see a toolchain upgrade on the host. |
| `spare_slots_only` | `false` | Whether a prediction runs only when no ordinary head is waiting, in a slot that would otherwise stay idle. Without it, predictions go before every head but the Merger's own, one that has waited `checks.max_wait_minutes`, and the default branch's once it has waited `checks.depends_minutes`. For a host whose slots are mostly full and whose queue reorders often, where most predictions go unused. designs/0014. |
| `batch` | `4`, or `depth` + 1 if less | How many predictions one run covers ([designs/0032](designs/0032-merge-in-batches.md)). With more than 1, only the batch's top, the last of the first `batch` predictions, is run; once it is green, each member's head is posted green as GitHub's update gives it the member's tree, and the Merger merges them one a tick with no run between. A red top makes its members the batch's suspects ([designs/0035](designs/0035-batches-take-stacks-run-side-by-side-and-size-themselves.md), second amendment), kept in `suspects.json`: they lead the queue and nothing joins in front of them or among them, a suspect that is pushed to, handed back, unapproved or closed leaves, and their prefixes are tested front to back at cut points (halving, with `batches` 1), merging the longest green prefix as they go, until one suspect is red on its own and is handed back (at once, with `hand_back_red_suspect`). When every suspect merges green the Merger logs `BATCH-FLAKE`. Before predicting, each pull request's approval and `gate` tools are checked once per head, approval and description (`checked.json`), and one that fails is handed back at once rather than from the middle of a batch (designs/0035, fourth amendment). One a `gate` tool refused, at merge time or here, is predicted again once its title or body changes, at the same head and approval. 3 or 4 suits a queue that grows by a few an hour; at most `depth` + 1. |
| `batches` | as many as fit (`batches` × `batch` ≤ `depth` + 1), up to `2`; `1` when `batch` is 1 | How many batches are in flight at once ([designs/0035](designs/0035-batches-take-stacks-run-side-by-side-and-size-themselves.md) part 2). The Merger predicts up to this many end to end, each from the one before's top, and lists those after the first as `later` in `ahead.json`; `forge-pr-check` runs their tops, in order, only in a slot no ordinary head is waiting for. A later batch whose top's run has started is `fixed`; the first that isn't takes newly ready pull requests at its end, up to `batch`. Once the batch before has merged, a fixed one is the batch at its own size, and its top's green covers its members. Nothing follows a red top. While a red batch's suspects are searched, the later batches are the search's other cut points instead, `search_cuts` of them (`batches` - 1 by default, at least one), and the build check stops a run of a prefix longer than one already red (`stop` in `ahead.json`). `batches` × `batch` must be at most `depth` + 1. |
| `search_cuts` | `batches` - 1, at least 1 | How many prefixes of a red batch's suspects the search runs at once (agent-forge #454): the cut points are spaced evenly between the longest green prefix and the shortest red one, and each is a `later` batch in `ahead.json`, whose top the build check runs in a spare full slot. Unlike `batches` it isn't bound by `batches` × `batch` ≤ `depth` + 1, so a project with long trains (where `batches` can only be 2, one cut point, plain halving) can search 16 suspects in 2 rounds with 3 cut points instead of 4. At least 1, at most 8; more cut points than free slots just wait for one. |
| `window` | none: new trains are cut at `batch` | `{"floor": n, "grow": 1, "shrink": 0.5}`: the length new trains are cut at follows what survives ([designs/0056](designs/0056-wasting-less-when-a-member-leaves-a-train.md) item 4, after Zuul's gate window). The Merger keeps the current length in `ahead.json` as `window`, starting at `batch`. When a member leaves a train whose top's run has started (`TRAIN-LEFT`), or a train's top is red, it is multiplied by `shrink` and rounded up, but never below `floor`. When a train merges whole, with none of its members having left it, it grows by `grow`, up to `batch`. A tick that sees both shrinks it. Trains already cut keep their length. A change is logged as `TRAIN-WINDOW: old -> new: why`. The tick's record carries `window`, and `forge-flow` shows it under the trains. `floor` is required, from 1 to `batch`; `grow` is at least 1; `shrink` is above 0 and below 1. Needs `trains` `"live"`. |
| `fixed_order` | `true` | Whether the batches up to the last whose top's run has started keep their order ([designs/0044](designs/0044-a-quieter-merger-and-batches-that-keep-their-order.md), rule 3). An overdue candidate (`merge.age_first`), one with `merge.right_of_way`, one newly approved and a stack's returning layer go behind them, and right of way holds none of their members. An urgent one (`labels.urgent`) still goes ahead of all but the batch being merged, and a red default branch's fix still goes first, as before. A member that drops out (a new head whose tree isn't the one predicted, a hand-back, a lost approval, a hold) ends it from its batch on, since every tree from there changes anyway; one that merged doesn't. Without `batch`, each prediction is a batch of one. The tick's record lists the members under `fixed`. `false` lets them in front, as before. |
| `hand_back_red_suspect` | `true` | Whether a red batch's suspect that the search finds red on its own, on top of the suspects before it, is handed back at once ([designs/0044](designs/0044-a-quieter-merger-and-batches-that-keep-their-order.md), rule 4), once, as is a suspect whose own head the build check finds red while the search runs, at the head the search holds: the search then ends without waiting for its prefixes, and the others are predicted again (agent-forge #596), with the reason `a red batch's search found it red on its own: ...`. Until it has a new head it is kept out of every batch and is neither updated nor merged (`red-suspects.json` in the state directory, with when it was found red and the tip it was found red on), even under a new approval, or until the build check's green verdict on the same head, merged with that tip or a later one, finishes after it was found red, as `labels.rerun` gives (amendment, 2026-11-04). The tick logs `SUSPECT-RED #N`, and on release `SUSPECT-CLEARED #N` and a comment on the pull request. The hand-back's comment names both ways out, and `labels.rerun` when set. With `false`, it goes back into the queue when the search ends, and is handed back when its own check is red. |
| `unstable_after_recuts` | none: off | How many ticks in the last hour may re-cut a batch whose top's run had started before the Merger predicts fewer batches ([designs/0044](designs/0044-a-quieter-merger-and-batches-that-keep-their-order.md), rule 5). A tick re-cuts one when what is left of such a batch, without the pull requests that merged, is no longer the same pull requests with the same trees; its record then says `"recut": true`. Above this many, only `batches_when_unstable` batches are predicted, the record says `unstable` with the count, and the tick logs `UNSTABLE` once, then `SETTLED` once the count is no longer above it. At least 1. |
| `batches_when_unstable` | `1` | How many batches are in flight while `unstable_after_recuts` is exceeded. At least 1 and at most `batches`. Needs `unstable_after_recuts`. |
| `stacks` | `false` | Whether a stack's ready layers join their base's batch ([designs/0035](designs/0035-batches-take-stacks-run-side-by-side-and-size-themselves.md)). Each layer stacked on a predicted pull request, climbing the stack, that is eligible but for its base and whose approval covers its head, is predicted straight after it, so its base's batch covers it; it merges once retargeted, with no run of its own. A layer doesn't join a batch already being run. Layers side by side on one base are taken in number order, depth first (a layer, the layers on it, then the next one beside it; amendment of 2026-11-12); one that isn't ready, or won't merge onto the train ahead of it, holds back the layers on it and no others, and one that leaves a train takes only those with it. A queued pull request a layer pushes out of the batch is `owed` in `ahead.json`, and no layer may push an owed one out again. Needs `merge.stacks` and `batch` above 1. |
| `blocked_by` | `false` | Whether a pull request held only by its `Blocked-by:` queues behind its blockers ([designs/0035](designs/0035-batches-take-stacks-run-side-by-side-and-size-themselves.md), first amendment, section 2). One on the default branch that would be eligible but for its `Blocked-by:` (see [`merge.blocked_by`](#mergeblocked_by)), where every open number it names is an open pull request predicted this tick (in the queue, or a stack's layer or another such one predicted before it), and whose approval covers its head, with its code owners, area reviewers, gated instances and, with `merge.own_head_green`, its own `checks.context` green as a candidate's would be, is predicted straight after the last of its blockers, after that one's stack layers, as a stack's layer is after its base: in the same batch or train, with the same `owed` fairness (with `trains` it rides its blocker's carriage, so a blocker that leaves takes it along). One whose blocker's batch is already being run goes first in the next batch instead. It stays held as `Blocked-by: #N` until its blockers have merged, and meanwhile counts as its batch's, so the batch holds and its blockers merge on the top's green; then it is updated, covered by the top's green and merged like any other member. A blocker that is an issue, held, handed back or not approved keeps it held, as without the key; so does one that leaves the prediction. Needs `batch` above 1. |
| `trains` | `"live"` when `batch` is above 1, else off | Whether batches are trains ([designs/0047](designs/0047-fixed-trains-of-pull-requests-that-touch-different-files.md)). `"live"`: each batch is a train of carriages (a stack with `stacks`, else one pull request) cut once, in the queue's order: the first that merges cleanly, then each next one that touches no file the train already touches, up to `batch` pull requests (a stack is never split; one longer than `batch` is a train of its own), and each later train on the one before. A cut train is fixed: nothing joins it or moves in it, and overdue candidates, right of way and new approvals only order the trains not yet cut. A member pushed to whose new head, predicted where it was, still gives the tree predicted for it (it only merged the default branch, or the head of a member ahead of it in the train) keeps its place (`TRAIN-KEPT #n: pushed <sha>, same tree in its place`, amendment of 2026-11-12). A member that leaves (a push to a tree other than the one predicted, a hand-back, a lost approval) goes alone, with its stack's layers above it, and the rest of the train keeps its place; its top's tree is then new and is run again. A pull request labelled urgent never cuts a train already cut: it heads the next train cut, behind them, and that train fills up with the others as usual; only a bypass merge goes in front of cut trains (2026-11-13). Only a red default branch's or nightly's fix cuts trains again: it cuts the trains after the first whose top the build check hasn't started and heads the first of them (designs/0047, amendment of 2026-11-11), and one the queue puts in front of the first train cuts them all; the default branch moving to a tree no train predicted (a force merge) cuts them all, and a red train's members are searched as a red batch's are, its layers held as stacked among them, and a suspect pushed to a new head ends the search at once (`SEARCH-ENDED #n: new head <sha>`), its batches predicted again that tick from the heads there are, as is a green batch that can't merge because a member moved (`BATCH-STALE`; agent-forge #447); the trains are kept through the search and taken up again when it ends: the one found red leaves, those merged are gone, the rest keep their places, and newer pull requests go into later trains (amendment of 2026-11-12, seventh). A pull request whose own head is red doesn't board, nor does one red on a commit its head only brought up to date with the default branch (agent-forge #502: the Merger's update had left a red head without a verdict, and it boarded), unless the default branch is red, or the head was red only because it conflicted with an older tip (the cut's own merge decides whether it merges now). The record's `train_waits` says why each candidate that didn't board waits: its own head is red, no room, a file the train touches, a conflict onto the train, a layer below it can't board, or every train is full. One that conflicts only with a train ahead waits for a later train and isn't handed back for it (`early_conflicts` still hands back what conflicts with the default branch itself). Logged as `TRAIN-CUT k: #a #b`, `TRAIN-LEFT #n: ...` and `TRAIN-RECUT: ...`. Live, each pull request that leaves (and the layers that go with it) is told why once, in a `Not-a-review` comment, "Left the Merger's train: <why>." (`TOLD-LEFT #<pr> <sha>`, the record's `told_left`, kept in `train-left.json` while it is open; agent-forge #706), and ahead.json's `spent_tops` keeps, for an hour, why each top no longer predicted was spent and its train's length, which `forge-pr-check` logs with the seconds lost when it stops that top's run. The record says `trains` and `train_events`, and ahead.json `"trains": true`. `"off"`: batches without trains. `"dry-run"`: batches as without it, and the trains it would have cut are logged (`TRAIN-DRY 1: #a #b \| 2: #c` when they change, `TRAIN-DRY LEFT ...` and so on), kept in `trains-dry.json`, and in the record as `trains` with `"trains_dry": true`, and `recut_avoided` when the batches were cut again but no train was. Needs `batch` above 1, and `fixed_order` not false (except `"off"`). |
| `trains_within` | `"files"` | What carriages in one train must be: `"files"`, touching no file another does (`git diff --name-only` since each left the default branch), or `"clean"`, merging cleanly in order. Urgent ones, in a train of their own, need only merge cleanly in order either way (agent-forge #298). Needs `trains`. |
| `stop_spent` | `false` | Whether `forge-pr-check` stops a running prediction whose tree the Merger no longer predicts ([designs/0014](designs/0014-predictions-only-in-spare-slots.md), amendment of 2026-11-10). Each tick compares each running prediction with `ahead.json`'s entries, later batches' included: one whose commit and tree are in none of them has been spent by a re-cut, so its run is stopped as a superseded head's is (SIGTERM to its process group), logged `STOPPED-SPENT`, and its slot is freed. Nothing is stopped while `ahead.json` is stale, unreadable or empty, or for a commit whose tree git can't name. |
| `green_batch_first` | `false` | Whether a batch green on the default branch's tip merges before the pull request in flight while that one's own run hasn't finished ([designs/0047](designs/0047-fixed-trains-of-pull-requests-that-touch-different-files.md), amendment of 2026-11-10). The batch must be the one the last tick predicted on today's tip, with a green top, and the one in flight not among its members and without a verdict on its head. The tick logs `BATCH-FIRST`; the one in flight keeps no place and is updated onto the new tip like any other. Without it, the one in flight goes first and the green batch waits for its run, and is spent when it merges. |
| `retry_red` | `false` | Whether `forge-pr-check` runs a prediction's red steps once more, in the same slot on the same tree, before its red stands ([designs/0035](designs/0035-batches-take-stacks-run-side-by-side-and-size-themselves.md), amendment of 2026-11-10). Green the second time, the run is green and the batch merges with no search; red again, the red stands and the Merger searches the suspects as before. Logged `RETRIED AHEAD`; the verdict records `retried`. A step stopped by `checks.scoped_minutes` is not run again, nor is a pull request's own head. With `checks.flake_issue`, each step that turns green on its retry files an issue. |
| `stop_on_red` | `false` | Whether a prediction's run (a train's top, a search's probe) stops at its first red step (agent-forge #506): the steps still running are stopped and none starts after it, since a train or a probe only needs to be red, and the member found red runs its own check in full. Logged `STOPPED-ON-RED AHEAD`; the verdict records the steps left out as `not_run`. With `retry_red`, the red step runs once more first, and if it turns green the steps left out run then, a red among them retried in its turn. A pull request's own head and the default branch's runs are unchanged. |
| `tell_boarded` | `false` | Whether the Merger tells a pull request that boards a live train (`trains: "live"`) not to push to it (agent-forge #286): once, as it boards, a comment starting `Not-a-review` (so `said_since` doesn't hold it) says it is in the train at its head and that a push takes it out and runs the check again for every pull request after it. Kept in `told-boarded.json` while it rides the trains, so the Merger's own updates and restacks don't repeat it; one that leaves the trains while still open (`TRAIN-LEFT`, a hand-back, a hold, the trains emptying) is told once, in another `Not-a-review` comment, that the note no longer stands and it may push again (agent-forge #700; `TOLD-RELEASED #<pr> <sha>`), and is told again when it reboards. One that leaves by `TRAIN-LEFT` reads why it left in that same comment ("Left the Merger's train: <why>.", agent-forge #706); without `tell_boarded`, or when it was never told, the Merger posts the reason on its own (`TOLD-LEFT`). Logged `TOLD-BOARDED #<pr> <sha>`; the record's `told_boarded`, whose release items carry `released`. A dry run says it but posts nothing. |
| `train_merge` | `false` | Whether a green train goes in as one pull request (designs/0047, amendment of 2026-11-11). When the batch's top is green and the default branch hasn't moved since it was predicted, the Merger makes a chain of merge commits, one per member, each of the tree its prediction tested with that member's head as a parent; pushes it to `train_branch` + `<first>-<last>`; posts `checks.context` green on its top (its tree is the green top's), as `checks.poster`'s App, minting its token, since the default branch's protection may take that status only from it (agent-forge #456); opens a pull request to the default branch listing the members; and merges it as a merge commit pinned to that top. Each member's head is then in the default branch, so GitHub marks it merged; one based on another's branch is retargeted to the default branch first. Members GitHub doesn't mark merged within 20 seconds, and any train it won't take (branch protection asking for something else, a refused push, `merge.ci_workflow` set), merge one at a time as before. With `merge.code_owners`, a train holding a member that changes a path CODEOWNERS gives an owner isn't tried at all: GitHub asks the owner's review of the train's own pull request too, so it would be refused (agent-forge #459); its members merge one at a time, logged `TRAIN-SKIP #a..#b: ...`. Logged `TRAIN-MERGE #a..#b: ...`; the record's decisions say `"train": true`, and `train_pr`, the number of the pull request the train merged as. Meanwhile, a member of the first train (with `trains: "live"`) that is behind the default branch is not updated: the update changes nothing the train merges and would only start a build of its new head, so the Merger waits for the top (`WAIT`: "in a train of N that merges as one"; amendment of 2026-11-12). A train GitHub refused that tick is updated as before. A train of one merges as a train too (amendment of 2026-11-12, eighth): updated and merged on its own, it moved the default branch off the sha the next train was predicted on, and that train was cut again. Nor is a member of a train whose top is red, nor a suspect of its search, updated (`WAIT`: "a suspect of the red train #a..#b; not updated while the search runs"), until the search finds it green: then it merges, with the green ones before it as one train, or alone after an update (amendment of 2026-11-12, seventh). Needs the repository to allow merge commits. With live `trains`, a pull request outside the first train whose own merge is due waits once the build check has started that train's top (and the top isn't red): merged on its own it would move the default branch under that run and every train would be cut again (`WAIT`, "train 1 (#a..#b) is building; ... waits for its train"; amendment of 2026-11-12, eleventh). A red default branch's or nightly's fix merges all the same. One labelled urgent, or carrying `labels.keep_trains`, waits like any other: only a bypass merge goes in front of trains, and `keep_trains` makes such a merge keep them. |
| `train_branch` | `"forge/train-"` | With `train_merge`: the prefix of a train's branch. |
| `layers_need_own_green` | `true` | With `stacks` and `merge.own_head_green`: whether a stack's layer needs its own `checks.context` green to board its base's train (amendment of 2026-11-12). `false`: it boards on its approval (still covering its head), its code owners, its gated instances and its hand-backs alone, and its train's top tests it. Once its base has merged it stays a candidate without a green of its own while its head is the one it boarded with, or that one brought up to date by merges of the default branch or of the base's final head; and with `train_merge` the train goes in as one with its layers in it. Needs `stacks`. |
| `left_top_covers` | `true` | With `train_merge` and `trains: "live"` (agent-forge #296): when a member leaves the first train after its top's run has started, and the run isn't red, the members below the one that left merge as one train on that run's green (`TRAIN-UNDER-LEFT`), rather than waiting for the run of the new top. The old top's tree held each of their trees as the new train does, as any green top covers the members under it. Kept in ahead.json's `left_top` while those members still start the first train at the same heads and the trains stay on the same base. `false`: they wait for the new top. On one project a push to the fourth member of six made the third wait 24 minutes. |
| `rerun_red_suspect` | `true` | With `labels.rerun` and `hand_back_red_suspect` (agent-forge #684): whether a suspect the search finds red on its own is run once more before it is handed back. The Merger puts `labels.rerun` on it (`SUSPECT-RERUN #N`), and it waits out of batches with nothing said on it. A green run releases it as a flaky or host red (`SUSPECT-CLEARED #N`). A red one, or none within three hours, hands it back as before (`SUSPECT-RED #N`). The counts of each are in `suspect-reruns.json` in the state directory. A head the build check has already run again is handed back at once. |
| `bypass_search` | `false` | With `trains: "live"`, `train_merge` and `hand_back_red_suspect` ([designs/0060](designs/0060-a-train-of-non-suspects-runs-during-a-search.md)): whether, while a red train's suspects are searched, one train of the boarding pull requests that are neither suspects nor stacked on one is cut on the default branch's tip (`TRAIN-BYPASS: #a #b`, ahead.json's `bypass`), run in a slot the search's own runs leave free, and merged as a train once green. The search stays on its base meanwhile (`SEARCH-KEPT`); a green prefix it finds there no longer merges, so the search ends once nothing is left to find, the one found red is handed back, and the kept trains are cut again on the new tip, where the green ones run once more. |
| `urgent_spare` | `false` | With `trains: "live"` ([designs/0070](designs/0070-an-urgent-pull-request-rides-a-spare-train.md)): whether an urgent pull request that waits because every train is full ("every train is full", or no room in a train) rides a spare train rather than waiting for a train to land and then a whole run of its own. The spare is cut on the last train's top, so its tree holds every train ahead; it takes the urgent pull requests waiting so, their stacks with them, in the queue's order (those that rode it last tick first). No train is cut again for it, and it doesn't count in `batches`. It is the last `later` batch in `ahead.json`, marked `"spare": true`, and the tick record says `"spare": true`, its `trains`' last being the spare; the Merger logs `TRAIN-SPARE n: #a #b` when it changes. Like any train it merges once its top is green and every train ahead has merged (a green top folds the trains ahead into it, as a later train's does), a red train ahead spends it, and when a train ahead lands it is kept as an ordinary train. The build check runs its top only in a free full slot: after every other top, when no head wants the slot, never in one `train_slots` keeps (it counts as a head's run against them while it runs), never first under `later_first`, and stopping nothing (`STARTED-SPARE`, and `SPARE-WAITS` saying why when it gets no slot; [forge-pr-check](tools/forge-pr-check.md)). [forge-flow](tools/forge-flow.md) draws it last among the trains now, as the spare train. |
| `own_green_to_board` | `true` | With `merge.own_head_green` and `trains: "live"`: whether a pull request needs its own `checks.context` green to board a train (amendment of 2026-11-12, ninth). `false`: one held only for its own green (pending or absent, not red), at its approved commit or that one brought up to date, is tried for a train too, after the candidates, and its train's top tests it; once aboard it is a candidate while its head is the one it boarded with, or that one brought up to date. Its gated instances, hand-backs, approval and code owners still apply, and a red train is searched as any. For a build check whose queue of own runs is long: on one project four approved pull requests waited an hour for their own runs while one train ran. |
| `train_slots` | `0` | How many of the build check's slots (`checks.slots`) only the Merger's predictions, its train tops, may use (amendment of 2026-11-12). The pull requests' own heads and the default branch's runs share the rest: one starts only while fewer than `slots` - `train_slots` of them are running, and a prediction running in any slot counts against `train_slots`. No more slots are kept than there are predictions running or waiting to start (second amendment of 2026-11-12): a slot is never kept for a train that doesn't exist. A prediction may still use any free slot, and goes in a kept slot even while the Merger's own head waits (that head couldn't have it). Running checks are never stopped for it. Logged `RESERVED: k free slots kept for the Merger's predictions ...` when a head waits for want of a slot. At least `0` and less than `checks.slots`. |
| `later_first` | `0` | How many later batches' tops (`batches`) go before an ordinary waiting head (designs/0035, amendment of 2026-11-11). With `0`, a later top runs only in a slot no ordinary head wants, so on a host whose slots are always full no batch's top starts until the one before it has merged, and the merge rate is one batch per run. With `1`, the next batch's top takes the next free slot once the batch's own top is running or green, so the two overlap. The rules that put a head first (the Merger's own pull request, `labels.urgent`, `checks.first_authors`, `max_wait_minutes`, the default branch's run) still win, and `spare_slots_only` still keeps every prediction behind every head. A later top whose batch before it goes red was run for nothing. At least `0`. |
| `wait_runs` | `6` | The limit on a pull request's 90th-percentile wait, in runs, under which `forge-merger --batch-report` picks the best batch size ([designs/0035](designs/0035-batches-take-stacks-run-side-by-side-and-size-themselves.md) part 3; [The batch report](tools/forge-merger.md#the-batch-report)). Only the report reads it: the Merger's own batch size is still `batch`. At least 1. |

How it works, and why it is safe:

* **The prediction.** For the queue's first pull request, the Merger
  writes a local commit with the tree `git merge-tree --write-tree`
  gives for its head on the default branch's tip, and that tip as its
  parent: a squash of an up-to-date head has the head's tree. For each
  one after, it merges that pull request's head onto the commit before
  it, as GitHub's update will once the one before has merged. A
  conflict ends the list. The commits stay on the host, under
  `refs/agent-forge-merger/ahead/<k>` in the Merger's checkout, listed
  in `ahead.json` in its state directory. The build check reads them
  from the same object store, so the two must use the same checkout.
* **Green by tree.** The build check records each verdict's tree, host
  and steps. A head whose tree has a green verdict here, younger than
  `max_age_hours`, is posted `success` without a run, the description
  naming the commit it was tested as. A red verdict is never reused.
* **What it guarantees.** Nothing a merge requires changes: the head
  is still up to date, the status is still on exactly that head, and
  green is only ever posted for a tree a real run turned green. If
  GitHub's merge ever gives a different tree, that tree has no verdict
  and the head is checked as without `test_ahead`. Nothing more is
  written to GitHub.
* **What it costs.** Build time spent on predictions thrown away: a
  hand-back, or a push to a pull request in the list, spends every
  prediction behind it, at most `depth` + 1 runs. Other pull requests'
  checks wait behind the predictions, at most `depth` + 1 runs each
  time the queue or the default branch moves. A flaky test is accepted
  once per tree rather than once per head; a green after a red on the
  same tree is logged `FLAKE`.
* **When not to use it.** The steps must depend on the tree alone. A
  matched head is never checked out itself, and a prediction's history
  is not the head's, so a step that reads commit messages, authors or
  history can pass on one commit and fail on another with the same
  tree. Run such a check in `merge.gate`, on the real head, or leave
  `test_ahead` off. Without branch protection that requires heads to
  be up to date, the queue isn't serial and there is no wait to remove.
* **Batches.** With `batch` above 1, the default branch's tip is still
  always a tree a run turned green once a whole batch has merged, but
  the commits between are not run on their own: if a later member
  fixes what an earlier one broke, the default branch is broken for
  the minute or two between those merges. A member's head is posted
  `success` as `green on <host>: covered by batch #a..#b (tested as
  <sha>)`, and the Merger merges it only while that batch still holds
  (its later members unchanged and still queued); otherwise it waits
  for the new batch's top. The default branch's own check is the
  backstop if a batch stops halfway.
* **The queue doesn't churn.** With `test_ahead`, a pull request the
  Merger last updated or waited on keeps its place: a blocker isn't
  promoted past it, since that would spend the run it is having and
  every prediction behind it.

### `merge.main_conflicts`

agent-forge #667, off without it. A pull request's build check is
judged against the default branch's tip it ran on, so after the branch
moves a head can read green, or its approval wait for a green, while it
no longer merges. The Merger hands back only candidates, so nobody told
such an author: one project found 14 pull requests in a morning that
way, one 22 hours old. With `main_conflicts: true`, each tick
test-merges open pull requests on the default branch that aren't
candidates, drafts or already handed back at their head, against its
tip (`git merge-tree`: no build), at most 40 a tick, those checked
longest ago first, and again only when the head or the tip moves. One
that conflicts gets a `Not-a-review` comment naming the paths, once per
head (`main-conflicts.json` in the state directory), logged
`MAIN-CONFLICT`. Stack layers are left to the Merger, which carries
them.

### `merge.hold_conflicting`

An author with several approved pull requests that change the same
lines, such as a generated file each one regenerates, otherwise goes
round after every merge: each of the others now conflicts with the
default branch, is handed back, rebased, approved again and rebuilt,
and the next merge does it all again. With `hold_conflicting: true`,
each tick compares every pull request in the queue but the first with
the ones ahead of it that are not held this way, by `git merge-tree
--write-tree` of the two heads. One that conflicts with one ahead (Q)
is held instead (`conflicts with #Q, ahead of it in the queue`): not
updated, merged, handed back or predicted. The Merger says so on it
once per head and Q, asking the author to leave it until Q merges;
then it is judged as usual, and handed back once if it still conflicts.
So each merge costs the author one rebase, not one per pull request.
Off by default.

### `merge.yield_after_hand_back`

The queue is taken blockers first, then oldest first, so a pull
request handed back to its author goes straight back to the front once
it is fixed and approved again. If it fails again, everything behind it
waits another update and build, and with `test_ahead` every prediction
behind it is spent too. With `yield_after_hand_back: N`, a candidate
handed back to its author K times in the last 24 hours is moved back N
times K places after that order, K at most `yield_cap` (default 3),
less one place for each other pull request that has merged while it
was a candidate since its latest hand-back. So the yield is spent:
once N times K others have merged ahead of it, it takes its place in
the order again. (Before v0.4.34 the yield was taken afresh from every
tick's order, so the oldest candidate, first in that order, could not
reach the front while N others were ready, for a whole 24 hours.) The
count is of distinct heads and reasons in the Merger's own record
(`merger.jsonl`, or `dry-run.jsonl` for a dry run), so a hand-back a
tick repeats counts once. A hand-back to the approving reviewer (the
approval no longer covers the head, so a fresh review is wanted), a
hold, a wait and a stall don't count. It moves within its group: a pull
request another is blocked by is never moved behind one that isn't,
and none past the group's end. With `test_ahead`, the one a run is in
flight for keeps its place. The tick's record says, under `yielded`,
who moved back how many places. Off by default.

With `yield_ignores_conflicts: true`, a hand-back for a conflict with
`main` doesn't count. A conflict is mostly what merged after the
approval, not the pull request's own failure, and counting it moves
back the very pull request others keep overtaking.

### `merge.early_conflicts`

The Merger stops at the first candidate it acts on, so one behind it
that a merge has left conflicting with the default branch hears nothing
until it reaches the front. With `early_conflicts: true`, after each
tick every candidate it didn't reach whose head conflicts with the
default branch's tip (`git merge-tree`) is handed back to its author at
once. The comment and reason are the same as at the front, it is said
once per approval and head, and it is recorded with `"early": true`.
A held candidate isn't checked, as its hold already covers it, except
one held only for an instance's context on `checks.instances`: waiting
won't remove the conflict, and the instance may never run. Off by
default (designs/0012).

### `merge.resolve_slots`

A conflict handed back while others merge is often resolved against a
default branch that has moved again by the time the pull request
reaches the front, so it conflicts again, and the resolution, its
re-review and its check run are spent. With `resolve_slots: N` (an
integer, default 0: no limit, every conflict is handed back as
before), at most N pull requests are out for resolving at once. One is
out while it was handed back for a conflict with the default branch
(a restack's conflict too) at the head and under the approval it has
now, isn't a draft, and still conflicts. Its author's push, a new or
lost approval, closing, merging, or the default branch moving so that
it merges cleanly frees its slot; the re-review after the fix holds
none.

Every other candidate that conflicts, whether found at the front,
behind it with `early_conflicts`, or by GitHub refusing an update, is
held rather than handed back: nothing is said to its author and
nothing is written to `handed-back.json`, `held` says `conflicts with
main; waits for a resolve slot (2 out: #a, #b)`, it leaves the
record's `queue` and every prediction, and the tick prints one
`RESOLVE-WAIT #c #d: conflict with main; 2 of 2 slots out (#a, #b)`
line. Free slots go, in this order, to those carrying `labels.urgent`,
then other urgent ones (a red nightly's or default branch's fix), then
the one with right of way, then those that would board soonest: their
place in the queue, counted in groups of `test_ahead.batch` when there
are batches, within a group a stack's base with more approved layers
above it first, and last the oldest. The record says `resolving` and
`resolve_waiting`.

With `resolve_slot_minutes: M` (a number above 0; needs
`resolve_slots`; default none: a slot is held until it frees), a slot
held M minutes with no push runs out. The tick prints `RESOLVE-EXPIRED
#n` once, and the slot goes to the next that waits. The pull request
whose slot ran out is still with its author: a push frees it as before,
and if it still conflicts it is held like those that wait, behind them
all, and gets a slot again, untold, only when none of them is left
(`held` says why). A slot given, or given again, counts from then; the
state directory's `resolve-slots.json` keeps when, and the record
says `resolve_expired`.

With `resolve_slot_on: "push"`
([designs/0053](designs/0053-a-resolve-slot-is-for-a-push-ready-to-check.md)),
nothing is held for a slot: every conflict with the default branch is
handed back at once, as with no slots, and the hand-back says to merge
the default branch (or, better, the head the Merger suggests, for now
the default branch's tip) and push without running the full tests
first. A **resolution** is a pull request handed back for that
conflict whose head has since moved, isn't a draft or a candidate
again, and merges cleanly with the default branch. The slots go to
resolutions, in the order above; the rest wait. `next.json` lists them
as `resolve_slotted` and `resolve_queue` (each `{"pr", "head"}`), and
the suggested head as `resolve_base`. `forge-pr-check` runs a slotted
resolution's head with the approved heads, approved or not, and runs
no queued one (`HELD #n ...: a resolution, waiting for a resolve
slot`). A slot frees when its pull request is a candidate again,
merges or closes, or conflicts again, or, with `resolve_slot_minutes`,
that long after it was given, its head last moved, or it last made
progress: a green build check on its head, or a newer approval
(agent-forge #372). The tick prints
`RESOLVE-SLOTS: #a checking; #b #c queued`, and the record says
`resolving` and `resolve_queue`.

It keeps right of way and `hold_conflicting` as they are: a pull
request either holds is not in the queue the slots are given from, and
right of way, which counts conflict hand-backs, is earned only by the
hand-backs given. A stack's layers stay held as stacked while their
base is out. Where most changes meet in one file, every merge undoes
the other resolutions out at the time, so a small N (1 or 2) saves the
most; a limit above the number usually out at once changes little.
Designs/0012, amendment of 2026-11-12.

### `merge.mode`

`"auto"` (the default) or `"manual"` (agent-forge #274), for a project
that merges by hand, such as one with a single developer agent and no
reviewer. With `manual`, `forge-merger` merges nothing: each live tick
records, in `merger.jsonl`, a `MERGE` decision (`"by"`: who merged it,
the record `"manual": true`) at its merge time for each pull request
merged into the default branch since the last tick, so `forge-stats`
and `forge-flow` count hand merges as they count the Merger's; the
first tick only starts the clock (`hand-merges.json`). The default
rules' rule 23 makes a green pull request that names nothing holding it
its author's turn: "check it with forge-merger --ready N, then merge
it, or say why not"; rules 6 to 8 (reviews) don't apply. `forge-merger
--ready N` says what, if anything, holds it (docs/tools/forge-merger.md);
merge with `gh pr merge N --match-head-commit <head>`.

### `merge.area_reviewers`

With `area_reviewers: true`, or `{"ignore": [...], "tell": ..., "general": ...}`
([designs/0058](designs/0058-the-merger-waits-for-each-areas-reviewer.md)),
`agents.<name>.reviews` decides what merges as well as who
reviews. A candidate that changes, since the default branch, a path
some reviewer's `reviews` globs match (`fnmatch`, `*` crossing `/`, as
the routing matches them) is held until a reviewer of that path's
**area** has approved it: her newest `APPROVED`, `CHANGES_REQUESTED` or
`DISMISSED` review is `APPROVED`, at a commit that covers the head as
any approval must (a merge of the default branch or a regenerated file
keeps it; a real change doesn't). Reviewers with identical globs are one
area, and any one of them clears it; a path two areas match needs one
approval from each. An `away` reviewer's stand-in clears her area. The
author never clears her own. Paths no glob matches, and paths an
`ignore` glob matches (such as `".agent-forge/**"`, which a code owner
reviews), hold nothing. `held` says `waits for UIReviewer
(crates/x/reports/**): crates/x/reports/a.typ and 3 more`, or `waits
for Reviewer2 or Reviewer3 (...)` for a shared area. It adds a hold and
never replaces the general approval, which the area's approval also is,
so one review can be both. It is independent of `code_owners`; a held
candidate never boards a train, and a stack's layer is judged as for
code owners. `forge-merger --ready N` reports it too. With `tell`
(default `true`), a live tick wakes each waiting area's first reviewer
(her stand-in when she is `away`) through the relay, once per pull
request, head and area (`AREA-TOLD #<pr> <sha> <name>`; kept in the
state directory's `told-areas.json`), and a message nobody took is
tried on the next tick. Nothing is posted on GitHub and no issue is
opened; `false` leaves the hold silent. `forge-config check` refuses it
without a reviewer that has `reviews`, an `ignore` entry that isn't a
non-empty string, and a `tell` that isn't a boolean. Off by default
(`false` or left out): `reviews` only routes. With `general: true`
(agent-forge #573, the amendment to designs/0058), an area reviewer's
approval stops standing in for the general one: a path no area's globs
match (and no `ignore` glob does) waits for a reviewer with no
`reviews`, judged as an area's reviewer is, `waits for Reviewer
(outside every area): src/a.rs`. That reviewer isn't woken by `tell`,
since the routing already sends her the pull request. `forge-config
check` refuses `general` without a reviewer that has no `reviews`.
Off by default.

### `merge.code_owners`

With `code_owners: true` (designs/0003), a candidate that changes,
since the default branch, a path its CODEOWNERS file gives owners is
held until, for each such path, one of its owners wrote the pull
request or has approved it: their newest review is `APPROVED`, at a
commit that covers the head as a reviewer's approval must. The file is
the default branch's `.github/CODEOWNERS`, `CODEOWNERS` or
`docs/CODEOWNERS`, the first found, read as GitHub reads it (the last
matching pattern wins). Owners are `@login`s: a path owned by a team or
an email waits until someone merges it by hand, since the Merger can't
check those. A pull request whose changed paths git can't list waits
too. `held` says `waits for code owner @owner: path`. It is a hold, so
nothing is posted and the author is asked for nothing. Off by default.
With `train_merge`, such a pull request merges on its own, never in a
train's pull request, where GitHub would refuse that pull request for
want of the owner's review on it (`TRAIN-SKIP`; agent-forge #459).
That's only when the review is required: when a ruleset on the default
branch has `require_code_owner_review`, or when GitHub has refused such
a train for it before (remembered in the Merger's
`owner-review-required.json`; classic branch protection can't be read
with an App's token, so it costs one refused train, once). Where the
rules don't require it, the member, already approved by its owner,
trains like any other (agent-forge #472).

`code_owner_ask`, `{"labels": [...], "title": ...}` (each optional;
needs `code_owners`; agent-forge #153), makes that hold visible to an
owner who works from a list of asks: the first live tick that holds a
pull request for a code owner at a head opens one issue, titled
`title` with `{pr}` filled in (default `#{pr} waits for a code owner's
approval`), naming the head and the `held` reason, labelled `labels`
(such as the project's `labels.waiting_on_owner`). It is closed, with a
comment saying why, once the pull request is closed, has a new head, or
is judged and not held; a new head that is held opens a new one. One
not judged on a tick, because it stopped being a candidate for another
reason, stays open. Kept in `code-owner-asks.json` in the Merger's state
directory; a refused create or label is tried again on the next tick, a
refused close is logged and forgotten. Logged `CODE-OWNER-ASK`,
`CODE-OWNER-ASK-CLOSED`. The merger's App needs `issues: write`.

`code_owner_sequence`, `true` (needs `code_owners`; default `false`;
agent-forge #264), asks the owner one at a time when pull requests
held for a code owner change the same lines: of two such pull requests
whose changes since the default branch touch overlapping lines of the
same owned path (the default branch's lines, from `git diff -U0`; a
pure insertion counts as the line it follows), the newer is held
instead with `waits for #A: both change <path> lines N-M, which a code
owner must approve; one at a time`, and gets no `code_owner_ask` issue
(an open one is closed). Once #A merges, the newer is merged with the
default branch by its author as usual and is asked then. Changes to
different lines of one file are not held: they merge cleanly, and a
clean merge of the default branch keeps an approval.

### `merge.age_first`

`{"after_minutes": N}` (default 90; designs/0037). A tick remembers
when it first saw each pull request as a candidate
(`waiting-since.json` in the Merger's state directory,
`dry-run-waiting-since.json` for a dry run). The time survives a
hand-back and a new head, and is forgotten when the pull request merges
or closes, or hasn't been a candidate for 24 hours. A candidate that
has waited N minutes is overdue, and the tick's record lists it under
`overdue` with the minutes waited. An overdue candidate:

- goes ahead of every other candidate but the one a `test_ahead` run is
  in flight for, urgent ones and the members of a batch being merged,
  the longest waiting first, ahead of those already predicted. One that
  is itself a member keeps its place in the batch: the batch's green
  covers its trees in that order only. With `test_ahead.fixed_order`
  (on by default), it goes behind every batch whose top's run has
  started, too;
- is never predicted past while it conflicts with one predicted ahead
  of it: the prediction ends there;
- isn't held for a newer candidate's `right_of_way`;
- never yields (`yield_after_hand_back`).

Off by default.

### `merge.right_of_way`

`{"after_conflicts": N, "minutes": M, "while_eligible": B}` (defaults
2, 60 and `true`; designs/0002). A pull request P handed back to its
author for a conflict with `main` at N heads in the last 24 hours has
earned right of way. It has it for its head H while H is clean against `main`, H
wasn't handed back for anything else, no request for changes stands
on P (designs/0002, amendment), and less than M minutes have
passed since a tick first saw H with it earned (`right-of-way.json` in
the Merger's state directory, `dry-run-right-of-way.json` for a dry
run). Meanwhile every other candidate whose head conflicts with H is
held, `conflicts with #P, which has right of way`, and told once per
head, as `hold_conflicting` tells; P goes first once it is a candidate,
after only the one a `test_ahead` run is in flight for, and never
yields. Of several that earned it, the first in the queue's order has
it. The tick's record says who has it under `right_of_way`. Off by
default.

With `while_eligible` (on unless set to `false`;
[designs/0044](designs/0044-a-quieter-merger-and-batches-that-keep-their-order.md),
rule 2), P holds nobody while it is not a candidate at H (not
approved there, drafted, blocked, or waiting for a code owner) or was
handed back at H under its approval. Its clock keeps running. The
record's `right_of_way` then says why, under `idle`. With `false`, P
holds others from the moment it has right of way, as before. With
`merge.test_ahead.fixed_order`, P never holds a member of a batch
whose top's run has started, and goes behind those batches.

### `merge.stacks`

`{"max_run": N, "wait_hours": H, "predict_restacked": B}` (`max_run`
default 0, no limit; designs/0025; `wait_hours` default none,
designs/0033; `predict_restacked` default false, designs/0042). A pull request
built on another open one is stacked on it, and held as `stacked on #Q`
rather than as based on another branch, so it can be reviewed and
approved while it waits. Stacks are checked against commits
(designs/0025, amendment of 2026-11-11): one GitHub has on the default
branch that holds an open pull request's head is held as stacked on
it; one GitHub has on another open one's branch is built on it if it
holds any of its commits, even an older head's, and keeps that base
either way; where they differ its author is told once
(`STACK-BASE`). A layer that lacks its base's head (`STALE`) is held,
and its author told at once, if that head conflicts with it, naming
the paths.
If the merge is clean and an approval covers its head, the Merger
merges that head into it itself, once per approval and head. Without
an approval it is told once.
A layer GitHub has on the default branch that holds its base's head,
and is otherwise ready (approved, green), while the base is red on a
gate the layer is green on or isn't subject to, can never merge: both
authors are told so once per head and base head (`STACK-DEADLOCK`),
so a person closes the base or fixes it. Nothing else changes.
When a live tick merges Q, the open pull requests stacked on it are
recorded (`stacks.json` in the Merger's state directory) and the run
goes on: the next tick retargets such a layer to the default branch
(`RETARGET`, `STACK #N: retargeted to main after #Q merged; K above`)
when it is eligible but for its base, and once its base is the default
branch it goes first in the queue, after only the one a `test_ahead`
run is in flight for. While such a run is in flight, a layer that
isn't in that run's batch goes after the batch instead, first in the
next one, so it doesn't change the batch being run. It is then
updated, checked and merged like any other. A layer that isn't eligible
ends the stack, and is held as
usual. With `wait_hours` (1 to 168), it stays in the stack instead,
held as `stacked on #Q, which merged; waiting for: <why>`, and is
judged again every tick: once it is eligible but for its base it is
retargeted, and takes its usual place in the queue rather than the
first (it became ready after those ahead of it), while the layers above
it still go first once it merges. The merged heads below it are kept
while it waits, and it counts its own `wait_hours` from when it began
waiting. After that it leaves the stack, held as without the setting,
and the Merger says once on it that it no longer retargets it, so its
author retargets it and asks for its approvals again (the record's
`stack_waited`). A layer whose base was merged without the Merger, by
hand on GitHub, is found and retargeted the same way: the Merger asks
GitHub about a branch that is no open pull request's head, once an
hour while none from it has merged (`merged-elsewhere.json`). A merge
of the layer below's branch into a layer, made after its approval,
covers its head when it is a clean merge and that
branch's head has merged in this stack. When the default branch
conflicts with a retargeted layer that lacks the final head of the
layer below, and merging that head into it is clean, the Merger makes
that merge on the layer's branch first (`RESTACK`, `STACK #N: merged
#Q's head <sha> into it`), through GitHub's merges API, once per
approval and head (`restacked.json`), and posts that no review is
needed again; the next tick updates it as usual. If that merge
conflicts, the hand-back says so, and to merge that head first. A
layer that holds that head but still conflicts with the default branch,
because the squash on it has none of the layer below's history, gets
the default branch merged in against that head instead of the old
merge base (`STACK-UPDATE`, `STACK #N: merged main into it against #Q's
head <sha>`), when that is clean and the default branch's first-parent
history has a commit with exactly that head's tree: committed as the
Merger and pushed with a lease on the head, once per approval and head
(`stack-updated.json`). Such a merge covers the layer's approval too,
since `covers_head` makes it again from its parents. So
authors don't merge or rebase a layer by hand after the layer below
merges unless it is handed back. With `max_run`, after N layers
merged in a row the next one keeps its usual place in the queue. The
tick's record says which stack is in progress under `stack`. Off by
default.

With `predict_restacked: true` (designs/0042; needs
`merge.test_ahead`, and the configuration check refuses it without),
a layer waiting to be restacked whose plain merge onto what is
predicted ahead of it conflicts is predicted as the Merger will make
it: the final head of the layer below merged into its head (unless it
holds it), then that merged onto the prediction against that head,
with the same safety conditions as `STACK-UPDATE`. Its entry in
`ahead.json` says `"restacked": true`. When the layer's head reaches
that tree, the build check's verdict on the prediction is its own.
With `merge.early_conflicts`, such a layer whose restack would conflict
with the default branch itself is handed back early, with the reason
`RESTACK` or `STACK-UPDATE` would give; without this option every layer
waits to be told until it is reached.

### `merge.resolve`

`[{"paths": [...], "command": [...], "check": [...]}]` (designs/0026),
or, to set `union` or `board_unreviewed` too, an object:
`{"regenerate": [the same rules], "union": [...], "board_unreviewed":
true}` (see `merge.resolve.union` and `merge.resolve.board_unreviewed`,
below).
When every path of a candidate's conflict with the default branch is in
one rule's `paths` (generated files), the Merger resolves it rather
than handing it back (`RESOLVE`): in a scratch worktree of the head it
merges the default branch, runs `command` there (a relative first
argument is run from that worktree), commits the result as the
Merger's App and pushes it to the head branch with a lease. It tries
once per approval and head (`resolved.json` in the state directory);
if a step fails, the pull request is handed back for the conflict, with
the step named. A merge of the default branch whose only non-clean
paths are one rule's `paths` then still covers the head, once `check`
exits 0 in a worktree of that merge (the verdict is kept per commit and
rule in `resolve-checked.json`). Any other conflict is handed back as
before. Off by default.

With `merge.test_ahead.trains` live, a pull request with such a
conflict can't board as it stands, and train members stay ahead of it,
so each live tick resolves the first one behind the trains ahead of its
turn, with `merge.resolve.union` too (the decision has `"early": true`).
It boards at the next cut.

### `merge.resolve.union`

A list of path globs
([designs/0046](designs/0046-the-merger-resolves-conflicts-of-additions.md)),
default empty: off. Each glob is matched against the whole path, as
Python's `fnmatch` does, so `*` matches `/` too: `["CHANGELOG.md",
"docs/*.md"]`. When merging the default branch into a candidate
conflicts, and every conflict is in the lines of a file a glob matches,
with every conflicting hunk's base empty (both sides only added lines),
the Merger resolves it (`UNION`): each hunk becomes the pull request's
lines, then the default branch's. It commits that merge as its own App
(parents: the head, then the default branch's tip), pushes it to the
head branch with a lease on the head it judged, comments, signed
`— Merger`, with each file and the lines it kept from each side, and
waits for the build check on the new head. Any other conflict anywhere,
a changed or removed line in a matching file included, is handed back
as before, and the hand-back says why.

The approval of the head before still covers the merge: a merge whose
tree is this resolution of its two parents covers the head as a clean
merge does, whoever made it. `forge-resolve`, run on the branch, makes
the same merge for an author. Name only files whose concurrent edits
are additions, such as lists, tables of contents and changelogs: the
project's review of this setting is what makes it safe.

### `merge.resolve.board_unreviewed`

`true` or `false`
([designs/0056](designs/0056-wasting-less-when-a-member-leaves-a-train.md)
item 3), default `false`. Needs `merge.test_ahead` with `trains`
`"live"` and `train_merge`. An author's resolution of a conflict with
the default branch is tested while its reviewer reads it, rather than
after. A head whose only commits since its approval are merges of the
default branch, each either the clean merge of its parents or
differing from git's own merge of them (`git merge-tree`, with
`zdiff3` conflict markers) only in the lines of its conflicted hunks,
is provisionally covered:

* it isn't handed back to its reviewer; the Merger asks the reviewer
  once per head, in a comment starting `Not-a-review` and
  `RESOLUTION-REVIEW #n`, to read only those hunks, each listed by
  file and line (`resolution-review.json` keeps each head judged and
  the ask said);
* it boards a train, but only as the last member of a train that has
  others, never alone and never inside a stack;
* it never merges until a reviewer approves its head: at the front it
  is `SKIP`, and when its train's top is green the members below it
  merge as one train on that green (`TRAIN-UNDER-REVIEW #a..#b`). If
  the merges ahead of it leave it at the head of the first train, it
  leaves that train (`TRAIN-LEFT`) to wait for its review.

Anything else after the approval (a commit that isn't a merge of the
default branch, a changed line outside the hunks, another file
changed, conflict markers committed) is handed back to the reviewer as
before. The record lists the heads as `unreviewed` and the asks as
`resolution_review`.

### `merge.hold_labels`

A list of label names. A pull request carrying one is held, `labelled
<name>`. Nothing is posted. Empty by default.

### `merge.only_labels`

A list of label names, for a freeze: while it is set, the Merger takes
only a pull request carrying at least one of them, and holds every
other one, `merging only pull requests labelled <a> or <b>`. Nothing
is posted, and nothing else changes: reviews, checks and hand-backs go
on as before, so a held pull request merges as soon as it gets a
listed label or the setting is removed. `hold_labels` still holds a
pull request that carries both. Empty, which holds nothing, by
default.

### `merge.blocked_by`

`"body"` (the default) reads `Blocked-by:` lines from the pull
request's body only. With `"everywhere"`, the body, its comments and
its reviews (`Not-a-review` comments included) are read, and the
newest of them with a `Blocked-by:` line decides. Either way, every
strict line in that text counts: `Blocked-by: #N`, or several numbers
on one line, `Blocked-by: #N, #M` (commas, semicolons, `and` or
spaces between them). `Blocked-by: none` (or `(none)`) clears, and a
line that starts `Blocked-by:` but doesn't parse holds the pull
request, `unparsed Blocked-by line: ...`, since it was meant as a hold.
With [`merge.test_ahead`](#mergetest_ahead)'s `blocked_by`, one held
only by approved, queued pull requests is still held, but tested ahead
straight after them.

### `merge.said_since`

`{"author": bool, "approvals": bool, "quiet": [names]}`. With
`author: true`, the author's own remarks after the approval hold it as
anyone else's do. With `approvals: true`, a later approval with text by
anyone whose approval doesn't count (not a reviewer App) is a remark
too, and holds it until a reviewer approves again. An approval with no
text never holds: it says nothing the approver hasn't seen. `quiet`
names more agents or machinery Apps whose remarks never hold, beside
the Merger's own. Off by default.

### `merge.update_once`

With `update_once: true`, after any hand-back under an approval (not
only one for a conflict) the Merger neither updates nor resolves the
pull request again until it is approved again: it is skipped,
`handed back under this approval (...); not updated until it is
approved again`. One way out needs no approval: a hand-back for the
build check's own red on the head (`<status> is failure`) is
forgotten once the build check runs the same head green, a run of its
own rather than a batch's cover, finished after the hand-back was
said (as `labels.rerun` gives one). The tick logs
`HAND-BACK-CLEARED #n`, and the pull request is updated and merged
again under its approval. A hand-back said before this was added
carries no time, and still waits for a new approval. Another needs
none either: a pull request whose head is back at the approved commit
itself, after a hand-back for another head, has that hand-back
forgotten (`HAND-BACK-CLEARED #n: the head is back at the approved
commit ...`), since the approval covers it exactly. Off by default.

### `merge.hand_back_once_per_head`

A hand-back is posted once per approval and head
([designs/0044](designs/0044-a-quieter-merger-and-batches-that-keep-their-order.md),
rule 1). Once one is said, the Merger says nothing more on that head,
whatever the reason, until the head or its approval changes: a second
reason for the same head is recorded as `already said`. Two still
count as new: one after a `gate` tool's refusal, unless it is the
same refusal of the same title and body, since the author may fix
the description alone; and one after a gate's refusal for now, for
another reason. With `false`, each new reason for the same head is
said again. On by default.

### `merge.gate_tier`

`"head"` (default) or `"train"`
([designs/0055](designs/0055-a-quick-check-on-heads-the-full-check-on-trains.md),
step 2; the design calls it `merge.gate: "train"`, a name `gate`, the
list of tools, already had). `"train"` needs `checks.quick`,
`own_head_green`, and `merge.test_ahead` with `train_merge`, `trains:
"live"` and a `batch` above 1; the configuration check refuses it
without them, and refuses `checks.quick` without it. With it:

* **A head is judged by `checks.quick.context`.** Wherever the
  Merger read `checks.context` on a pull request's head, it reads the
  quick context: whether it is a candidate (`own_head_green`, with the
  same walk back through merges of the default branch), and so
  `own_green_to_board`, `layers_need_own_green` and `merge.approval:
  "green"`; and what it hands back (a red quick check goes to the
  author, quoting its description). The greens it remembers are kept
  in `greens-quick.json`, apart from the full check's.
* **Only trains merge.** A candidate whose quick check is green waits
  (`WAIT`: "… merges only in a train, on `checks.context` green on the
  train's top"); `train_merge` merges it with its train, a lone one as
  a train of one, on the full check's green on the top; its train is
  predicted, for the full check to run first, in the tick its quick
  check turns green. Nothing merges on the quick context alone, and
  nothing merges one at a time when GitHub refuses a train: the members
  wait for the next. A red default branch's fix, or a nightly's, which
  under `"head"` merges on its own, instead leads train 1, which is
  cut again for it as for any other such fix (`TRAIN-RECUT`). One
  labelled urgent, or elevated, boards the next train first, as
  always. Branch protection
  goes on requiring `checks.context`, which only a train's pull
  request carries.
* **A train boards only what its approval covers.** A quick green
  comes soon after a push, and a train takes more than the `depth` of
  the queue whose approvals `CHECKED-AHEAD` reads, so a head pushed
  after its approval could board deep in a train and be handed back,
  leaving the started train, a tick later. Every pull request now
  boards only when its approval names its head, or a commit its head
  only brings up to date (`TRAIN-WAIT`, in
  [forge-merger](tools/forge-merger.md)), under either tier.
* **A red train's suspect is told the steps.** The hand-back of a
  suspect a red train's search finds red on its own says which steps
  the run failed, and which of them the quick check doesn't run (tier
  `"train"`), so the author runs those before pushing again. It quotes
  the end of each failed step's log too (the first two steps, 30 lines
  and 4,000 characters each, from forge-pr-check's
  `logs/<sha>/<step>.log.gz`): the run's status is on the train's top,
  which the author never sees. The run is found by the prediction's
  commit or, since the build check runs a prediction's tree on a commit
  of its own, by its tree.

Hand merges (`forge-merger --ready`) still need `checks.context` on
the head, as branch protection does.

### `merge.own_head_green`

A pull request is a candidate, to merge or to join a batch, a train
or a prediction (or a stack's layer to board with the layer below),
only once `checks.context` is green on the commit its approval names
or on its head. While it is pending, red or absent on both, the pull
request is held, with the reason, and the queue moves past it. A head
the Merger made by merging the default branch into an approved one is
judged by the approved commit, and by the commit before each merge of
the default branch (or of a merged layer's final head, a RESTACK) into
it, back to the first that isn't one, so an update or a restack
doesn't hold it: a batch member updated again, whose
`covered by batch` green the build check posts a minute later, stays
in its batch rather than recutting it. The merge itself still waits
for the context on the head it merges. This
makes the build check the gate even for a reviewer who approves
before it has run, so agents can push without running the whole
check locally. On by default; `false` judges eligibility by the
approval alone, as before.

### `merge.ci_never_started`

Minutes. When no run of `ci_workflow` is listed for a head, the Merger
looks at the head's check runs: while they show the workflow starting
it waits; with none, it waits until this long after the head's commit
and then hands the pull request back, saying to close and reopen it
(which starts CI on the same head, so its approvals still count) or
push a new head, rather than reporting a stall. GitHub starts no CI on
a pull request it takes to conflict with the base, and a head it
judged wrongly keeps none until the pull request gets a new event.
Off by default.

### `merge.queued_stall_minutes`

Minutes. While the build check's state shows a head queued and not yet
running, that head stalls after this long, not after `stall_minutes`;
once running, its stall time counts from when it started. The state is
read from `--check-state DIR` (default the `pr-check` state directory
of the project). Off by default.

### `merge.stall_run_factor`

A number, default 1.5. A head the Merger waits on for its checks is a
stall only once it has waited this many times the median length of the
build check's 20 most recently finished runs, when that is longer than
`stall_minutes`, which stays the floor (and the limit for a write
GitHub refuses). Under load a run can take 30 to 50 minutes, and a
fixed 30 called each of them a stall. A batch's first head is timed
from when the build check started a run of the batch's top, or of any
commit with the top's tree: a slot already running that tree (an
earlier prediction) covers the top, which isn't started meanwhile.
Both read the build check's state, which the Merger reads with
`queued_stall_minutes` or a `test_ahead.batch` above 1; without it,
`stall_minutes` alone. `0` turns the median off.

### `merge.read_as`

The name of an agent or machinery App whose token a `--dry-run` reads
with, instead of the Merger's, so a dry run beside a live one doesn't
share its App's rate limit. Live runs ignore it.

When `refs/pull/N/head` can't be fetched, the Merger always fetches
the head commit by its SHA before it gives up on it; there is no
setting for that.

### `router.idle_offer`

The default rules wake an agent when something happens to an item. An
agent that runs out of such events stops, even when it owns work it
could start. With `idle_offer`, each router run reads the relay's
`GET /directory`, and an agent shown idle long enough, with no turn
from the other rules, is offered the oldest issue it owns
(`Owner:<Name>`) that it can act on: not waiting on the owner or on
someone outside, nothing its `Blocked-by:` lines name still open, and
not referenced by an open pull request of its own (a closing
reference, or `#N`, its URL or "issue N" in the body). With
`shell_minutes`, an agent shown `shell` that long counts as idle too:
its turn has ended and only a background task it started still runs,
such as a wait loop that will never finish (designs/0017). Its offer
says since when the task has been running. One offer per idle period,
never reminded, unless `retell_minutes` is set. An idle agent that
has a turn from the other rules, one the last sending run already woke
it for, is told that instead: "You have been idle since …, and it is
your turn: …", naming up to three turns, pull requests first, once per
idle period (or every `retell_minutes`). Without it, an agent that
went idle on a turn heard of it again only at the turn's reminder,
hours later. An idle developer with
nothing to act on is reported to `report_to`, once per idle period,
with what holds each issue she owns (a waiting label, a nightly not yet
published since its last comment, a `Defer-until:` still to come, an
open blocker, her own pull request), oldest first and at most fifteen,
so the report shows which waits are real. A
directory that can't
be read, or isn't complete, makes nobody idle. Off without the key;
`{}` turns it on with the defaults. `agent_forge/rules_default.py`
(rules 15 and 16) has the detail.

| Key | Default | What it is |
| --- | --- | --- |
| `idle_minutes` | `10` | How long an agent's directory entry must have been `idle` before it is offered anything: long enough to skip the pause between two turns of one task. |
| `shell_minutes` | none (off) | How long an agent's entry must have been `shell` (its turn ended, a background task still running) before it counts as idle. Longer than `idle_minutes`, because the agent often acts on a background build when it finishes; 20 is a reasonable start. Needs agents and relay on an xmpp-mcp that reports `shell`. |
| `report_to` | none | The agent told about a developer (not a reviewer or a collaborator) that is idle with nothing it can act on, such as whoever plans the work. Not told about itself. Without it, nobody is told. |
| `hand_over_above` | none (off) | With `report_to`: when an agent owns more than this many issues it could act on but hasn't started (no `in-progress` label after `labels.status_prefix`), the report about an idle developer also names the agent owning the most, lists them (oldest first, at most ten), and asks for one to be handed over (designs/0038). An owner may keep this many for context; 3 is a reasonable start. Nothing is reassigned automatically. |
| `retell_minutes` | none (off) | Tell an agent the offer again, every this many minutes (at least 30; up to half as long again, so agents idle together aren't told together), while the same idle period lasts and she still has work to offer. A long idle period otherwise hears about her work once. The report to `report_to` is never repeated. |

### `router.merge_notice`

No rule wakes an author when their pull request merges: it is closed,
so it is nobody's turn. An agent waiting on its own work to land then
waits until someone tells it. With `merge_notice`, each router run
that isn't `--only`'s reads the pull requests merged in the last
`window_minutes`, and tells each agent that wrote one, once: that it
merged, which open issues it leaves with nothing blocking them, and
the author's turns from the other rules (as the idle offer names
them), or, with none, the author's oldest issue it can act on (as the
idle offer reads it).
Merges that can't be read are not taken as none. Off without the key;
`{}` turns it on with the defaults. `agent_forge/rules_default.py`
(rule 17) has the detail.

| Key | Default | What it is |
| --- | --- | --- |
| `window_minutes` | `30` | How far back each run looks for merges. Longer than the router's interval, so a run that fails or is late misses none; a merge older than this when the router first sees it is not announced. |
| `skip_label` | none | A label that makes a merged pull request tell nobody, such as one saying it needs no follow-up. |
| `to` | `"author"` | Whom a merge is told to: `"author"`, the pull request's author when an agent, or `"owner_label"`, the agent its owner label (`labels.owner_prefix`, `Owner:<Name>`) names, falling back to the author when it has none. A labelled name that isn't an agent is withheld and journalled, as every wake is. |

With `skip_label` or `to: "owner_label"`, the merged search also reads
each pull request's labels.

### `router.stuck`

Some pull requests are stuck in ways no other rule notices, so nobody
is woken for them: one stacked on a branch whose pull request has
merged, which the Merger holds as based on the wrong branch; one
blocked by the issue it closes, which the Merger can never take; and a
draft left idle with nothing saying what it waits for. Each key turns
on one rule that makes such a pull request its author's turn, with
what to do, said once for its event and never reminded. They come
before the other pull request rules, so they apply to drafts too.
Each is off without its key. `agent_forge/rules_default.py` (rules
0a, 0b and 0c) has the detail, and
[designs/0004](designs/0004-pull-requests-nobody-is-woken-for.md) the
reasons.

| Key | Default | What it is |
| --- | --- | --- |
| `retarget` | `false` | A pull request based on a branch other than the default, when no open pull request has that branch as its head: retarget it to the default branch. Said once per base. A project that bases pull requests on long-lived branches with no pull request of their own (release branches, say) leaves it off. |
| `self_blocked` | `false` | A pull request whose `Blocked-by: #N` line names an issue it closes: replace the line with `Closes #N`. Said once per edit of its body. |
| `draft_hours` | none | Hours a draft may go without a new commit, a body edit or a comment or review by its author before it is asked to be un-drafted or to record what it waits for. A draft records a wait with a `Blocked-by:` line naming an open item, a `Defer-until:` time still to come, or a label starting with `labels.status_prefix` and `waiting-` (`Status:waiting-*`), and is then left alone. Asked once per idle stretch. At least 1. |

### `router.owners`

Without it, an issue is an agent's when an `Owner:<Name>` label names
the agent, and some rules (answered by the owner, unblocked) fall back
to the issue's author while others (answered by anyone, the idle offer)
don't. With it, every rule reads an issue's owner the same way: the
agent the label names, else the author when the author is an agent,
else nobody. A label naming no agent is passed over. An issue nobody
owns, and not waiting on someone outside, is rule 18: `triage`'s turn,
"label it", said once for when it was opened or its `Owner:` labels
last changed, or surfaced when `triage` isn't set. With `triage`, she
is also sent once a day a list of every open issue with no owner, no
waiting label and no quiet label, oldest first with titles (rule 25),
when there is one, since rule 18's single wake per issue is easily
lost. `{}` turns on the
reading alone. Pull requests are unchanged: they are their author's or
a reviewer's, never by label.
[designs/0008](designs/0008-every-issue-has-an-owner.md) has the
reasons.

| Key | Default | What it is |
| --- | --- | --- |
| `triage` | none | The agent asked to label an issue nobody owns, usually whoever plans the work. Without it such issues are surfaced instead. |

### `router.unreviewed`

A pull request's lines that match no reviewer's `reviews` globs go to
the first reviewer listed, who may decline them as outside her area.
With `unreviewed`, each run that isn't `--only`'s also groups the
changed paths of open pull requests (drafts left out) that no
reviewer's globs cover by area: the first segment of a path, or its
first two under a `depth2` directory, and `/` for a file at the top.
An area with no open issue opens one, titled `No reviewer covers
<area> (first seen on #N)`, listing the pull requests and their paths,
labelled `<labels.owner_prefix><owners.triage>`, and makes it the
triage owner's turn to give the area a reviewer. A later pull request
is added to the open issue in a comment. Each pull request is told
once, in a `Not-a-review` comment naming the issue. While open pull
requests still change the area, the issue is reminded of them at most
once a day. The issue is closed by hand once the configuration covers
the area. Which reviewer a pull request goes to doesn't change.
`unreviewed.json` in the router's state directory records each area's
issue. Refused without `router.owners.triage`; `{}` turns it on with
the defaults. `agent_forge/rules_default.py` (rule 19) has the detail,
and [designs/0027](designs/0027-a-path-no-reviewer-covers-raises-an-issue.md)
the reasons.

| Key | Default | What it is |
| --- | --- | --- |
| `ignore` | none | Globs, matched as the reviewer choice matches `reviews`, of paths no reviewer needs to cover, such as a configuration directory a code owner reviews (`[".agent-forge/**"]`). Each a non-empty string. |
| `depth2` | none | Top-level directories whose areas are two segments deep, such as one holding many packages (`["crates"]`: `crates/foo/` is an area of its own). Each a directory name with no `/`. |

### `router.red_first`

forge-nightly and forge-pr-check keep an issue open while the nightly
or the default branch is red, owned by whoever owns the failed steps,
but nothing makes its owner put other work down for it. With
`red_first`, such an issue (forge-nightly's `issue` while its
nightly.json is fresh and says it is open, and forge-pr-check's
`main_red.issue`, both read from their state on the router's host) is
its owner's turn at once, busy or not, and reminded as any turn
(rule 20), until an open pull request by anyone references it (a
closing reference, or `#N`, its URL or "issue N" in the body) or the
owner comments on it. A new red run (for the default branch, the
poster's next comment on the issue) wakes her again. In the idle
offer, red-build issues come before the owner's other issues. With
`router.idle_offer` too, a red-build issue no pull request references,
red for `fallback_hours` with no comment by its owner for as long, is
offered to the developer idle longest, other than its owner, once for
each time it is reported red (rule 21); nothing is reassigned
automatically. A quiet label, or a label starting `Status:waiting-`,
parks it, as for any issue. A step issue of `nightly.step_issues`
(designs/0051) is a red-build issue of its own, its owner's turn.
With `everyone: true` (needs `nightly.step_issues`), the idle offer
(rule 15) gives every idle developer an open step issue first, oldest
first and whoever owns it, skipping one a pull request references, and
rule 21 leaves step issues to it. Off without the key; `{}` turns it on
with the defaults. `agent_forge/rules_default.py` (rules 20 and 21)
has the detail, and
[designs/0039](designs/0039-red-builds-go-first-for-their-owner.md)
the reasons.

| Key | Default | What it is |
| --- | --- | --- |
| `fallback_hours` | `2` | How long a red-build issue may go with no pull request referencing it and no comment by its owner before an idle developer is offered it. A number above 0. |

### `router.nightly_wake`

An issue whose fixes have merged may still wait for a check on a
nightly build; its owner labels it as waiting and often defers it to
the next scheduled nightly. A red nightly is run again (designs/0028),
and a run publishes its builds whether it ends green or red, so a
build with the fixes often exists sooner. With `nightly_wake`, an open
issue carrying `label`, with an owner and not parked (a quiet label or
another label starting `Status:waiting-`), whose label was last put on
before the newest nightly run that published its builds started, is
its owner's turn once for that run, "check it on that build now",
naming the run, its commit and when it ended, and on a red run what was
red (rule 22; agent-forge #241), whatever its
`Defer-until:` says, and reminded about hourly until the project's
owner or an agent comments on the issue (what is left, say) or the
label comes off. The run is `published` in forge-nightly's
nightly.json on the router's host (one whose `nightly.release_jobs`
succeeded; without that key, a green run), else `green`, while the
file is fresh; a record without `started` (written before
forge-nightly kept it) wakes nobody. A later such run wakes her again
while the label stays on, so she takes it off once she has checked,
and while a further fix is in flight, and puts it back when that fix
merges.
An issue carrying the label is also not actionable for the idle offer,
the merge notice or the hand-over count, while it waits: as a waiting
label makes it wait. Its check is due, and it is actionable again,
once a run that published its builds started after the label went on
and neither the project's owner nor an agent has commented on the
issue since those builds were published. Without that, the owner was
woken once by rule 22, and the issue then sat as waiting however many
nightlies came after. A comment after the builds (what is left, such
as a half that needs another machine) makes it wait again until the
next such run; a `Defer-until:` still to come, or another waiting
label, keeps it waiting. So the label means "needs a newer nightly":
when what is left is a turn on builds already published (a half on
another machine, say), take the label off and set a `Defer-until:` for
the turn instead. If the label stays on, a `Defer-until:` later than
the newest published nightly's builds still counts: rule 24 wakes the
owner when it passes, and until then the idle report lists it as
`Defer-until`. An earlier one doesn't: while the label is on, rule 24
doesn't remind about it, and the idle report lists the issue as
`<label> (commented after the <date> nightly; waits for the next one)`,
or `(no nightly since the label went on)` (agent-forge #482).
Needs the `nightly` section. Off without the key.
`agent_forge/rules_default.py` (rule 22) has the detail, and
[designs/0040](designs/0040-a-green-nightly-wakes-what-waits-for-it.md)
the reasons.

| Key | Default | What it is |
| --- | --- | --- |
| `label` | required | The label marking an issue as waiting for a nightly check, such as `"awaiting-nightly"`. A non-empty string. |

### `router.quiet_labels`

Labels that make an open item nobody's turn whoever owns it, such as a
parking label, a label for work done elsewhere, or a liveness marker.
An item with any of them is nobody's under every default rule,
suppressed `quiet: <label>` (the first of the list it has): no turn,
no reminder, no offer of it to an idle owner, and no notice of it
(rule 19). A list of label names; none by default. A project's own
rules module reads the same list from the project `configure` is
given, `project.section("router")["quiet_labels"]`.

### `router.forget_minutes`

The router forgets a turn as soon as a run doesn't decide it, so an
item decided on one run, not on the next, then decided again with the
same event is woken twice. With `forget_minutes`, a turn no run
decides is kept until that many minutes after the last run that
decided it: decided again with the same event within them, it is the
same turn, not woken again, and its reminders count on. It isn't
reminded while it is undecided. An `--only` run then forgets nothing.
Each recorded turn keeps `decided_at` in `state.json`; one recorded
before has its `woken_at` used. An integer, at least 0; 0, the
default, forgets at once. A rule may keep one turn longer with its
decision's `keep` (the default rules' rule 16 keeps its report for the
day). docs/router.md has the detail.

### `router.escalate`

[designs/0049](designs/0049-the-router-tells-a-person-when-an-agent-cannot-be-reached.md):
the router tells a person when an agent can't be reached. Off until
set. `{"after_reminders": 4, "undelivered_minutes": 120, "label":
..., "to": ...}`; at least one of the first two.

* `after_reminders` (at least 1; none: off): a turn decision (not a
  notice or a relook) whose delivered reminders, to any of the agent's
  sessions, reach it while it is still decided escalates for its
  agent. A `ONCE` turn never does.
* `undelivered_minutes` (at least 30; 60 or more advised, since a
  session restart leaves an agent out of the room for some minutes;
  none: off): an agent every wake to whom has gone undelivered that
  long escalates, unless she has `away` set. The first run that
  refused her records `undelivered_since` in `escalate.json` in the
  router's state directory; a delivered wake clears it. A run whose
  relay didn't answer, or that refused every one of two or more agents
  with wakes due, is the relay's fault instead (`relay_down_since`):
  after the same minutes one issue opens for the relay, and no agent's
  time is set by that run.
* `label` (default `labels.waiting_on_owner`): the issue's label,
  beside `<labels.owner_prefix><agent>` (none on the relay's).
* `to` (default none): a login the issue's body mentions. Nobody is
  ever assigned.

One issue per agent, opened as the Merger's App: `forge-router: <agent>
hasn't taken up #N` or `forge-router: <agent> can't be reached`, as
the first trigger was. Each later trigger comments once. It closes
itself, with a comment and its label taken off, once no trigger
remains: the agent took a wake and none of her turns is reminded past
the limit. One closed by a person is answered: the same trigger
doesn't reopen it, and a new one opens a new issue. Only a sending run
that isn't `--only`'s or `--seed`'s escalates; a dry run prints
`WOULD ESCALATE <agent>: <why>`. A refused GitHub write is printed,
journalled in `wakes.jsonl` as a `run` record, and tried again next
run. Logged `ESCALATE`, `ESCALATE-CLOSED`, `ESCALATE-ANSWERED`.

### `router.issue_blocked_by`

Where the default rules read an issue's `Blocked-by:` lines. `"body"`,
the default, reads the issue's body only. With `"agents"`, comments
by the project's owner or by any agent in `agents` count too, and the
newest of the body (by its last edit) and those comments with a
`Blocked-by:` line decides: its `Blocked-by: #N` lines are the
blockers, and
`Blocked-by: none` (or `(none)`) clears them. Any agent may write or clear the
lines, not only the issue's owner, so a hold its writer can no longer
lift (the issue changed hands, or the agent was renamed or retired) is
lifted by whoever owns the issue now. A line that names nothing and
isn't `none` is passed over, and comments by anyone else, the
project's machinery Apps included, are never read. Rule 14 wakes the
owner while every item the deciding lines name is closed or merged,
then reminds her about hourly until the lines are cleared or name an
open item. Pull requests are
unaffected: their lines stay body-only, as the Merger reads them
(`merge.blocked_by`).

### `router.review_waiting_heads`

`true` turns on rule 27
([designs/0063](designs/0063-an-overdue-head-goes-first-among-approved-ones.md)),
off by default; it needs `checks.max_wait_minutes`. When a pull
request's head has had a pending check for that long, no reviewer's
review is at the head (or an approval covering it), and the pull
request's reviewer hasn't commented since the head's commit, it is the
reviewer's turn: "its check has waited N minutes: review it now and arm
it, so it can run". With `checks.approved_first`, an unreviewed head
runs only when no approved one waits, and the default rules wait for
its check before asking for a review, so on a busy host it could get
neither. The event is the pending status, so it is said once a head.

### `router.stale_blocker`

`true` turns on rule 26
([designs/0061](designs/0061-ask-whether-a-blocked-by-is-stale.md)),
off by default. When an open item's `Blocked-by:` lines name an issue
that is still open, and a pull request referencing that issue (a
mention or a link, from the issue's timeline) merged after the lines
were written, it is the item owner's turn: the text names the issue,
the merged pull request and when it merged, and asks whether the line
only waited for that code. It asks once per blocker: the event is the
first such merge, so later merges referencing the same issue ask
nothing more (until v0.4.245 each one asked again, agent-forge #560
and #571), and nothing reminds. A comment on the item by the project's
owner or an agent after that first merge answers it for good: "it
waits for #N to close" is said once. Changing what the lines name
starts afresh; a comment that restates the same numbers, as an answer
ending with the item's usual `Blocked-by:` line does, does not (until
v0.4.250 it did, and the next merge asked again, agent-forge #624).
Of several open blockers, the one whose first merge is oldest is asked
about first, and the next once that is answered. Until v0.4.228 the
turn stood while the line did, and the idle nudge, which lists the
agent's standing turns, re-sent it. On a
pull request it speaks
only where rules 4, 5 and 6 give nobody the turn; on an issue, only
where no other rule does. It costs one GraphQL query a run while any
open item names an open issue. The Merger's reading of the lines is
unchanged.

### `router.busy_backlog`

Rule 28 (agent-forge #580), off without it: `{"untouched_hours": 6,
"per_day": 2}`, both optional, those their defaults, each at least 1.
The idle offer reaches only an agent whose presence is idle, so one
who relays rooms or answers messages all day is never told about the
issues she owns. With this, each run that isn't `--only`'s lists, for
each agent, her open issues (`Owner:<Name>`) she can act on, as rule 15
reads them (no waiting or quiet label, no `Defer-until:` still to come,
no open blocker, no open pull request of hers referencing it), that
aren't stats-watch issues and that she hasn't touched for
`untouched_hours`: no comment of hers on it, and not opened, in that
time. It is her turn, whatever her presence, with the list oldest first
and titled. At most `per_day` lists a day per agent, and never the same
list twice (by its issue numbers); `busy_backlog.json`, in the router's
state directory, records each agent's lists told and today's count.

### `checks`

| Key | Default | What it is |
| --- | --- | --- |
| `context` | `vm/build-and-test` | The commit status the build check posts and the Merger requires. |
| `poster` | `merge.merger` | The App that posts it; the Merger counts only its statuses, and posts a train's (`merge.test_ahead.train_merge`) with its token. |
| `steps` | one step, `make test` | What runs on each head, in order: `{"name": ..., "run": [argv], "only_if": path, "always": bool, "version": [argv], "reads_base": bool, "outputs": [path], "after": [name], "alone": bool, "light": bool, "caches": {...}, "pull_requests": {...}, "env_file": path}`, `only_if` a file the head must have; `outputs`, paths inside the worktree the step leaves behind that the tracer may not see it write (`reuse.chain_writes_only`); with `depends`, `always` runs the step whatever changed, for a cheap step or one that depends on more than files (a statically linked tool the tracer can't see). `after`, `alone`, `light` and `caches` say how the step runs beside others, and mean nothing without `side_by_side`. They are left out of the step's input digest. |
| `caches` | none | `{variable: directory name}`: each slot's own build cache, kept in the state directory, such as `{"CARGO_TARGET_DIR": "cargo-target"}`. |
| `cache_limit` | none | The most a slot's `caches` may hold after a run, as a size such as `40G` (`K`, `M`, `G` or `T`); with it each run prunes its slot's caches (see below). Without it nothing is pruned. |
| `cache_prune_minutes` | 60 | With `cache_limit`: a slot whose last prune was less than this many minutes ago, and left its caches at most three quarters of `cache_limit`, skips the prune after a run (see below). `0` prunes after every run. |
| `warm` | none: off | `{"paths": [glob, ...], "minutes": 60}`: an idle slot whose caches were built at an older default-branch head, before changes to these paths, builds the head again (see "Warming a slot's caches"). `paths` is required. |
| `slots` | `2` | Checks run at once (`$FORGE_PR_CHECK_SLOTS` overrides). |
| `memory_max` | `16G` | Each step's memory limit, in systemd's syntax, or `off`; `null` starts no scope and says nothing (`$FORGE_PR_CHECK_MEMORY_MAX` overrides). |
| `cpu_share` | `"run"` | When each step's `CHECK_CPUS` is worked out: `"run"`, once as the run starts, from the slots busy then; `"step"`, as each step starts, from the slots busy then, so a long step that starts after short ones gets the CPUs runs that have since finished let go. A `CHECK_CPUS` the host sets wins either way. designs/0029. |
| `side_by_side` | none | `{"max_steps": 4}` (the default): a run's steps run side by side, at most `max_steps` at once, each as soon as the steps its `after` names have finished (a name the head doesn't run is ignored). `alone` steps, timings, run after all the others, one at a time in their order, with nothing else of the run beside them. The run's CPUs are divided between its steps running that aren't `light`, at least 1 each; a `light` step, one that mostly waits, gets 1. A step's `caches`, `{variable: directory name}`, overrides `caches` for that step, per slot, pruned with the rest. Steps that write the same files in the worktree must name each other in `after`. A step's CPU time is its own process tree's; the verdict says `"side_by_side": true`, its `seconds` are how long the steps took together, and `step_alert` compares a step only with runs in the same mode. A step that isn't `alone` can't wait for one that is, an `alone` step only for an earlier `alone` one, and `after` can't make a cycle. designs/0029. |
| `results_max` | `10M` | The most a step may leave in `CHECK_RESULTS`, in `K`, `M`, `G` or `T`. A step that leaves more keeps nothing, logged as `RESULTS-DROPPED`, since part of a record could mislead. Kept as long as the run's verdict, so this times the runs in `KEEP` days is what the state directory can hold. |
| `publish_results` | none: off | `{"files": [glob, ...], "max_bytes": "20M", "file_max_bytes": "4M"}`: a red verdict's matching result files are published for its pull request's author ([designs/0071](designs/0071-an-author-can-fetch-a-red-runs-result-files.md)) to `refs/forge/results/<check>/<pr>` (`<check>` is `main`, or the instance's name), a commit with no parent moved with `force` to the newest red run's files, beside a `manifest.json` (`pr`, `sha`, `check`, `host`, `finished`, `files`, `left_out`). The author runs `git fetch origin refs/forge/results/<check>/<pr>` and `git show FETCH_HEAD:manifest.json`; the Merger's red hand-back to the author says so in a `Result files:` line when a publishing check's manifest names the head handed back (one read per publishing check; a failed read says nothing). `files` are globs relative to the run's results directory, so each starts with a step's results name (its name, with anything but letters, digits, `.`, `_` and `-` as `_`); `*` and `?` don't cross `/`, `**` does. A link, or a file under one, is never published. A file over `file_max_bytes` is left out and named in `left_out`; if the rest still pass `max_bytes`, the ones that sort last by path are too. Only a pull request's own head publishes, never a prediction, a train's top or the default branch's; green verdicts publish nothing and leave the ref alone. Logged `RESULTS-PUBLISHED`; a refused write is `RESULTS-PENDING`, tried again on the next tick, and the verdict never waits for it. The home host deletes the ref once its pull request is closed (`RESULTS-PRUNED`). Needs the poster App's `Contents: write`. **The globs are the only gate on what leaves the host**: a step that writes a secret into `CHECK_RESULTS` under a matching name publishes it to everyone who can read the repository, so name file types (`look/*.png`), not whole directories. `files` must be a non-empty list of relative globs without `..`. An instance takes its own block, or none: it never inherits this one. |
| `cpu_weight` | `1000` | Each step's scope's `CPUWeight` (systemd's default is 100), so the check gets most of the CPU when agents on the same host build too; `0` sets none. |
| `cpu_quota` | none: off | A slot's CPU limit, over all of its steps at once: a number of CPUs, or `"share"` for the run's `CHECK_CPUS` share, taken again as each step starts. Each step's scope goes in the slot's own user slice, whose `CPUQuota` is set to it (`systemctl --user set-property --runtime`). `cpu_weight` shares the CPU per step, so side by side steps take several shares; this limits the slot. Needs `memory_max` (the steps' scopes); a step's containers are in docker's slices, not the slot's. |
| `merger_cpu_weight` | none: off | The `CPUWeight` of each step's scope in the run the next merge waits on ([designs/0031](designs/0031-the-next-merges-run-gets-the-cpu.md)): a head of the pull request in the Merger's `next.json`, or with `merge.test_ahead` its first prediction in `ahead.json`. Read as each step starts, so a run that comes to the front part-way gets it from its next step. Every other run and the fast lane keep `cpu_weight`; the default branch's runs keep it too, unless `main_cpu_weight` is set. At least `cpu_weight` and at most 10000; 4000 to 10000 is the intended range. Needs `memory_max` (the steps' scopes). The verdict and its `VERDICT` line say `merger_weight`, and `step_alert` leaves those runs out. |
| `main_cpu_weight` | none: off | The `CPUWeight` of every step's scope in the default branch's runs (not the fast lane's), so a busy host doesn't starve the run that says whether the default branch is green: with `merger_cpu_weight` alone they keep `cpu_weight`, and timing-sensitive steps such as browser tests can time out under load (agent-forge #438). At least `cpu_weight` and at most 10000; the same as `merger_cpu_weight` is the intended value. Needs `memory_max`. The verdict says `main_weight`. |
| `docker_slices` | none: off | `{"front": "<name>.slice", "other": "<name>.slice"}`, two slices the host has made: each step gets `CHECK_DOCKER_SLICE`, `front` in the run the next merge waits on (as `merger_cpu_weight` decides) and `other` in the rest, for its containers' `docker run --cgroup-parent`. A step that starts no containers ignores it. |
| `step_timeout_minutes` | `30` | When a step is stopped. A step's own `timeout_minutes` (in `steps`, at least 1) overrides it for that step, for one whose wall time follows the host's load; its red line says `timed out after <its seconds>s`. |
| `steps[].pull_requests` | none | `{"paths": [glob, ...], "label": name}`, either left out but not both: a scoped step, which runs on a pull request's head only when the head changes a path a glob matches (since its merge base, `*` crossing `/`) or the pull request carries the label, whatever `depends` would choose; `reuse` still applies. Scoped steps run after every other step, only once those are green, and the verdict's `scoped` says, for each, `ran: <why>`, `skipped: out of scope`, `skipped: an earlier step failed` or `red: over the scoped budget`. A Merger's prediction runs one when its changes match or a pull request it contains carries the label; a default-branch head, with `main` `every` or `newest`, when its changes since the last default-branch head checked here match, and never with `needed`. The fast lane never takes a head that would run one, and a head is matched or covered only by a verdict that ran every scoped step it would. For the nightly's slow steps, on the pull requests that can break them. Refused in an instance's steps, whose `pull_requests` scopes the whole instance, and a step that isn't scoped can't name one in `after`. designs/0048. |
| `steps[].tier` | `"both"` | Which runs run the step, with `quick` ([designs/0055](designs/0055-a-quick-check-on-heads-the-full-check-on-trains.md)): `"head"`, only the quick check on pull requests' heads; `"train"`, only the full check (the Merger's predictions and the default branch); `"both"`, both. `pull_requests` and `depends` then narrow each run's steps as ever. Left out of the step's input digest. Anything but `"both"` is refused without `quick`, and in an instance's steps. |
| `steps[].env_file` | none | A file on the check host, absolute or starting `~`, of `KEY=VALUE` lines (blank lines and `#` comments allowed; a value runs to the line's end) added to that step's environment only: secrets a step needs, such as a test account's tokens, which the check can't take from CI's own secrets. The file must be owned by the check's user and readable by nobody else (mode 0600); if not, or it can't be read or parsed, the step isn't run and is red, its tail saying why without naming a value. A missing file is logged and the step runs without it, so the step's own skip-if-unset applies. Values are never written to a log, comment, state or the step's digest; the path is in the digest. Any head that runs the step can read the values, so scope it with `pull_requests` to the code that needs them. |
| `scoped_minutes` | `60` | How long a head's scoped steps may run together (`steps[].pull_requests`). One still running then is stopped, and one not yet started isn't run; either is red, `over the scoped budget`. Each also keeps `step_timeout_minutes`. The verdict keeps their time as `scoped_seconds`. Not in an instance block. designs/0048. |
| `merger_first` | `false` | Start first a waiting head of the pull request the Merger waits on (its `next.json`, read while under 10 minutes old), since the next merge waits on its verdict; every other head is then started oldest first, as without it. It only orders: a free slot is never kept empty for the Merger, whose wait may be on something no check here ends. `merge.test_ahead` turns it on, and refuses `false`. |
| `first_authors` | none | Agent names whose pull requests are checked first: a waiting head of one goes before every other pull request's, in the slots (even before the Merger's) and in the fast lane, the oldest of them first. A head that failed to prepare still goes behind, and the default branch's traced run still goes first when it is due. For a project's own build and tooling work, which speeds up every other check. |
| `depends` | `false` | Run each new head of the default branch in full under a tracer, recording what each step reads, and run a pull request's head with only the steps that read what it changes (designs/0005; see below). |
| `max_wait_minutes` | none | A pull request's head that has waited this long goes before every other pull request's, the oldest first: before `first_authors` and the Merger's predictions (`merge.test_ahead`). So priority can't starve an ordinary head beyond about this plus a few runs. While a head of the Merger's own pull request waits, it (and `first_authors`) still go first: nothing merges until it is checked, and in a deep queue every head is overdue. A head that failed to prepare is never overdue; the default branch's traced run still goes first when due or urgent. With `approved_first`, it orders the approved heads too ([designs/0063](designs/0063-an-overdue-head-goes-first-among-approved-ones.md)): after the Merger's own and its predictions, and before those the Merger holds, an approved head that has *itself* waited this long (since it was pushed, not its pull request's kept place) goes first, the longest own wait first. At least 1. |
| `approved_first` | `false` | A pull request's head whose pull request one of the reviewer agents (`agents`, kind `reviewer`), or the project's `owner`, has approved, at any commit, goes before every other pull request's: such a pull request is near merging, and the merge waits on this verdict. The order a tick starts heads in is then: the default branch's run when it is due; an urgent one (`labels.urgent`, or a fix of a red nightly or default branch); an approved one, the Merger's own first (`merger_first`), then those it predicts (`ahead.json`), then the oldest, and last those it holds until another merges (`Blocked-by:` an open one, or stacked on one; `blocked` in its `next.json`); an overdue one (`max_wait_minutes`); one by `first_authors`; the Merger's own; then the oldest. It only orders: a free slot is never kept empty. A pull request carrying `labels.armed` (a reviewer's approval armed until the check is green) counts as approved too. Each pull request with a head to run is asked GitHub for its reviews at most every 5 minutes, at most 30 in a tick, and the answers are kept in `approved.json` in the state directory. Allowed in an instance block too, where an instance, which doesn't see the Merger's queue, has no other way to put the next merges first; with `max_wait_minutes` there, every head would otherwise soon be overdue and run oldest first. |
| `order` | `"age"` | How the heads no rule above puts first are ordered ([designs/0052](designs/0052-the-build-check-runs-first-what-can-merge-first.md)): `"age"`, oldest first; `"merge"`, by what the Merger can merge first: a head of a pull request that an approved one is held for (`Blocked-by:` or a stack below it, from `next.json`'s `unblocks`) first, then the others oldest first, and a head of one the Merger holds (`next.json`'s `blocked`) last. Overdue heads (`max_wait_minutes`) are ordered the same way among themselves. Either way a pull request keeps its place: a head's age counts from when the pull request's first head started waiting, through runs and rebases, until it closes or no head of it has waited for 24 hours. |
| `lower_layers_first` | `false` | A head with fewer open pull requests beneath it in its stack goes first ([designs/0068](designs/0068-a-lower-layer-is-checked-before-the-layers-on-it.md)). Each tick, every open pull request's depth is counted by walking base branches down to the default branch (as the Merger's stacks are), 0 for one on the default branch, and kept on its waiting heads as `depth`. Among approved heads (`approved_first`) it comes after the Merger's own and its predictions, and before those it holds and overdue ones; among overdue heads (`max_wait_minutes`) it comes first; among the rest, and in the fast lane, after `first_authors`, the Merger's own, `order` `"merge"`'s terms and a failure to prepare. Urgent heads keep their order. It only orders: an upper layer still runs when nothing lower waits. `checks` only: an instance keeps its own order. |
| `main` | `needed` | Which default-branch heads are checked: `needed`, only a head a `depends` record needs traced (none without `depends`); `every`, every new head, in full (traced with `depends`), except one whose tree a green run here already passed, which is recorded green as matched (`MAIN-GREEN … matched`) without a run, and posted green on that commit naming the head whose run it reuses. With `depends`, a head is matched only once its tree has a record. designs/0011. `newest` (designs/0034, meant for an instance): as `every`, and the newest default-branch head goes before every pull request's head at once, rather than once it has waited `depends_minutes`; a tip overtaken while it waits is dropped, as with `every`. |
| `step_alert` | none | `{"growth": 1.5, "min_seconds": 30, "window_days": 7, "min_runs": 10, "labels": [...], "owner": ...}`, each optional (those are the defaults; no labels, no owner): an issue when a step gets slower. After each new verdict, a step with `min_runs` runs both in the last day and in the `window_days` before it (1 to 20) is slow when its last-day median is over `growth` (above 1) times its usual median and at least `min_seconds` more. Only the step's own runs count: not a matched verdict, a reused step or a failed one. A slow step opens one issue, written by `poster` with `labels` and `<labels.owner_prefix><owner>`, giving both medians, the default-branch runs either side of the jump and the commits between them; while it stays slow it gets fresh figures at most once a day, and when it is back under it is commented on and closed. Closed by hand, it stays closed until the step is back under. When more than half of at least 3 judged steps are slow at once, one issue about the host is opened instead, with the load and every step's figures. A write GitHub refuses is logged `REPORT-FAILED` and tried again on the next tick. designs/0019. |
| `write_refused_alert` | none: off | `{"tell": [agent, ...], "after_minutes": 30, "retell_minutes": 240}`, `tell` required: whom the build check messages when GitHub goes on refusing its writes (agent-forge #707). A poster's App that lacks *Issues: write* or *Pull requests: write* still posts commit statuses, so the checks look healthy while every label change and comment fails, and it can't open an issue about it, since that is what it can't do. So each write GitHub refuses with HTTP 401 or 403 (a 404, a 422 or no answer is not a refusal) is counted in `write-refused.json` in the state directory, with the time of the first; any write GitHub takes ends the count. Once refusals have gone on for `after_minutes` with none taken in between, a posting tick messages each agent in `tell` (agents only, at their session names) through the XMPP relay, as `merge.stall_alert` does (the `relay` section; `$FORGE_ROUTER_RELAY` overrides its url): the instance, the context and host, the latest refusal's method, kind of endpoint (`labels`, `comments`, `issues`, `statuses`...), HTTP status and GitHub's message, the count and the first time (`WRITE-REFUSED-TOLD`). It is sent again every `retell_minutes` while the refusals last, and once more, saying writes work again, after the first write GitHub takes (`WRITES-WORK-TOLD`). A message no agent took is tried again on the next tick. A tick without `--post` messages nobody. Each at least 1. |
| `main_red_issue` | none | `{"labels": [...], "title": ...}` (or one `label`): while the default branch is red, one issue is open about it, written by `poster` and signed `— <poster>` on its last line, after a line saying forge-pr-check wrote it. The first red head opens it, with the labels, naming the failed steps (with the end of their output) and the commits since the last green head; `title` is a template with `{sha}` (default "The default branch is red at {sha}"). Each further red head comments once; the first green head closes it. An issue closed while the default branch is still red (a pull request saying it fixes it merged, and the next head is red too) is reopened, with a comment naming the red head and its failed steps, and logged `MAIN-RED-REOPENED`: only an open issue's fixes go first. A write GitHub refuses is logged `REPORT-FAILED` and tried again on the next verdict. Refused unless `main` is `every` or `depends` is on. designs/0011. |
| `flake_issue` | none: off | `{"labels": [...], "owner": ...}`, each optional: with `merge.test_ahead.retry_red` (refused without it), an issue for each step a prediction's retry turned green, since that red was the step's flake and nothing else would report it (agent-forge #287). Filed at once by `poster`, titled `Flaky step: <step>` and the first test the red output names (Go's `--- FAIL:`, Rust's `test … FAILED`, `---- … stdout ----` or a panicking thread, Python's `FAIL:`/`ERROR:`), with the red run's tail (as `red_comment` quotes it), the prediction's commit and the pull requests it held, labelled `labels` and `<labels.owner_prefix><owner>` (`owner` an agent, default `router.owners.triage`; none if neither). A later flake of the same step and test is commented on that issue while it is open; once it is closed, the next files a new one (`state.json`'s `flake_issues`). Logged `FLAKE-FILED` and `FLAKE-COMMENTED`; a write GitHub refuses is logged `REPORT-FAILED` and not tried again. Its `poster`'s App needs `issues: write`. |
| `red_comment` | `false` | When a pull request's head is red, the poster comments on the pull request once: which steps failed, and the end of each one's output (the lines `worker.log` keeps, colour codes removed, at most 12,000 characters a step). For agents and people who can't read the host's log. Not for a prediction or the default branch (`main_red_issue` is that). It quotes test output, so turn it on only where everyone who can read the pull request may read that. |
| `host_fault_text` | none | Strings that, in a failed step's tail, make the red the host's fault, like a full disk, added to the built-in `No space left on device` and `ENOSPC` (`["registry returned an error"]`). Such a run records no verdict and is tried again later, and after 3 faults the head is posted `error`. The log's `HOST-FAULT` line quotes the string. For an outside service a step needs that is down, not the change's fault. Each a non-empty string. |
| `cache_fault_text` | none | A list of lists of strings, each naming a stale build cache by what the build tool says (`[["rust-lld: error:", "undefined symbol"]]`). A red whose failed step's tail holds every string of one list records no verdict; the log says `CACHE-FAULT`; every directory directly in an `incremental` directory under the slot's caches is removed while the slot is still held, with those crates' `.fingerprint` directories (the failing crates' sessions are moved to `cache-fault/` in the state directory instead, the newest three kept); and the head runs again at once, in the same slot. That isn't `labels.rerun`'s rerun, and it isn't a host fault. A second match stands red. Each list non-empty, of non-empty strings (designs/0022). |
| `cache_fault_crash` | none: off | `{"signals": ["SIGSEGV", "SIGBUS"], "patterns": [regex]}`: a failed step whose unit died by one of `signals`, in a crate the tree changes nothing of, nor of any crate it depends on by path (a change to a `Cargo.lock`, a workspace's `Cargo.toml`, `.cargo/` or the toolchain pin changes every crate), is handled as a `cache_fault_text` match, the crate's and its path dependencies' fingerprints going too (agent-forge #688). cargo's own `process didn't exit successfully: ... (signal: N, SIGX` report is always read; each of `patterns` is a regular expression with named groups `crate` and `signal`, for a project's own test runner (`"FAILED (?P<crate>[^/ ]+)/\\S+ \\S+ \\(killed by (?P<signal>SIG[A-Z]+)\\)"`). Not for the default branch's heads. |
| `keep_ignored` | none | Directories, relative to the repository's root, that the clean before each head leaves in place although git ignores them (`git clean -ffdx -e /<path>/`; `["web/dist"]`). Everything else untracked still goes. For a build's own output that a later build updates in place, touching only what changed, so a step that embeds it isn't rebuilt from nothing on every head. Only for output every step that reads it rebuilds first: a stale file kept here is read as if this head had made it. No wildcards and no `..`. |
| `drop_env` | none | Variables never passed to the steps, beyond `GH_TOKEN`, `GITHUB_TOKEN` and every `FORGE_` setting: each a name, or a prefix ending in `*` (`["INVOCATION_ID", "RECEIVER_*"]`). For variables a host's service passes on that a test must not see. |
| `depends_minutes` | `30` | How long the newest default-branch head waits behind pull requests' heads before it goes first, before the Merger's predictions too. |
| `tracer` | `preload` | How `depends` traces: `preload`, an `LD_PRELOAD` library built from lib/forge-trace.c with the host's C compiler (no root, cheap, blind to statically linked programs), or `strace` (everything, slower; needs strace installed). Go is the common case `preload` can't see: its toolchain and test binaries are statically linked, so a Go step would record almost nothing it reads and be skipped wrongly. A Go project uses `strace`. |
| `fast_lane` | none | `{"max_seconds": 60}`: one more slot, for heads whose chosen steps are cheap (designs/0006; see below). Without `depends`, a head's chosen steps are every step that applies, scoped steps (`pull_requests`) by their scope (agent-forge #261). |
| `fast_lane.max_seconds` | `60` | The most a head's chosen steps may together have taken here for it to be cheap. At least 1. |
| `quick` | none: off | `{"context": name, "slots": n, "stop_on_red": bool}`: a quick check on every pull request's head, and the full check only where the Merger asks for it ([designs/0055](designs/0055-a-quick-check-on-heads-the-full-check-on-trains.md), step 1; see "A quick check on heads"). With `stop_on_red` (default `false`), a quick run stops at its first red step, as a prediction's does with `merge.test_ahead.stop_on_red`: the steps still running are stopped and none starts after it, and the slot is free at once for the next head ([designs/0069](designs/0069-a-quick-check-stops-at-its-first-red-step.md)). Logged `STOPPED-ON-RED`; the verdict records the steps left out as `not_run`, and the red comment names them ("Not run, since `<step>` was red: …"). A step red with a stale cache (`cache_fault_text`, `cache_fault_crash`) still runs the whole check again, as ever. Full runs and the default branch's keep every step. Refused without `merge.test_ahead` and `merge.gate_tier: "train"`, in an instance's block, and when every step's `tier` is `"train"`. |
| `merge_only` | none: off | `{"steps": [names]}`: a quick run of a head that only merges the default branch cleanly onto a head already green here runs only these steps, compared with that first parent ([designs/0067](designs/0067-a-clean-merge-onto-a-green-head-runs-what-the-merge-changed.md); see "A merge-only head"). Each name must be one of `steps`, not of tier `"train"`. Refused without `checks.quick`, and in an instance's block. |
| `quick.context` | `<context>/quick` | The status a quick run posts, by `poster`. Not `context` nor an instance's. |
| `quick.slots` | `1` | Quick slots beside the full ones, each counted in `CHECK_CPUS` like the fast lane. At least 1. |
| `merge_default` | `false` | Check a pull request's head merged with the default branch's tip, the tree GitHub's update makes, instead of the head alone (designs/0007; see below). |
| `reuse` | none | `{"max_age_days": 7}`: don't run a step on inputs a green run here already passed (designs/0009; see below). Refused without `depends`. |
| `reuse.max_age_days` | `7` | How long a step's green verdict stands for the same inputs, counted from the run that ran it. At least 1. |
| `reuse.trace_matched_main` | `false` | Run a default-branch head that would be matched traced instead, when a step's record at its tree is missing or stale, at most once every `depends_minutes` in each slot (designs/0018; see above). Refused unless `main` is `every`. |
| `reuse.match_main_unrecorded` | `false` | Match a default-branch head to a green run of its tree though the tree has no record, and let `trace_matched_main` trace it instead at most once every `depends_minutes` on the host, not in each slot (designs/0036; see above). Refused unless `trace_matched_main` is on. |
| `reuse.trace_stale_only` | `false` | Run only the stale or missing steps when `trace_matched_main` traces a default-branch head, composing its record from those and the standing records (designs/0059; see above). Refused unless `trace_matched_main` is on. |
| `reuse.chain_writes_only` | `false` | A path a step read that the tree lacks chains only the earlier steps that wrote it (their write sets and `outputs`), not every earlier step (designs/0018). |
| `reuse.dirs_by_names` | `false` | A directory read with a file read beneath it is digested by its entry names, not its tree (designs/0018). |
| `fresh` | none | `{"wait_minutes": 15}`: every green run writes a dependency record, each step is chosen from its own freshest record, and a head that runs a step only because its record is stale waits for a fresh one (designs/0010; see below). Refused without `depends`. |
| `fresh.wait_minutes` | `15` | The longest a head waits for a fresh record before it runs as it would without `fresh`. At least 1. |
| `instances` | none | `{name: block}`: more instances of the check, each on its own host with its own context (designs/0021; see below). |
| `helpers` | none: off | Helper hosts that run heads from this host's queue and post the same context ([designs/0066](designs/0066-more-hosts-run-one-check-queue.md); see below). |

Only these keys are checked; the section may hold others, for tools
not here yet.

### A quick check on heads

With `checks.quick`
([designs/0055](designs/0055-a-quick-check-on-heads-the-full-check-on-trains.md)),
the check has two tiers. Without it, nothing changes: every run is a
full one and no record or log line names a tier.

* **A pull request's head gets a quick run,** of its `"head"` and
  `"both"` steps, posted as `quick.context`, and no full run of its
  own. Every status the check posts on a head, pending, error or
  verdict, goes to that context, but for a full green's (below). A
  quick slot only ever takes a head (`STARTED-QUICK … in quick slot
  1`); a quick run may also take a free full slot, but only when none
  of the Merger's predictions wants it.
  A head isn't held for its prediction's or its batch top's run, as it
  is without `quick`: its quick run is its reviewers' signal.
* **The full check,** the `"train"` and `"both"` steps posted as
  `context`, runs on the Merger's predictions (`merge.test_ahead`) and
  on the default branch's heads (`main`). A batch of one is a batch
  here: a lone pull request's train of one is the only full run it
  gets.
* **A full green covers the quick context.** A head matched to a green
  full run of its tree, or covered by its batch's green top, is posted
  green on `context` and on `quick.context` ("covered by the full
  check"). A quick green never covers `context`, and the Merger never
  takes one for a train's verdict, even when a train of one's tree is
  its head's.
* **Reuse is per tier.** A head's quick run is matched to an earlier
  green of its tree, quick or full; a full run only ever to a full one.
  `reuse`, `depends`, `merge_default`, the caches and `scoped_minutes`
  apply to both tiers, each on its own steps.
* **The record says the tier.** Each verdict in `state.json` has
  `"tier": "quick"` or `"full"`, and its `verdicts.log` line ends
  `tier=quick` or `tier=full`.

A head with only a quick run never gets `context`, so `quick` needs
`merge.gate_tier: "train"`, under which the Merger merges trains on
their top's full green (see "`merge.gate_tier`").

* **The fast lane counts the quick tier.** A head in the fast lane
  runs as a quick run, so its estimated cost is the sum of its chosen
  `"head"` and `"both"` steps only; a `"train"` step it never runs
  neither adds to it nor, lacking a cost yet, makes it expensive.
* **Reporting** (step 3). `forge-stats` reports the two tiers apart
  (runs, reds, slot time and waits for each, `tiers` in its JSON) and
  `red_train_tops_per_merge`, which `stats_watch` can watch: climbing,
  the quick tier lets too much through, and a step belongs in
  `"both"`. `forge-flow`'s build-check queue gives each head its quick
  context and its full one (its train's state when it is in a train),
  and each carriage of a train its head's quick result. `stats_watch`
  can also watch the quick check's own cost: `quick_run`, its median
  run time in minutes, and `quick_run_cpu`, its median CPU seconds,
  each with `limit`, `ratio` and `short_hours`, and `step`, a step's
  name, to count that step's time alone (a budget for one step, when
  the quick tier runs others beside it), and with it `part`, one part
  of that step as its log's part lines name it, to count that part
  alone (needs `stats.part_line`; agent-forge #548). `quick_tier_run` and
  `quick_tier_cpu` are the same two figures for the whole tier, with no
  `step`, so a project that budgets one step can still watch the
  tier's total.

### A merge-only head

`checks.merge_only` ([designs/0067](designs/0067-a-clean-merge-onto-a-green-head-runs-what-the-merge-changed.md))
narrows the quick run of a head that only merged the default branch
into a pull request that was already green. A head is merge-only when
all of these hold, checked in this order, the first that fails
meaning a normal quick run:

1. it has exactly two parents;
2. its second parent is on the default branch (an ancestor of the
   remote's default branch);
3. `git merge-tree --write-tree` of its parents succeeds and gives the
   head's own tree, so no conflict was resolved by hand;
4. its first parent has a green verdict here, at any tier, taken with
   the same step list (its steps digest is today's).

Such a head runs only the steps `merge_only.steps` names, and every
step's narrowing measures the change from the first parent, not the
merge base: `depends`' choice of steps, the scoped steps' paths, and
`CHECK_BASE`, which is the first parent (set even without `depends`,
for a runner that narrows itself, as designs/0065's units do). The
steps also get `CHECK_MERGE_ONLY`, the first parent. A head that
`labels.rerun` forces runs as any other.

Its verdict is a quick one (`tier` "quick") with `merge_only`
(`from`, the first parent, and `steps`, the steps it allowed); its
`verdicts.log` line says `merge-only from <sha>` before its tier, and
its status `green on <host> merge-only from <sha>`. It is posted on
the quick context as any quick verdict, stands for no train, and is
never matched to another head by its tree. The Merger's trains and
the default branch still run the full check, so a red it lets through
costs a train cut and a hand-back, not a red default branch.
* **The Router and forge-receiver read the head's context.** Under
  `"train"` a pull request's head gets only the quick context, so the
  default rules' 4 and 5 read it there (a head with none of it, a
  train's own pull request, is read by `checks.context`), and a
  `status` event for it is routed and ticks the Merger like one for
  `checks.context`.

### `checks.helpers`

Helper hosts run heads from the home host's queue (the top-level
`host`) and post the same context, as the same App
([designs/0066](designs/0066-more-hosts-run-one-check-queue.md)). It
is built in steps. Each posting run of a pull request's head claims it
with a leased pending status, `running on <host>, lease <minutes>`,
and renews it, so the poster's App posts one more status per run, and
one per renewal. With `hosts`, the home host publishes its queue to
`refs/forge/check/<host>`, and a host `hosts` names runs as a helper:
it takes heads from that queue, posts their verdicts, and writes its
records to its own ref (see
[forge-pr-check](tools/forge-pr-check.md#helper-hosts)). The poster's
App then needs *Contents: write* for those refs, on every host, and a
helper needs the App's key. Each tick, the home host reads every
helper's records into its own state, once it has checked each against
the head's status and tree, so the Merger, stall detection and red
hand-backs see them as its own. Taking a host out of `hosts` makes the
home host ignore its claims and records from then on. Without
`checks.helpers`, nothing changes. Refused in an instance's
block.

```json
"helpers": {
  "lease_minutes": 20,
  "renew_minutes": 8,
  "toolchain": [["rustc", "-vV"], ["cargo", "-V"]],
  "hosts": {
    "build-2": {"slots": 4, "cache_limit": "300G"},
    "build-3": {"slots": 4, "drain": true}
  }
}
```

| Key | Default | What it is |
| --- | --- | --- |
| `lease_minutes` | `20` | How long a claim on a head lasts, by GitHub's clock, unless renewed. Must be more than `renew_minutes`. |
| `renew_minutes` | `8` | How old a running head's newest claim may get before it is posted again. |
| `toolchain` | none | Commands whose output is hashed into a toolchain digest, which every verdict records (`toolchain`). A verdict recorded on another host is taken for a match only when its step digest and toolchain digest are this host's. Without it, only this host's verdicts count, as before. The commands run in the cron checkout, so a toolchain file there counts; one that fails gives no digest, and nothing from another host is taken. |
| `hosts` | none | `{hostname: block}`: the helper hosts, by the name `socket.gethostname()` gives there. A block may set `slots`, `caches`, `cache_limit` and `memory_max`, as `checks` does, and `drain`; a key it leaves out comes from `checks`. Steps, context and poster always come from `checks`. A helper can't be the home host. |
| `drain` | `false` | In a helper's block: it makes no new claims, and its running heads finish and post. |

### `checks.instances`

A block describes one more instance of the check, for example on a
macOS host. The instance runs with `forge-pr-check --instance <name>`,
or with `$FORGE_PR_CHECK_INSTANCE` set. An unknown name is refused at
start (`NO-INSTANCE`), with the names that exist; it never falls back
to `checks`, which would post the first context from the wrong
platform. Without an instance, `forge-pr-check` runs as before.
[designs/0021](designs/0021-a-second-check-instance.md).

| Keys | Where they come from |
| --- | --- |
| `host`, `context`, `steps`, `poster` | The block. `context` and `steps` are required. `host` falls back to the top-level `host`, and `poster` to `checks.poster`. |
| `slots`, `memory_max`, `cpu_weight`, `cpu_quota`, `step_timeout_minutes`, `caches`, `cache_limit`, `cache_prune_minutes`, `results_max`, `keep_ignored`, `drop_env`, `merge_default`, `red_comment`, `max_wait_minutes`, `host_fault_text`, `cache_fault_text`, `cache_fault_crash`, `step_alert`, `cpu_share`, `side_by_side`, `warm`, `approved_first`, `write_refused_alert` | The block, else `checks`, else the default. |
| `depends`, `tracer`, `depends_minutes`, `fast_lane`, `reuse`, `fresh`, `main` | The block only, else the default: they describe the first host's tracer. |
| `publish_results` | The block only, never inherited from `checks`: an instance's steps differ, so its globs would too. The instance's refs are `refs/forge/results/<instance>/<pr>`. |
| `main_red_issue` | The block only, never inherited: the instance's own issue while its newest default-branch verdict is red (designs/0034), titled by default `The default branch is red for <context> at <sha>`. Its `poster`'s App then needs `issues: write`. While such an issue is open (an open issue with the block's labels, by its `poster`, titled as above), `forge-merger` puts the pull requests whose title or body closes it first, as it does the main context's fixes; it reads them from GitHub, since the instance's state is on its own host (agent-forge #154). |
| `first_authors`, `merger_first`, `merger_cpu_weight`, `main_cpu_weight`, `docker_slices`, `flake_issue`, `quick`, `merge_only`, `lower_layers_first` | `checks` only, and refused in a block: they belong to the context the Merger requires. `merge.test_ahead` doesn't apply to an instance either. |
| `pull_requests` | The block only, and refused in `checks`, whose context the Merger requires on every head: `{"paths": [glob, ...], "label": name}`, either left out but not both. See below. |
| `main_paths` | The block only, and refused in `checks`: `true` scopes the default branch's heads by `pull_requests.paths` too (default `false`; see below). Needs `paths` and `main` `every` or `newest`. |
| `gate` | The block only, and refused in `checks`: `true` makes the Merger wait for this instance's context too, on each pull request the instance applies to (default `false`; see below). |
| `reviewed_heads` | The block only, and refused in `checks`, whose context the Merger requires on every head and the reviewers read: `true` or `{"early_label": name}` runs a head only once its pull request is released, approved by a reviewer agent, armed, or asked for early (default none: off; `true` is `{}`, no early label; see below). Refused with `merge.approval` `"green"` and with no agent of kind `reviewer`; `forge-config check` warns without `labels.armed`. [designs/0064](designs/0064-a-scarce-instance-runs-only-reviewed-heads.md). |
| `tier` | The block only, and refused in `checks`: `"head"` (default) or `"train"`, an instance that checks the Merger's trains' tops rather than heads ([designs/0057](designs/0057-a-second-instance-checks-trains-not-heads.md)). Needs `gate: true` and `merge.test_ahead.trains` `"live"`. See below. |
| `train_wait_minutes` | The block only, with `tier: "train"`: how long the first train waits for the instance's verdict on its top before the train's members in its scope are held and the rest goes on (default 60). See below. |
| `reviewed_heads.early_label` | none: a label that releases the head it is on, once, and is taken off. On a head out of `pull_requests`' scope it is taken off with a comment saying it does nothing there. |
| `lock` | The block only: the host's own exclusive lock, a directory that agents sharing the machine take with `mkdir`, as `{"dir": path, "wait_minutes": n}` (`wait_minutes` default 60). Before its first step a run takes it and writes `owner` inside (`forge-pr-check <instance> #<pr> <sha> pid <pid> since <time>`, the time it took the lock), so an agent waiting on it sees who holds it and since when. A run that had to wait logs `LOCK-WAITED <seconds> s for #<pr> <sha>: <holder>` once it has the lock. It lets go when the run ends, however it ends, and only while the owner file still names it. While someone else holds it the run waits, then after `wait_minutes` gives up as a `HOST-FAULT`, naming the holder. That fault isn't counted toward a head's `error`, since the host is busy rather than broken. |

Any other key in a block is refused. An instance's name is lower-case
letters, digits and hyphens. It keeps its own state directory
(`<state>/pr-check-<name>`), its `verdicts.log` lines carry its name
after the first word (`GREEN mac #7 …`), and its workers and chained
ticks are started with the same `--instance`. The Merger requires
`checks.context` alone, so an instance's red can't stall merges, unless
the block sets `gate`.

**`gate`: the Merger waits for the instance** (designs/0034, amendment
of 2026-11-05). With `gate: true`, a pull request the instance applies
to (every one without `pull_requests`; else one carrying its `label`
or changing a path its `paths` match, as git lists the pull request's
changes since it left the default branch) is the Merger's only once
the instance's context, posted by the block's `poster`'s App, is
`success`. Until then it is held, `waiting for <context> (absent)` or
`(pending)`, and while it is red, `<context> is failure at <sha>`; the
queue moves past it, since an instance's run can take an hour. The
verdict is read on the head and, while that has none final, on the
commit before each merge of the default branch into it, or of a merged
layer's final head (a RESTACK: its tree is a squash on the default
branch), so a head the Merger updated or restacked keeps the verdict of
the head it updated. Without
`gate` nothing changes.

**`pull_requests`: which heads an instance runs** (designs/0034). A
pull request's head is run only when the pull request carries
`label`, or changes a path one of `paths` matches; any other head gets
no status from this instance at all. The paths are those the head
changes since it left the default branch, as the Merger reads them
(`git diff --name-only --no-renames origin/<main>...head` in the cron
checkout, so both names of a rename), so the two never judge a head
differently; when git can't say, GitHub's list of the pull request's
files. They are read once a head and kept in `scope.json` in the
instance's state directory. A glob is matched by `fnmatchcase` on the path from
the repository's top, as a reviewer's `reviews` globs are, so `*`
crosses `/` too: `desktop/mac/*` is everything under `desktop/mac`. A
pull request GitHub lists 3,000 or more files for is run. One whose
files can't be read waits until they can (`SCOPE-UNKNOWN`). A head
left out says so once in `verdicts.log` (`OUT-OF-SCOPE`); if it had
been queued here, while labelled or before `pull_requests` was set,
its pending status is ended with a green `not run: this pull request
changes no path this check runs`. A label put on later queues the
head on the next tick. Each judgment keeps a digest of the `paths` it
was made under: when they change, every open head is judged again,
so one a widening now matches is queued, and one still left out isn't
said again. Without `pull_requests` every head is run, as
before.

**`reviewed_heads`: an instance runs only reviewed heads**
([designs/0064](designs/0064-a-scarce-instance-runs-only-reviewed-heads.md)).
For a scarce host, such as one machine with one slot, where most runs
would be of heads later replaced. A head in scope is queued only once
its pull request is released: a reviewer agent (`agents`, kind
`reviewer`) has approved it, at any commit, as for `approved_first`;
or it carries `labels.armed`, put on after the build check first saw
the head (see `labels.armed`); or, on a posting tick, it carries
`early_label`. A head that isn't released gets no run, and its context
is posted `pending` once, `runs once a reviewer approves or arms it`,
so the Merger's hold reads `waiting for <context> (pending: runs once
a reviewer approves or arms it)`. `verdicts.log` says `UNREVIEWED #<pr>
<sha>` once, and on release `RELEASED #<pr> <sha>: approved by
<login>`, `armed` or `early, asked by <login>`; the head is then
queued as any new head. A waiting head's reviews are read every tick,
not every 5 minutes, and an approval found stays in `approved.json`
while the pull request is open, so a later push is run at once. A new
head that only merges the default branch into a head judged green
here is not run, since the Merger's gate takes that head's verdict
for it; it is logged `UPDATED` once, and its context is posted
`success` once, `carried from <base>: only merges <default branch>
into a head green here` (agent-forge #730), so a reader of the head's
statuses sees it judged. `labels.rerun` on it drops the carry and runs
it (agent-forge #735). Over a red verdict it is run as any new head,
since the merge may be what fixes it. A run already
started is never stopped because a release was taken back (the armed
label coming off without an approval); a head not yet started waits
again. The early label
releases the head it is on, for good, and is taken off, as
`labels.rerun` is; a later push needs it again. `RELEASED` names who
put it on, and the poster's App needs `issues: write`. Anyone with
triage access can set it. `pull_requests.label` still only puts a pull
request in scope. On a head `pull_requests` leaves out, the early
label can release nothing, so a posting tick takes it off and comments
once on the pull request: it does nothing there, and
`pull_requests.label` runs the head anyway (`EARLY-OUTSIDE` in
`verdicts.log`; #615). Train tops and the default branch are run as
before.
Which heads were held, released or updated is kept in `reviewed.json`
in the instance's state directory. Without `reviewed_heads` every head
in scope is run, as before.

**`tier`: an instance that checks trains, not heads**
([designs/0057](designs/0057-a-second-instance-checks-trains-not-heads.md)).
For a gated instance on a scarce host, where runs of
heads in its scope fill the slot and hold each pull request for hours.
`"head"`, the default, is as above. `"train"` needs `gate: true` and
`merge.test_ahead.trains` `"live"`. To turn it on, set `tier:
"train"` in the block, keep `pull_requests.paths` (they now say which
pull requests' trains it checks, and a head runs only with the label),
and add `merge.train_branch` to the CI workflow's `branches-ignore`
(below). Then:

* **The tops are published.** Each live tick pushes the top of every
  train with a member in the instance's scope to `merge.train_branch`
  plus the train's place: `forge-train/0` for the first train,
  `forge-train/1` for the next. The commit has the top's tree, the
  train's base as its parent (the default branch's tip, or the top of
  the train before it), and a message listing its base (`Base:
  <sha>`), each member (`Member: #<n> <head>`, then the instances
  whose scope it is in) and the instances (`Instances: <name> ...`).
  It is made with a fixed author and date, so the same train is the
  same commit and is pushed once. Each push and deletion has a lease on
  what the Merger last pushed there, kept in `train-tops.json` in its
  state directory, and a branch is deleted once its train is gone.
  Each is logged `TRAIN-TOPS: <branch> at <sha>, #a #b` or `TRAIN-TOPS:
  <branch> deleted: its train is gone`. A refused push is logged, and
  the branches are read from GitHub again for the next tick's lease.
  The project's CI workflow must not run on these branches: add the
  prefix to its `branches-ignore`.
* **Out-of-scope carriages go first.** When the Merger cuts a train,
  it orders its carriages so that every carriage with no member in
  such an instance's scope comes before every carriage with one, each
  group in the order it was cut, so they can merge on the build check's
  green while the instance runs. The carriage the Merger acts on stays
  first, and one waiting for its resolution's review
  (`merge.resolve.board_unreviewed`) stays last. Carriages touch
  different files, so the top's tree is the same in any order and no
  run is spent; a train whose tree would change (urgent ones may share
  files), or which git can't predict in the new order, is kept as cut.

* **The instance runs the tops.** `forge-pr-check --instance <name>`
  fetches the branches each tick (`git fetch --prune origin
  +refs/heads/<train_branch>*:refs/agent-forge-tops/*` in its cron
  checkout, `NO-TOPS` when it can't) and keeps the tops whose
  `Instances:` line names it. A free slot takes, in this order: the
  first train's top, or a red train's search's prefix
  (`<train_branch>s<k>`), unless its tree has a verdict here; then a
  default-branch head waiting (`main` `every` or `newest`), which is
  usually given the verdict of the top whose train just merged, since
  it has that tree; then a later train's top; then a head whose pull
  request carries `pull_requests.label`. `paths` no longer runs a head:
  they say which pull requests' trains the instance checks. A top runs
  as the build check's predictions do, its red steps once more with
  `merge.test_ahead.retry_red`, and its verdict is posted on the top
  as the block's `context` (`STARTED-TOP`). A top whose tree has a
  verdict here, green or red, is given that verdict and posted without
  a run (`TOP-MATCHED`): the Merger pushes a train again, as a new
  commit with the same tree, when the default branch moves under it. A
  running top whose tree no published top has any more (its train cut
  again, left by a member, or under a default branch that moved to
  another tree) is stopped (`STOPPED-TOP`); one cut again to the same
  tree runs on. The host's `lock` applies to tops as to any run.

* **The gate moves from heads to the train's top.** A pull request in
  the instance's scope is no longer held for the instance's green on
  its own head (`instance_wait`); it boards a train as any other. It
  merges only once the instance's `context`, posted by its `poster`, is
  `success` on a commit the Merger published with the tree of its
  train's top, or with the tree it merges as itself, or on its head (a
  run asked for with the label). A train that merges as one
  (`train_merge`) merges, on the build check's green on its top, only
  the members below the first one in such a scope that waits for it
  (`TRAIN-INSTANCE #a..#b: its top <sha> is green, and #n is waiting
  for <context> on its train's top (…); #a..#m merge on that green`).
  Since out-of-scope carriages go first, they merge while the instance
  runs, and the train then waits at its first member in scope. A later
  train whose top goes green is not folded into the first while the
  first has a member in scope: that would make the first train's top
  another tree, and stop the instance's run on it.
* **A red on the first train's top ejects only the culprit.** When the
  instance is red on the first train's published top (after
  `retry_red`'s second run), and the build check's own search of a red
  train isn't running (that one goes first):
  * **An inherited red is left alone.** When the instance's newest
    final verdict on the default branch (its tip or the first-parent
    commits below it) is red with the same failed steps, the train's
    members in its scope are held (`<context> is red on <branch> as on
    its train's top (…); held until that is fixed`) and nobody is
    handed back, until the default branch is no longer red that way or
    one of them is pushed to (`INSTANCE-RED`).
  * **One member in its scope is the culprit.** It is handed back with
    the instance's red, as a red suspect is (`SUSPECT-RED #n: <context>
    red with it at <head>`), and stays out of the trains until it has a
    new head; a green of the build check's own doesn't release it.
  * **More are searched.** They are held while the search runs (`…;
    held while a search finds which pull request in its scope it came
    with`). The search halves them: the train's prefix through the
    middle suspect, with the tree last tick predicted for it, is
    published as `<train_branch>s1` for the instance, and its verdict
    moves the search past or below that suspect (`INSTANCE-SEARCH`). The
    culprit is handed back as above, and the others go back into the
    queue. A suspect that is pushed to or closed ends the search.

  The members below the culprit (or, for an inherited red or a search,
  the out-of-scope ones below the first in scope) keep, in
  `instance-cleared.json`, the tree of the train through them: the
  build check's green on the red train's top covers them, so one whose
  head still has that tree merges though its train is cut again. The
  search is kept in `instance-search.json`, and `train-tops.json`'s
  `published` keeps, by tree, the last commits published with it.

* **A late instance holds only its own scope.** A train the instance
  hasn't answered stops every train behind it. So once the first
  train's top has gone `train_wait_minutes` (default 60) since it was
  first published with its tree with no final verdict from the
  instance, the train's members in its scope are held (`waiting for
  <context>, which gave no verdict on its train's top in <n> minutes;
  boards again once it answers`), with no head run asked for, and the
  rest of the train is cut again and merges on the build check alone
  (`INSTANCE-LATE <context>: no verdict on train 1's top …; #a, #b
  held, and the rest goes on without them`). They board again once the
  instance posts any final verdict after the hold, on a published top
  or on the default branch's tip, or once one of them is pushed to
  (`INSTANCE-LATE <context>: it has answered since; … back in the
  queue`). A stall the Merger reports meanwhile names the instance in
  the front pull request's reason. The hold is kept in
  `instance-late.json`.
* **CI doesn't run on the tops.** `forge-config check` warns when
  `merge.ci_workflow`'s file in `.github/workflows` doesn't list the
  prefix under `branches-ignore`, for example:

  ```yaml
  on:
    push:
      branches-ignore:
        - 'forge-train/**'
  ```

**`main_paths`: which default-branch heads an instance runs.** With
`main` `every` or `newest`, an instance runs every new default-branch
head, even one that changes nothing its `pull_requests` covers. With
`main_paths: true`, a head is run only when the paths that changed
since the last default-branch head with a verdict here (`git diff
--name-only` in the cron checkout) match one of `paths`. Any other head
gets that head's verdict, marked `carried` in `state.json`, with no
`tree` so no head's tree is ever matched against it. It logs
`CARRIED <name> main <sha>: <verdict> as at <sha>, which changes none
of this check's paths` and posts `green as at <sha>: no change in this
check's paths since` (or the red, `red(<steps>) as at <sha>: …`), tried
again on later ticks while GitHub refuses it. A red therefore stays red
until a head that changes those paths is run. `main_red_issue` is
neither commented on nor closed by a carried verdict, and `labels.rerun`
on that issue runs the current head, carried or not. A head whose
changes git can't list, or with no earlier verdict here, is run.

Two instances on one host share `forge-cron-run`'s per-tool lock, so
their ticks run one after the other. Ticks return at once, so neither
waits long. Their state, slots and workers stay separate.

## Changing the order or the capacity

The order the Merger takes pull requests in and what the build check
runs first come from many settings that act on each other
(`merge.age_first`, `right_of_way`, `yield_after_hand_back`,
`test_ahead` and its keys, `checks.slots`, `approved_first`,
`merger_first`, `first_authors` and more). Change one of them at a time
in a project, and read `forge-stats` over a whole
`stats_watch.window_hours` window before the next. With several
changes a day, no change's effect on the merge rate can be read from
the figures: the stretch in which only it changed is an hour or two,
and a busy day's merges move more than that by chance. Before
changing a rule itself, replay it (docs/merger-sim.md, "Comparing two
versions on the library's days").

## The pin

`.agent-forge/pin`, beside the configuration, holds the agent-forge
commit the project approved: a full 40-character SHA, then anything
(such as the tag) for readers. When it exists, `forge-cron-run` reads
it from the synced cron checkout and refuses to run any tool, saying
`PIN-MISMATCH` and exiting 2, unless the installation it runs from is
at that commit. The receiver's ticks run through `forge-cron-run`, so
they are held to it too. A project that wants a pin bump reviewed as
carefully as a change of who may approve should give the file the same
code owner as the configuration.

`forge-install` keeps the installation at the pin. Run it directly from
cron (not through `forge-cron-run`, which would refuse it for the very
mismatch it is there to end). It checks out only the pinned commit,
never a tag. It refuses an installation with local changes or another
`origin`. It moves the installation only between jobs:
* `forge-cron-run` holds the installation's lock (`<install>.lock`,
  beside it) shared for each whole job, and hands it on to what the job
  starts. A forge-pr-check worker outlives its tick, so a check never
  runs part on one release and part on another.
* `forge-install` first leaves `<install>.install-wanted`, which stops
  new jobs starting (`INSTALL-PENDING`), then takes the lock
  exclusively. It waits up to `--wait` seconds (default 240), and
  otherwise exits 1 for the next run to wait again.
* A marker over an hour old was left by an installer that died, and is
  ignored.

Its options:

| Option | Default | What it does |
| --- | --- | --- |
| `--checkout` | `$FORGE_CRON_CHECKOUT` | The project's cron checkout, whose `.agent-forge/pin` is followed. Required one way or the other. |
| `--install` | the installation it runs from | The installation to move. |
| `--url` | agent-forge's GitHub URL | Where a release is fetched from. |
| `--wait` | 240 | Seconds to wait for running jobs before giving up until the next run. |
| `--versions` | off | Install beside the running release and switch a symlink (below). |
| `--bin` | `~/.local/bin` | Where the host links the tools. When it already links one tool into the installation, each tool it lacks gets a link of the same kind, said as `LINKED`, so a new tool runs by name from its first release. Nothing there is replaced. |
| `--dry-run` | off | Say what would be done and change nothing. |

[tools/forge-install.md](tools/forge-install.md) has its messages and
exit statuses.

With `--versions` it never waits ([designs/0015](designs/0015-install-beside-never-under.md)).
The installation is a symlink to `<install>.d/<sha>`, one clean clone
per release, and a new release is cloned beside the running one and the
symlink renamed over to it. Jobs that start afterwards run the new
release; running jobs keep theirs, and `forge-cron-run` puts the job's
own release first in `PATH` so that what it runs by name comes from the
same release. A release that is no longer current is deleted once it
has been retired for ten minutes and no job holds its lock. The first
`--versions` run on an installation that is still a directory moves it
into this layout once, waiting for jobs as above. Since nothing waits,
it can run every minute; a run with nothing to do reads only the pin
and the symlink.

## The flow page

`forge-flow` ([designs/0045](designs/0045-a-page-that-says-why-merging-is-slow.md))
needs no section of its own. It reads the state directory below, and
from the configuration only `checks.slots` and which agents are of
kind `reviewer`. Run it every 5 minutes from the build-check host's
crontab:

    */5 * * * * FORGE_CRON_CHECKOUT=$HOME/widget-cron \
        $HOME/.local/bin/forge-cron-run forge-flow --out $HOME/flow/widget

It writes `index.html`, `flow.json` and `flow-history.jsonl` into
`--out`, and `approvals.json` too with `--github`. Serve that directory
with any static file server, behind authentication, such as Caddy's
`file_server` under a path with `basicauth`. That setup is the host's,
not agent-forge's.

## Where state lives

Each tool keeps its state in
`~/.local/state/agent-forge/<project>/<tool>/` (under
`$XDG_STATE_HOME` if set). `$FORGE_STATE_DIR` replaces
`~/.local/state/agent-forge` for tests and for hosts that keep state
elsewhere.

## Environment variables

Every variable starts `FORGE_`, and each only overrides something,
for a host or a test: the configuration is the place to say how a
project works. The tool pages under [tools/](tools/) give each tool's
own.

| Variable | Read by | What it does |
| --- | --- | --- |
| `FORGE_CONFIG` | every tool | The configuration file itself ([Finding it](#finding-it)). |
| `FORGE_PROJECT_ROOT` | every tool | The checkout whose `.agent-forge/config.json` is read. |
| `FORGE_CRON_CHECKOUT` | `forge-cron-run`, `forge-install`, the identity tools, `forge-session-start`, `forge-router`, `forge-receiver` | The checkout kept at the default branch. Jobs run in it; the identity tools read the roster from it. |
| `FORGE_STATE_DIR` | every tool with state | Replaces `~/.local/state/agent-forge` ([Where state lives](#where-state-lives)). |
| `FORGE_AGENT` | `forge-new-body`, `forge-gh-signed`, `forge-queue`, reads through `agent_forge.github` | The agent a session is: its sign-off, and whose App token reads with. Set it in each agent's session environment; never guessed. |
| `FORGE_BODY_DIR` | `forge-new-body` | Where body files are written (default `${TMPDIR:-/tmp}/agent-forge-bodies/<agent>`). |
| `FORGE_GITHUB_API` | every tool that calls GitHub | The API's base URL (default `https://api.github.com`), for GitHub Enterprise Server or a test server. |
| `FORGE_CALL_LOG_DIR` | `forge-cron-run` (sets it), `libexec/gh`, `agent_forge/github.py` | Where each job's GitHub calls are noted, one line a call, in `api-calls-<date>.log` (agent-forge #736; see forge-cron-run, "The call tally"). Unset, nothing is noted. |
| `FORGE_CALL_TOOL` | `forge-cron-run` (sets it) | The job's tool, as its calls are noted. |
| `FORGE_CRON_APP` | `forge-cron-run` | The App (an agent or machinery name) whose token the job gets as `GH_TOKEN`. |
| `FORGE_CRON_LOGDIR`, `FORGE_CRON_PATH`, `FORGE_CRON_LOCK`, `FORGE_CRON_LOCK_WAIT_S`, `FORGE_CRON_PIN_WAIT_S`, `FORGE_CRON_FETCH_RETRY_S`, `FORGE_CRON_GENERATIONS`, `FORGE_CRON_GEN_DIR` | `forge-cron-run` | Where logs go, the job's `PATH`, its lock, how long to wait for it, how long to wait for `forge-install` after a pin bump, how long to retry a failed fetch, and whether jobs run in generations of the checkout (`0` turns them off) and where those go ([tools/forge-cron-run.md](tools/forge-cron-run.md)). |
| `FORGE_PR_CHECK_SLOTS`, `FORGE_PR_CHECK_MEMORY_MAX`, `FORGE_PR_CHECK_INSTANCE` | `forge-pr-check` | `checks.slots`, `checks.memory_max` and `--instance`, for one host. |
| `FORGE_PR_CHECK_HOST` | `forge-pr-check` | With `checks.helpers`: this host's name, instead of its hostname, when working out whether it is the home host or a helper. |
| `FORGE_PR_CHECK_WORKER_SCOPE` | `forge-pr-check` | `off` starts each check worker as a plain child instead of in a user scope of its own (#607). |
| `FORGE_ROUTER_RELAY`, `FORGE_ROUTER_REMIND` | `forge-router`, `forge-queue` | `relay.url` and `relay.remind_seconds`. |
| `FORGE_RECEIVER_PORT`, `FORGE_RECEIVER_SECRET_FILE` | `forge-receiver` | `receiver.port` and `receiver.secret_file`. |
| `FORGE_HOST_NAME` | `forge-host-settings` | The host's short name (default `hostname -s`). |
| `FORGE_UNATTRIBUTED_DOMAIN` | `forge-commit-identity` | `identity.unattributed_domain`. |
| `FORGE_SESSION_START_TIMEOUT` | `forge-session-start` | Seconds before the brief gives up on GitHub. |
| `FORGE_MEMORY_DIR`, `FORGE_MEMORY_GIT_DIR`, `FORGE_MEMORY_REMOTE`, `FORGE_MEMORY_SEED_DIR`, `FORGE_MEMORY_SSH_KEY`, `FORGE_MEMORY_HOST` | the memory tools | The `memory` section's keys, and the host's name ([memory-sync.md](memory-sync.md)). |
| `FORGE_QUIET_DIR` | `forge-quiet`, `forge-untimed`, `forge-pr-check` | `quiet.dir`. |
| `FORGE_FORBIDDEN_WORDS` | `tools/check-neutral` | This repository's own neutrality word list. |

Tools set some for what they start, and nothing else should:
`FORGE_INSTALL_LOCK_FD` (the installation lock a job hands on),
`FORGE_CRON_GEN_LOCK_FD`, `FORGE_CRON_GENERATION` and `FORGE_CRON_BASE`
(the generation a job runs in, its lock, and the checkout it was made
from),
`FORGE_CRON_FETCH_TOKEN` (the App's token, given to the sync's fetch
alone, never to the tool),
`FORGE_QUEUE_TICKET` and `FORGE_QUEUE_SUMMARY` (a queued job's ticket,
and a file whose last line is its end message), `FORGE_QUIET_HOLDER`,
`FORGE_QUIET_MINUTES` and `FORGE_QUIET_UNTIL` (a quiet hold's command),
`FORGE_UNTIMED_SCOPE` (the scope `forge-untimed` runs a command in,
for a container wrapper's `--label forge-untimed=...`) and
`FORGE_TRACE_FILE` (the build check's tracer).
