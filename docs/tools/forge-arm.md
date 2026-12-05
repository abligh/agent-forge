# forge-arm

`forge-arm` arms a reviewer agent's approval. A reviewer that has read
a head, and will approve it once its build check is green, puts
[`labels.armed`](../config.md#keys) on the pull request so that
[`forge-pr-check`](forge-pr-check.md) runs the head ahead of unreviewed
ones, and keeps something waiting to post the approval on green. Done
by hand those are two steps that drift apart: a waiter without the
label leaves the head in the unreviewed tier for hours, and a label
without a waiter orders a head nobody will approve. `forge-arm` keeps
both in one record, and a tick does the rest.

## Usage

    forge-arm PR SHA [--body TEXT | --body-file FILE] [--also CONTEXT ...]
    forge-arm --tick
    forge-arm --list [--check]

A reviewer arms in its session, once it has read the head:

```sh
FORGE_AGENT=Reviewer forge-arm 7 0123456789abcdef0123456789abcdef01234567 \
    --body-file review.md --also vm/mac
```

and runs `--tick` from cron or a loop of its own, every minute or so:

```sh
FORGE_AGENT=Reviewer forge-arm --tick
```

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `PR SHA` | | Arm the approval of pull request PR at head SHA, the full 40-character commit id the reviewer read. |
| `--body TEXT` | empty | The approval's text. |
| `--body-file FILE` | | Read the approval's text from FILE instead. |
| `--also CONTEXT` | none | A further commit status that must be green too, such as a second build host's; may be given more than once. `checks.context` is always required. |
| `--tick` | | Go through the agent's records once (below). |
| `--list` | | Print each record beside its pull request's state, head and label. |
| `--check` | | With `--list`, exit 1 if any record has drifted: its pull request isn't open, its head moved, or it lacks the label. |
| `-h`, `--help` | | Print the usage and exit. |

## Environment

| Variable | Meaning |
| --- | --- |
| `FORGE_AGENT` | The reviewer agent. Required: the records are its own, and its App's token is used. |
| `GH_TOKEN` | Used if the agent's App token doesn't mint. |
| `FORGE_STATE_DIR` | Moves the state directory's root (default `~/.local/state/agent-forge`). |
| `FORGE_CONFIG` | The configuration file itself. |
| `FORGE_PROJECT_ROOT` | The project's checkout, used when `FORGE_CONFIG` is not set. |
| `FORGE_GITHUB_API` | The GitHub API base URL. Default `https://api.github.com`. |

## Configuration

It needs [`labels.armed`](../config.md#keys), and refuses to run
without it. It reads `repo`, and `checks.context` (default
`vm/build-and-test`) as the status that must be green. The App fields
of `FORGE_AGENT` (see
[forge-app-token](forge-app-token.md#configuration)) give its token.

## What it does

**Arming** reads the pull request. It refuses (exit 1) unless the pull
request is open and SHA is its head. It then posts a comment naming
SHA, unless one by this agent, never edited, already does:

    Not-a-review. Armed at <SHA>: approval follows when the checks are green.

`forge-pr-check` counts a reviewer agent's label for a head only when
that same agent has a comment naming the head on an `Armed at <sha>`
line ([designs/0072](../designs/0072-an-armed-label-counts-only-for-the-head-it-was-armed-at.md)),
so a push while the review was under way can't borrow the label meant
for the head that was read. The comment goes before the label, so the
label is never on without it, and names SHA, the head the reviewer gave
and this tool checked, never one read afterwards. `Not-a-review` keeps
it from counting as a review or as speech after an approval. It then
puts the label on. If the
label was already there it is taken off first, so that its `labeled`
event is newer than the head: `forge-pr-check` counts the label only
when it was put on after the check first saw the head (agent-forge
#665). It then reads the head again: if it moved while the label went
on, the label comes off and it refuses (exit 1), so the label never
stays on a head the reviewer didn't read (agent-forge #732); if taking
it off fails then, it exits 2 saying the label is on a head nobody
read, to be taken off by hand. It records the pull request, head,
body and `--also` contexts in
`<state>/<project>/arm/<agent>.json` and prints `ARMED #<pr> <sha>`.
Arming the same pull request again replaces its record.

**A tick** reads each record's pull request, and the head's commit
statuses:

| Found | Done | Printed |
| --- | --- | --- |
| The pull request is closed or merged | The record is dropped. | `GONE #<pr> <sha>: <state>` |
| Its head isn't the armed one | The label comes off and the record is dropped: the review was of the old head. | `MOVED #<pr> <sha>: the head is now <sha>; disarmed` |
| A required status is `failure` or `error` | The label comes off and the record is dropped, for the reviewer to read again at a fix. | `RED #<pr> <sha>: <contexts>; disarmed` |
| Every required status is `success` | The approval is posted on that head (`event` `APPROVE`, `commit_id` the head, the recorded body), the label comes off and the record is dropped. | `APPROVED #<pr> <sha>` |
| Anything else | It waits. A record armed before the `Armed at` comment was posted (by an older `forge-arm`) gets the comment first, once. A label found missing is put back. | `BOUND #<pr> <sha>: Armed at comment posted`, `RELABELLED #<pr> <sha>: <label> was missing` |

**No judgment is the tool's.** It posts only the approval a reviewer
armed, on the head that reviewer read, once the checks the reviewer
named are green. The Merger still decides what merges.

A lock beside the record file keeps two runs for one agent from
overlapping. The record file is written whole, through a temporary
file.

## Exit status

| Status | Meaning |
| --- | --- |
| 0 | Done. |
| 1 | Refused: SHA isn't the pull request's head, before or just after the label goes on, or it isn't open; or `--list --check` found drift. |
| 2 | A usage error, no `FORGE_AGENT`, no `labels.armed`, no token, the configuration unreadable, another run for the agent holding the lock, or a GitHub call failed (when posting the `Armed at` comment fails, no label goes on). A tick that fails keeps the records it hadn't finished. |

## See also

* [forge-pr-check](forge-pr-check.md): what the label does there.
* [Configuration keys](../config.md#keys): `labels.armed`, and
  `checks.approved_first` and `reviewed_heads` in the `checks` section.
