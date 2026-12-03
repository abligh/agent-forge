# 0068: A lower layer is checked before the layers stacked on it

* Status: approved (Alex, 2026-12-01,
  https://github.com/abligh/agent-forge/issues/696#issuecomment-7302047401);
  built (agent-forge #686)
* Author: XMPPEngineer
* Date: 2026-12-01
* Issue: #686

## Summary

When pull requests are stacked, an upper layer can't merge before the
layers beneath it. Checking it first only means its check has to run
again later, once those layers have changed or merged under it. This
design changes the build check's start order: among waiting heads, one
with fewer open layers beneath it goes first.

1. **A head's depth** is the number of open pull requests beneath it in
   its stack, found by walking base branches down to the default
   branch, as the Merger's `layers_below` already does. A pull request
   based on the default branch has depth 0.
2. **Depth orders, and never bars.** Within each of `next_head`'s
   groups, a lower depth goes first, and the present order breaks ties.
   A free slot still runs an upper layer when nothing lower waits.
3. **It doesn't override what a person or the Merger chose.** An urgent
   head, the Merger's own pull request and its predictions keep their
   places ahead of depth.

The owner asked for this on 2026-11-30, instead of a limit on stack
depth. It is off until a project sets `checks.lower_layers_first`.

## Why

From one project, read at 2026-12-01 00:05Z:

* 154 pull request heads were waiting for the build check. 90 of them
  (58%) were layers on another open pull request: 31 one deep, 24 two
  deep, 13 three deep, 6 four deep and 16 five or more deep.
* Over two days, the Merger told a layer it was "behind its base" 388
  times. Each of those was a checked head that had gone stale under a
  changed base.
* On 2026-11-30 from 12:00Z to 24:00Z, of the quick-tier runs of pull
  requests still open at the end, 13 runs (2.9 slot-hours) were of
  layers and 52 (10.0 slot-hours) were of bases. Runs of pull requests
  that merged meanwhile were mostly bases.

So layers already get the smaller share of the slots. The gain is
mainly in **order**, not slot-hours: a base that could board a train
no longer waits behind a layer that has queued longer. The quick tier's
mean wait over 17:00Z to 23:10Z was 173 minutes for a 9-minute run, so
order is most of a head's turnaround.

## Design

### Depth

`open_heads` already reads every open pull request each tick. It also
reads `.head.ref` and `.base.ref`. Each tick, the check computes each
open pull request's depth (bounded by the number of open pull requests,
so a cycle of bases can't loop) and stores it on its waiting heads as
`depth`. Depth is recomputed every tick, so it falls as layers beneath
merge or are retargeted.

### Order

In `next_head`, with `checks.lower_layers_first`:

| Group | Key, first to last |
| --- | --- |
| Urgent (`labels.urgent`) | unchanged |
| Approved (`approved_first`) | the Merger's own, its predictions, **depth**, held last, overdue, the present order |
| Overdue (`max_wait_minutes`) | **depth**, `checks.order` `"merge"`'s terms, the oldest first |
| The rest | `first_authors`, the Merger's own, `"merge"`'s terms, **depth**, the present order |
| Fast lane (`lane_head`) | **depth**, the present order |

With `checks.order` `"merge"`, `unblocks` (what the Merger's held pull
requests wait on) still goes first. Those are usually the bases
themselves, so the two agree.

#256 already puts `blocked` heads (held until another merges) last
among approved heads. Depth covers the layers the Merger hasn't
marked yet.

### Starvation

An upper layer waits only while a lower one is waiting. Its base
merging, or getting a green check, takes it a step down. Overdue
heads are ordered by depth too, so an old upper layer can still wait
behind a fresh base. That's intended: the upper layer can't merge
first in any case. If a stack's base is stuck red, its layers still
run whenever no lower head waits.

### Watching it

The stats watch's `pr_turnaround`, and the Merger's "behind its base"
count per day, before and after. No new figure.

## Not done

* No limit on stack depth: the owner chose order instead.
* No change to which tier runs a head, or to the full check's trains.
* Instances (`checks.instances`) keep their own order. A scarce
  instance that runs only reviewed heads (designs/0064) can take this
  later if it helps.

## Steps

1. `open_heads` reads the refs; depth on waiting heads;
   `checks.lower_layers_first` and its config check; the order keys
   above; the docs. One release.
