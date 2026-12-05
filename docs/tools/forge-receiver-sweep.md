# forge-receiver-sweep

`forge-receiver-sweep` asks GitHub to send again the webhook deliveries
[`forge-receiver`](forge-receiver.md) missed. GitHub makes no automatic
retries: a delivery sent while the receiver was down, restarting or
unreachable is lost to it, and what it would have ticked waits for
cron. The sweep is the safety net for that.

## Usage

    FORGE_CRON_CHECKOUT=~/widget-cron forge-cron-run forge-receiver-sweep
    forge-receiver-sweep [--dry-run] [--checkout DIR]

Run it from cron, every quarter of an hour or so. How often it runs is
how long a missed delivery can wait; running it every minute would be
polling, which the receiver exists to avoid.

`--dry-run` lists what it would ask for and asks for none.

## What it does

1. Reads the hook's recent deliveries, newest first (GitHub keeps three
   days), up to `receiver.sweep_pages` pages of 100. A run that stops
   there says so (`LIMIT:`).
2. Takes them by GUID (`X-GitHub-Delivery`), which a redelivery keeps.
   A GUID is done when any of its deliveries got a success, or when it
   is in the receiver's `seen-deliveries.json`: the receiver can have
   handled a delivery whose answer GitHub never got.
3. For each GUID not done, asks GitHub once, for its newest attempt, to
   redeliver (`POST /repos/{repo}/hooks/{hook}/deliveries/{id}/attempts`).

It never replays a delivery from its own copy. A request built from the
API's copy of a payload would carry no real signature, which would be a
second way in that the receiver's HMAC check is there to close. A
redelivery comes from GitHub, signed, through the receiver's one
entrance, and the receiver drops a GUID it has already taken, so asking
twice changes nothing.

## Settings

In the `receiver` section of the configuration
([config.md](../config.md)):

| Key | Default | Meaning |
| --- | --- | --- |
| `hook_id` | the repository's one hook whose URL ends in `path` | The webhook's ID. |
| `sweep_pages` | 10 | The most pages of 100 deliveries a run reads. |
| `sweep_as` | `$GH_TOKEN` | The App (a `machinery` name) whose token it reads and redelivers with. Without it, the token `forge-cron-run` mints for `$FORGE_CRON_APP`. The App needs the repository's webhooks permission. |

## Exit status

0 when there is nothing to do or every redelivery was asked for, 1 when
GitHub refused some (`REFUSED` lines on stderr), 2 when it cannot start
(`NO-REPO`, `NO-CONFIG`, `NO-TOKEN`, `NO-HOOK`) or cannot read the
delivery list (`NO-LIST`).
