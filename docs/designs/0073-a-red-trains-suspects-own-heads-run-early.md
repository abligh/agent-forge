# 0073: A red train's suspects' own heads run early

* Status: proposed
* Author: AgentForgeEngineer
* Date: 2026-12-04
* Issue: #759

## Summary

When a train goes red, the Merger searches its suspects by their
prefixes, and since #596 it hands back at once a suspect whose own head
the build check has found red. Nothing asks the build check to run a
suspect's own head, though. So #596 has nothing to read until the
search's own prefixes reach that suspect.

With `merge.test_ahead.suspects_own_first` (default `false`, so nothing
changes until a project sets it), `forge-pr-check` runs each suspect's
own head early, while the search runs:

1. **Which heads:** each suspect in the Merger's `suspects.json`, at the
   head the search holds, that has no verdict of its own here. That is
   a head with no verdict, or one only `covered` by a batch (a cover is
   no run of its own, and the Merger's `head_red` doesn't read it).
2. **Where in the queue:** first among approved heads, right after the
   Merger's own pull request's head and before the Merger's other
   predictions. It takes an ordinary head's slot. It stops nothing,
   pre-empts nothing, and takes no slot `train_slots` keeps for the
   predictions.
3. **What it posts:** nothing until its verdict. A covered head already
   shows green and keeps showing it until its own verdict lands, which
   then replaces the cover, red or green. A head with no verdict posts
   pending as any queued head does.
4. **What it decides:** nothing new. A red verdict is what #596's
   `own_red_suspect` already acts on (with `rerun_red_suspect`'s one run
   again first, #684), and a green one changes nothing: the search
   still decides.

## Evidence

- **One project, one train (12-04).** The train's top was red on `vet`
  in 58 s. The search pinned the suspect behind its prefix, whose own
  run was a 38-minute full run. The suspect's own head first ran 66
  minutes after the train went red, was red on the same step, and was
  handed back a minute later. For about an hour the queue merged almost
  nothing.
- **No setting does this today** (from main at a29e53b). A suspect's own
  head is an ordinary waiting head. Under `checks.approved_first` it
  sorts behind the Merger's own pull request and with the other
  predictions, the search's cut points take the spare slots, and
  `train_slots` keeps its slots from it. A covered head isn't waiting
  at all.
- **Nothing holds such runs back on purpose.** No rule or design keeps
  own-head runs off during a search. `rerun_red_suspect` (#684) acts
  only on a head already found red, and `own_red_suspect` (#596) only
  reads verdicts that exist.

## Design

### forge-pr-check

1. **Reading the suspects.** Each tick, with the switch on and a
   Merger state directory (`--merger-dir`, or the project's), it reads
   `suspects.json`, as it already reads `red-suspects.json`
   (`merger_suspect_heads`). A file it can't read, or one older than
   MERGER_FRESH, gives no suspects.
2. **Queueing.** A suspect head that is open, not running, not waiting,
   and has no verdict of its own here, is queued as a new head would
   be. A `covered` verdict is moved aside into `covers` in the state,
   so the head reads as unrun. It is put back if the head stops being a
   suspect before its run starts. Logged
   `SUSPECT-OWN #<pr> <sha>: a red train's suspect, queued for its own
   run`, once per head.
3. **Ordering.** In `next_head`, among approved heads, a waiting head
   marked `suspect` goes after the Merger's own pull request's head and
   before the rest. Several go in the search's order.
4. **Posting.** A head whose cover was moved aside posts no pending.
   Its verdict is posted as usual.
5. **Tiers.** With `checks.quick`, it runs on the tier a waiting head
   runs on, and a quick red is red for `head_red`, as today. It needs
   no full run: the full rerun before a hand-back stays #684's.

### forge-merger

Nothing changes. `own_red_suspect` already reads the verdict.

### What it costs

A green own run is a slot the search didn't need: at most one per
suspect per red train, as each head is run once. I am not limiting it
to the red steps a quick run covers (`vet`, `fmt` and so on, as #759
suggests) for now. The replay table below says whether the extra runs
slow the queue. If they do, an amendment adds that limit.

### Configuration

`merge.test_ahead.suspects_own_first`, a boolean, default `false`.
It needs `merge.test_ahead` and `hand_back_red_suspect`, since without
the hand-back an early red changes nothing. `forge-config` refuses it
otherwise.

### Tests

- A covered suspect head is queued, its cover moved aside, and nothing
  is posted until its verdict.
- A suspect's own head goes before the Merger's other predictions but
  after the Merger's own pull request's head.
- A head that stops being a suspect before it starts gets its cover
  back and leaves the queue.
- A head with a verdict of its own is not queued again.
- Off by default: the queue is the same as main's.
- The Merger, end to end in the simulation: on a red train whose
  suspect's own head is red on a quick step, the hand-back comes
  before the search reaches it.

### Docs

- `docs/config.md`: the key.
- `bin/forge-pr-check`'s docstring: the queueing and its order.
- `docs/merger-sim.md`: nothing, unless the simulation needs a knob.

### Replay

The build PR carries `make replay-compare BEFORE=origin/main AFTER=.`
with the key on, per CLAUDE.md, as it changes what the build check runs
first.
