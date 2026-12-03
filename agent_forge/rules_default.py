"""The default rules for `forge-router`: whose turn each open item is.

`router.rules: "default"` in the configuration chooses these, and so
does leaving it out. The engine, bin/forge-router, fetches, delivers
and keeps state; this says whose turn an item is, from GitHub alone.
docs/router.md is the interface between the two.

The labels are the configuration's `labels`: `owner_prefix` (default
`Owner:`), `status_prefix` (default `Status:`), `waiting_on_owner`
(default `Status:waiting-owner`) and `waiting_external` (default
`Status:waiting-external`). "The owner" is the person whose login is
the configuration's `owner`.

**Whose turn it is.** The first rule that matches decides; none means
nobody's.

With `router.quiet_labels`, an open item with one of those labels is
nobody's under every rule below, suppressed `quiet: <label>` (the
first of the list it has): no turn, no reminder, no offer of it (rule
15) and no notice of it (rule 19). Off without the key.

Pull requests:

With `router.stuck` in the configuration, three rules come first, so
they apply to drafts and waiting pull requests too, each off until its
key is set (designs/0004). Each is the author's turn, and is said once
for its event, never reminded:

0a. `retarget`: its base is not the default branch (the Merger's), and
    no open pull request has that base as its head branch: what it was
    stacked on has merged or closed, or never was. "Retarget it". The
    event is the base, so it is said once until the base changes. A
    base whose open pull requests couldn't be read wakes nobody;
0b. `self_blocked`: a `Blocked-by: #N` line (the Merger's notation, as
    for rule 14) names one of its closing references
    (`closingIssuesReferences`: `Closes #N` and the like). #N stays
    open until it merges, so the Merger can never take it. "Replace the
    line with `Closes #N`". The event is the body's last edit;
0c. `draft_hours: H`: a draft with no new commit (the head's commit
    date), no body edit and no comment or review by its author for H
    hours, that records no wait: no `Blocked-by:` line naming an open
    item (a number naming nothing is left out, as for rule 14), no
    newest `Defer-until:` (as the Merger reads it) whose time is still
    to come (one that is not a time is no wait here), and no label
    starting with the labels' `status_prefix` and `waiting-`
    (`Status:waiting-*`). "Un-draft it, or record what it waits for".
    The event is that last activity, so it is asked once per idle
    stretch.

Then:

1. a draft, or waiting on the owner or on someone outside: nobody's;
   so is the Merger's own train (head branch `merge.ahead.train_branch`,
   default `forge/train-`), which has no commit of its own to review;
2. a Merger hand-back of the current head is the newest thing said (a
   comment by the Merger, "Not merging <head>:" (or "Not merging <head>
   yet:", a stacked layer's conflict with the head beneath it), newer than every review
   and every author comment): the approving reviewer's if it starts
   `Not-a-review`, unless that reviewer has commented since (nobody's
   then), otherwise the author's;
3. a request for changes stands (a reviewer's or the owner's newest
   verdict, `APPROVED`, `CHANGES_REQUESTED` or `DISMISSED`, is
   `CHANGES_REQUESTED`, as `forge-merger` reads it, which counts anyone
   GitHub says can push to the repository too) and the author has
   not answered it: no author comment after it, and only merges since
   its commit (it covers the head). Or a reviewer's newest review is
   `COMMENTED`, at the head, with no author comment after it. Either is
   the author's. A request stands until its reviewer's next verdict,
   so neither the Merger's merges of main nor another reviewer's
   approval lift it;
4. the build check's status is `failure` or `error` on the head: the
   head's context is `checks.context`, or, with `checks.quick` and
   `merge.gate_tier` "train" (designs/0055), the quick check's, which
   is all a head gets there (a head with none of it, a train's own pull
   request, is read by `checks.context`); the author's, unless a `Blocked-by:` line in its body
   names an item still open (the `blockers` lookup): then nobody's,
   suppressed "red, and blocked by #N: the Merger holds it". A head
   built on a base that predates a fix is red until the base merges,
   and the author can't act on that; once every named item has closed,
   the red is the author's again, woken then, as a new turn. Nobody's
   too while the Merger's newest comment is a hold of this head
   ("Holding <head>:", newer than the author's last comment and younger
   than `merge.right_of_way.minutes`, 60 by default), suppressed "red,
   and the Merger holds it": the hold asks the author to leave it, and
   the Merger hands it back once when the hold ends;
5. it is `pending` or absent on the head: nobody's, except
27. with `router.review_waiting_heads` (designs/0063), which needs
   `checks.max_wait_minutes`: it is `pending` on the head, the pending
   status is that old or older, no reviewer's review is at the head
   (or an approval covering it), and the pull request's reviewer hasn't
   commented since the head's commit: the reviewer's, "its check has
   waited N minutes: review it now and arm it, so it can run". With
   `checks.approved_first` an unreviewed head runs only when no
   approved one waits, so without a review it could get neither. The
   event is the pending status, so it is said once a head;
23. with `merge.mode` `manual` (agent-forge #274), after rule 5: green,
   and nothing it names holds it (a `Blocked-by:` item open, a
   `Defer-until:` to come, a `Status:waiting-*` label): the author's,
   "check it with forge-merger --ready N, then merge it, or say why
   not"; held, nobody's. Rules 6 to 8 don't apply then;
6. no request for changes stands, a reviewer's newest review is
   `APPROVED`, covers the head, and nothing has been said after it (by
   `forge-merger`'s own test): nobody's, it is the Merger's (with
   `merge.approval` "green": no request for changes
   stands and nothing has been said since the head's commit);
7. green, and no reviewer but its author exists: the author's, "merge
   it, close it, or ask the owner" (agent-forge #374; it was a surface,
   and such pull requests sat for days);
8. green, and a request for changes stands that the author has
   answered: the reviewer's who asked, to review again, or the agent's
   who asked when it isn't a reviewer but can push, as `forge-merger`
   counts it (nobody's when the owner or someone else asked). Or green, a reviewer's newest review is an
   approval covering the head, and someone other than the author said
   something after it that holds it (`forge-merger`'s test again): the
   approver's, to approve again or answer it. Otherwise green, and no
   reviewer has reviewed it: no reviewer's review at the head (or
   approval covering it), or an author comment after the newest one:
   the pull request's reviewer's, unless that reviewer has commented
   since it went green or the author last spoke (nobody's then, until
   a push or the author speaks).

**A reviewer** is an agent the configuration marks `"kind":
"reviewer"`. **A pull request's reviewer** is the one, other than its
author, whose `reviews` path globs match the most changed lines; a tie,
and lines nobody's globs match, go to the reviewer listed first.

Issues:

9. waiting on someone outside: nobody's;
10. waiting on the owner, and a comment by the owner newer than the
    item owner's last comment: the item owner's (`Owner:<Name>`, else
    the issue's author), because the owner has answered. A comment by
    the owner's login whose last non-empty line is `— <Name>`, for any
    agent or machinery App in the configuration, is an agent writing
    under the owner's login, not the owner;
11. waiting on the owner otherwise: nobody's;
12. `Owner:<Name>` and a comment by anyone but Name newer than Name's
    last comment: Name's;
13. no `Owner:` label, and a comment by the owner newer than the issue
    author's last comment: the author's, with rule 10's exception. The
    owner usually takes the waiting label off when answering, which
    ends rule 10;
14. its body has `Blocked-by: #N` lines (one number a line, the
    Merger's notation, outside code) and every item they name is closed
    or merged: the item owner's (`Owner:<Name>`, else the author),
    "carry on, and replace the line with what it waits for now, or
    Blocked-by: none". The event is the last close, so it is woken
    once, then reminded about hourly for as long as the lines stay as
    they are, whoever has spoken since: it ends when the lines are
    cleared or name an open item. A merged pull request is nobody's
    turn, so without this a step waiting on others' work waits until
    someone notices, and a line left naming closed items hid the issue
    from the idle offer's counts as blocked work (agent-forge, 2026-11-16:
    about fifty such lines). A number that names nothing is left out. Pull requests
    don't need it: the Merger holds a blocked one and takes it up
    itself, and rule 4 leaves a blocked red with it. What the named items are now is the `blockers` lookup.
    With `router.issue_blocked_by: "agents"`, an issue's lines may also
    be in a comment by the project's owner or by any agent in the
    configuration: the newest such text with a `Blocked-by:` line
    decides (the body by its last edit), replacing earlier numbers, and `Blocked-by: none` clears
    them. "Written" is then that text's time. Anyone on the project can
    so correct a line another wrote, whoever owns the issue now. Pull
    requests still read their body only (the Merger's `merge.blocked_by`).

With `router.red_first` (designs/0039), a red-build issue is one a
build tool on this host keeps open while a build is red: forge-nightly's
(`issue` in its nightly.json, while `issue_open` and the file is
fresh, and each of its step issues, `steps`, designs/0051, with the
same red event) and forge-pr-check's (`main_red.issue` in its state.json). Its
**red event** is when its build was last reported red: for the
nightly, the end of its newest red run, else when the issue was
opened; for the default branch, the issue's newest comment by the
build check's poster, else its creation. It is **in hand** when an
open pull request, by anyone, references it (as rule 15 reads a
reference). It is **parked** when it has a quiet label or a label
starting `Status:waiting-` (the labels' `status_prefix`). It is
**rerunning** while forge-nightly has dispatched a rerun with
`nightly.defer_until` (designs/0048 §5), its expected end
(`dispatched.until`) is still to come, and no red run has ended since
the dispatch: nobody is woken to say there is nothing to do while it
runs. The `red builds` lookup reads the tools' state. Off without the
key:

20. after rules 9-11 and 18, and before rule 12: an open red-build
    issue with an owner (the item owner), not parked, not in hand, not
    rerunning, on
    which the owner hasn't commented since its red event: the owner's,
    "red builds go first", reminded as any turn. The event is the red
    event, so a new red run wakes her again; her comment ends it, and
    the rules below then apply.

With `router.nightly_wake` (designs/0040), the issue's decision above
comes with a second one, beside it rather than in its place, so rule
22 neither hides rules 12-20 nor is hidden by them (off without the
key):

22. an open issue carrying `nightly_wake.label`, with an owner (the
    item owner), not parked (as rule 20 reads it, but for that label
    itself), whose label was last put on (its newest `LabeledEvent`
    among the last 30 label events fetched; none found wakes nobody)
    before the newest nightly run that published its builds started,
    red or green: the owner's, "check it on that build now", naming the
    run, its commit and when it ended, and on a red run what was red
    ("the run is red: build-and-test (test-slow)", from forge-nightly's
    record; agent-forge #241). A label that old means the fixes
    were in the build. It
    applies whatever the issue's `Defer-until:` says: no rule above
    reads one on an issue (only rule 15's offer does). Only while
    neither the project's owner nor an agent has commented on the issue
    since the run's builds were published: a comment after them (what
    is left, such as a half that needs another machine) ends it until
    the next run. The event is the run's end, so it is said once for
    each such run, then reminded about hourly while that holds; while
    the label stays on, a later run wakes her again. The run is
    `published` in forge-nightly's nightly.json (a run whose
    `nightly.release_jobs` succeeded; without that key, a green run),
    else `green`, while the file is fresh; one without `started` wakes
    nobody. The `published nightly` lookup reads it. An issue carrying the label is also not
    actionable for rules 15-17 or rule 16's unstarted count: it waits,
    as a waiting label makes it wait, and rule 22 wakes it.

After rule 14, for an issue:

24. an issue with an owner, no waiting label, not waiting for a
    nightly (rule 22's) and not blocked by an open item, whose newest
    `Defer-until:` (as the Merger reads it) has passed, and on which
    neither the project's owner nor an agent has commented since that
    time: the owner's, "act on it, or set a new one". The event is the
    deferral's time, so it is woken once and then reminded about
    hourly until someone comments or the deferral moves. A deferral
    that lapsed unnoticed held work, and what its issue blocked, for a
    day and more (agent-forge, 2026-11-16).

With `router.idle_offer` in the configuration, a run also sweeps for
agents with nothing to do (off without it):

15. an agent the relay's directory shows idle (status `idle`, every
    entry of its session name, for at least `idle_minutes`, default 10;
    with `shell_minutes` set, an entry `shell` for at least that long
    counts too: its turn has ended and only a background task it started
    still runs), with no turn from rules 0a-14, which owns an actionable issue: the
    agent's, offered the oldest such issue by creation. An issue is
    actionable when it is labelled `Owner:<Name>`, is waiting neither
    on the owner nor on someone outside (nor, with
    `router.nightly_wake`, on a nightly: rule 22, unless its check is
    due: the newest nightly run that published its builds started after
    the label went on, and neither the owner nor an agent has commented
    on the issue since those builds were published), every item its `Blocked-by:`
    lines name is closed or merged (a number naming nothing is left
    out, as for rule 14), and no open pull request by the agent
    references it (a closing reference, `#N` or its URL in the body).
    Issues go by tier (designs/0054): urgent (`labels.urgent`, put on
    by the owner) first, then with `router.red_first` red-build issues
    (and the offer says "Red builds go first"), then bugs (`labels.bug`),
    then the rest; oldest first within each.
    With `red_first.everyone` (designs/0051), an idle developer (as
    rule 16 reads one) is offered instead an open step issue of a red
    nightly (`nightly.step_issues`), whoever owns it, oldest first and
    one not yet offered that run if there is one, skipping a parked one,
    one a pull request references and one rerunning: "take it".
    The event is when the idle period began, and it is about no item,
    so it is offered once per idle period, never reminded, and the
    next idle period offers again. With `idle_offer.retell_minutes`
    (at least 30), an agent still idle in the same period, with work
    still there to offer, is told again every `retell_minutes` (plus a
    little jitter); rule 16's report is never repeated. An agent idle through `shell` is
    also told since when its background task has been running;
16. an idle developer (not a reviewer or a collaborator) with no such
    turn and nothing actionable: `idle_offer.report_to`'s, so whoever
    plans the work knows, once a day while what the report says (all
    but the time) stays the same, and again when it changes (agent-forge
    #489: room traffic starts a new idle period with every wake, and the
    same report came every few minutes). Its turn is kept for the day
    (`keep`) even while the developer is busy for a while (agent-forge
    #561: busy for one run, the turn was forgotten, and the next idle
    period's same report went out again as new). A collaborator works
    on the project only when given something: idle with nothing of
    hers to do is where she is meant to be. Not for `report_to` itself, and not
    without `report_to`. With `idle_offer.hand_over_above` (designs/0038),
    the report also names the agent owning the most unstarted issues,
    when that is more than `hand_over_above`, and asks for one of them
    to be handed to the idle developer: an issue is unstarted when it is
    actionable, as above, and isn't labelled `in-progress` (after the
    labels' `status_prefix`). The most is the larger count, then the
    owner of the oldest such issue; the list is oldest first, at most
    ten. The report ends with what holds each of the idle developer's
    own issues, oldest first, at most fifteen and then how many more:
    a waiting or quiet label by name, "awaiting-nightly (no nightly
    since its last comment)", "Defer-until 11-17 09:00Z", "Blocked-by
    #M (open)", or "in hand: PR #P", so whoever plans the work can see
    which of those waits are real.

An agent whose entry says `"offer": false` is never offered work by
rule 15 nor reported by rule 16. One whose entry says `"hand_over":
false` keeps her issues: rule 16 never asks for one to be handed on.

With `router.red_first` as well (designs/0039; off without either):

21. an open red-build issue, not parked, not in hand and not
    rerunning, whose red
    event is at least `red_first.fallback_hours` old and whose owner
    hasn't commented on it for as long: the idle developer (as rule 16
    reads one) idle longest, the name breaking a tie, other than its
    owner or her stand-in and with no turn from rules 0a-14 and 18-20,
    is offered it, "take it". One issue a developer, and she is then
    offered nothing by rules 15 and 16 that run. The event is the issue
    and its red event, so it is said once to her for each red event,
    never reminded. With no such developer nothing is said. With
    `red_first.everyone`, step issues are left to rule 15.

A directory that couldn't be read, or isn't complete, makes nobody
idle: unknown is never idle.

With `router.merge_notice`, a run also tells authors of their merges
(off without it):

17. a pull request by an agent merged in the last `window_minutes`
    (default 30): its author's, "merged", naming any open issue it
    leaves with every `Blocked-by:` item closed (whose owners rule 14
    wakes in their own right) and the author's oldest actionable issue
    (as rule 15 reads it), so an author learns their work landed and
    what to do next. The event is the pull request and when it merged,
    so each merge is told once and never reminded. Nothing is said
    when the merges couldn't be read: unknown is never "nothing
    merged". With `merge_notice.skip_label`, a pull request merged with
    that label tells nobody. With `merge_notice.to: "owner_label"`, the
    notice goes to the agent its `Owner:<Name>` label names, else, with
    none, to its author; a name that isn't an agent is withheld (and
    journalled) by the engine, as every wake is. Either adds `labels`
    to the merged search.

With `router.owners` (designs/0008), "the item owner" in rules 10, 12,
14 and 15 is the agent an `Owner:<Name>` label names, else the author
when an agent, else nobody; a label naming no agent is passed over.
Rule 13 then never applies, and an issue with no owner, past rule 9 and
not waiting on the owner, is rule 18's:

18. an unowned issue: `owners.triage`'s turn, "label it", or surfaced
    without `triage`. The event is the later of its creation and its
    `Owner:` labels' last change, so it is said once and said again if
    its label is taken off.

With `owners.triage`, a run that isn't `--only`'s also sweeps:

25. once a day, `triage`'s list of the open issues with no owner, no
    waiting label and no quiet label, oldest first with their titles
    (at most thirty, then how many more), "give each an Owner:<Name>
    label, or a waiting label"; nothing on a day there are none. The
    event is the day, so rule 18's one wake per issue, easily lost, is
    followed by a reminder of all of them each day.

With `router.unreviewed` (designs/0027), which needs `owners.triage`,
a run that isn't `--only`'s also sweeps for paths no reviewer covers
(off without it):

19. an open pull request, not a draft, changes paths that match no
    reviewer's `reviews` glob (by the reviewer choice's
    `fnmatchcase`, which still gives their lines to the first
    reviewer) and no `unreviewed.ignore` glob. They are grouped by
    area: a path's first segment, or its first two under a directory
    `unreviewed.depth2` lists, and `/` for a file at the top. For an
    area with no open issue (the one `unreviewed.json` records, else
    one titled for it), `triage`'s turn, "give it a reviewer", whose
    action opens one, titled `No reviewer covers <area> (first seen on
    #N)`, listing the pull requests and their paths and labelled
    `Owner:<triage>`. With one open, the pull requests not yet on it
    are added to it in a comment, surfaced. Either way each pull
    request is told once, in a `Not-a-review` comment naming the
    issue. While open pull requests still change the area, the issue
    is reminded of them in a comment once a day, surfaced, on a day
    nothing else was written to it. `unreviewed.json`, in the router's
    state directory, records each area's issue, the pull requests told
    and the day it last wrote, as each write is done. The event has
    the day in it, so a write GitHub refused is tried again the next
    day.

With `router.busy_backlog` (agent-forge #580), a run that isn't
`--only`'s also reminds each agent of her own untouched issues,
whatever her presence (off without it):

28. an agent owns open issues (`Owner:<Name>`) she can act on, as rule
    15 reads them (no waiting or quiet label, not deferred, not
    blocked, not in hand), that aren't stats-watch issues and that she
    hasn't touched for `busy_backlog.untouched_hours` (default 6): no
    comment of hers, and not opened, in that time. Her turn, listing
    them oldest first with their titles (at most thirty, then how many
    more): "yours and untouched for N hours: start one, or say on it
    why not". An agent who relays rooms all day is never idle, so the
    idle offer never reached her. At most `busy_backlog.per_day`
    (default 2) such lists a day per agent, and never the same list
    twice: `busy_backlog.json`, in the router's state directory,
    records each agent's lists told and how many today, as each is
    told. The event is a digest of the list.

**Who wrote something is read from its login**, never its text (but
for rule 10's exception): an App's bot login (`<slug>[bot]`) maps to
its name through the configuration, the Merger's under `machinery`,
and the `owner` login is the owner. What a review saw is read from the
commit it was made at, never a clock: a review is at the head when its
commit is the head, and an approval covers the head when its commit is
the head or every commit after it on the pull request is a merge (two
parents). An author's comment is an issue comment or a review by the
author's login. Only a status the poster's App posted counts, as for
the Merger.

**The event** that keys a turn is the time of what started it (a
comment, a review, a status, the last blocker's close), so rules 10, 12
and 13, which all mean "you were answered", are one turn for one
comment.

Each rule is written as `route_pr` or `route_issue` returning the dict
`turn` or `nobody` builds; `decide` hands the engine that as a
`Decision`.
"""

import dataclasses
import datetime
import fnmatch
import hashlib
import os
import re

from agent_forge import locks, nightly, state
from agent_forge.router import (ONCE, Action, AddLabel, Decision, Lookup,
                                 Reminder)

# The Merger's hand-back names the head it judged, in both its forms.
# "Not merging <head> yet:" is the Merger's note on a stacked layer that
# conflicts with the head beneath it (CONFLICT_NOTE): the author's to
# restack, as much a hand-back as any. Without the "yet", rule 2 missed
# it and the layer sat with nobody (agent-forge, 2026-11-20).
HAND_BACK_RE = re.compile(r"^Not merging ([0-9a-f]{7,40})(?: yet)?:",
                          re.MULTILINE)

# The Merger's hold of a head, right of way's or the queue's ("Holding
# <head>: it conflicts with #N, ..."). It asks the author to leave the
# pull request, so a red check there is not their turn (agent-forge,
# 2026-11-21: #13891 was offered four times while held).
HOLD_RE = re.compile(r"^Holding ([0-9a-f]{7,40}):", re.MULTILINE)

# bin/forge-merger, given by `configure`: its own test of "nothing said
# since the approval" and its Blocked-by reading, so the two never
# disagree.
merger = None

# Set from the project's configuration by `configure`.
MERGER = "Merger"
OWNER = ""
WAITING_OWNER = "Status:waiting-owner"
WAITING_EXTERNAL = "Status:waiting-external"
OWNER_PREFIX = "Owner:"
STATUS_CONTEXT = "vm/build-and-test"
# The context a pull request's head is judged by: checks.quick's under
# merge.gate_tier "train" (designs/0055), else STATUS_CONTEXT. A head
# with none of it (a train's own pull request, whose top the full check
# runs) is read by STATUS_CONTEXT instead.
HEAD_CONTEXT = "vm/build-and-test"
# `router.idle_offer`, with its defaults filled in, or None: off.
IDLE_OFFER = None
# forge-stats-watch's label (designs/0038 hand-overs skip its issues).
STATS_WATCH_LABEL = "stats-watch"
# A label saying its issue is being worked on (designs/0038).
IN_PROGRESS = "Status:in-progress"
# How many unstarted issues rule 16 names at most (designs/0038).
HAND_OVER_LIST = 10
DEFAULT_IDLE_MINUTES = 10
# The engine reads the relay's directory only for the idle offer, and
# the last run's decisions only for its reminder of turns.
wants_directory = False
wants_previous = False
# `router.merge_notice`, with its defaults filled in, or None: off.
MERGE_NOTICE = None
# `router.busy_backlog` (agent-forge #580), with its defaults filled
# in, or None: off.
BUSY_BACKLOG = None
DEFAULT_UNTOUCHED_HOURS = 6
DEFAULT_BUSY_PER_DAY = 2
BUSY_BACKLOG_FILE = "busy_backlog.json"
# How many lists of digests `busy_backlog.json` keeps per agent.
BUSY_BACKLOG_KEPT = 50
DEFAULT_MERGE_WINDOW = 30
# `router.quiet_labels`: labels that make an open item nobody's.
QUIET_LABELS = ()
# How far back, in minutes, the engine reads merges: 0, none.
merged_window = 0
# `router.stuck`: rules 0a, 0b and 0c, each off until set.
RETARGET = False
SELF_BLOCKED = False
# Hours a draft sits before it is asked about, or None: off.
DRAFT_HOURS = None
# A label recording what a draft waits for starts with this.
WAITING_PREFIX = "Status:waiting-"
# `router.owners` (designs/0008), or None: off. `triage` is the agent
# an unowned issue goes to, or None: surfaced.
OWNERS = None
# `router.unreviewed` (designs/0027), {"ignore", "depth2"}, or None: off.
UNREVIEWED = None
# `router.red_first` (designs/0039), {"fallback_hours"}, or None: off.
RED_FIRST = None
# `labels.urgent` (designs/0054), or None: off. An issue carrying it
# goes first when the owner put it on; a pull request goes first when
# it carries it or closes such an issue, and each_run puts it on one
# that closes such an issue.
URGENT = None
# `labels.bug` (designs/0054), or None: off. An item carrying it, or a
# pull request closing an open issue carrying it, comes after a red
# nightly's fixes and before the rest.
BUG = None
DEFAULT_FALLBACK_HOURS = 2
# `router.nightly_wake` (designs/0040), {"label"}, or None: off.
NIGHTLY_WAKE = None
# merge.mode manual (agent-forge #274): rule 23.
MANUAL = False
# `labels.armed`, set by setup: an armed pull request is no reviewer's turn.
ARMED = None
GREEN_APPROVES = False
# `router.issue_blocked_by`: "body" (the default), or "agents": an
# issue's `Blocked-by:` lines may be in a comment by the owner or an
# agent (`issue_blocker_state`).
ISSUE_BLOCKED_BY = "body"
# `router.stale_blocker` (designs/0061): rule 26, off by default.
STALE_BLOCKER = False
# `router.review_waiting_heads` (designs/0063): checks.max_wait_minutes
# as a timedelta when on, else None.
REVIEW_WAITING = None
# With "agents": the logins whose comments may carry them.
BLOCKER_WRITERS = frozenset()
# The project, from `configure`: whose tools' state the red-build and
# green-nightly lookups read.
PROJECT = None
# The environment that lookup finds those state directories by; None:
# the process's.
ENVIRON = None

# What the rules read of each open item, besides its number.
graphql = {
    "PullRequest": """isDraft headRefOid author { login } body
        baseRefName headRefName createdAt lastEditedAt
        closingIssuesReferences(first:20) { nodes { number } }
        labels(first:30) { nodes { name } }
        files(first:100) { nodes { path additions deletions } }
        reviews(last:100) {
          nodes { databaseId author { login } authorCanPushToRepository
                  state createdAt submittedAt
                  body commit { oid } comments { totalCount } }
        }
        comments(last:100) {
          nodes { databaseId author { login } createdAt body }
        }
        commits(last:100) {
          nodes { commit { oid parents { totalCount } } }
        }
        headCommit: commits(last:1) {
          nodes { commit { oid committedDate
            status { contexts { context state createdAt
                                creator { login } } } } }
        }""",
    "Issue": """title author { login } body createdAt lastEditedAt
        labels(first:30) { nodes { name } }
        comments(last:100) {
          nodes { databaseId author { login } createdAt body }
        }""",
}
ISSUE_FIELDS = graphql["Issue"]
# With `merge_notice.skip_label` or `to: "owner_label"`: a merged pull
# request's labels.
MERGED_LABELS = "labels(first:30) { nodes { name } }"
# With `router.owners` or `router.nightly_wake`: when labels went on and
# off, for rule 18's event and rule 22's label time.
OWNER_LABEL_EVENTS = """
        ownerLabels: timelineItems(last:30,
                                   itemTypes:[LABELED_EVENT, UNLABELED_EVENT]) {
          nodes { ... on LabeledEvent { createdAt label { name } }
                  ... on UnlabeledEvent { createdAt label { name } } }
        }"""
# Read as lists; `commits` and `headCommit` keep their nodes.
# With `labels.urgent`: who put which label on, so that only the
# owner's urgent label counts (designs/0054).
URGENT_LABEL_EVENTS = """
        urgentLabels: timelineItems(last:50, itemTypes:[LABELED_EVENT]) {
          nodes { ... on LabeledEvent { label { name } actor { login } } }
        }"""
flatten = ("labels", "reviews", "comments", "files")


def configure(project, merger_tool):
    """Set the rules' settings from `project`. `merger_tool`, already
    configured for it, is bin/forge-merger."""
    global merger, MERGER, OWNER, WAITING_OWNER, WAITING_EXTERNAL
    global OWNER_PREFIX, STATUS_CONTEXT, HEAD_CONTEXT, IDLE_OFFER, \
        wants_directory, \
        wants_previous
    global MERGE_NOTICE, merged_window
    global RETARGET, SELF_BLOCKED, DRAFT_HOURS, WAITING_PREFIX, OWNERS
    global UNREVIEWED, QUIET_LABELS, IN_PROGRESS, RED_FIRST, PROJECT
    global NIGHTLY_WAKE, ISSUE_BLOCKED_BY, BLOCKER_WRITERS, MANUAL
    global GREEN_APPROVES, STALE_BLOCKER, REVIEW_WAITING
    global BUSY_BACKLOG
    global URGENT, BUG, ARMED
    merger = merger_tool
    MANUAL = project.section("merge").get("mode") == "manual"
    GREEN_APPROVES = project.section("merge").get("approval") == "green"
    PROJECT = project
    labels = project.section("labels")
    ARMED = labels.get("armed")
    MERGER = merger.ACT_AS
    OWNER = project.owner.lower()
    WAITING_OWNER = labels.get("waiting_on_owner", "Status:waiting-owner")
    WAITING_EXTERNAL = labels.get("waiting_external",
                                  "Status:waiting-external")
    OWNER_PREFIX = labels.get("owner_prefix", "Owner:")
    STATUS_CONTEXT = merger.STATUS_CONTEXT
    HEAD_CONTEXT = merger.head_context()
    offer = project.section("router").get("idle_offer")
    IDLE_OFFER = None if offer is None else {
        "idle_minutes": offer.get("idle_minutes", DEFAULT_IDLE_MINUTES),
        "shell_minutes": offer.get("shell_minutes"),
        "report_to": offer.get("report_to"),
        "hand_over_above": offer.get("hand_over_above"),
        "retell_minutes": offer.get("retell_minutes")}
    IN_PROGRESS = labels.get("status_prefix", "Status:") + "in-progress"
    global STATS_WATCH_LABEL
    STATS_WATCH_LABEL = (project.section("stats_watch") or {}).get(
        "label", "stats-watch")
    wants_directory = IDLE_OFFER is not None
    wants_previous = IDLE_OFFER is not None
    busy = project.section("router").get("busy_backlog")
    BUSY_BACKLOG = None if busy is None else {
        "untouched_hours": busy.get("untouched_hours",
                                    DEFAULT_UNTOUCHED_HOURS),
        "per_day": busy.get("per_day", DEFAULT_BUSY_PER_DAY)}
    notice = project.section("router").get("merge_notice")
    MERGE_NOTICE = None if notice is None else {
        "window_minutes": notice.get("window_minutes",
                                     DEFAULT_MERGE_WINDOW),
        "skip_label": notice.get("skip_label"),
        "to": notice.get("to", "author")}
    merged_window = MERGE_NOTICE["window_minutes"] if MERGE_NOTICE else 0
    if MERGE_NOTICE and (MERGE_NOTICE["skip_label"]
                         or MERGE_NOTICE["to"] == "owner_label"):
        graphql["Merged"] = MERGED_LABELS
    else:
        graphql.pop("Merged", None)
    QUIET_LABELS = tuple(project.section("router").get("quiet_labels")
                         or ())
    stuck = project.section("router").get("stuck") or {}
    RETARGET = stuck.get("retarget") is True
    SELF_BLOCKED = stuck.get("self_blocked") is True
    DRAFT_HOURS = stuck.get("draft_hours")
    WAITING_PREFIX = labels.get("status_prefix", "Status:") + "waiting-"
    owners = project.section("router").get("owners")
    OWNERS = None if owners is None else {"triage": owners.get("triage")}
    gaps = project.section("router").get("unreviewed")
    UNREVIEWED = None if gaps is None else {
        "ignore": list(gaps.get("ignore") or []),
        "depth2": list(gaps.get("depth2") or [])}
    red = project.section("router").get("red_first")
    RED_FIRST = None if red is None else {
        "fallback_hours": red.get("fallback_hours", DEFAULT_FALLBACK_HOURS),
        "everyone": red.get("everyone") is True}
    wake = project.section("router").get("nightly_wake")
    NIGHTLY_WAKE = None if wake is None else {"label": wake.get("label")}
    ISSUE_BLOCKED_BY = project.section("router").get("issue_blocked_by",
                                                     "body")
    STALE_BLOCKER = project.section("router").get("stale_blocker") is True
    cap = project.section("checks").get("max_wait_minutes")
    REVIEW_WAITING = datetime.timedelta(minutes=cap) if (
        project.section("router").get("review_waiting_heads") is True
        and isinstance(cap, int) and not isinstance(cap, bool)
        and cap > 0) else None
    BLOCKER_WRITERS = frozenset(
        {OWNER} | {project.slug(n).lower() for n in project.agents})
    URGENT = labels.get("urgent") or None
    BUG = labels.get("bug") or None
    graphql["Issue"] = ISSUE_FIELDS + (
        OWNER_LABEL_EVENTS if OWNERS or NIGHTLY_WAKE else "") + (
        URGENT_LABEL_EVENTS if URGENT else "")


# --- who is who -------------------------------------------------------------


class Roster:
    """The configuration's Apps: names to logins and session names, and
    back. Only `agents` are woken; machinery (the Merger) is known by
    login and signature but is never anyone's turn."""

    def __init__(self, project):
        self.project = project
        self.agents = project.agents
        self.machinery = project.machinery
        self.by_login = {self.slug(n): n
                         for n in list(self.agents) + list(self.machinery)}

    def slug(self, name):
        return self.project.slug(name)

    def who(self, login):
        """The name a login maps to, or the login itself."""
        login = strip_bot(login)
        return self.by_login.get(login, login or "ghost")

    def login_of(self, who):
        """The login, without "[bot]", of a name or of a plain login."""
        if who in self.agents or who in self.machinery:
            return self.slug(who)
        return (who or "").lower()

    def is_agent(self, who):
        return who in self.agents

    def signatures(self):
        """Every sign-off line an agent or the Merger ends a comment
        with."""
        return {"— " + n for n in list(self.agents) + list(self.machinery)}

    def session_name(self, who):
        return self.project.session_name(who)

    def sessions(self, who):
        """Where her turns go: her session, then her twins', or her
        stand-in's when she is `away`."""
        return self.project.sessions(self.stand_in(who))

    def stand_in(self, who):
        """Who works for her: her `away` stand-in, else herself."""
        return self.project.stand_in(who) if self.is_agent(who) else who

    def reviewers(self):
        """Every agent of kind `reviewer`, in the configuration's order."""
        return self.project.reviewers()

    def areas(self, who):
        """Her `areas`, {"paths": [globs], "labels": [names]}, or None
        without them. The default rules don't read them: a module's
        offer by area does."""
        return self.project.areas(who)

    def offered(self, who):
        """Whether she may be offered idle work (rules 15 and 16): not
        with `"offer": false`."""
        return self.project.offered(who)

    def handed_over(self, who):
        """Whether rule 16 may ask for one of her unstarted issues to
        be handed on: not with `"hand_over": false`."""
        return self.project.handed_over(who)

    def reviewer_logins(self):
        return {self.slug(n) for n in self.reviewers()}

    def reviewer_for(self, pr):
        """The reviewer whose `reviews` globs match the most changed
        lines of `pr`, leaving out its author. A tie, and lines no
        reviewer's globs match, go to the first listed. Reviewers with
        the same globs share that work: the pull request goes to one of
        them by its number, so each takes every other one and a pull
        request keeps its reviewer. A reviewer who is `away` is left
        out, and her stand-in reviews her globs too. None when no
        reviewer but the author exists."""
        author = self.who(author_of(pr))
        names = [n for n in self.reviewers()
                 if n != author and self.stand_in(n) == n]
        if not names:
            return None

        def globs_of(name):
            return sorted({g for n in self.reviewers()
                           if self.stand_in(n) == name
                           for g in self.agents[n].get("reviews") or []})
        globs_by = {n: globs_of(n) for n in names}
        score = dict.fromkeys(names, 0)
        for f in pr.get("files") or []:
            lines = (f.get("additions") or 0) + (f.get("deletions") or 0)
            path = f.get("path") or ""
            owner = next((n for n in names if any(
                fnmatch.fnmatchcase(path, glob) for glob in globs_by[n])),
                names[0])
            score[owner] += lines
        best = max(names, key=lambda n: (score[n], -names.index(n)))
        globs = globs_by[best]
        peers = [n for n in names if globs and globs_by[n] == globs]
        if not peers:
            return best
        return peers[(pr.get("number") or 0) % len(peers)]


def strip_bot(login):
    """A login lowercased, without the "[bot]" REST adds and GraphQL
    leaves off."""
    login = (login or "").lower()
    return login[:-len("[bot]")] if login.endswith("[bot]") else login


def author_of(node):
    return strip_bot(((node or {}).get("author") or {}).get("login"))


# --- the rules --------------------------------------------------------------


def labels_of(item):
    return [l.get("name") or "" for l in item.get("labels") or []]


def quiet(item):
    """The first of `router.quiet_labels` the item has, or None."""
    labels = labels_of(item)
    return next((l for l in QUIET_LABELS if l in labels), None)


def owner_of(item):
    """The Name of the first `Owner:<Name>` label, by name, or None."""
    for name in sorted(labels_of(item)):
        if name.startswith(OWNER_PREFIX) and name[len(OWNER_PREFIX):].strip():
            return name[len(OWNER_PREFIX):].strip()
    return None


def issue_owner(issue, roster):
    """Whose issue it is. Without `router.owners`, the `Owner:` label's
    name, whoever it names (or None). With it (designs/0008): the agent
    the label names, else the author when an agent, else None: unowned.
    A label naming no agent is passed over."""
    labelled = owner_of(issue)
    if OWNERS is None:
        return labelled
    if labelled and roster.is_agent(labelled):
        return labelled
    author = roster.who(author_of(issue))
    return author if roster.is_agent(author) else None


def unowned(issue, roster):
    """Rule 18: an unowned issue is `owners.triage`'s turn, or surfaced
    without one. The event is when it was created or its `Owner:`
    labels last changed, so a label taken off asks again."""
    n = issue["number"]
    labelled = owner_of(issue)
    why = ("its %s label names nobody" % (OWNER_PREFIX + labelled)
           if labelled else "has no owner")
    triage = OWNERS["triage"]
    if not triage:
        return nobody(n, 18, why, kind="surface")
    changed = [e.get("createdAt") or "" for e in (
        (issue.get("ownerLabels") or {}).get("nodes") or [])
        if ((e or {}).get("label") or {}).get("name", "").startswith(
            OWNER_PREFIX)]
    event = max([issue.get("createdAt") or ""] + changed)
    return turn(n, triage, 18, event, "%s: label it %s<Name>" % (
        why, OWNER_PREFIX))


# How many issues the daily list of unowned issues names.
UNOWNED_LIST = 30


def unowned_list(ctx):
    """Rule 25: once a day, `owners.triage`'s list of the open issues
    with no owner, no waiting label and no quiet label, oldest first,
    with their titles; nothing when there are none. The event is the
    day, so it is said once a day."""
    found = [i for i in sorted(ctx.issues, key=lambda i: (
                 i.get("createdAt") or "", i["number"]))
             if is_issue(i) and issue_owner(i, ctx.roster) is None
             and not quiet(i)
             and not any(l.startswith(WAITING_PREFIX) or l in (
                 WAITING_OWNER, WAITING_EXTERNAL) for l in labels_of(i))]
    if not found:
        return []
    listed = "; ".join("#%d%s" % (i["number"], ' "%s"' % i["title"].strip()
                                   if (i.get("title") or "").strip() else "")
                       for i in found[:UNOWNED_LIST])
    more = len(found) - UNOWNED_LIST
    return [Decision(
        None, OWNERS["triage"], 25, "unowned %s" % ctx.when.strftime(
            "%Y-%m-%d"),
        "%s with no owner, oldest first: %s%s. Give each an %s<Name> "
        "label, or a waiting label." % (
            counted(len(found), "open issue", "open issues"), listed,
            "; and %d more" % more if more > 0 else "", OWNER_PREFIX),
        reminder=ONCE)]


def last_by(items, logins, stamp="createdAt"):
    """The newest `stamp` of the `items` written by one of `logins`, or
    "" when there is none. GitHub's UTC times compare as strings."""
    return max((i.get(stamp) or "" for i in items
                if author_of(i) in logins), default="")


def status_of(pr):
    """The newest Merger-posted HEAD_CONTEXT context on the head commit,
    or, when there is none, its newest STATUS_CONTEXT one (a train's
    own pull request, whose top the full check runs); None when there
    is neither."""
    nodes = (pr.get("headCommit") or {}).get("nodes") or []
    commit = (nodes[-1] or {}).get("commit") if nodes else None
    if not commit or commit.get("oid") != pr.get("headRefOid"):
        return None
    contexts = ((commit.get("status") or {}).get("contexts")) or []
    for wanted in dict.fromkeys((HEAD_CONTEXT, STATUS_CONTEXT)):
        status = None
        for ctx in contexts:
            creator = strip_bot((ctx.get("creator") or {}).get("login"))
            if (ctx.get("context") == wanted
                    and creator == strip_bot(merger.STATUS_CREATOR)
                    and (status is None or (ctx.get("createdAt") or "")
                         > (status.get("createdAt") or ""))):
                status = ctx
        if status is not None:
            return status
    return None


def commit_of(review):
    return (review.get("commit") or {}).get("oid") or ""


def at_head(review, pr):
    """True when `review` was made at the pull request's head commit."""
    return commit_of(review) == pr.get("headRefOid")


def covers_head(review, pr):
    """True when `review` was made at the head, or every commit after
    its own on the pull request is a merge (two parents): the Merger's
    update-branch merges of main. A commit not one of the pull request's
    (last 100) commits covers nothing."""
    if at_head(review, pr):
        return True
    oids = [((n or {}).get("commit") or {})
            for n in (pr.get("commits") or {}).get("nodes") or []]
    at = [i for i, c in enumerate(oids) if c.get("oid") == commit_of(review)]
    if not at or not oids or oids[-1].get("oid") != pr.get("headRefOid"):
        return False
    return all(((c.get("parents") or {}).get("totalCount") or 0) == 2
               for c in oids[at[-1] + 1:])


def signed_by_agent(comment, roster):
    """True when the comment's last non-empty line is an agent's or the
    Merger's sign-off."""
    lines = [l.strip() for l in (comment.get("body") or "").splitlines()
             if l.strip()]
    return bool(lines) and lines[-1] in roster.signatures()


def turn(number, who, rule, event, line, reminder=None):
    return {"item": number, "who": who, "rule": rule, "event": event,
            "line": "#%d %s" % (number, line), "reminder": reminder}


def nobody(number, rule, why, kind="turn"):
    return {"item": number, "who": None, "rule": rule, "why": why,
            "kind": kind}


def route_pr(pr, roster, when=None):
    """The turn for one pull request, as `turn` or `nobody` builds it.
    `when` is the run's clock, for rule 0c; it defaults to now. Rule 26
    (designs/0061) speaks only where rules 4, 5 and 6 give nobody the
    turn: red or pending and blocked, or the Merger's."""
    decided = route_pr_rules(pr, roster, when)
    if decided.get("who") is None and decided.get("rule") in (4, 5, 6):
        stale = stale_blocker(pr, roster.who(author_of(pr)), when)
        if stale:
            return stale
    return decided


def route_pr_rules(pr, roster, when=None):
    """`route_pr` without rule 26."""
    n, head = pr["number"], pr.get("headRefOid") or ""
    labels = labels_of(pr)
    # `router.quiet_labels`, before every rule.
    hushed = quiet(pr)
    if hushed:
        return nobody(n, None, "quiet: " + hushed)
    # Rules 0a, 0b and 0c, before rule 1: a draft can be stuck too.
    # Rule 2 reuses `when` for the hand-back's time, a string.
    now = when or merger.now_utc()
    stuck = stuck_pr(pr, roster, now)
    if stuck:
        return stuck
    # Rule 1.
    if pr.get("isDraft"):
        return nobody(n, 1, "draft")
    branch = pr.get("headRefName") or ""
    if merger.TRAIN_BRANCH and branch.startswith(merger.TRAIN_BRANCH):
        return nobody(n, 1, "the Merger's train")
    for label in (WAITING_OWNER, WAITING_EXTERNAL):
        if label in labels:
            return nobody(n, 1, label)
    author_login = author_of(pr)
    author = roster.who(author_login)
    reviewer_logins = roster.reviewer_logins() - {strip_bot(author_login)}
    status = status_of(pr)
    reviews = [r for r in pr.get("reviews") or [] if r.get("submittedAt")]
    comments = pr.get("comments") or []
    spoke = max(last_by(comments, {author_login}),
                last_by(reviews, {author_login}, "submittedAt"))

    # Rule 2. A hand-back names the head it judged ("Not merging
    # <head[:10]>:"), and holds only while that is still the head: a push
    # is neither a comment nor a review, so without this a fixed and
    # green head would stay the author's for ever.
    handed = [c for c in comments
              if author_of(c) == roster.login_of(MERGER)]
    if handed:
        back = max(handed, key=lambda c: c.get("createdAt") or "")
        when = back.get("createdAt") or ""
        newest_review = max((r["submittedAt"] for r in reviews), default="")
        judged = HAND_BACK_RE.search(back.get("body") or "")
        if (judged and head.startswith(judged.group(1))
                and when > newest_review and when > spoke):
            to = author
            if (back.get("body") or "").lstrip().startswith("Not-a-review"):
                approval = merger.approval_of(dict(pr, reviews=reviews),
                                              roster.reviewer_logins())
                to = (roster.who(author_of(approval)) if approval
                      else roster.reviewer_for(pr) or roster.reviewers()[0])
                # The reviewer has answered it since (a re-read, an
                # approval armed for a pending check): that is its
                # answer until the Merger speaks again (agent-forge #530).
                said = last_by(comments, {roster.login_of(to)})
                if said > when:
                    return nobody(n, 2, "%s has answered the hand-back"
                                  % to)
            return turn(n, to, 2, when, "the Merger handed it back "
                        "(comment %s)" % back.get("databaseId"))
    # Rule 3. A request for changes stands until its reviewer's next
    # verdict, whatever else is said or pushed: the Merger's merges of
    # main after it, and another reviewer's approval, don't lift it.
    theirs = [r for r in reviews
              if strip_bot(author_of(r)) in reviewer_logins]
    newest = max(theirs, key=lambda r: r["submittedAt"]) if theirs else None
    standing = merger.changes_requested(
        dict(pr, reviews=reviews),
        reviewer_logins | ({OWNER} if OWNER else set()))
    answered = [r for r in standing
                if spoke > r["submittedAt"] or not covers_head(r, pr)]
    for request in standing:
        if request not in answered:
            return turn(n, author, 3, request["submittedAt"],
                        "%s asked for changes (review %s)" % (
                            roster.who(author_of(request)),
                            request.get("databaseId")))
    if (newest is not None and at_head(newest, pr)
            and newest.get("state") == "COMMENTED"
            and spoke <= newest["submittedAt"]):
        return turn(n, author, 3, newest["submittedAt"],
                    "%s commented (review %s)" % (
                        roster.who(author_of(newest)),
                        newest.get("databaseId")))
    state = ((status or {}).get("state") or "").lower()
    # Rule 4. A blocked red is the Merger's to hold (rule 14: "the
    # Merger holds a blocked one"), not a turn that rule 15 repeats.
    if state in ("failure", "error") and blocked(pr):
        return nobody(n, 4, "red, and blocked by %s: the Merger holds it"
                      % ", ".join("#%d" % b for b in open_blockers(pr)))
    if state in ("failure", "error"):
        hold = merger_hold(handed, head, spoke, now)
        if hold is not None:
            return nobody(n, 4, "red, and the Merger holds it (comment %s)"
                          % hold.get("databaseId"))
        return turn(n, author, 4, status.get("createdAt") or head,
                    "%s is %s at %s" % (status.get("context")
                                        or HEAD_CONTEXT, state, head[:7]))
    # Rule 27 (designs/0063): an unreviewed head whose check has waited
    # the cap is its reviewer's, to arm, so it can go with the approved.
    if state == "pending" and REVIEW_WAITING is not None:
        late = waiting_unreviewed(pr, status, theirs, roster, now)
        if late:
            who, minutes = late
            return turn(n, who, 27, status.get("createdAt") or head,
                        "its check has waited %d minutes at %s, with no "
                        "review: review it now and arm it, so it can run"
                        % (minutes, head[:7]))
    # Rule 5.
    if state != "success":
        return nobody(n, 5, "%s is %s" % (HEAD_CONTEXT, state or "absent"))
    # Rule 23 (agent-forge #274): with merge.mode manual, a green pull
    # request nothing holds is its author's to merge.
    if MANUAL:
        if waits(pr, when or merger.now_utc()):
            return nobody(n, 23, "green, and waits for what it names")
        return turn(n, author, 23, status.get("createdAt") or head,
                    "is green at %s: check it with forge-merger --ready %d, "
                    "then merge it, or say why not" % (head[:7], n))
    # Rule 6. With merge.approval "green" (2026-11-13), the head
    # approves itself, so a green one nothing holds is the Merger's.
    if GREEN_APPROVES and not standing and not merger.said_since(
            dict(pr, reviews=reviews, comments=comments),
            merger.green_approval(pr)):
        return nobody(n, 6, "the Merger's: green, and green is approval")
    if (not standing and newest is not None
            and newest.get("state") == "APPROVED"
            and covers_head(newest, pr)
            and not merger.said_since(dict(pr, reviews=reviews,
                                           comments=comments), newest)):
        return nobody(n, 6, "the Merger's: approved, nothing said since")
    # Rule 7 (agent-forge #374). When no reviewer but its author
    # exists, a green pull request is the author's: nobody else will
    # ever pick it up, and a surface sat for days.
    reviewer = roster.reviewer_for(pr)
    if reviewer is None:
        return turn(n, author, 7, status.get("createdAt") or head,
                    "is green at %s, and nobody but you can review it: "
                    "merge it, close it, or ask the owner" % head[:7])
    # agent-forge #745: `labels.armed` is a reviewer's approval waiting
    # for a green check (designs/0064), posted then by the Merger. The
    # review is done, so no rule 8 turn: with a slow check (one Mac) the
    # idle offer handed the same armed pull requests back to their
    # reviewers every 15 minutes for hours.
    if ARMED and ARMED in labels:
        return nobody(n, 8, "its approval is armed (%s): it posts at "
                      "green" % ARMED)
    # Rule 8. A standing request the author has answered (a comment, or
    # a commit that isn't a merge) is its reviewer's to review again.
    if standing:
        request = standing[0]
        who = roster.who(author_of(request))
        # An agent that can push counts too, as for forge-merger, which
        # holds the pull request on its request just the same: without
        # its re-review it was nobody's, and sat (agent-forge,
        # 2026-11-20). The owner, or anyone else, is still nobody's.
        if strip_bot(author_of(request)) not in reviewer_logins \
                and not roster.is_agent(who):
            return nobody(n, 8, "answered %s's request for changes" % who)
        since = max(status.get("createdAt") or "", spoke,
                    request["submittedAt"])
        # agent-forge #515: the reviewer has said something since (that
        # the request waits for evidence, say): that is its answer until
        # the author pushes or speaks again.
        said = max(last_by(comments, {author_of(request)}),
                   last_by([r for r in reviews if r is not request],
                           {author_of(request)}, "submittedAt"))
        if said > since:
            return nobody(n, 8, "%s has said since it went green" % who)
        return turn(n, who, 8, since,
                    "needs your review again: you asked for changes "
                    "(review %s), green at %s" % (request.get("databaseId"),
                                                  head[:7]))
    # Someone other than the author spoke after the approval: the Merger
    # holds it until a newer approval, so it is the approver's to read.
    if (newest is not None and newest.get("state") == "APPROVED"
            and covers_head(newest, pr)):
        said = merger.said_since(dict(pr, reviews=reviews,
                                      comments=comments), newest)
        if said:
            who, at, kind = said[-1]
            return turn(n, roster.who(author_of(newest)), 8, at,
                        "%s's %s came after your approval, so the Merger "
                        "holds it: approve again if nothing needs to change"
                        % (roster.who(who), kind))
    seen = [r for r in theirs if at_head(r, pr) or (
        r.get("state") == "APPROVED" and covers_head(r, pr))]
    last = max((r["submittedAt"] for r in seen), default=None)
    if last is None or spoke > last:
        # The owner's review is an event too: a reviewer who waits for
        # the owner's approval on a code-owned path is woken by it.
        owned = last_by(reviews, {OWNER}, "submittedAt") if OWNER else ""
        since = max(status.get("createdAt") or "", spoke, owned)
        # agent-forge #530, as #515 above: the reviewer has said
        # something since (it holds for a Blocked-by, say).
        if reviewer and last_by(comments,
                                {roster.login_of(reviewer)}) > since:
            return nobody(n, 8, "%s has said since it went green"
                          % reviewer)
        return turn(n, reviewer, 8, since,
                    "needs your review (green at %s)" % head[:7])
    return nobody(n, None, "no rule matched")


# --- stuck pull requests (rules 0a, 0b and 0c) ------------------------------


def stuck_pr(pr, roster, when):
    """Rules 0a, 0b and 0c, each when `router.stuck` turns it on: the
    author's turn for a pull request nothing else would wake anyone
    for, said once for its event, else None."""
    n = pr["number"]
    author = roster.who(author_of(pr))
    # Rule 0a. `baseOpen` is the `bases` lookup's: False only when
    # GitHub said no open pull request has the base as its head.
    base = pr.get("baseRefName") or ""
    if (RETARGET and base and base != merger.MAIN
            and pr.get("baseOpen") is False):
        return turn(n, author, "0a", "base " + base,
                    "is based on %s, and no open pull request has %s as "
                    "its head: what it was stacked on has merged or "
                    "closed, or never was. Retarget it to %s, merging %s "
                    "into it first "
                    "if needed." % (base, base, merger.MAIN, merger.MAIN),
                    reminder=ONCE)
    # Rule 0b.
    if SELF_BLOCKED:
        both = sorted(merger.blockers_of(pr) & closing_of(pr))
        if both:
            k = both[0]
            return turn(n, author, "0b",
                        pr.get("lastEditedAt") or pr.get("createdAt") or "",
                        "says Blocked-by: #%d, which it closes: #%d stays "
                        "open until it merges, so the Merger can never take "
                        "it. Replace the line with `Closes #%d`." % (k, k, k),
                        reminder=ONCE)
    # Rule 0c. A last activity that can't be read is never idle.
    if DRAFT_HOURS and pr.get("isDraft"):
        last = last_activity(pr)
        since = parse_stamp(last)
        if since is None or waits(pr, when):
            return None
        hours = int((when - since).total_seconds() // 3600)
        if hours >= DRAFT_HOURS:
            return turn(n, author, "0c", last,
                        "has been a draft with nothing new for %s (since "
                        "%s), and records no wait. Un-draft it, or record "
                        "what it waits for: a Blocked-by: line, a "
                        "Defer-until: line or a %s* label." % (
                            counted(hours, "hour", "hours"),
                            since_text(last, when), WAITING_PREFIX),
                        reminder=ONCE)
    return None


def closing_of(pr):
    """The issue numbers GitHub says the pull request closes."""
    refs = pr.get("closingIssuesReferences") or {}
    nodes = refs.get("nodes") if isinstance(refs, dict) else refs
    return {n.get("number") for n in nodes or [] if isinstance(n, dict)}


# --- what goes first (designs/0054) -------------------------------------------


def owner_marked_urgent(issue):
    """Whether `issue` carries `labels.urgent` and the owner put it on:
    the last time the label went on, the owner did it."""
    if not URGENT or URGENT not in labels_of(issue):
        return False
    events = issue.get("urgentLabels") or {}
    nodes = events.get("nodes") if isinstance(events, dict) else events
    last = None
    for node in nodes or []:
        if isinstance(node, dict) \
                and (node.get("label") or {}).get("name") == URGENT:
            last = node
    return last is not None and (strip_bot(
        (last.get("actor") or {}).get("login")) or "").lower() == OWNER


def urgent_issues(ctx):
    """The open issues the owner marked `labels.urgent`."""
    return {i["number"] for i in ctx.issues if owner_marked_urgent(i)}


def bug_issues(ctx):
    """The open issues carrying `labels.bug`."""
    return {i["number"] for i in ctx.issues
            if BUG and BUG in labels_of(i)}


def is_pr(item):
    return item.get("__typename") == "PullRequest" \
        or "headRefOid" in item


def urgent_item(item, ctx):
    """designs/0054: an issue the owner marked urgent, or a pull request
    carrying the label or closing such an issue."""
    if not URGENT:
        return False
    if is_pr(item):
        return URGENT in labels_of(item) \
            or bool(closing_of(item) & urgent_issues(ctx))
    return owner_marked_urgent(item)


def rank(item, ctx):
    """An item's tier, lowest first (designs/0054): 0 urgent, 1 a pull
    request fixing the red nightly or (with `router.red_first`) a red
    build, 2 a bug, or a pull request closing one, 3 the rest. Within a
    tier, oldest first."""
    if urgent_item(item, ctx):
        return 0
    if is_pr(item):
        if item.get("number") in merger.NIGHTLY_FIXES:
            return 1
        if BUG and (BUG in labels_of(item)
                    or closing_of(item) & bug_issues(ctx)):
            return 2
        return 3
    if red_build(item) is not None:
        return 1
    return 2 if BUG and BUG in labels_of(item) else 3


def first_mark(number, ctx):
    """What ends a wake's line for an item that goes first, else ""."""
    node = next((n for n in ctx.prs + ctx.issues
                 if n.get("number") == number), None)
    if node is not None and urgent_item(node, ctx):
        return " (urgent: first)"
    if number in merger.NIGHTLY_FIXES:
        return " (fixes the red nightly: first)"
    return ""


def each_run(ctx):
    """designs/0054: put `labels.urgent` on each open pull request that
    closes an issue the owner marked urgent, so the Merger and the build
    check take it first too."""
    if not URGENT:
        return ()
    urgent = urgent_issues(ctx)
    return [AddLabel(pr["number"], URGENT) for pr in ctx.prs
            if closing_of(pr) & urgent and URGENT not in labels_of(pr)]


def merger_hold(handed, head, spoke, when):
    """Rule 4: the Merger's newest comment of `handed` (its comments on
    the pull request) when it holds `head` ("Holding <head>:"), is newer
    than `spoke` (the author's last word) and younger than the Merger's
    right of way (`merger.ROW_FOR`); else None. The bound keeps a hold
    whose end the Merger never reports from hiding the red for ever."""
    if not handed:
        return None
    newest = max(handed, key=lambda c: c.get("createdAt") or "")
    at = newest.get("createdAt") or ""
    held = HOLD_RE.search(newest.get("body") or "")
    if not held or not head.startswith(held.group(1)) or at <= spoke:
        return None
    try:
        since = datetime.datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when - since >= merger.ROW_FOR:
        return None
    return newest


def waiting_unreviewed(pr, status, theirs, roster, when):
    """Rule 27: (reviewer, minutes) when `pr`'s head has a pending check
    REVIEW_WAITING old or older, no review of `theirs` at the head (or
    an approval covering it), and its reviewer hasn't commented since
    the head's commit; else None."""
    try:
        pending = datetime.datetime.fromisoformat(
            (status.get("createdAt") or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if when - pending < REVIEW_WAITING:
        return None
    if any(at_head(r, pr) or (r.get("state") == "APPROVED"
                              and covers_head(r, pr)) for r in theirs):
        return None
    reviewer = roster.reviewer_for(pr)
    if reviewer is None:
        return None
    nodes = (pr.get("headCommit") or {}).get("nodes") or []
    commit = ((nodes[-1] or {}).get("commit") or {}) if nodes else {}
    if last_by(pr.get("comments") or [], {roster.login_of(reviewer)}) > (
            commit.get("committedDate") or ""):
        return None
    return reviewer, int((when - pending).total_seconds() // 60)


def last_activity(pr):
    """The newest of the head's commit date, the body's last edit (or
    the pull request's creation) and anything its author said."""
    nodes = (pr.get("headCommit") or {}).get("nodes") or []
    commit = ((nodes[-1] or {}).get("commit") or {}) if nodes else {}
    mine = {author_of(pr)}
    reviews = [r for r in pr.get("reviews") or [] if r.get("submittedAt")]
    return max(commit.get("committedDate") or "",
               pr.get("lastEditedAt") or pr.get("createdAt") or "",
               last_by(pr.get("comments") or [], mine),
               last_by(reviews, mine, "submittedAt"))


def waits(pr, when):
    """Whether a pull request records what it waits for at `when`: a
    `Blocked-by:` item still open (as `blocked` reads it), a
    `Defer-until:` still to come, or a `Status:waiting-*` label."""
    if any(l.startswith(WAITING_PREFIX) for l in labels_of(pr)):
        return True
    if blocked(pr):
        return True
    until = deferred_until(pr)
    return until is not None and until > when


def deferred_until(pr):
    """The time of the newest `Defer-until:` line on the pull request,
    found as the Merger finds it (`texts_of`: the body dated by its last
    edit, then comments and reviews by time), or None when there is none
    or it is not a time. A body edited after a comment's line is the
    newer text (agent-forge #522: an expired comment's line outranked a
    later body edit, and the issue was offered as unstarted)."""
    latest = None
    for _, text in merger.texts_of(pr):
        found = merger.DEFER_ANY_RE.findall(merger.markers_of(text))
        if found:
            latest = found[-1]
    return None if latest is None else merger.parse_defer(latest)


# --- issues -----------------------------------------------------------------


def route_issue(issue, roster, ctx=None):
    """The turn for one issue, as `turn` or `nobody` builds it. `ctx`,
    the run's, is what rule 20 reads the open pull requests and the
    clock from; without it rule 20 never applies."""
    n = issue["number"]
    labels = labels_of(issue)
    comments = issue.get("comments") or []
    owner = issue_owner(issue, roster)
    # `router.quiet_labels`, before every rule.
    hushed = quiet(issue)
    if hushed:
        return nobody(n, None, "quiet: " + hushed)
    # Rule 9.
    if WAITING_EXTERNAL in labels:
        return nobody(n, 9, WAITING_EXTERNAL)
    if WAITING_OWNER in labels:
        # Rule 10.
        answered = owner_answered(n, issue, owner, comments, roster, 10)
        # Rule 11.
        return answered or nobody(n, 11, WAITING_OWNER)
    # Rule 18, with `router.owners`: nothing below can wake anyone.
    if OWNERS is not None and owner is None:
        return unowned(issue, roster)
    # Rule 20, with `router.red_first`.
    red = red_turn(issue, owner, comments, roster, ctx)
    if red:
        return red
    # Rule 12.
    if owner:
        mine = {roster.login_of(owner)}
        theirs = last_by(comments, mine)
        others = [c for c in comments if author_of(c) not in mine
                  and (c.get("createdAt") or "") > theirs]
        if others:
            newest = max(others, key=lambda c: c.get("createdAt") or "")
            return turn(n, owner, 12, newest["createdAt"],
                        "has a comment by %s (comment %s)" % (
                            roster.who(author_of(newest)),
                            newest.get("databaseId")))
    # Rule 13: the owner usually takes the waiting label off when
    # answering, which ends rule 10.
    if not owner:
        answered = owner_answered(n, issue, None, comments, roster, 13)
        if answered:
            return answered
    # Rule 14.
    unblocked = unblocked_by(issue, owner, comments, roster)
    if unblocked:
        return unblocked
    # Rule 24.
    lapsed = deferral_passed(issue, owner, ctx)
    if lapsed:
        return lapsed
    # Rule 26 (designs/0061).
    stale = stale_blocker(issue, owner or roster.who(author_of(issue)),
                          ctx.when if ctx is not None else None)
    if stale:
        return stale
    return nobody(n, None, "no rule matched")


def deferral_passed(issue, owner, ctx):
    """Rule 24: the owner's turn while the issue's newest `Defer-until:`
    has passed and neither the project's owner nor an agent has
    commented since that time, else None. Not for an issue with a
    waiting label or one still blocked by an open item, nor for one
    waiting for a nightly (rule 22's) unless the deferral is later
    than the newest published nightly's builds: an owner who set a time
    for a turn on those builds is woken at it (agent-forge #482). The
    event is the deferral's time, so it is woken once and reminded about
    hourly until someone comments or the deferral is moved."""
    if ctx is None or not owner:
        return None
    if any(l.startswith(WAITING_PREFIX) for l in labels_of(issue)) \
            or blocked(issue):
        return None
    until = deferred_until(issue)
    if until is None or until > ctx.when:
        return None
    if awaits_nightly(issue) and not deferred_past_nightly(issue):
        return None
    stamp = until.astimezone(datetime.timezone.utc).strftime(STAMP)
    said = [as_stamp(c.get("createdAt"))
            for c in issue.get("comments") or ()
            if author_of(c) in BLOCKER_WRITERS]
    if any(t and t > stamp for t in said):
        return None
    d = turn(issue["number"], owner, 24, stamp, "", reminder=HOURLY)
    d["line"] = "#%d's Defer-until (%s) has passed: act on it, or set a " \
        "new one." % (issue["number"], since_text(stamp, ctx.when))
    return d


# Rules 14 and 22 go on reminding while what they say stays true: a
# stale `Blocked-by:` line, or a nightly check due and untouched, is
# still the owner's to deal with however long ago the first wake was.
HOURLY = Reminder(3600.0, 3600.0, 0.1)


def unblocked_by(issue, owner, comments, roster):
    """Rule 14: the item owner's turn while every item its `Blocked-by:`
    lines name is closed or merged, else None. The event is the last
    close, so the turn is woken once and then reminded about hourly
    until the lines are cleared or name something open again."""
    named, said = issue_blocker_state(issue)
    known = {b: info for b, info in (issue.get("blockedBy") or {}).items()
             if b in named and info}
    if not known or any(i.get("state") == "OPEN" for i in known.values()):
        return None
    event = max((i.get("closedAt") or "" for i in known.values()),
                default="")
    if not event:
        return None
    who = owner or roster.who(author_of(issue))
    names = ", ".join("#%d" % b for b in sorted(known))
    return turn(issue["number"], who, 14, event,
                "says Blocked-by: %s, but %s closed or merged: carry on "
                "with it, and replace the line with what it waits for now, "
                "or Blocked-by: none." % (
                    names, "it is" if len(known) == 1 else "they are all"),
                reminder=HOURLY)


def stale_blocker(item, who, when=None):
    """Rule 26 (designs/0061), with `router.stale_blocker`: the item
    owner's turn when one of its `Blocked-by:` lines names an issue that
    is still open, and a pull request referencing that issue merged
    after the line was written; else None. It asks once per blocker
    (agent-forge #560, #571): the event is that blocker's first such
    merge, so later merges referencing it ask nothing more, and a
    comment by the project's owner or an agent after that first merge
    answers it for good (else the idle nudge, which lists standing
    turns, re-sent it). Changing what the lines name starts afresh;
    restating the same numbers does not (agent-forge #624). Of several
    blockers still unanswered, the one whose first merge is oldest is
    asked about first; nothing reminds. Not while the item's
    `Defer-until:` is still to come at `when`."""
    if not STALE_BLOCKER:
        return None
    # A `Defer-until:` still to come is the owner's own answer to when to
    # look again (agent-forge #522: one asked six times in a day, each
    # merge that referenced the blocker, while deferred to the morning).
    until = deferred_until(item)
    now = when or datetime.datetime.now(datetime.timezone.utc)
    if until is not None and until > now:
        return None
    named, written = issue_blocker_state(item)
    known = item.get("blockedBy") or {}
    since = written or item.get("lastEditedAt") or item.get("createdAt") \
        or ""
    # Answered: the project's owner or an agent spoke on the item after
    # a blocker's first merge (leaving the line and saying why, say).
    said = [as_stamp(c.get("createdAt"))
            for c in item.get("comments") or ()
            if author_of(c) in BLOCKER_WRITERS]
    asked = []
    for b in sorted(named):
        info = known.get(b) or {}
        if info.get("state") != "OPEN":
            continue
        merges = sorted((ref.get("mergedAt") or "", ref.get("number"))
                        for ref in info.get("mergedRefs") or ()
                        if (ref.get("mergedAt") or "") > since
                        and ref.get("number") != item["number"])
        if not merges:
            continue
        at, number = merges[0]
        if any(t and t > at for t in said):
            continue
        asked.append((at, b, number, len(merges)))
    if not asked:
        return None
    at, b, number, count = min(asked)
    more = "" if count == 1 else " (and %s since)" % counted(
        count - 1, "other", "others")
    return turn(item["number"], who, 26, at,
                "says Blocked-by: #%d, which is open, but #%d, which "
                "references it, merged at %s%s. If #%d's code in the "
                "default branch is all this waits for, remove the line or "
                "write what it waits for now; if it really waits for #%d "
                "to close, leave it and say so here once: later merges "
                "won't ask again." % (b, number, at[:16].replace("T", " "),
                                      more, b, b))


def owner_answered(n, issue, owner, comments, roster, rule):
    """The item owner's turn (`Owner:<Name>`, else the issue's author)
    when a comment by the project's owner is newer than the newest by
    any agent, else None. Not only the item owner's: when another agent
    posts the ask (a lead writing up a change on someone's issue), an
    owner comment between the two answered an earlier ask, not this one
    (agent-forge #637)."""
    who = owner or roster.who(author_of(issue))
    theirs = last_by(comments, {roster.login_of(who)} |
                     {roster.login_of(a) for a in roster.agents})
    answers = [c for c in comments if author_of(c) == OWNER
               and (c.get("createdAt") or "") > theirs
               and not signed_by_agent(c, roster)]
    if not answers:
        return None
    newest = max(answers, key=lambda c: c.get("createdAt") or "")
    return turn(n, who, rule, newest["createdAt"],
                "%s answered (comment %s)" % (OWNER, newest.get("databaseId")))

# --- the interface ----------------------------------------------------------


def as_decision(d):
    """A `turn` or `nobody` dict as the engine's Decision: nobody's
    reason goes in `suppressed`, with its kind (a surface, say)."""
    if d["who"] is None:
        return Decision(d["item"], None, d["rule"], None, None,
                        kind=d["kind"], suppressed=d["why"])
    return Decision(d["item"], d["who"], d["rule"], d["event"], d["line"],
                    reminder=d.get("reminder"))


def decide(item, ctx):
    """The decisions for an open item: the one its rules give, and for
    an issue, with `router.nightly_wake`, rule 22's beside it."""
    if item.get("__typename") == "PullRequest":
        return [as_decision(route_pr(item, ctx.roster, ctx.when))]
    decisions = [as_decision(route_issue(item, ctx.roster, ctx))]
    woken = nightly_turn(item, ctx.roster, ctx)
    if woken:
        decisions.append(as_decision(woken))
    return decisions


# A decision rests on nothing a later fetch could change but GitHub.
recheck = decide


def sweep(ctx):
    """Rules 15 and 16, the idle offer, rule 21, a red build's fallback
    (which needs the idle offer too), rule 17, the merge notice, and
    rule 19, the paths no reviewer covers, and rule 28, an agent's
    untouched issues, each when it is configured;
    nothing on a run started by an event
    (`ctx.only`), whose items are all it may decide about. An agent
    rule 21 offers a red build to is offered nothing else that run."""
    if ctx.only is not None:
        return []
    decisions = []
    if IDLE_OFFER is not None:
        taken = set()
        if RED_FIRST is not None:
            fallbacks, taken = red_fallbacks(ctx)
            decisions += fallbacks
        decisions += idle_offers(ctx, skip=taken)
    if OWNERS is not None and OWNERS.get("triage"):
        decisions += unowned_list(ctx)
    if MERGE_NOTICE is not None:
        decisions += merge_notices(ctx)
    if UNREVIEWED is not None:
        decisions += unreviewed(ctx)
    if BUSY_BACKLOG is not None:
        decisions += busy_backlogs(ctx)
    return decisions


def author(node, ctx):
    """Who wrote `node`, by login: the configuration's name for an App,
    else the login."""
    return ctx.roster.who(author_of(node))


def summary(ctx):
    """The run's tally of issues waiting on the owner."""
    waiting = sum(1 for i in ctx.issues if WAITING_OWNER in labels_of(i))
    return "%d waiting on %s" % (waiting, OWNER)


# --- the idle offer (rules 15 and 16) -----------------------------------------


def parse_stamp(stamp):
    """A directory time ("2026-10-10T14:10:00Z") as an aware datetime,
    or None."""
    try:
        return datetime.datetime.strptime(
            stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def idle_agents(ctx):
    """{agent: when its idle period began (the directory's string)} for
    each agent the directory shows idle: see `idle_sweep`."""
    return {agent: stamp for agent, (stamp, _) in idle_sweep(ctx).items()}


def idle_sweep(ctx):
    """{agent: (when its idle period began, the directory's string;
    whether a background task still runs)} for each agent the directory
    shows idle: `idle` for at least `idle_minutes`, or, with
    `shell_minutes` set, `shell` (its turn over, a background task it
    started still running) for at least that. A session is matched by
    its name; one listed more than once is idle only when every entry
    is, since the latest of them. An agent with twins is idle when any
    of her sessions is, since the longest idle of them: an offer then
    reaches the one with nothing to do. Nobody is idle when the
    directory is unknown."""
    listing = ctx.directory
    if not isinstance(listing, dict) or listing.get("complete") is not True \
            or not isinstance(listing.get("agents"), list):
        return {}
    # An agent who is away isn't offered work: her stand-in is.
    sessions = {s: a for a in ctx.roster.agents
                if ctx.roster.stand_in(a) == a
                for s in ctx.roster.sessions(a)}
    cutoffs = {"idle": IDLE_OFFER["idle_minutes"]}
    if IDLE_OFFER.get("shell_minutes"):
        cutoffs["shell"] = IDLE_OFFER["shell_minutes"]
    cutoffs = {status: ctx.when - datetime.timedelta(minutes=minutes)
               for status, minutes in cutoffs.items()}
    seen = {}
    for entry in listing["agents"]:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        if name not in sessions:
            continue
        status = entry.get("status")
        since = parse_stamp(entry.get("idle_since")) \
            if status in cutoffs else None
        # Long enough in its status, or None: not idle.
        if since is not None and since > cutoffs[status]:
            since = None
        seen.setdefault(name, []).append(
            (since, entry.get("idle_since"), status == "shell"))
    idle = {}
    for name, entries in seen.items():
        if any(since is None for since, _, _ in entries):
            continue
        since, stamp, _ = max(entries)
        shell = any(in_shell for _, _, in_shell in entries)
        agent = sessions[name]
        if agent not in idle or since < idle[agent][0]:
            idle[agent] = (since, stamp, shell)
    return {agent: (stamp, shell)
            for agent, (_, stamp, shell) in idle.items()}


# A pull request body's reference to an issue: `#N`, or its URL.
REFERENCE_RE = re.compile(
    r"(?<![\w/&])#(\d+)\b|/issues/(\d+)\b")
# "issue 12", "issues 12 and 13", "issues 12, 13 and 14": how commit
# messages, and so many pull request bodies, name an issue.
WORDED_RE = re.compile(
    r"\bissues?[ \t]+(\d+(?:(?:[ \t]*,[ \t]*(?:and[ \t]+)?|[ \t]+and[ \t]+)"
    r"\d+)*)\b", re.IGNORECASE)


def referenced_by(pr):
    """The issue numbers a pull request references: GitHub's closing
    references, and every `#N`, issue URL or "issue N" in its body."""
    refs = pr.get("closingIssuesReferences") or {}
    nodes = refs.get("nodes") if isinstance(refs, dict) else refs
    numbers = {n.get("number") for n in nodes or [] if isinstance(n, dict)}
    body = pr.get("body") or ""
    for m in REFERENCE_RE.finditer(body):
        numbers.add(int(m.group(1) or m.group(2)))
    for m in WORDED_RE.finditer(body):
        numbers |= {int(n) for n in re.findall(r"\d+", m.group(1))}
    return numbers


def is_issue(item):
    return "headRefOid" not in item and \
        item.get("__typename") != "PullRequest"


def issue_blocker_state(issue):
    """(numbers, written) for an issue's `Blocked-by:` lines: what they
    name, and when the text that decides was written ("" for the body,
    whose own times rule 14 reads). With `router.issue_blocked_by:
    "agents"`, the newest of the body and the comments by
    `BLOCKER_WRITERS` that has a `Blocked-by:` line decides: its strict
    lines replace earlier numbers, and `Blocked-by: none` clears them.
    Otherwise, and for a pull request, it is the Merger's reading."""
    if ISSUE_BLOCKED_BY != "agents" or not is_issue(issue):
        return merger.blockers_of(issue), ""
    # The body ranks by when it was last written, not as the oldest
    # text: an edit adding lines after a comment's must win (agent-forge
    # #442). Its `written` stays "" (rule 14 reads the body's own times).
    body_at = issue.get("lastEditedAt") or issue.get("createdAt") or ""
    texts = sorted(
        [(body_at, 0, "", issue.get("body"))] +
        [(c.get("createdAt") or "", 1, c.get("createdAt") or "",
          c.get("body"))
         for c in issue.get("comments") or ()
         if author_of(c) in BLOCKER_WRITERS],
        key=lambda t: (t[0], t[1]))
    # A text restating the numbers already in force keeps the earlier
    # `written`: agents end their comments with the item's
    # `Blocked-by:` line, and an answer to rule 26 that did so moved its
    # start past the first merge, so the next merge asked again
    # (agent-forge #624). Only a change of what the lines name, or a
    # clearing, starts afresh.
    named, written, seen = set(), "", False
    for _, _, when, text in texts:
        text = merger.markers_of(text)
        if not any(merger.BLOCKED_LINE_RE.match(l)
                   for l in text.splitlines()):
            continue
        found = merger.blocked_numbers(text)
        if found or merger.UNBLOCK_RE.search(text):
            if not seen or found != named:
                named, written = found, when
            seen = True
    return named, written


def blockers_of(item):
    """The numbers an item's `Blocked-by:` lines name, as
    `issue_blocker_state` reads them."""
    return issue_blocker_state(item)[0]


def blocked(issue):
    """Whether an item an issue's `Blocked-by:` lines name is still open,
    or what they name is unknown. A number naming nothing is left out,
    as rule 14 leaves it out."""
    named = blockers_of(issue)
    if not named:
        return False
    known = issue.get("blockedBy")
    if not isinstance(known, dict):
        return True
    return any((known.get(b) or {}).get("state") == "OPEN" for b in named)


def open_blockers(item):
    """The numbers an item's `Blocked-by:` lines name that are still
    open, or not known, as `blocked` reads them: oldest first."""
    known = item.get("blockedBy")
    named = sorted(blockers_of(item))
    if not isinstance(known, dict):
        return named
    return [b for b in named if (known.get(b) or {}).get("state") == "OPEN"]


def owned_issues(agent, ctx):
    """(actionable, blocked, waiting): the agent's issues (`Owner:<Name>`)
    that it can act on, oldest first, and how many it can't, because
    something they name is open, or they wait on someone, on a nightly
    (`router.nightly_wake`'s label) or until a `Defer-until:` time still
    to come, or its own
    open pull request already references them."""
    actionable, held, waiting = [], 0, 0
    for issue, kind, _ in owned_issue_states(agent, ctx):
        if kind == "waiting":
            waiting += 1
        elif kind == "blocked":
            held += 1
        elif kind is None:
            actionable.append(issue)
    # designs/0054: urgent, then (with `router.red_first`, designs/0039)
    # red builds, then bugs, then the rest; oldest first in each.
    actionable.sort(key=lambda i: (rank(i, ctx), i.get("createdAt") or "",
                                   i["number"]))
    return actionable, held, waiting


def owned_issue_states(agent, ctx):
    """(issue, kind, why) for each of the agent's issues, oldest first:
    `kind` None for one it can act on, else "waiting", "blocked" or
    "in hand", and `why` what holds it, as rule 16's report says it."""
    mine = ctx.roster.login_of(agent)
    in_hand = {}
    for pr in sorted(ctx.prs, key=lambda p: p["number"]):
        if author_of(pr) == mine:
            for number in referenced_by(pr):
                in_hand.setdefault(number, pr["number"])
    found = []
    for issue in sorted(ctx.issues, key=lambda i: (
            i.get("createdAt") or "", i["number"])):
        if issue_owner(issue, ctx.roster) != agent:
            continue
        labels = labels_of(issue)
        # Any waiting label, not only the two named in the offer: a
        # project's own, such as one for the backlog, is a wait too.
        waiting = [l for l in labels
                   if l in (WAITING_OWNER, WAITING_EXTERNAL)
                   or l.startswith(WAITING_PREFIX)]
        until = deferred_until(issue)
        hushed = quiet(issue)
        if waiting:
            found.append((issue, "waiting", waiting[0]))
        elif hushed:
            found.append((issue, "waiting", hushed))
        elif awaits_nightly(issue) and not nightly_due(issue) \
                and not deferred_past_nightly(issue):
            found.append((issue, "waiting", "%s (%s)" % (
                NIGHTLY_WAKE["label"], nightly_wait_reason(issue))))
        elif until is not None and until > ctx.when:
            found.append((issue, "waiting", "Defer-until %s" % (
                until.strftime("%m-%d %H:%MZ"))))
        elif blocked(issue):
            found.append((issue, "blocked", "Blocked-by %s (open)" % (
                ", ".join("#%d" % b for b in open_blockers(issue)))))
        elif issue["number"] in in_hand:
            found.append((issue, "in hand", "in hand: PR #%d" % (
                in_hand[issue["number"]])))
        else:
            found.append((issue, None, None))
    return found


def turns_of(agent, ctx):
    """The turns rules 0a-14 give the agent on open items, as `turn`
    builds them: pull requests first, then issues, each oldest first."""
    found = []
    for item in ctx.prs + ctx.issues:
        pr = item.get("__typename") == "PullRequest"
        decided = route_pr(item, ctx.roster, ctx.when) if pr \
            else route_issue(item, ctx.roster, ctx)
        if decided["who"] == agent and decided.get("line"):
            found.append((not pr, item["number"], decided))
    return [decided for _, _, decided in sorted(found, key=lambda t: t[:2])]


def has_turn(agent, ctx):
    """Whether rules 0a-14 make any open item the agent's turn."""
    return bool(turns_of(agent, ctx))


def already_decided(agent, decided, ctx):
    """Whether the last sending run (`ctx.previous`) gave `agent` the
    turn `decided` (`turn`'s dict), at the same event. False when that
    run is unknown."""
    items = (ctx.previous or {}).get("items")
    if not isinstance(items, dict):
        return False
    return any(isinstance(e, dict) and e.get("agent") == agent
               and e.get("event") == decided.get("event")
               for e in items.get(str(decided.get("item"))) or ())


# The most turns an idle reminder names.
IDLE_TURNS = 3


def turns_text(turns):
    """The turns an idle reminder names: "#5 the Merger handed it back
    (...)", up to IDLE_TURNS of them, then how many more."""
    text = "; ".join(t["line"] for t in turns[:IDLE_TURNS])
    if len(turns) > IDLE_TURNS:
        text += "; and %d more" % (len(turns) - IDLE_TURNS)
    return text


def since_text(stamp, when):
    """When an idle period began, for a message: "14:10Z" today, else
    with its date."""
    since = parse_stamp(stamp)
    if since.date() == when.date():
        return since.strftime("%H:%MZ")
    return since.strftime("%Y-%m-%d %H:%MZ")


def counted(n, one, many):
    return "%d %s" % (n, one if n == 1 else many)


# Kinds never reported idle with nothing to do (rule 16): a reviewer's
# work comes to her, and a collaborator works here only when given some.
NOT_REPORTED = ("reviewer", "collaborator")


def retell():
    """Rule 15's reminder: never, or every `idle_offer.retell_minutes`."""
    minutes = IDLE_OFFER.get("retell_minutes")
    if not minutes:
        return ONCE
    return Reminder(minutes * 60.0, minutes * 60.0)


def idle_offers(ctx, skip=()):
    """Rules 15 and 16: an offer to each idle agent with an actionable
    issue and no turn, and a report to `report_to` of each idle
    developer with none. Agents in `skip` (rule 21's) are left out."""
    report_to = IDLE_OFFER["report_to"]
    decisions = []
    steps = open_steps(ctx)
    offered = set()
    for agent, (stamp, shell) in sorted(idle_sweep(ctx).items()):
        if agent in skip or not ctx.roster.is_agent(agent) \
                or not ctx.roster.offered(agent):
            continue
        turns = turns_of(agent, ctx)
        # Only turns the last sending run already had (`ctx.previous`),
        # so woken for: a new one's own wake tells it, in this run.
        told = [t for t in turns if already_decided(agent, t, ctx)]
        if turns and not told:
            continue
        if told:
            turns = told
            # Idle with a turn: its own wake may have come hours ago and
            # its reminder is hours away, so the idle period reminds it
            # (agent-forge, 2026-11-13: a stack's base handed back for a
            # conflict sat with an idle author for over an hour).
            decisions.append(Decision(
                None, agent, 15, stamp,
                "You have been idle since %s, and it is your turn: %s. "
                "Act on it, or say on it why not.%s" % (
                    since_text(stamp, ctx.when), turns_text(turns),
                    " A background task of yours has been running since "
                    "%s. Stop it if it is stale." % since_text(
                        stamp, ctx.when) if shell else ""),
                reminder=retell()))
            continue
        if steps and ctx.roster.project.kind(agent) not in NOT_REPORTED:
            # `red_first.everyone` (designs/0051): a red step first,
            # whoever owns it; one not yet offered this run if any.
            issue = next((i for i in steps if i["number"] not in offered),
                         steps[0])
            offered.add(issue["number"])
            owner = issue_owner(issue, ctx.roster)
            decisions.append(Decision(
                None, agent, 15, stamp,
                "#%d%s says %s is red%s. Red builds go first, and while "
                "the nightly is red every idle developer is offered its "
                "steps: take it (move its owner label to %s%s and say so "
                "on the issue), unless a pull request is about to "
                "reference it. You have been idle since %s." % (
                    issue["number"], ' "%s"' % (issue.get("title") or "")
                    .strip() if (issue.get("title") or "").strip() else "",
                    red_build(issue)["what"],
                    " (%s's)" % owner if owner else "",
                    OWNER_PREFIX, agent, since_text(stamp, ctx.when)),
                reminder=retell()))
            continue
        actionable, held, waiting = owned_issues(agent, ctx)
        if actionable:
            issue = actionable[0]
            title = (issue.get("title") or "").strip()
            red = red_build(issue)
            decisions.append(Decision(
                None, agent, 15, stamp,
                "#%d%s is yours and %s: start it, or say on "
                "the issue why not (a %s or %s label, or a Blocked-by: "
                "line). You have been idle since %s.%s" % (
                    issue["number"], ' "%s"' % title if title else "",
                    "says %s is red. Red builds go first" % red["what"]
                    if red else "nothing blocks it",
                    WAITING_OWNER, WAITING_EXTERNAL,
                    since_text(stamp, ctx.when),
                    " A background task of yours has been running since "
                    "%s. Stop it if it is stale." % since_text(
                        stamp, ctx.when) if shell else ""),
                reminder=retell()))
            continue
        if not report_to or agent == ctx.roster.stand_in(report_to) or \
                ctx.roster.project.kind(agent) in NOT_REPORTED:
            continue
        mine = ctx.roster.login_of(agent)
        prs = sum(1 for pr in ctx.prs if author_of(pr) == mine)
        why = ", ".join(part for n, part in (
            (prs, counted(prs, "open pull request", "open pull requests")),
            (held, counted(held, "issue blocked", "issues blocked")),
            (waiting, counted(waiting, "issue waiting", "issues waiting")))
            if n) or "no open issues of its own"
        said = "(%s).%s%s" % (why, hand_over(agent, ctx),
                              held_list(agent, ctx))
        decisions.append(Decision(
            None, report_to, 16, report_event(agent, said, ctx),
            "%s has been idle since %s with nothing it can act on %s"
            % (agent, since_text(stamp, ctx.when), said),
            reminder=ONCE, keep=REPORT_KEEP))
    return decisions


def report_event(agent, said, ctx):
    """Rule 16's event: the agent, the day and a digest of what the
    report says but when (agent-forge #489). Room traffic wakes an
    idle developer whose work all waits, each wake starts a new idle
    period, and a report keyed on the period was said again every few
    minutes with nothing in it changed. Keyed on its content, it is
    said once a day while that stays the same, and again as soon as
    something in it changes."""
    digest = hashlib.sha256(said.encode("utf-8")).hexdigest()[:12]
    return "%s %s %s" % (agent, ctx.when.strftime("%Y-%m-%d"), digest)


# How long rule 16's turn is kept while no run decides it: its event
# names the day, so a day covers it (agent-forge #561).
REPORT_KEEP = 24 * 3600

# How many held issues rule 16's report lists before "and K more".
HELD_LIST = 15


def held_list(agent, ctx):
    """Rule 16's list of what holds each of the agent's issues, oldest
    first, at most HELD_LIST: " Held: #N why; ...", or "" when none
    is held."""
    held = [(i["number"], why) for i, kind, why
            in owned_issue_states(agent, ctx) if kind is not None]
    if not held:
        return ""
    shown = "; ".join("#%d %s" % h for h in held[:HELD_LIST])
    more = len(held) - HELD_LIST
    return " Held: %s%s." % (shown, "; and %d more" % more if more > 0
                             else "")


def hand_over(idle, ctx):
    """Rule 16's ask for an issue to hand to `idle` (designs/0038): " P
    owns K actionable issues it hasn't started (#a, ...): hand one to
    D, or say why not.", or "" without `hand_over_above`, or when no
    agent owns more unstarted issues than that. A stats-watch issue
    isn't one to hand over: forge-stats-watch names its owner from the
    figure, and the owner re-measures it (agent-forge #522). Nor are the
    issues of an agent whose entry says `"hand_over": false`: work given
    to her alone, such as research one person assigns."""
    above = IDLE_OFFER.get("hand_over_above")
    if above is None:
        return ""
    best = None
    for agent in sorted(ctx.roster.agents):
        if agent == idle or not ctx.roster.handed_over(agent):
            continue
        unstarted = [i for i in owned_issues(agent, ctx)[0]
                     if IN_PROGRESS not in labels_of(i)
                     and STATS_WATCH_LABEL not in labels_of(i)]
        if len(unstarted) <= above:
            continue
        key = (-len(unstarted), unstarted[0].get("createdAt") or "",
               unstarted[0]["number"])
        if best is None or key < best[0]:
            best = (key, agent, unstarted)
    if best is None:
        return ""
    _, agent, unstarted = best
    listed = ", ".join("#%d" % i["number"]
                       for i in unstarted[:HAND_OVER_LIST])
    return (" %s owns %d actionable issues it hasn't started (%s%s): hand "
            "one to %s, or say why not." % (
                agent, len(unstarted), listed,
                ", ..." if len(unstarted) > HAND_OVER_LIST else "", idle))


# --- red builds first (rules 20 and 21) ----------------------------------------


# Where forge-pr-check keeps the default branch's red issue.
CHECK_STATE = "state.json"
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def as_stamp(text):
    """A time as GitHub writes one ("2026-10-31T05:40:00Z"), from any
    ISO 8601 time with a zone, or None."""
    if not isinstance(text, str) or not text:
        return None
    try:
        return nightly.parse_time(text).strftime(STAMP)
    except (TypeError, ValueError):
        return None


def red_builds(project, environ=None, now=None):
    """{issue number: (what is red, the red event or None)} for the
    issues the build tools keep open while a build is red: forge-nightly's
    (`issue` in nightly.json, while `issue_open` and the file is fresh,
    as `nightly.current` reads it; its event is when its newest red run
    ended, else when the issue was opened) and forge-pr-check's
    (`main_red.issue` in its state.json; its event is the issue's to
    read, so None here). Nothing that can't be read is red."""
    found = {}
    data = nightly.current(project, environ, now)
    number = data.get("issue")
    if data.get("issue_open") and isinstance(number, int) \
            and not isinstance(number, bool):
        red = data.get("red") if isinstance(data.get("red"), dict) else {}
        found[number] = ("the nightly", as_stamp(red.get("ended"))
                         or as_stamp(data.get("opened")))
        # designs/0051: each step issue is a red build of its own.
        for step in nightly.steps(project, environ, now):
            if step["issue"] not in found:
                found[step["issue"]] = (
                    "the nightly's `%s`" % step["name"], found[number][1])
    check = state.load(os.path.join(locks.state_dir(
        project.name, "pr-check", environ, create=False), CHECK_STATE))
    main = check.get("main_red")
    number = main.get("issue") if isinstance(main, dict) else None
    if isinstance(number, int) and not isinstance(number, bool) \
            and number not in found:
        found[number] = ("the default branch", None)
    return found


def nightly_rerun(project, environ=None, now=None):
    """(the nightly's issue, when its rerun should end, as STAMP) while
    forge-nightly has dispatched a rerun with `nightly.defer_until`
    (designs/0048 §5) and no red run has ended since the dispatch;
    None otherwise. Rules 20 and 21 hold the issue until then: nobody
    is woken to say there is nothing to do while it runs."""
    data = nightly.current(project, environ, now)
    number = data.get("issue")
    sent = data.get("dispatched")
    if not data.get("issue_open") or not isinstance(number, int) \
            or isinstance(number, bool) or not isinstance(sent, dict):
        return None
    at, until = as_stamp(sent.get("at")), as_stamp(sent.get("until"))
    red = data.get("red") if isinstance(data.get("red"), dict) else {}
    ended = as_stamp(red.get("ended"))
    if not at or not until or (ended and ended >= at):
        return None
    return number, until


def red_event(issue, event):
    """The red event of the default branch's issue: its newest comment
    by the build check's poster (each red head after the first says so
    there), else its creation. `event`, when known already, wins."""
    if event:
        return event
    poster = strip_bot(merger.STATUS_CREATOR)
    said = last_by(issue.get("comments") or [], {poster}) if poster else ""
    return as_stamp(said or issue.get("createdAt"))


def attach_red_builds(github, repo, prs, issues):
    """Rules 20 and 21's lookup, with `router.red_first`: give each open
    issue a build tool keeps open while a build is red `redBuild`,
    {"what": "the nightly" or "the default branch", "event": when it
    was last reported red}. It reads those tools' state on this host,
    not GitHub."""
    if RED_FIRST is None or PROJECT is None:
        return
    found = red_builds(PROJECT, ENVIRON)
    rerun = nightly_rerun(PROJECT, ENVIRON)
    for issue in issues:
        if issue["number"] not in found:
            continue
        what, event = found[issue["number"]]
        event = red_event(issue, event)
        if event:
            issue["redBuild"] = {"what": what, "event": event}
            if what.startswith("the nightly's "):
                issue["redBuild"]["step"] = True
            if rerun and rerun[0] == issue["number"]:
                issue["redBuild"]["rerun_until"] = rerun[1]


def red_build(issue):
    """The issue's `redBuild`, with `router.red_first`, or None."""
    red = issue.get("redBuild") if RED_FIRST is not None else None
    return red if isinstance(red, dict) and red.get("event") else None


def rerunning(red, ctx):
    """Whether a red build's rerun is still expected to be running
    (`rerun_until`, designs/0048 §5)."""
    until = red.get("rerun_until")
    return bool(until) and until > ctx.when.strftime(STAMP)


def in_hand(number, ctx):
    """Whether an open pull request, by anyone, references the issue."""
    return any(number in referenced_by(pr) for pr in ctx.prs)


def parked(issue):
    """Whether a person has parked the issue: a quiet label, or a label
    saying what it waits for (other than `router.nightly_wake`'s, which
    rule 22 reads)."""
    labels = [l for l in labels_of(issue)
              if NIGHTLY_WAKE is None or l != NIGHTLY_WAKE["label"]]
    return bool(quiet(issue)) or WAITING_OWNER in labels \
        or WAITING_EXTERNAL in labels \
        or any(l.startswith(WAITING_PREFIX) for l in labels)


def red_turn(issue, owner, comments, roster, ctx):
    """Rule 20: an open red-build issue the owner hasn't commented on
    since its red event, and that no open pull request references, is
    the owner's turn, reminded as any turn is. None otherwise."""
    red = red_build(issue)
    if red is None or ctx is None or not owner or parked(issue) \
            or rerunning(red, ctx):
        return None
    n = issue["number"]
    if in_hand(n, ctx) or \
            last_by(comments, {roster.login_of(owner)}) >= red["event"]:
        return None
    return turn(n, owner, 20, red["event"],
                "says %s is red (since %s), and no pull request references "
                "it. Red builds go first: put other work down and fix it, "
                "or say on the issue who is fixing it." % (
                    red["what"], since_text(red["event"], ctx.when)))


def open_steps(ctx):
    """With `router.red_first.everyone` (designs/0051): the open step
    issues of a red nightly, oldest first, that rule 15 offers every
    idle developer: not parked, not in hand, not rerunning. [] without
    it."""
    if RED_FIRST is None or not RED_FIRST.get("everyone"):
        return []
    found = []
    for issue in ctx.issues:
        red = red_build(issue)
        if red is None or not red.get("step") or parked(issue) \
                or in_hand(issue["number"], ctx) or rerunning(red, ctx):
            continue
        found.append(issue)
    return sorted(found, key=lambda i: (i.get("createdAt") or "",
                                        i["number"]))


def red_fallbacks(ctx):
    """Rule 21: ([Decision], {agent offered}): each open red-build issue
    not parked and not in hand, whose red event is `fallback_hours` old
    and whose owner hasn't commented on it for as long, offered to the
    idle developer idle longest (the name breaks a tie), other than its
    owner (or her stand-in), with no turn of her own and of a kind rule
    16 reports; one issue each. Said once for each red event."""
    hours = RED_FIRST["fallback_hours"]
    cutoff = (ctx.when - datetime.timedelta(hours=hours)).strftime(STAMP)
    pool = sorted(
        (parse_stamp(stamp), agent)
        for agent, (stamp, _) in idle_sweep(ctx).items()
        if ctx.roster.is_agent(agent) and ctx.roster.offered(agent)
        and ctx.roster.project.kind(agent) not in NOT_REPORTED
        and not has_turn(agent, ctx))
    decisions, taken = [], set()
    for issue in sorted(ctx.issues, key=lambda i: i["number"]):
        red = red_build(issue)
        n = issue["number"]
        if red is None or parked(issue) or in_hand(n, ctx) \
                or red["event"] > cutoff or rerunning(red, ctx):
            continue
        if red.get("step") and RED_FIRST.get("everyone"):
            # Rule 15 offers it to everyone idle already.
            continue
        owner = issue_owner(issue, ctx.roster)
        if owner and last_by(issue.get("comments") or [],
                             {ctx.roster.login_of(owner)}) >= cutoff:
            continue
        away = {owner, ctx.roster.stand_in(owner)} if owner else set()
        pick = next((a for _, a in pool
                     if a not in away and a not in taken), None)
        if pick is None:
            continue
        taken.add(pick)
        decisions.append(Decision(
            None, pick, 21, "#%d %s" % (n, red["event"]),
            "#%d says %s is red since %s, and for %s h no pull request has "
            "referenced it and %s. You are idle: take it (move its owner "
            "label to %s and say so on the issue) and fix it first, unless a pull "
            "request is about to reference it." % (
                n, red["what"], since_text(red["event"], ctx.when),
                "%g" % hours,
                "its owner, %s, hasn't commented" % owner if owner
                else "nobody owns it", OWNER_PREFIX + pick),
            reminder=ONCE))
    return decisions, taken


# --- a published nightly wakes what waits for it (rule 22) ---------------------


def published_nightly(project, environ=None, now=None):
    """The newest nightly run that published its builds, red or green,
    {"run", "sha", "started", "ended"}: `published` in forge-nightly's
    nightly.json, else `green` (a file from before it kept
    `published`), while the file is fresh (as `nightly.current` reads
    it), its times as GitHub writes them; None when there is none, or it
    lacks any of them (a record without `started` wakes nobody)."""
    data = nightly.current(project, environ, now)
    built = data.get("published")
    if built is None:
        built = data.get("green")
    if not isinstance(built, dict):
        return None
    run, sha = built.get("run"), built.get("sha")
    started, ended = as_stamp(built.get("started")), as_stamp(
        built.get("ended"))
    if not (isinstance(run, int) and not isinstance(run, bool)
            and isinstance(sha, str) and sha and started and ended):
        return None
    found = {"run": run, "sha": sha, "started": started, "ended": ended}
    red = built.get("red")
    if isinstance(red, list) and red and all(
            isinstance(r, str) for r in red):
        found["red"] = red
    return found


def attach_published_nightly(github, repo, prs, issues):
    """Rule 22's lookup, with `router.nightly_wake`: give each open issue
    carrying its label `publishedNightly`, the newest nightly run that
    published its builds, as `published_nightly` reads it. It reads
    forge-nightly's state on this host, not GitHub."""
    if NIGHTLY_WAKE is None or PROJECT is None:
        return
    built = None
    for issue in issues:
        if not awaits_nightly(issue):
            continue
        if built is None:
            built = published_nightly(PROJECT, ENVIRON) or {}
        if built:
            issue["publishedNightly"] = dict(built)


def awaits_nightly(issue):
    """Whether the issue carries `router.nightly_wake`'s label."""
    return NIGHTLY_WAKE is not None and \
        NIGHTLY_WAKE["label"] in labels_of(issue)


def deferred_past_nightly(issue):
    """Whether an issue carrying `router.nightly_wake`'s label has a
    `Defer-until:` later than when the newest published nightly's builds
    were published: its owner set a time for a turn on those builds (a
    half on another machine, say), so rule 24 wakes it then and the idle
    report counts it as the `Defer-until:` says, not as waiting for the
    next nightly (agent-forge #482)."""
    built = issue.get("publishedNightly")
    until = deferred_until(issue)
    if until is None or not isinstance(built, dict) or not built.get("ended"):
        return False
    return until.astimezone(datetime.timezone.utc).strftime(STAMP) \
        > built["ended"]


def nightly_due(issue):
    """Whether an issue carrying `router.nightly_wake`'s label has its
    check due: the newest nightly run that published its builds started
    after the label went on (so its fixes are in them, as rule 22 reads
    it), and nobody in `BLOCKER_WRITERS` (the project's owner and its
    agents) has commented on the issue since those builds were
    published. A comment after them says what is left, so the issue
    waits again until the next nightly. The idle offer (rule 15) counts
    a due issue as one its owner can act on, not as waiting; rule 22
    still wakes the owner once per run."""
    if not awaits_nightly(issue):
        return False
    built = issue.get("publishedNightly")
    if not isinstance(built, dict) or not built.get("started") \
            or not built.get("ended"):
        return False
    labelled = labelled_at(issue, NIGHTLY_WAKE["label"])
    if labelled is None or labelled >= built["started"]:
        return False
    said = [as_stamp(c.get("createdAt"))
            for c in issue.get("comments") or ()
            if author_of(c) in BLOCKER_WRITERS]
    said = [t for t in said if t]
    return not said or max(said) < built["ended"]


def nightly_wait_reason(issue):
    """Why an issue carrying `router.nightly_wake`'s label isn't due, as
    the idle report says it: no nightly has published its builds since
    the label went on, or one has and an agent commented after them,
    which reads as the work left waiting for the next nightly. The
    second names that nightly, so an owner whose work left is a turn on
    its builds can see the label is the wrong one (see docs/router.md:
    take it off and set a `Defer-until:` instead)."""
    built = issue.get("publishedNightly")
    if isinstance(built, dict) and built.get("started") \
            and built.get("ended"):
        labelled = labelled_at(issue, NIGHTLY_WAKE["label"])
        if labelled is not None and labelled < built["started"]:
            return "commented after the %s nightly; waits for the next " \
                "one" % built["started"][:10]
    return "no nightly since the label went on"


def labelled_at(issue, label):
    """When `label` was last put on the issue: its newest `LabeledEvent`
    among those fetched, as GitHub writes a time, or None."""
    nodes = (issue.get("ownerLabels") or {}).get("nodes") or []
    times = [as_stamp(e.get("createdAt")) for e in nodes
             if isinstance(e, dict)
             and (e.get("label") or {}).get("name") == label
             and "createdAt" in e]
    times = [t for t in times if t]
    return max(times) if times else None


def nightly_turn(issue, roster, ctx):
    """Rule 22: an open issue carrying `router.nightly_wake`'s label,
    with an owner, not parked, labelled before the newest nightly run
    that published its builds started (so its fixes are in those
    builds), red or green, and that neither the project's owner nor an
    agent has commented on since those builds were published
    (`nightly_due`), is its owner's turn: the event is the run's end,
    so it is woken once for that run, then reminded about hourly until
    someone comments (what is left, say) or the label comes off. A
    `Defer-until:` in its body doesn't hold it. None otherwise."""
    if NIGHTLY_WAKE is None or ctx is None or not awaits_nightly(issue):
        return None
    built = issue.get("publishedNightly")
    if not isinstance(built, dict) or not built.get("started") \
            or not built.get("ended"):
        return None
    owner = issue_owner(issue, roster)
    if not owner or parked(issue):
        return None
    if not nightly_due(issue):
        return None
    n = issue["number"]
    red = built.get("red")
    return turn(n, owner, 22, built["ended"],
                "waits for a nightly check, and nightly run %s (%s, builds "
                "published at %s) includes its fixes%s: check it on that "
                "build now." % (
                    built["run"], built["sha"][:7],
                    since_text(built["ended"], ctx.when),
                    "; the run is red: %s, so check it was not what this "
                    "issue fixes" % "; ".join(red) if red else ""),
                reminder=HOURLY)


# --- the merge notice (rule 17) -----------------------------------------------


def unblocked_by_merge(number, ctx):
    """"#N (Owner)" for each open issue whose `Blocked-by:` lines name
    `number` and whose every named item is now closed or merged."""
    out = []
    for issue in sorted(ctx.issues, key=lambda i: i["number"]):
        if number in blockers_of(issue) and not blocked(issue):
            out.append("#%d (%s)" % (issue["number"],
                                     issue_owner(issue, ctx.roster)
                                     or ctx.roster.who(author_of(issue))))
    return out


def merge_notices(ctx):
    """Rule 17: a word to the author of each pull request an agent wrote
    that merged in the window, with what it unblocks and the author's
    next item; or, with `to: "owner_label"`, to the agent its owner
    label names. None for one labelled `skip_label`. Nothing when the
    merges are unknown."""
    if not isinstance(ctx.merged, list):
        return []
    cutoff = ctx.when - datetime.timedelta(
        minutes=MERGE_NOTICE["window_minutes"])
    decisions = []
    for pr in sorted(ctx.merged, key=lambda p: (p.get("mergedAt") or "",
                                                p.get("number") or 0)):
        at = parse_stamp(pr.get("mergedAt"))
        if at is None or not cutoff <= at <= ctx.when:
            continue
        if MERGE_NOTICE.get("skip_label") and \
                MERGE_NOTICE["skip_label"] in labels_of(pr):
            continue
        # A labelled owner who isn't an agent is the engine's to
        # withhold and journal; an author who isn't is passed over.
        agent = owner_of(pr) \
            if MERGE_NOTICE.get("to") == "owner_label" else None
        if agent is None:
            agent = ctx.roster.who(author_of(pr))
            if not ctx.roster.is_agent(agent):
                continue
        title = (pr.get("title") or "").strip()
        text = "#%d%s merged at %s." % (
            pr["number"], ' "%s"' % title if title else "",
            since_text(pr["mergedAt"], ctx.when))
        freed = unblocked_by_merge(pr["number"], ctx)
        if freed:
            text += " It unblocks %s." % ", ".join(freed)
        actionable, _, _ = owned_issues(agent, ctx)
        turns = turns_of(agent, ctx)
        if turns:
            text += " Your turn next: %s." % turns_text(turns)
        elif actionable:
            nxt = actionable[0]
            nxt_title = (nxt.get("title") or "").strip()
            text += " Your oldest item nothing blocks: #%d%s." % (
                nxt["number"], ' "%s"' % nxt_title if nxt_title else "")
        decisions.append(Decision(
            None, agent, 17, "#%d %s" % (pr["number"], pr["mergedAt"]),
            text, reminder=ONCE))
    return decisions


# --- paths no reviewer covers (rule 19) ---------------------------------------


# Rule 19's record, in the engine's state directory: {area: {"issue",
# "prs" (told so far), "said" (the day it last wrote to the issue)}}.
UNREVIEWED_FILE = "unreviewed.json"
# The most paths a comment names for one pull request.
MAX_PATHS = 20


def area_of(path):
    """A path's area, with its trailing slash: its first segment, or its
    first two under a `depth2` directory; "/" for a file at the top."""
    parts = path.split("/")
    if len(parts) == 1:
        return "/"
    if parts[0] in UNREVIEWED["depth2"] and len(parts) > 2:
        return "%s/%s/" % (parts[0], parts[1])
    return parts[0] + "/"


def uncovered(ctx):
    """{area: {number: [path]}}: each open pull request's changed paths,
    drafts left out, that match no reviewer's `reviews` glob (by the
    reviewer choice's `fnmatchcase`) and no `ignore` glob."""
    globs = [g for n in ctx.roster.reviewers()
             for g in ctx.roster.agents[n].get("reviews") or []]
    globs += UNREVIEWED["ignore"]
    found = {}
    for pr in ctx.prs:
        if pr.get("isDraft") or quiet(pr):
            continue
        for f in pr.get("files") or []:
            path = f.get("path") or ""
            if path and not any(fnmatch.fnmatchcase(path, g) for g in globs):
                found.setdefault(area_of(path), {}).setdefault(
                    pr["number"], []).append(path)
    return found


def load_unreviewed(state_dir):
    state = merger.load_json(os.path.join(state_dir, UNREVIEWED_FILE), {})
    return state if isinstance(state, dict) else {}


def area_issue(area, known, ctx):
    """The open issue about `area`: the one `unreviewed.json` records,
    else the oldest titled for it; or None."""
    if known.get("issue") in {i["number"] for i in ctx.issues}:
        return known["issue"]
    prefix = "No reviewer covers %s (" % area
    titled = sorted(i["number"] for i in ctx.issues
                    if (i.get("title") or "").startswith(prefix))
    return titled[0] if titled else None


def path_list(paths):
    shown = ", ".join("`%s`" % p for p in sorted(paths)[:MAX_PATHS])
    more = len(paths) - MAX_PATHS
    return shown + (" and %d more" % more if more > 0 else "")


def pr_lines(prs):
    """One line a pull request, for an issue: its number and paths."""
    return "".join("- #%d: %s\n" % (n, path_list(paths))
                   for n, paths in prs)


def numbered(prs):
    return ", ".join("#%d" % n for n, _ in prs)


class Unreviewed(Action):
    """Rule 19's writes about one area, recording each in
    `unreviewed.json` as it is done, so no later run does it again."""

    def path(self):
        return os.path.join(self.state_dir, UNREVIEWED_FILE)

    def save(self, entry):
        state = load_unreviewed(self.state_dir)
        state[self.area] = entry
        os.makedirs(self.state_dir, exist_ok=True)
        merger.save_json(self.path(), state)


@dataclasses.dataclass(frozen=True)
class ReportUnreviewed(Unreviewed):
    """Open the area's issue naming `prs`, or, with `issue`, the open
    one, add them to it; then say so once on each pull request, in a
    `Not-a-review` comment. `prs` is ((number, (path, ...)), ...),
    those not yet told."""
    state_dir: str
    area: str
    issue: int | None
    prs: tuple
    label: str
    day: str

    def describe(self):
        if self.issue is None:
            return "open an issue for %s naming %s, and say so on each" % (
                self.area, numbered(self.prs))
        return "add %s to #%d, and say so on each" % (numbered(self.prs),
                                                      self.issue)

    def run(self, github, repo):
        if self.issue is None:
            issue, why = github.create(
                "repos/%s/issues" % repo,
                title="No reviewer covers %s (first seen on #%d)" % (
                    self.area, self.prs[0][0]),
                body="No reviewer's `reviews` globs cover `%s`, so its lines "
                "go to the first reviewer listed. Give it a reviewer in the "
                "configuration, then close this issue.\n\nPull requests "
                "that change it:\n%s\n%s" % (
                    self.area, pr_lines(self.prs), merger.SIGNATURE),
                **{"labels[]": self.label})
            if issue is None:
                return False, why
            entry = {"issue": issue, "prs": []}
        else:
            issue = self.issue
            entry = load_unreviewed(self.state_dir).get(self.area)
            if not isinstance(entry, dict) or entry.get("issue") != issue:
                entry = {"issue": issue, "prs": []}
            ok, why = github.write(
                "POST", "repos/%s/issues/%d/comments" % (repo, issue),
                body="Also:\n%s\n%s" % (pr_lines(self.prs), merger.SIGNATURE))
            if not ok:
                return False, why
        entry["said"] = self.day
        self.save(entry)
        failed = []
        for n, paths in self.prs:
            ok, why = github.write(
                "POST", "repos/%s/issues/%d/comments" % (repo, n),
                body="Not-a-review: no reviewer's `reviews` globs cover `%s` "
                "(%s), so #%d asks for one. Its lines still go to the first "
                "reviewer listed meanwhile.\n\n%s" % (
                    self.area, path_list(paths), issue, merger.SIGNATURE))
            if not ok:
                failed.append("#%d: %s" % (n, why))
                continue
            entry["prs"] = sorted(set(entry["prs"]) | {n})
            self.save(entry)
        return (False, "; ".join(failed)) if failed else (True, "")


@dataclasses.dataclass(frozen=True)
class RemindUnreviewed(Unreviewed):
    """Comment on the area's open `issue` that `prs` still change it."""
    state_dir: str
    area: str
    issue: int
    prs: tuple
    day: str

    def describe(self):
        return "remind #%d that %s still change %s" % (
            self.issue, numbered(self.prs), self.area)

    def run(self, github, repo):
        ok, why = github.write(
            "POST", "repos/%s/issues/%d/comments" % (repo, self.issue),
            body="Open pull requests still change `%s`, which no "
            "reviewer's `reviews` globs cover:\n%s\n%s" % (
                self.area, pr_lines(self.prs), merger.SIGNATURE))
        if not ok:
            return False, why
        entry = load_unreviewed(self.state_dir).get(self.area)
        if not isinstance(entry, dict) or entry.get("issue") != self.issue:
            entry = {"issue": self.issue, "prs": []}
        entry["said"] = self.day
        self.save(entry)
        return True, ""


def unreviewed(ctx):
    """Rule 19: for each area open pull requests change that no reviewer
    covers, its issue opened (the triage owner's turn) or the new pull
    requests added to it, each told once; and, on a day nothing else
    was written to it, a reminder on the open issue. Nothing without
    the engine's state directory to record it in."""
    state_dir = getattr(ctx, "state_dir", None)
    if not state_dir:
        return []
    state = load_unreviewed(state_dir)
    day = ctx.when.strftime("%Y-%m-%d")
    triage = OWNERS["triage"]
    label = OWNER_PREFIX + triage
    decisions = []
    for area, found in sorted(uncovered(ctx).items()):
        known = state.get(area) if isinstance(state.get(area), dict) else {}
        issue = area_issue(area, known, ctx)
        told = set(known.get("prs") or []) \
            if issue is not None and known.get("issue") == issue else set()
        prs = tuple((n, tuple(sorted(found[n]))) for n in sorted(found))
        new = tuple(p for p in prs if p[0] not in told)
        if new and issue is None:
            decisions.append(Decision(
                None, triage, 19, "%s %s %s" % (area, numbered(new), day),
                "No reviewer covers %s: %s change it. Give it a reviewer in "
                "the configuration; its issue is labelled %s." % (
                    area, numbered(new), label),
                actions=(ReportUnreviewed(state_dir, area, None, new, label,
                                          day),),
                reminder=ONCE))
        elif new:
            decisions.append(Decision(
                None, None, 19, "%s %s %s" % (area, numbered(new), day), None,
                kind="surface", suppressed="%s change %s, which no reviewer "
                "covers (#%d)" % (numbered(new), area, issue),
                actions=(ReportUnreviewed(state_dir, area, issue, new, label,
                                          day),)))
        elif (known.get("said") or "") < day:
            decisions.append(Decision(
                None, None, 19, "%s %s" % (area, day), None, kind="surface",
                suppressed="#%d: %s still change %s, which no reviewer "
                "covers" % (issue, numbered(prs), area),
                actions=(RemindUnreviewed(state_dir, area, issue, prs, day),)))
    return decisions


def load_busy_backlog(state_dir):
    value = merger.load_json(os.path.join(state_dir, BUSY_BACKLOG_FILE), {})
    return value if isinstance(value, dict) else {}


@dataclasses.dataclass(frozen=True)
class RecordBusyBacklog(Action):
    """Record in `busy_backlog.json` that `agent` was told the list
    `digest` on `day`, so no later run tells it again, and today's
    count of lists told her."""
    state_dir: str
    agent: str
    digest: str
    day: str

    def describe(self):
        return "record %s's untouched list %s" % (self.agent, self.digest)

    def run(self, github, repo):
        state = load_busy_backlog(self.state_dir)
        entry = state.get(self.agent)
        if not isinstance(entry, dict):
            entry = {}
        told = [d for d in entry.get("told") or () if isinstance(d, str)]
        if self.digest not in told:
            told.append(self.digest)
        count = entry.get("count") if entry.get("day") == self.day else 0
        state[self.agent] = {"day": self.day,
                             "count": (count or 0) + 1,
                             "told": told[-BUSY_BACKLOG_KEPT:]}
        os.makedirs(self.state_dir, exist_ok=True)
        merger.save_json(os.path.join(self.state_dir, BUSY_BACKLOG_FILE),
                         state)
        return True, ""


def untouched_since(issue, login):
    """When the agent with `login` last touched `issue`: her newest
    comment on it, or when it was opened, whichever is later."""
    return max([issue.get("createdAt") or ""] +
               [c.get("createdAt") or ""
                for c in issue.get("comments") or ()
                if author_of(c) == login])


def untouched_issues(agent, ctx):
    """The agent's issues for rule 28, oldest first: ones she can act
    on, not stats-watch issues, untouched by her for
    `busy_backlog.untouched_hours`."""
    cutoff = (ctx.when - datetime.timedelta(
        hours=BUSY_BACKLOG["untouched_hours"])).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
    login = ctx.roster.login_of(agent)
    return [issue for issue, kind, _ in owned_issue_states(agent, ctx)
            if kind is None and STATS_WATCH_LABEL not in labels_of(issue)
            and untouched_since(issue, login) <= cutoff]


def busy_backlogs(ctx):
    """Rule 28 (agent-forge #580): each agent's list of her own issues
    she can act on and hasn't touched for `untouched_hours`, whatever
    her presence; at most `per_day` lists a day, never one already
    told. Nothing without the engine's state directory to record it."""
    state_dir = getattr(ctx, "state_dir", None)
    if not state_dir:
        return []
    state = load_busy_backlog(state_dir)
    day = ctx.when.strftime("%Y-%m-%d")
    hours = BUSY_BACKLOG["untouched_hours"]
    decisions = []
    for agent in sorted(ctx.roster.agents):
        found = untouched_issues(agent, ctx)
        if not found:
            continue
        numbers = ",".join(str(i["number"]) for i in found)
        digest = hashlib.sha256(numbers.encode("utf-8")).hexdigest()[:12]
        known = state.get(agent) if isinstance(state.get(agent),
                                               dict) else {}
        if digest in (known.get("told") or ()):
            continue
        if known.get("day") == day and \
                (known.get("count") or 0) >= BUSY_BACKLOG["per_day"]:
            continue
        listed = "; ".join(
            "#%d%s" % (i["number"], ' "%s"' % i["title"].strip()
                       if (i.get("title") or "").strip() else "")
            for i in found[:UNOWNED_LIST])
        more = len(found) - UNOWNED_LIST
        decisions.append(Decision(
            None, agent, 28, "busy %s" % digest,
            "%s yours and untouched by you for %d hours or more, oldest "
            "first: %s%s. Start one, or say on it why not (a waiting "
            "label, a Blocked-by: or a Defer-until: line)." % (
                counted(len(found), "open issue is",
                        "open issues are"), hours, listed,
                "; and %d more" % more if more > 0 else ""),
            actions=(RecordBusyBacklog(state_dir, agent, digest, day),),
            reminder=ONCE))
    return decisions


# --- lookups ----------------------------------------------------------------


# What each number named in an open issue's `Blocked-by:` lines (or a
# draft's, for rule 0c) is now, for those that aren't open issues or
# pull requests themselves.
BLOCKER_QUERY = """
query($owner:String!, $name:String!) {
  repository(owner:$owner, name:$name) {
%s
  }
}"""
BLOCKER_FIELD = ("    n%d: issueOrPullRequest(number:%d) {\n"
                 "      ... on Issue { state closedAt }\n"
                 "      ... on PullRequest { state closedAt }\n"
                 "    }")


def attach_blockers(github, repo, prs, issues):
    """Give each open issue a `blockedBy` map, {number: {"state",
    "closedAt"} or None}, for the numbers its `Blocked-by:` lines name,
    and each pull request whose body names any (rule 4 holds a blocked
    red; rule 0c and `waits` read it too). An open item is known from
    the listing; the rest are asked for in one more query, only when
    there are any. None: names nothing."""
    owner, name = repo.split("/")
    open_now = {i["number"] for i in prs + issues}
    covered = issues + [p for p in prs if merger.blockers_of(p)]
    named = {i["number"]: blockers_of(i) for i in covered}
    ask = sorted(set().union(*named.values()) - open_now) if named else []
    def look_up(numbers):
        query = BLOCKER_QUERY % "\n".join(BLOCKER_FIELD % (b, b)
                                           for b in numbers)
        repo = github.api("graphql", "-f", "query=" + query,
                          "-F", "owner=" + owner, "-F", "name=" + name
                          )["data"]["repository"]
        return {b: repo.get("n%d" % b) or None for b in numbers}
    found = {}
    if ask:
        # GitHub fails the whole query when one number names nothing, so
        # a mistyped line mustn't stop every run: ask one at a time then,
        # and leave out what still fails.
        try:
            found = look_up(ask)
        except Exception:  # noqa: BLE001 - gh's failures vary
            for b in ask:
                try:
                    found.update(look_up([b]))
                except Exception:  # noqa: BLE001
                    found[b] = None
    for item in covered:
        item["blockedBy"] = {
            b: {"state": "OPEN", "closedAt": None} if b in open_now
            else found.get(b) for b in named[item["number"]]}


# Whether any open pull request has each base as its head branch, for
# those no pull request in the listing has: one count per base, the
# names passed as variables.
BASE_QUERY = """
query($owner:String!, $name:String!%s) {
  repository(owner:$owner, name:$name) {
%s
  }
}"""
BASE_FIELD = ("    b%d: pullRequests(states:OPEN, headRefName:$b%d, "
              "first:1) { totalCount }")


def attach_bases(github, repo, prs, issues):
    """Rule 0a's lookup, when it is on: give each pull request based on
    another branch than the default `baseOpen`, whether an open pull
    request has that branch as its head. One in the listing answers
    it; the rest are asked for in one more query, only when there are
    any. None: GitHub couldn't say, which wakes nobody."""
    if not RETARGET:
        return
    stacked = [p for p in prs
               if p.get("baseRefName") not in (None, "", merger.MAIN)]
    heads = {p.get("headRefName") for p in prs}
    ask = sorted({p["baseRefName"] for p in stacked} - heads)
    found = {}
    if ask:
        owner, name = repo.split("/")
        query = BASE_QUERY % (
            "".join(", $b%d:String!" % i for i in range(len(ask))),
            "\n".join(BASE_FIELD % (i, i) for i in range(len(ask))))
        args = ["graphql", "-f", "query=" + query,
                "-F", "owner=" + owner, "-F", "name=" + name]
        for i, base in enumerate(ask):
            args += ["-f", "b%d=%s" % (i, base)]
        try:
            answer = github.api(*args)["data"]["repository"]
            found = {base: ((answer.get("b%d" % i) or {}).get("totalCount")
                            or 0) > 0 for i, base in enumerate(ask)}
        except Exception:  # noqa: BLE001 - gh's failures vary
            pass  # unknown: `baseOpen` None
    for pr in stacked:
        base = pr["baseRefName"]
        pr["baseOpen"] = True if base in heads else found.get(base)


# Rule 26's lookup: the pull requests that reference each open issue a
# `Blocked-by:` line names, newest events first, merged ones kept.
REFS_QUERY = """
query($owner:String!, $name:String!) {
  repository(owner:$owner, name:$name) {
%s
  }
}"""
REFS_FIELD = (
    "    r%d: issue(number:%d) {\n"
    "      timelineItems(last:50, itemTypes:[CROSS_REFERENCED_EVENT, "
    "CONNECTED_EVENT]) {\n"
    "        nodes {\n"
    "          ... on CrossReferencedEvent { source { ... on PullRequest "
    "{ number mergedAt } } }\n"
    "          ... on ConnectedEvent { subject { ... on PullRequest "
    "{ number mergedAt } } }\n"
    "        }\n"
    "      }\n"
    "    }")


def merged_refs(answer):
    """[{number, mergedAt}] from one issue's timeline answer: the merged
    pull requests among its references, each once."""
    seen = {}
    for node in ((answer or {}).get("timelineItems") or {}).get("nodes") \
            or ():
        pr = (node or {}).get("source") or (node or {}).get("subject") or {}
        if pr.get("number") and pr.get("mergedAt"):
            seen[pr["number"]] = pr["mergedAt"]
    return [{"number": k, "mergedAt": v} for k, v in sorted(seen.items())]


def attach_stale_blockers(github, repo, prs, issues):
    """Rule 26's lookup, with `router.stale_blocker`: give each
    `blockedBy` entry naming an open issue its `mergedRefs`. One query
    for every such issue; on a failure, none (rule 26 stays silent)."""
    if not STALE_BLOCKER:
        return
    open_issues = {i["number"] for i in issues}
    covered = [i for i in prs + issues if i.get("blockedBy")]
    ask = sorted({b for i in covered for b, info in i["blockedBy"].items()
                  if b in open_issues and info
                  and info.get("state") == "OPEN"})
    if not ask:
        return
    owner, name = repo.split("/")
    query = REFS_QUERY % "\n".join(REFS_FIELD % (b, b) for b in ask)
    try:
        answer = github.api("graphql", "-f", "query=" + query,
                            "-F", "owner=" + owner, "-F", "name=" + name
                            )["data"]["repository"]
    except Exception:  # noqa: BLE001 - gh's failures vary
        return
    refs = {b: merged_refs(answer.get("r%d" % b)) for b in ask}
    for item in covered:
        for b, info in item["blockedBy"].items():
            if b in refs and info:
                item["blockedBy"][b] = dict(info, mergedRefs=refs[b])


lookups = (Lookup("blockers", attach_blockers),
           Lookup("bases", attach_bases),
           Lookup("red builds", attach_red_builds),
           Lookup("published nightly", attach_published_nightly),
           Lookup("stale blockers", attach_stale_blockers))
