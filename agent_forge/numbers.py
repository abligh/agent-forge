"""The numbers-only file (#621): a flat JSON object of names to numbers
that a monitoring host can copy off a project's host without any text
the project wrote coming with it.

forge-flow and forge-stats each write one, at a fixed path under the
project's state directory (`path`). The file is:

- flat JSON, an object of names to numbers: no strings, no nesting, no
  nulls, no booleans (a figure with no value is left out);
- limited to the tool's fixed list of names (a name off the list is
  refused, so adding one is a code and docs change);
- at most `LIMIT` bytes;
- a regular file with one hard link, owned by the state directory's
  owner, mode 0644, replaced atomically (a temporary file in the same
  directory, then a rename): a reader never sees half a file, and a
  failed write leaves the old file as it was and no temporary file.

A symlink or hard link at the path is not followed or written through:
the rename replaces the directory entry itself.

The project's name is not in the file. The path names it (the state
directory is per project), and the reader knows which host it asked.
"""

import json
import math
import os
import tempfile

LIMIT = 64 * 1024
NAME = "numbers.json"

FLOW_WINDOWS = ("1h", "6h", "24h")
FLOW_WINDOW_FIGURES = ("merges", "merges_per_hour", "arrivals",
                       "approvals", "runs_per_hour", "eligible_mean",
                       "held_mean", "hand_backs_per_hour")
FLOW_NOW = ("batch", "later", "queued", "held", "handed_back", "overdue",
            "searching")
FLOW_FIELDS = ("generated",) + tuple(
    "%s_%s" % (f, w) for w in FLOW_WINDOWS for f in FLOW_WINDOW_FIGURES) + \
    tuple("now_%s" % f for f in FLOW_NOW)

STATS_FIELDS = (
    "generated", "since", "until", "merges", "waiting", "held_seconds",
    "hand_backs", "queue_to_merge_median_seconds",
    "queue_to_merge_p90_seconds", "check_runs", "check_conflicts",
    "check_red",
    "check_waited_median_seconds", "check_waited_p90_seconds",
    "check_ran_median_seconds", "check_ran_p90_seconds", "busy_share",
    "slots", "quick_slots")


class NumbersError(ValueError):
    """The figures or the place they go break the file's rules."""


def path(state_dir, tool):
    """The fixed place: <project state dir>/<tool>/numbers.json."""
    return os.path.join(state_dir, tool, NAME)


def is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def render(figures, allowed):
    """The file's bytes: `figures` with None values left out, after
    checking every name is in `allowed` and every value a finite
    number."""
    allowed = set(allowed)
    kept = {}
    for name, value in figures.items():
        if name not in allowed:
            raise NumbersError("%r is not on the list of names" % (name,))
        if value is None:
            continue
        if not is_number(value):
            raise NumbersError("%s is not a number: %s"
                               % (name, type(value).__name__))
        kept[name] = value
    text = json.dumps(kept, sort_keys=True, separators=(",", ":")) + "\n"
    data = text.encode("ascii")
    if len(data) > LIMIT:
        raise NumbersError("%d bytes, over %d" % (len(data), LIMIT))
    return data


def write(target, figures, allowed):
    """Write `figures` to `target` atomically under the rules above."""
    data = render(figures, allowed)
    directory = os.path.dirname(os.path.abspath(target))
    os.makedirs(directory, exist_ok=True)
    if os.path.isdir(target) and not os.path.islink(target):
        raise NumbersError("%s is a directory" % target)
    owner = os.stat(directory)
    if os.geteuid() not in (0, owner.st_uid):
        raise NumbersError("%s belongs to uid %d, not this process "
                           "(uid %d)" % (directory, owner.st_uid,
                                         os.geteuid()))
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".numbers-",
                               suffix=".tmp")
    try:
        if os.geteuid() == 0:
            os.fchown(fd, owner.st_uid, owner.st_gid)
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "wb") as handle:
            fd = None
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except BaseException:
        if fd is not None:
            os.close(fd)
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise
    return len(data)
