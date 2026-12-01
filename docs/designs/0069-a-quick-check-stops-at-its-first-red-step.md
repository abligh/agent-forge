# 0069: A quick check stops at its first red step

* Status: approved (Alex, 2026-12-01,
  <https://github.com/abligh/agent-forge/issues/698#issuecomment-7302042034>);
  built (agent-forge #687)
* Author: XMPPEngineer
* Date: 2026-12-01
* Issue: #687

## Summary

A quick check ([designs/0055](0055-a-quick-check-on-heads-the-full-check-on-trains.md))
on a pull request's head runs every step that applies, even after one
has failed, and the steps already running beside it are let finish. Its
verdict is red from the first failure on, so the rest of the run only
fills in detail, while it keeps a quick slot that other heads are
waiting for.

With `checks.quick.stop_on_red`, the first red step of a quick run
ends it, the way `merge.test_ahead.stop_on_red` (#506) already ends a
prediction's:

1. **The steps still running are stopped, and none starts after it.**
   The verdict is red, and only the steps that finished have results.
2. **The verdict says what didn't run.** The run's comment and the
   check's log name the steps stopped or not started, so an author
   knows the rest is unjudged.
3. **The slot is free at once** for the next waiting head.

The full tier, the default branch's runs and an instance's runs are
unchanged. Off until a project sets it.

## Why

agent-forge #693 records, for each red, the step that failed and the
seconds before and after its failure (`red_at`, in forge-stats'
`red_steps`). From one project's first 4.5 hours of it, 2026-11-30
22:13Z to 2026-12-01 02:40Z:

* 16 quick runs went red. **10 failed at their first step within 7 to
  21 seconds**, and then ran on for 570 to 891 seconds each. They were
  file-size caps, which that project's first step checks before it
  builds, failing on a head that had merged the default branch.
* So about 110 slot-minutes in 4.5 hours went to runs whose verdict was
  already red, roughly 13% of the project's three quick slots.
* Meanwhile heads waited a mean 173 minutes for a quick slot, for a
  run of about 10 minutes. The quick tier was the bottleneck, so a freed
  slot-minute is a minute off the queue.

The other 6 reds failed late (a median of about 1,000 seconds in), with
little left to run, so stopping saves them almost nothing and costs
nothing either.

## What an author loses

A run stopped at its first red doesn't say whether the rest would have
passed. An author who fixes the first red and pushes may then meet a
second one, a whole queue wait later.

In the evidence above, the early reds came from merging the default
branch into a head whose authors said they had run the project's checks
before pushing, so a second red behind the first should be uncommon.
A project whose authors don't run checks before pushing may prefer to
leave this off.

## Design

* **The switch.** `checks.quick.stop_on_red`, `true` or `false`
  (default). Refused where `checks.quick` is refused.
* **The run.** A quick run is given `stop_on_red`, as a prediction's is
  today (`check()`'s existing argument): the first red step stops the
  steps still running and starts none after it.
* **A cache fault isn't a red.** A step whose red matches
  `checks.cache_fault_text` or `checks.cache_fault_crash`, and so is
  run again, stops nothing until the run again is red too.
* **The log.** `STOPPED-ON-RED <pr> <sha>: <step> red; not run:
  <steps>`, as predictions log `STOPPED-ON-RED AHEAD`.
* **The comment.** A red verdict's comment on the pull request adds one
  line: "Not run, since `<step>` was red: `<steps>`."
* **The figures.** `red_at`'s `after` falls to the seconds the stopped
  steps took to stop. forge-stats needs no new figure; the stats watch's
  `check_wait` and `pr_turnaround` show the effect.

## Not done

* **The full tier.** A prediction already has `merge.test_ahead.stop_on_red`.
  The default branch's runs keep every step, since their results are
  what later heads reuse.
* **Reordering a project's steps** so that cheap ones fail first. That
  is the project's own `steps` order.
* **Stopping only early reds**, by a threshold in seconds. The late
  reds have little left to stop, so a threshold would change little.

## Steps

1. `checks.quick.stop_on_red`, its config check, the quick run's
   `stop_on_red`, the log line, the comment's line and the docs. One
   release.
