# forge-quiet

`forge-quiet` holds a shared host quiet while someone times something on
it, and tells a job whether it must wait. An agent measuring
performance on a host other agents also build on gets noise from their
builds, check runs and deploys. With a **hold**, that heavy work waits
until the hold ends or is released. A hold is one small file that ends
by itself, so a holder that dies blocks nothing for longer than it
asked. With `quiet.untimed.enabled`, a hold also freezes, waits for or
stops the untimed work agents run through
[forge-untimed](forge-untimed.md), and release or expiry thaws it.

## Usage

    forge-quiet [--dir DIR] hold MINUTES REASON... [--as NAME] [--no-settle]
    forge-quiet [--dir DIR] release [--as NAME]
    forge-quiet [--dir DIR] status [--wait MINUTES]
    forge-quiet [--dir DIR] thaw [--slice SLICE]

An agent takes and drops holds by hand, around a measurement:

    forge-quiet hold 45 "baseline timings of the release build"
    ./measure.sh
    forge-quiet release

A job asks before heavy work, and decides what to do if it is still
held:

    forge-quiet status --wait 180 || echo "still held; going ahead"

`forge-pr-check` reads the holds itself and starts no run while one is
live, so it needs no call to this tool.

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--dir DIR` | `$FORGE_QUIET_DIR`, else `quiet.dir` | The quiet directory. Given before the subcommand. |
| `hold MINUTES REASON...` | | Take this holder's hold for `MINUTES` (1 to `quiet.max_minutes`), or replace it. `REASON` is one line; several words are joined with spaces. |
| `release` | | Drop this holder's hold. |
| `status` | | List the live holds, soonest to end first. |
| `thaw` | | Thaw frozen untimed work, if no hold is live (below). What a hold's timer runs at its end. |
| `--slice SLICE` | `quiet.untimed.slice`, else `forge-untimed.slice` | For `thaw`: the slice whose scopes it thaws. |
| `--as NAME` | `$FORGE_AGENT` | For `hold` and `release`: the holder. Letters, digits, `.`, `_` and `-`, at most 64, starting with a letter or digit. |
| `--no-settle` | off | For `hold`: don't run `quiet.settle`. |
| `--wait MINUTES` | none: answer at once | For `status`: wait up to this long for every hold to end, looking again every 30 seconds. |

## Environment

| Variable | Meaning |
| --- | --- |
| `FORGE_QUIET_DIR` | The quiet directory, when `--dir` isn't given. Also read by `forge-pr-check`. Use it on a host where `quiet.dir` can't exist. |
| `FORGE_AGENT` | The holder, when `--as` isn't given. |
| `FORGE_CONFIG`, `FORGE_CRON_CHECKOUT`, `FORGE_PROJECT_ROOT` | Where to find the configuration, in that order ([config.md, Finding it](../config.md#finding-it)). |

The settle command (below) runs with these set:

| Variable | Value |
| --- | --- |
| `FORGE_QUIET_HOLDER` | The holder. |
| `FORGE_QUIET_MINUTES` | The minutes the hold was asked for. |
| `FORGE_QUIET_UNTIL` | When the hold now ends, as `YYYY-MM-DDTHH:MM:SSZ`. |
| `FORGE_QUIET_DIR` | The quiet directory. |

## Configuration

The `quiet` section ([config.md, Keys](../config.md#keys)): `dir`,
`max_minutes` (default 120), `settle` and `settle_minutes` (default
30), and `untimed`: `enabled` (default false), `default_on_hold` and
`slice` (default `forge-untimed.slice`).

Every subcommand reads the configuration when it can, for these keys;
`--dir` and `FORGE_QUIET_DIR` still name the directory before
`quiet.dir`. With no directory from anywhere, nothing is ever held:
`status` and `thaw` say so and exit 0.

## What it does

**A hold** is the file `<dir>/<holder>`, whose first line is

    until 2026-11-08T14:30:00Z baseline timings of the release build

It is written to a temporary file and renamed into place, so a reader
never sees half of one. A holder has at most one hold; holding again
replaces it. A hold is live until its time. One past its time, or a
file that can't be parsed, holds nothing. The directory must exist:
`hold` doesn't create it.

**Settling.** A hold stops heavy work from starting, not work already
under way. When the configuration has `quiet.settle`, a command (an
argument list), `hold` runs it once the hold is written, and then every
30 seconds until it exits 0, for at most `quiet.settle_minutes`. A
`forge-` name runs from this installation, a relative path from the
configuration's checkout, and the command's working directory is that
checkout. One run may take two minutes.

* Exit 0: settled. It prints `settled; held by <holder> until <time>`.
* Exit 1: busy. It waits and tries again, printing the command's output
  when it changes.
* Anything else is an error, said as one. Three errors in a row end the
  wait. A busy run in between resets the count.

Before each run the hold is taken again for its full minutes, and again
once settled, so settling doesn't spend the hold. If it doesn't settle
in time, or fails three times, the hold is kept and `hold` exits 3.
Whether to wait, go ahead or release is then the holder's call.

**Untimed work** ([designs/0020](../designs/0020-freeze-untimed-work-during-a-quiet-hold.md)).
With `quiet.untimed.enabled` true, `hold`, once the hold is written and
before the settle command, handles every scope `forge-untimed` runs
work in, in `quiet.untimed.slice`, other than the holder's own (so the
holder can keep a build of its own running), by the scope's mode:

1. It freezes every `freeze` scope (`systemctl --user freeze`) and
   `docker pause`s its running containers (those labelled
   `forge-untimed=<scope>`).
2. It stops every `stop` scope (`systemctl --user stop`: SIGTERM, then
   SIGKILL after 10 seconds) and `docker stop`s its containers.
3. It waits for every `finish` scope and its containers to end, for at
   most `quiet.settle_minutes`, printing what it is waiting for and
   renewing the hold, as settling does. Still running then, the hold is
   kept and `hold` exits 3 (after running the settle command).

A line says what it froze or stopped, and any `systemctl` or `docker`
failure. Without docker, containers are left alone.

**Thawing** has three triggers, so that a holder that dies can't leave
work frozen. Each thaws only when no hold is live, because another
holder may have taken one meanwhile.

* On release: `release` thaws.
* On expiry: when it froze anything, `hold` starts a transient user
  timer, `systemd-run --user --unit=forge-quiet-thaw-<end> --on-active=...`,
  that runs `forge-quiet --dir <dir> thaw --slice <slice>` 5 seconds
  after the hold ends: once after freezing, and again once settled, for
  the renewed end. A timer that finds a hold still live (the hold was
  taken again, or someone else's is) starts another for when the last
  live hold ends, while anything is frozen.
* As a safety net: `status` thaws whenever it finds no live hold, and
  so does each [forge-pr-check](forge-pr-check.md) tick on the host.

Thawing thaws every frozen scope in the slice and unpauses each paused
container labelled with one of them, or with a scope that is gone. A
thawed scope carries on where it was; a stopped one is not started
again. While `quiet.untimed.enabled` is off, `hold`, `release` and
`status` touch no scope. `thaw`, asked for by name, thaws whatever the
setting.

**status** prints `quiet: no hold is live`, or one line per live hold,
`held: <holder> until <time>: <reason>`. **thaw** prints what it thawed,
and the live holds if there are any.

## State and logs

| Path | What it is |
| --- | --- |
| `<quiet dir>/<holder>` | One hold. Mode 0664, so other users on the host can read and replace it. |
| `<quiet dir>/.<holder>.<pid>` | A hold being written. |

Output goes to stdout. Nothing else is kept.

## Exit status

| Status | Meaning |
| --- | --- |
| 0 | `hold`, `release`: done (also when there was no hold to release). `status`: no hold is live, or none is after `--wait`. |
| 1 | `status`: a hold is live, or still is when `--wait` runs out. `thaw`: a hold is live, so nothing was thawed. |
| 2 | Bad arguments, no holder for `hold` or `release`, no quiet directory for them, a hold too long or a bad holder name, or the directory can't be written. |
| 3 | `hold`: the hold is taken, but the settle command still fails at the end of `settle_minutes`, or failed with an error three times in a row (its last output is printed), or `finish` work is still running at the end of `settle_minutes`. |

## See also

* [config.md, Keys](../config.md#keys) (`quiet`)
* [forge-untimed](forge-untimed.md), the untimed work a hold freezes
* [agent_forge/quiet.py](../../agent_forge/quiet.py), the hold file's
  format, which a project's own jobs may read directly
