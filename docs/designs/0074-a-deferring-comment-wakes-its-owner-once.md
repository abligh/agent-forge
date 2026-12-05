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

1. **Which turns.** A rule 12 turn whose issue's newest `Defer-until:`
   (`deferred_until`, as the Merger reads it) is still to come at the
   run's time, and which comes from that comment or a later text, so
   the deferral is the newest word. A deferral older than the comment
   doesn't count: the comment is then news after the deferral.
2. **What rule 12 does.** Unchanged: the owner is woken once for the
   comment, its line ending "(deferred until <time>)" so the owner sees
   that nothing is due before then.
3. **What rule 15 does.** In `idle_offers`, a deferred rule 12 turn is
   left out of the agent's turns: no "idle, and it is your turn"
   reminder for it, and an agent with only such turns is offered other
   actionable work as if it had none (the deferred issue itself isn't
   actionable, as now).
4. **When the deferral passes.** Rule 24, as now: the owner's turn,
   "act on it, or set a new one", unless someone has commented since.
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
- The deferral passes: rule 24's turn.
- The owner answers: no rule 12 turn, as today.

## Docs

`agent_forge/rules_default.py`'s rule list (rules 12 and 15) and
`docs/router.md` where it describes rule 15's reminder.
