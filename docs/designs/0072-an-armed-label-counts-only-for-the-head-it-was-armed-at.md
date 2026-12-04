# 0072: An armed label counts only for the head it was armed at

* Status: approved (Alex Bligh, 2026-12-04, https://github.com/ashfield-common/agent-forge/issues/762#issuecomment-7418922558)
* Author: XMPPEngineer
* Date: 2026-12-04
* Issue: #732

## Summary

`labels.armed` names no commit. A reviewer reads head A and arms it.
If the author pushes B while that is happening, and a `forge-pr-check`
tick sees B before the label goes on, the label counts for B: B is
ordered as approved and, under `reviewed_heads` (designs/0064),
released, though nobody read it.

This design binds an arm to its head. `forge-arm` posts one
`Not-a-review` comment naming the head it armed. `forge-pr-check`
counts the label only for a head that such a comment names, written
by the same reviewer agent that put the label on. A head nobody named
is never armed, however the label's timing falls.

## Evidence

- **The race is real, if narrow.** Since #665 (PR #731), a label
  counts only if it went on after the build check first saw the head,
  so a label left on from an earlier head no longer counts. Since #733,
  `forge-arm` reads the head before and after it labels, and takes the
  label off if the head moved.
- **The window left:** a push that lands between `forge-arm`'s first
  read and its label POST, and is seen by a `forge-pr-check` tick, and
  then a second tick that falls in the seconds between the POST and
  `forge-arm`'s DELETE. That tick orders B as approved and releases it.
  A release is never taken back from a run already started (designs/0064).
- **A label put on by hand has no check at all.** Anyone with a
  reviewer App's token can label after a push and release the new head.
  Nothing records which head they read.
- **Timing can't close it.** Every timing rule compares two clocks
  (when the label went on, when a head was first seen). A push between
  a reviewer's read and the label always produces a head that arrived
  before the label. Only a record naming the head can tell the two
  apart.

## Options

### (a) A commit status on the armed head

`forge-arm` posts a status `armed/<reviewer>` on the sha it armed.
GitHub ties a status to its commit, so a push makes a head with no such
status, and `forge-pr-check` reads the creator from the status.

- **Cost: `statuses: write` on every reviewer App.** That permission
  lets the App post *any* context on *any* commit, including the build
  check's own (`checks.context`). A reviewer App could then mark a head
  green that no check ran. That widens what a reviewer can do far
  more than #732 narrows it, and each App's permission change is the
  owner's to make, per App and per installation.
- It also puts one more context in every pull request's checks list,
  which authors read as a check.

### (b) A comment naming the armed head (recommended)

`forge-arm` posts a comment on the pull request:

```
Not-a-review. Armed at 0123abcd…(full sha): approval follows when the checks are green.
```

`forge-pr-check` counts the label for head H only if a comment by a
reviewer agent names H in full on an `Armed at <sha>` line, and the
label's last `labeled` event is by that same login.

- **No new permission.** Reviewer Apps already comment and label on
  pull requests (they approve).
- **GitHub vouches for the author.** Only the reviewer's App can write
  a comment under its login; an author can't write one, and editing it
  needs that App, too.
- **`Not-a-review` keeps the Merger's rules as they are.** A
  `Not-a-review` comment is neither speech after an approval
  (`said_since`) nor a review that wakes anyone (`agent_forge.markers`).
- **The sha is the reviewer's own word.** `forge-arm` writes the sha
  it was given and checked against the head, never one it read
  afterwards.

## Design (option b)

### forge-arm

1. **Arming** checks the head as now, then posts the `Armed at <sha>`
   comment, then the label (off and on, as now), then reads the head
   again as now. The comment goes first, so a label is never on
   without its record.
2. **The second read** finding a new head takes the label off as now.
   The comment stays: it names A, and a later head can't use it.
3. **A tick** (`--tick`) that puts a missing label back (RELABELLED)
   posts the comment first if the pull request has none naming the
   record's sha, so records armed before the upgrade get bound on
   their next tick.
4. **One comment per arm.** Arming the same head again doesn't post a
   second comment if one by this login already names it.

### forge-pr-check

1. `fresh_armed` keeps every rule it has (#665 timing, #740, the
   reviewer-or-owner check, `ARMED-NOT-REVIEWER`). For a reviewer
   agent's label it also reads the pull request's comments (once per
   head; the answer is cached in `armed.json` like the label's) and
   requires a comment by **the login that put the label on** with an
   `Armed at <H>` line for this head H, in prose (`markers.prose`, so a
   quoted example never counts).
2. **No such comment:** the label doesn't count for H, logged once
   `ARMED-UNBOUND #<pr> <sha>: <label> put on by <login>, who named no
   armed head here; not counted`. It is asked again after
   APPROVED_FRESH, like a stale one, since the comment may still be on
   its way.
3. **The owner's label** orders a head as now and releases nothing
   (#578), so it needs no comment. A label by hand from anyone else
   isn't counted, as now.
4. The parsing goes in `agent_forge.markers` (`armed_shas(text)`), so
   that `forge-arm` and `forge-pr-check` read one format.

### What's left

- **A reviewer that names the wrong sha** arms what it named. That is
  its own word, and the tool posts only the sha it checked was the head.
- **A reviewer's App token used by someone else** can arm any head, as
  it can approve any head today. Keys are each agent's own.

### Migration

The change ships in one release. Both tools come from the same pin,
so a project upgrades `forge-arm` and `forge-pr-check` together.

- **Heads armed before the upgrade** carry the label but no comment.
  They stop counting until their reviewer's next `forge-arm --tick`
  posts the comment, which is within a tick on any agent running the
  waiter.
- **A head already released** (in `reviewed.json`) stays released.
  designs/0064 never takes a release back.
- **No config key.** It's a fix to a rule that didn't do what it said,
  not a new behaviour, so there is no switch to turn it off.

### Tests

- `forge-arm`: the comment is posted before the label, and only once
  per head. A tick posts a missing comment. The comment names the
  given sha even when the second read finds a new head.
- `forge-pr-check`:
  - the #732 race: label on after B was first seen, comment names A,
    so B isn't released or ordered;
  - a comment naming B counts;
  - a comment by another reviewer than the labeller doesn't count;
  - a quoted `Armed at` in a code block doesn't count;
  - the owner's label still orders without a comment;
  - `ARMED-UNBOUND` is logged once per head.
- `markers`: `armed_shas` takes full shas only, in prose only.
- The tests fail against main's code (the race test releases B there).

### Docs

- `docs/config.md`: `labels.armed` and `reviewed_heads` say a label
  counts only with its reviewer's `Armed at <sha>` comment.
- `bin/forge-arm`'s docstring: the comment, and why it comes first.
- `agent_forge/markers.py`'s docstring: the new marker line.
- The reviewer prompts that tell an agent to label by hand say to use
  `forge-arm`, or to post the comment themselves first.
