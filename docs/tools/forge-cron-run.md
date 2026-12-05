# forge-cron-run

`forge-cron-run` is the wrapper every scheduled agent-forge job runs
through. It resets a dedicated checkout of the project to the default
branch, so the code that runs is the code that was reviewed. It gives
every job the same `PATH`, whatever started it. It refuses to run an
agent-forge release the project didn't pin. It takes locks so that two
runs of one tool never overlap and no reset happens under a running
job. And it appends each run's output to a log file, since cron has
nowhere useful to put it. A project wants it because a crontab line
that calls a tool directly gets none of this.

## Usage

    FORGE_CRON_CHECKOUT=~/widget-cron forge-cron-run TOOL [ARGS...]

It is run from a crontab, one line per job, and by `forge-receiver` for
each tick a webhook delivery gives work to. A typical crontab:

    */5 * * * * FORGE_CRON_CHECKOUT=$HOME/widget-cron \
        $HOME/.local/bin/forge-cron-run forge-router --send
    */5 * * * * FORGE_CRON_CHECKOUT=$HOME/widget-cron \
        $HOME/.local/bin/forge-cron-run forge-nightly
    7 * * * * FORGE_CRON_CHECKOUT=$HOME/widget-cron \
        $HOME/.local/bin/forge-cron-run forge-stats-watch

The cron checkout (`~/widget-cron` here) is a clone of the project kept
only for jobs. Never point it at a person's or an agent's working copy:
every run resets it hard to `origin/<default branch>`.

Do not run `forge-install` through it. `forge-install` exists to end a
pin mismatch, which this wrapper refuses to run anything under.

## Options

It has no options of its own. Everything after `TOOL` is handed to the
tool unchanged.

| Argument | Default | Meaning |
| --- | --- | --- |
| `TOOL` | required | The tool to run. A name starting `forge-` is this installation's own `bin/<TOOL>`. Any other name is the project's `tools/<TOOL>`, in the cron checkout. A name with a `/` or starting `.` is refused. |
| `ARGS...` | none | The tool's own arguments, passed as they are. |

With no `TOOL` it prints `usage: forge-cron-run TOOL [ARGS...]` and
exits 2.

## Environment

| Variable | Default | Meaning |
| --- | --- | --- |
| `FORGE_CRON_CHECKOUT` | required | The project's cron checkout. The job runs in a generation of it (step 5), whose path it is given as `FORGE_CRON_CHECKOUT`. Unset, it exits 2. |
| `FORGE_CRON_LOGDIR` | `~/cron-logs` | Where each tool's log and the lock files go. |
| `FORGE_CRON_PATH` | none | Extra directories for `PATH`, colon-separated, such as a host's toolchains. They come after this release's `bin` and before `~/.local/bin` and the system directories. |
| `FORGE_CRON_APP` | none | An agent or machinery App the job acts as. Its installation token is minted into `GH_TOKEN`, and the sync's fetch uses it too (step 4). A mint that fails stops the job; there is no fallback to the host's own `gh` login. |
| `FORGE_CRON_LOCK` | none | The lock file of another wrapper that runs jobs from the same checkout, while a project moves its crontab over. This one then takes that file instead of its own checkout lock. The other wrapper must use `flock`. |
| `FORGE_CRON_LOCK_WAIT_S` | `300` | One budget, in seconds, for all the locks and the sync. Keep it shorter than any job's period. |
| `FORGE_CRON_PIN_WAIT_S` | `600` | How long a job waits for `forge-install` when the installation isn't at the pin yet, or an install is pending (steps 7 and 8). `0`: it stops at once, as before. |
| `FORGE_CRON_FETCH_RETRY_S` | `5` | How long to wait before the one retry of a fetch that lost a ref-lock race with another fetch. |
| `FORGE_CRON_GENERATIONS` | `1` | `0` runs jobs in the checkout itself, reset in place under an exclusive lock, as before agent-forge #297. |
| `FORGE_CRON_GEN_DIR` | `<checkout>.gen` | Where the generations go. |
| `HOME` | the user's | The home directory the defaults are under. |

The caller's `PATH` is discarded. The job's `PATH` is this release's
`libexec`, then its `bin`, then `FORGE_CRON_PATH`, then `~/.local/bin`,
`/usr/local/bin`, `/usr/bin` and `/bin`. The rest of the environment is
passed on, so variables a tool reads (`FORGE_STATE_DIR`, say) can be set
on the crontab line too.

**The call tally** (agent-forge #736). An App's installation has 5,000
REST calls an hour, shared by every job acting as it, and GitHub says
how many are used but not by whom. So every job gets
`FORGE_CALL_LOG_DIR` (the log directory) and `FORGE_CALL_TOOL` (its
tool's name), and `libexec/gh`, first on its `PATH`, writes one line
for each `gh` the job runs and then execs the real `gh`, the next on
`PATH`, leaving its input, output and status alone. The tools' own
requests (`agent_forge/github.py`'s `api_call`) are noted the same way.
The lines go to `api-calls-<YYYY-MM-DD>.log` in the log directory: the
time, the tool, `rest`, `graphql` or `gh`, the method and the path as a
template (no query, numbers as `N`, commit ids as `SHA`), and
`paginate` for a `gh api --paginate`, whose pages aren't counted. No
field, body or header is written. Days older than 7 are removed when a
job starts. [forge-api-calls](forge-api-calls.md) summarises them.

## Configuration

From `.agent-forge/config.json` it reads only `default_branch`
([config.md, Keys](../config.md#keys)), from the checkout before the
sync. So a change of default branch takes effect one run later. When
the file can't be read, it uses `main`.

It also reads `.agent-forge/pin`, after the sync
([config.md, The pin](../config.md#the-pin)). With `FORGE_CRON_APP` set,
it reads that App's entry (under `agents` or `machinery`) and `key_dir`
to mint the token.

## What it does

Each run, in order:

1. Takes `.<TOOL>.lock` in the log directory, exclusively: one run of
   each tool at a time.
2. Takes the checkout's lock, shared, so different jobs run side by
   side. Without generations it takes it exclusively instead when a
   `sync-wanted` marker is there (see below).
3. Writes the header, `=== <time> <TOOL> <ARGS> ===`. The time is when
   the job was launched, before any lock.
4. Checks the checkout is a git checkout (`NO-CHECKOUT` otherwise), and
   fetches the default branch from `origin`. A fetch that fails with
   `cannot lock ref` is retried once (`RETRY: …`). One that fails with
   `fatal: bad object refs/agent-forge-…` names a tool's own cache ref
   (forge-merger's `refs/agent-forge-merger/pr/N`, say) that points at
   an object the checkout doesn't have; git refuses every fetch while
   it exists, so that ref is deleted (`DROPPED-BAD-REF: <ref> …`) and
   the fetch tried again, for up to 20 such refs. A branch or tag is
   never dropped. Any other failure is `SYNC-FAILED: fetch`. With
   `FORGE_CRON_APP`, the fetch goes as that App: its token is minted
   from the checkout as it stands and handed to git in the
   environment, through a credential helper that names no
   secret, after an empty helper that clears any other login. Nothing
   is written to disk, and a remote over SSH goes on using its key. If
   that mint fails, the run logs `FETCH-UNAUTHENTICATED: …` and fetches
   without the token; the mint in step 10 still stops the job.
5. Runs in the **generation** of `origin/<branch>`: a worktree of the
   checkout at that commit, `<checkout>.gen/<sha>`, made by the first
   job that wants it (`git worktree add --detach`, about a second) and
   then shared by every job at that commit. Each job holds its
   generation's lock (`<sha>.lock`) shared while it runs. So when the
   branch moves, the next job starts at once on the new commit, beside
   the jobs still running on the old one: nothing waits for a reset
   (agent-forge #297). After its run, a job removes every generation
   but the newest that no job holds, trying each one's lock and never
   waiting for it. The checkout itself is reset to the branch too, for
   what reads it outside a job (`forge-install`'s pin), but only when
   no other job is doing so, and never waited for. The tool is told
   its generation as `FORGE_CRON_CHECKOUT` (and `FORGE_CRON_GENERATION`,
   with `FORGE_CRON_BASE` the checkout), and is handed the generation's
   lock as `FORGE_CRON_GEN_LOCK_FD`, so a worker it leaves running keeps
   the generation. A job started through `forge-cron-run` from inside a
   generation runs from the checkout it was made from.

   With `FORGE_CRON_GENERATIONS=0`, the old way: if the checkout isn't
   at `origin/<branch>`, or has an edited tracked file, it leaves a
   `sync-wanted` marker, waits for the checkout's lock exclusively,
   and runs `git reset --hard origin/<branch>`. The marker makes later
   jobs queue for the exclusive lock rather than slip past it. Whoever
   resets removes the marker. Then it goes back to a shared lock for
   the run. Every job then waits for the longest one running.
6. Logs `at <short sha>`, the commit the job runs at.
7. Waits while `forge-install` has left `<install>.install-wanted`
   (`INSTALL-PENDING`; see step 8 for the wait). Otherwise it takes
   the installation's lock, shared. That lock is handed to the tool,
   and on to anything the tool starts, so `forge-install` never moves
   the installation under a running job.
8. Checks the pin. Without `.agent-forge/pin`, nothing is checked. With
   it, the installation's `HEAD` must be the pinned commit. If it isn't,
   the job logs `PIN-WAIT: <why>` and waits for `forge-install` to move
   it, looking again every 10 seconds and holding none of the
   installation's lock meanwhile, then logs `PIN-WAITED <s>` and goes on.
   Only after `FORGE_CRON_PIN_WAIT_S` does the run stop with
   `PIN-MISMATCH` (or `INSTALL-PENDING`). After a pin bump, an hourly
   job that fired before `forge-install`'s next run used to lose its
   hour (agent-forge #262). A pin file that doesn't start with a full
   40-character SHA is `BAD-PIN`.
9. Finds the tool (`NO-SUCH-TOOL` if it isn't there and executable).
10. With `FORGE_CRON_APP`, mints the token (`APP-TOKEN-FAILED` on
    failure) and logs `as <App>`.
11. Logs `waited=<s>`, runs the tool in its generation with its standard
    input closed and its output in the log, then logs
    `ended <time> ran=<s>` and `exit=<status>`.

When a lock isn't had within `FORGE_CRON_LOCK_WAIT_S`, it logs
`LOCK-TIMEOUT: <which lock> for <s>s; giving up` and `exit=2`, and
says the same on standard error. A waiter so gives up before its
successor is launched, rather than piling up behind a hung job.

Every line that stops a run before the tool starts is written to the
log, followed by `exit=2`: `NO-CHECKOUT`, `SYNC-FAILED`,
`INSTALL-PENDING`, `PIN-MISMATCH`, `BAD-PIN`, `NO-SUCH-TOOL`,
`APP-TOKEN-FAILED`.

## State and logs

All in the log directory (`FORGE_CRON_LOGDIR`, default `~/cron-logs`):

| File | What it is |
| --- | --- |
| `<TOOL>.log` | Every run of the tool, appended: header, `at`, `waited=`, the tool's output, `ended`, `exit=`. |
| `.<TOOL>.lock` | One run of each tool at a time. |
| `.forge-cron.<checkout>.lock` | The checkout's lock. `<checkout>` is its real path with `/` and other odd characters made `_`. `FORGE_CRON_LOCK` replaces it. |
| `.forge-cron.<checkout>.sync-wanted` | Without generations: left while a job waits to reset the checkout. |
| `.forge-cron.<checkout>.base.lock` | Held while a job resets the checkout itself; a job that finds it held leaves the reset to that one. |

Beside the checkout, `<checkout>.gen/` holds the generations: `<sha>/`
(a worktree), `<sha>.lock` (held shared by each job in it), and
`.make.lock` (held while one is made).

Beside the installation it uses `<install>.lock` (shared for each job)
and reads `<install>.install-wanted`, both `forge-install`'s.

How long a job held the checkout can be read from its log: the
header's time, `waited=` and `ran=`.

## Exit status

The tool's own status, unchanged. A tool killed by a signal is reported
as 128 plus the signal, as a shell does.

2 when the tool did not run: no `TOOL`, no `FORGE_CRON_CHECKOUT`, no
checkout, a failed sync, an install pending, an installation not at the
pin, a bad pin file, no such tool, no lock in time, or no App token.

## See also

* [forge-install](forge-install.md), which moves the installation to the
  pin.
* [forge-receiver](forge-receiver.md), which ticks tools through this
  wrapper.
* [config.md, The pin](../config.md#the-pin) and
  [Where state lives](../config.md#where-state-lives).
