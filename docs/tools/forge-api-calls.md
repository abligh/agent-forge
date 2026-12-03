# forge-api-calls

`forge-api-calls` says which cron job spent a host's GitHub calls. An
App's installation has 5,000 REST calls an hour, shared by every job
that acts as it; when they run out, GitHub refuses every call until the
hour resets, and its `X-RateLimit-Used` counts the installation, not the
caller (agent-forge #736). [forge-cron-run](forge-cron-run.md) notes
every call its jobs make; this counts them.

## Usage

    forge-api-calls [--minutes N] [--top K] [--logdir DIR]

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--minutes N` | `60` | Count the calls of the last N minutes. |
| `--top K` | `8` | Under each tool, list its K most-made kinds of call. |
| `--logdir DIR` | `$FORGE_CRON_LOGDIR`, else `~/cron-logs` | Where forge-cron-run's tally is. |
| `-h`, `--help` | | Print the usage and exit. |

## What it prints

The total and the rate a minute, then each tool with its count, most
first, and under it its most-made calls: `rest`, `graphql` or `gh`, the
method and the path template. A `gh api --paginate` counts once and is
marked `(paginated)`: it may have taken several pages, which the tally
can't see.

```
5214 calls in the last 60 minutes (86.9 a minute)

  3120  forge-pr-check
  1480    rest GET /repos/o/r/commits/SHA/status
   ...
```

The tally covers jobs run through forge-cron-run on this host only.
Calls another host makes as the same App spend the same budget but are
counted on that host.

## Exit status

0, or 2 for a usage error.

## See also

* [forge-cron-run](forge-cron-run.md), "The call tally".
