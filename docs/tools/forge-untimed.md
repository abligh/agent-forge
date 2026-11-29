# forge-untimed

`forge-untimed` runs heavy untimed work, such as a build, a gate or a
review run that an agent starts by hand on a shared host, so that a
quiet hold can deal with it. A hold ([forge-quiet](forge-quiet.md))
stops the build check and deploys from starting, but not work an agent
started itself. Run through this tool, the work runs in its own systemd
user scope, and `forge-quiet hold` freezes it, waits for it to finish or
stops it before the holder's measurement starts. Release or expiry
thaws it. New work started through this tool waits for a live hold to
end before it starts.

It is opt-in: only work started through it is covered. A project says
in its own rules which work should be ([designs/0020](../designs/0020-freeze-untimed-work-during-a-quiet-hold.md)).
`forge-queue` runs every job through it.

## Usage

    forge-untimed [--on-hold freeze|finish|stop] [--name LABEL] [--no-wait] [--] COMMAND...
    forge-untimed list

For example:

    forge-untimed -- make gate
    forge-untimed --on-hold finish --name tests -- make test
    forge-untimed --on-hold stop -- ./review.sh 42

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--on-hold MODE` | `quiet.untimed.default_on_hold`, else `freeze` | What a hold does to this work (below). |
| `--name LABEL` | the command's program | A label for the scope: in its name, its description and `list`. |
| `--no-wait` | off | Start at once, even while a hold is live. |
| `list` | | Show each scope and record (below). |

What a hold does, by mode:

| Mode | What a hold does | For |
| --- | --- | --- |
| `freeze` | Freezes the scope's whole process tree (cgroup v2, through `systemctl --user freeze`) until the hold ends, and `docker pause`s its containers. | Builds, which don't mind a pause. |
| `finish` | The hold waits for the scope and its containers to end, for at most `quiet.settle_minutes`. | Test runs, which may fail on a timeout or a clock check when resumed. |
| `stop` | Stops the scope (SIGTERM, then SIGKILL after 10 seconds), and `docker stop`s its containers. | Work that is cheap to run again. |

A hold only does this when the configuration's
`quiet.untimed.enabled` is true. Everything this tool does itself, the
scope and the wait for live holds, happens either way, so a project can
adopt the tool first and turn freezing on later.

## Environment

| Variable | Meaning |
| --- | --- |
| `FORGE_AGENT` | The agent whose work it is: part of the scope's name, and how a hold skips its holder's own work. Required. |
| `FORGE_QUIET_DIR` | The quiet directory, when set; else `quiet.dir`. With neither, nothing is waited for. |
| `XDG_RUNTIME_DIR` | Where records are kept (below), and how `systemctl --user` finds the user's bus. When it's unset, `/run/user/<uid>` is used. |
| `FORGE_CONFIG`, `FORGE_CRON_CHECKOUT`, `FORGE_PROJECT_ROOT` | Where to find the configuration ([config.md, Finding it](../config.md#finding-it)). |

The command runs with `FORGE_UNTIMED_SCOPE` set to its scope's name.
A container the command starts runs in docker's cgroup, not in the
scope, so freezing the scope alone would freeze only the `docker`
client. A project's container wrapper therefore labels its containers:

    docker run --label "forge-untimed=$FORGE_UNTIMED_SCOPE" ...

and a hold applies the scope's mode to every running container with
that label. A container started without it is outside all this.

The real-scope test in `tests/test_forge_untimed.py` runs only with
`FORGE_UNTIMED_REAL_TEST=1` and a systemd user manager. It freezes a
busy loop it starts, in a slice of its own.

## Configuration

The `quiet` section ([config.md, Keys](../config.md#keys)): `dir`,
`settle_minutes`, and `untimed`, with `enabled` (default false),
`default_on_hold` (default `freeze`) and `slice` (default
`forge-untimed.slice`).

## What it does

**Waiting.** Before it starts, the command waits while a hold is live,
other than one its own agent holds, and says why on stderr:

    forge-untimed: waiting for the quiet hold to end: Ann until 2026-11-08T14:30:00Z: baseline

It looks again every 30 seconds. `--no-wait` skips this.

**Running.** The command runs as

    systemd-run --user --scope --quiet --collect \
        --unit=forge-untimed-<agent>-<label>-<n>.scope \
        --slice=<quiet.untimed.slice> \
        --description="forge-untimed mode=<mode> agent=<agent> label=<label>" \
        --property=TimeoutStopSec=10s -- [nice -n K] COMMAND...

A scope runs in place, so the command keeps the caller's terminal,
environment and working directory. It runs at nice 10 at least: the
caller's niceness is raised to 10 if it is lower, and left if it is
higher. In the unit's name, anything but letters, digits, `.`, `_` and
`-` in the agent or label becomes `_`, and each is cut to 40 characters;
`<n>` is the lowest number with no record yet. `forge-quiet` finds
scopes by their slice and description.

Without a systemd user manager (`systemctl --user is-system-running`
says nothing like `running` or `degraded`), the command runs directly,
with a warning, and no hold can touch it.

A thawed scope carries on where it was. A `finish` or `stop` scope that
a hold ended is not started again: that is its owner's call, and `list`
shows that it ended.

**list** prints one line per scope or record:

    SCOPE                             AGENT  LABEL   MODE    STATE             AGE
    forge-untimed-Ann-make-1.scope    Ann    make    freeze  frozen            12m
    forge-untimed-Bob-tests-1.scope   Bob    tests   finish  waiting           1m
    forge-untimed-Cat-review-2.scope  Cat    review  stop    ended (exit 143)  40m

The state is `waiting` (for a hold to end), `running`, `frozen`,
`ended` (with its exit status), `lost` (the `forge-untimed` process
died without saying how it ended), or `running (no scope)`. The age is
since it started, or since it began waiting.

## State and logs

| Path | What it is |
| --- | --- |
| `$XDG_RUNTIME_DIR/forge-untimed/<scope>.json` | One run's record: agent, label, mode, pid, state, when, and its exit status once it ends. Mode 0600. Kept a day after the run ends. |

Systemd is the truth for what is running and frozen; a record only adds
what systemd can't say. Messages go to stderr; `list` prints to stdout.

## Exit status

| Status | Meaning |
| --- | --- |
| the command's | The command's own exit status, or 128 + N when it was ended by signal N (143 for a `stop`). |
| 125 | This tool failed before the command ran: bad arguments, no command, or no `FORGE_AGENT`. |
| 127 | The command, or `systemd-run`, could not be started. |
| 0 | `list`. |
| 2 | `list` given arguments. |

## See also

* [forge-quiet](forge-quiet.md), the holds, and what `hold`, `release`,
  `status` and `thaw` do to these scopes
* [forge-queue](forge-queue.md), which runs each job through this tool
* [designs/0020](../designs/0020-freeze-untimed-work-during-a-quiet-hold.md)
* [agent_forge/untimed.py](../../agent_forge/untimed.py)
