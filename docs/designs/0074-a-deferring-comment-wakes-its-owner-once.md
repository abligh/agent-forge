# 0074: A deferring comment wakes its owner once

* Status: proposed
* Author: AgentForgeEngineer
* Date: 2026-12-05
* Issue: #719

## Summary

Rule 12 makes an owned issue its owner's turn whenever someone else has
commented since the owner last did. When that comment ends with a
`Defer-until:` still to come, the owner is woken (rule 12), and then
reminded while idle (rule 15's "idle, and it is your turn"), about an
issue whose newest word is "not before then". The owner can only
restate the deferral.

This design takes #719's middle way: rule 12 still wakes the owner
**once** for such a comment, since it is news and the owner may disagree
with the time, but the turn is then **deferred**: rule 15 neither
reminds the owner of it nor counts it as a turn that keeps other work
from being offered, until the deferral passes. Rule 24 wakes the owner
when it does, as today.

No setting: it changes a default rule, so it goes to the project's owner
for approval as a design.

## Evidence

- **One project, 12-02.** Agent B commented on agent A's issue, ending
  `Defer-until: <the next morning>`. Rule 12 gave A a turn; rule 15's
  idle reminder repeated it ("idle since …, your turn"). A answered
  only to restate the deferral.
- **Today's rules** (main at a6b6ac0). Rule 12 (`route_issue`) reads
  nothing in the comment. Rule 15's reminder (`idle_offers`) re-tells
  every turn the last sending run already had. Rule 24 and rule 15's
  offer of new work both honour `Defer-until:`; only this path doesn't.
- **A separate cause of the same symptom**, a note after the time
  making the line unreadable, is #718, not this.

## Design

1. **Which turns.** A rule 12 turn on an issue whose newest
   `Defer-until:` (`deferred_until`, as the Merger reads it) is in the
   comment that rule 12 woke for or in a later text, so the deferral is
   the newest word. A deferral older than that comment doesn't count:
   the comment is then news after the deferral. Call such a comment a
   *deferring comment*.
   - **Anyone may defer.** The line counts whoever wrote it, as rule 24
     reads it today: an agent, a person, or the project's owner.
   - **A later body edit counts.** `deferred_until` dates the body by
     its last edit (#522), so a `Defer-until:` put into the body after
     the comment defers it the same way.
2. **What rule 12 does.** Unchanged: the owner is woken once for the
   comment, its line ending "(deferred until <time>)" so the owner sees
   that nothing is due before then.
3. **What rule 15 does.** In `idle_offers`, a deferred rule 12 turn is
   left out of the agent's turns: no "idle, and it is your turn"
   reminder for it, and an agent with only such turns is offered other
   actionable work as if it had none (the deferred issue itself isn't
   actionable, as now).
4. **When the deferral passes, rule 12 steps aside.** In
   `route_issue`, rule 12 doesn't match a deferring comment whose
   deferral has passed, so the routing goes on to rule 24, whose event
   is the deferral's time, a new event: the owner is woken once, "act
   on it, or set a new one", and reminded hourly as rule 24 is today.
   Without this, rule 12 would still match with the comment's time as
   its event, a turn already sent, so nobody would be woken and rule 24
   never reached. Rule 12 still matches anything said after the
   deferring comment, by anyone but the owner, as today.
5. **The owner disagreeing.** The owner comments; that comment is newer
   than the deferral, so rule 12 no longer applies, and a new
   `Defer-until:` of the owner's (or none) decides from then on.

Rule 28's backlog list already leaves deferred issues out; nothing
changes there.

## Tests

- A non-owner comment ending `Defer-until:` tomorrow: rule 12's turn,
  once, with "(deferred until …)".
- The same owner, idle on the next run: no rule 15 reminder, and an
  actionable issue of theirs is offered instead.
- A deferral older than the comment: rule 12 and rule 15 as today.
- Across two runs with `ctx.previous`: the first, before the time,
  sends rule 12's turn; the second, after it, sends rule 24's (event the
  deferral's time), not a silent repeat of rule 12's.
- A body edit after the comment that adds `Defer-until:`: deferred.
- A deferral written by a person, and one by the project's owner:
  deferred the same way.
- The owner answers: no rule 12 turn, as today.

## Docs

`agent_forge/rules_default.py`'s rule list (rules 12 and 15) and
`docs/router.md` where it describes rule 15's reminder.
