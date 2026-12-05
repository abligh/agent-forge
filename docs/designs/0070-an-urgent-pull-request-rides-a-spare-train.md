# 0070: An urgent pull request rides a spare train

* Status: approved (Alex Bligh, 2026-12-03, https://github.com/abligh/agent-forge/issues/726#issuecomment-7371901107)
* Author: XMPPEngineer
* Date: 2026-12-03
* Issue: #708

## Summary

An urgent pull request that finds every train already cut and started
(`train_waits`: "every train is full") waits today until the first of
those trains lands. Only then is a new train cut, with it at the head,
and that train needs a whole run of its own. So an urgent fix waits for
the rest of one run and then all of another.

With `merge.test_ahead.urgent_spare` (default off), such a pull request
rides a spare train instead:

1. **A train of urgent pull requests only.** It holds the urgent
   pull requests waiting on "every train is full", their stacks
   included, in the queue's order. It is cut on the last train's top,
   so its tree contains every train ahead of it.
2. **It runs only in a slot that is free.** It is one more prediction
   after the trains, like a red search's extra cut points
   (`search_cuts`, agent-forge #454). The build check runs its top in a
   spare full slot. No running check is stopped for it, and it takes
   none of the `train_slots` kept for the trains' tops.
3. **It changes nothing ahead of it.** No train is cut again, so the
   2026-11-13 rule still holds: an urgent pull request never cuts a
   started train. The trains ahead merge as before. When the spare
   train's top is green and every train ahead has merged, it merges as
   one, like any train.
4. **It becomes an ordinary train when one lands.** When the first
   train merges, the spare train is the last train in the line. It
   keeps its run, and new trains are cut behind it as usual.

With no free slot, nothing changes: the urgent pull request heads the
next train cut, as today.

## Why

agent-forge #708 records two cases on one project, on the evening of
2026-12-02 and in the night that followed. In each, an urgent fix for a red check on the default
branch was first in the queue, approved and green, yet waited behind
two started trains of 12 and 16. The second case waited about an hour.

**Every urgent wait on "every train is full" over one project's last
week.** Counted from the Merger's tick records, 2026-11-26 04:00Z to
2026-12-03 04:20Z (13,083 ticks):

* 30 episodes, about 416 minutes in all.
* 12 of them lasted 20 minutes or more, for about 325 minutes. Those
  are the ones a spare train would shorten: their next train would
  otherwise start a full run only after they ended.
* The rest were under 12 minutes, about a typical candidate's wait. The
  median wait on "every train is full" over all 2,212 episodes of the
  week was 12 minutes (p90 32, max 78).

**Option 1 of #708 is not needed.** Six of the 30 episodes began just
after the Merger's own UPDATE of the urgent pull request. #708 asked
whether that update took it out of a train. It didn't. Tracing the
ticks of those pull requests:

* none was in a train before the update;
* the Merger updates the front of the queue while it waits, so the
  update and the wait only coincide;
* a member the Merger updates already keeps its place, by the
  amendment of 2026-11-11 ("the Merger's own pushes keep a member's
  place").

So a "reboard after the Merger's own update" rule would change nothing.

**Option 3 is built.** A STALLED line now names a train wait (PR #723),
so nobody looks at the build check for this.

## What it costs

* **One full run per episode, in a slot that was free.** Over the week
  above, 12 such runs, about 2 a day. A host whose full slots are always
  busy never runs one, so it gains nothing and loses nothing.
* **A run that may be wasted.** When a train ahead goes red, the spare
  train's tree contains it, so its run is spent, as a later train's is
  today. `stop_spent` stops it.
* **More code in the train cut.** The spare train uses the same
  prediction path as the trains: one more batch after them, restricted
  to urgent members. It needs no new state beyond a flag on that batch
  in `ahead.json` (`"spare": true`).

## Measuring it

forge-flow already records, for each merged pull request, its wait from
approval to merge. After a week with the key on, the 20-minute urgent
waits on "every train is full" are counted again from the tick records,
the same way, and set against the 12 above. Also counted: spare runs
started, and how many were spent.

## Not changed

* `trains`, `batch` and `batches` keep their meaning. The spare train
  is not counted in `batches`.
* An urgent pull request in front of the first train (a red default
  branch's fix the queue puts there) still cuts every train, as before.
* The label `urgent` stays a person's to set, sparingly.

## Order of work

1. The cut: one batch after the trains, of urgent members waiting on
   "every train is full", flagged `spare` in `ahead.json` and the tick
   record. Tests in the Merger simulator (`tests/merger_sim.py`): a
   spare train merges after the trains ahead, never before. A red train
   ahead spends it. With no free slot, nothing changes.
2. The build check runs a `spare` top only in a free full slot, never a
   kept one.
3. forge-flow shows the spare train under the trains.
4. Configuration: `merge.test_ahead.urgent_spare`, `false` by default,
   with `forge-config check` and docs/config.md.
