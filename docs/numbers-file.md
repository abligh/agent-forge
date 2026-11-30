# The numbers-only file

`forge-flow --numbers-out` and `forge-stats --numbers-out` each write a
second file beside their usual output (#621). It holds merge and check
figures as numbers and nothing else: no pull-request titles, branch
names, labels, comments or reasons. Any text an agent or a person wrote
stays on the project's host, so a monitoring host can collect several
projects' figures for one page. It needs only a forced-command `cat` of
this one file.

## Where

At one fixed path for each tool, under the project's state directory
(`~/.local/state/agent-forge/<project>/`, see
[config.md, Where state lives](config.md#where-state-lives)):

| Tool | Path |
| --- | --- |
| `forge-flow` | `<state dir>/flow/numbers.json` |
| `forge-stats` | `<state dir>/stats/numbers.json` |

`--numbers-out FILE` writes somewhere else instead. Without the option,
no file is written.

## The rules

A host-side reader enforces its own limits. An honest file meets all of
these:

- **Flat JSON, names to numbers.** One object. Every value is a finite
  integer or decimal: no strings, no nesting, no nulls, no booleans. A
  figure with no value (none in the window, say) is left out, not
  written as null.
- **Fixed names.** Only the names listed below. The writer refuses any
  other name, so a new figure is a code change and a change to this
  page.
- **No project name, and times as numbers.** The issue first proposed
  `project` and an ISO `generated` string. The stricter rules win: the
  path and the host the reader asked say which project it is, and
  `generated` is Unix seconds.
- **At most 64 KiB.** In practice it is a few hundred bytes.
- **A regular file with one hard link, mode 0644.** It is owned by the
  owner of the directory it is in, which is the state directory's
  owner. A process whose user differs is refused. root writes it as
  the directory's owner.
- **Written atomically.** The writer puts the file in a temporary file
  in the same directory, syncs it, then renames it over the path. A
  reader never sees half a file. A failed write leaves the old file as
  it was, and no temporary file behind. A symlink or extra hard link at
  the path is replaced, never followed or written through.

If the file can't be written, the tool says `NUMBERS: <path> not
written: <why>` and exits 1, after its usual output.

## forge-flow's names

`generated` is the time of the records read, in Unix seconds.

For each window `1h`, `6h` and `24h`, as `<figure>_<window>` (such as
`merges_1h`), with the same meanings as in `flow.json`'s `windows`:

| Figure | Meaning |
| --- | --- |
| `merges` | Pull requests merged. |
| `merges_per_hour` | The same, an hour. |
| `arrivals` | Pull requests first seen by the Merger. |
| `approvals` | Pull requests first listed as approved. |
| `runs_per_hour` | Build-check runs an hour. |
| `eligible_mean` | Mean length of the Merger's queue over its ticks. |
| `held_mean` | Mean number of held pull requests over its ticks. |
| `hand_backs_per_hour` | Hand-backs told, an hour. |

At the last Merger tick, from `flow.json`'s `now`:

| Name | Meaning |
| --- | --- |
| `now_batch` | Pull requests in the batch. |
| `now_later` | Pull requests in later carriages. |
| `now_queued` | Pull requests queued and not yet in either. |
| `now_held` | Pull requests held, of every kind. |
| `now_handed_back` | Pull requests handed back or skipped at that tick. |
| `now_overdue` | Pull requests past their wait. |
| `now_searching` | 1 while a suspect search runs, else 0. |

## forge-stats' names

For the window it was asked about:

| Name | Meaning |
| --- | --- |
| `generated` | When it ran, Unix seconds. |
| `since`, `until` | The window, Unix seconds. |
| `merges` | Pull requests merged. |
| `waiting` | Pull requests that waited in the Merger's queue. |
| `held_seconds` | Seconds the queue held work. |
| `hand_backs` | Hand-backs, every cause. |
| `queue_to_merge_median_seconds`, `queue_to_merge_p90_seconds` | Queue to merge. |
| `check_runs` | Build-check runs (red-at-once conflicts not counted). |
| `check_conflicts` | Runs red at once for a conflict. |
| `check_red` | Red runs, every kind. |
| `check_waited_median_seconds`, `check_waited_p90_seconds` | Wait for a slot. |
| `check_ran_median_seconds`, `check_ran_p90_seconds` | Run time. |
| `busy_share` | Share of slot time busy, 0 to 1. |
| `slots`, `quick_slots` | Configured slots. |
