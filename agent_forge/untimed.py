"""Untimed work in systemd user scopes, which a quiet hold can freeze,
wait for or stop (designs/0020).

`forge-untimed` runs a command in a transient scope in the slice
`quiet.untimed.slice` (default `forge-untimed.slice`), named

    forge-untimed-<agent>-<label>-<n>.scope

with a description that says what a hold does to it:

    forge-untimed mode=<freeze|finish|stop> agent=<agent> label=<label>

and `forge-quiet` finds scopes by that slice and description. A
container the command starts is outside the scope's cgroup, so a
project's container wrapper labels it `forge-untimed=<scope>` from
$FORGE_UNTIMED_SCOPE, and the scope's mode applies to it through
docker.

Each run also leaves a **record**, `<runtime dir>/forge-untimed/
<scope>.json`, so `forge-untimed list` can show work still waiting for a
hold to end, and work that has ended. Systemd is the truth for what is
running and frozen; a record is only what systemd can't say.

Everything that runs a command takes `run`, with agent_forge.proc.sh's
signature, so tests fake systemctl and docker.
"""

import datetime
import json
import os
import re

MODES = ("freeze", "finish", "stop")
DEFAULT_MODE = "freeze"
DEFAULT_SLICE = "forge-untimed.slice"
PREFIX = "forge-untimed-"
LABEL = "forge-untimed"
# A slice's name: what systemd allows, ending .slice.
SLICE_RE = re.compile(r"^[A-Za-z0-9:_.\\-]+\.slice$")
DESCRIPTION_RE = re.compile(
    r"^forge-untimed mode=(\S+) agent=(\S+) label=(.*)$")
# How long a stop waits between SIGTERM and SIGKILL.
STOP_S = 10
# How long one systemctl or docker command may take.
RUN_S = 60
# How long an ended record is kept for `list`.
KEEP_ENDED = datetime.timedelta(days=1)
PART_MAX = 40


def settings(section):
    """{enabled, default_on_hold, slice} from the `quiet` section."""
    untimed = (section or {}).get("untimed") or {}
    return {"enabled": untimed.get("enabled") is True,
            "default_on_hold": untimed.get("default_on_hold") or DEFAULT_MODE,
            "slice": untimed.get("slice") or DEFAULT_SLICE}


def bus_env(environ, uid=None, isdir=os.path.isdir):
    """`env XDG_RUNTIME_DIR=/run/user/<uid>` to put before systemctl or
    systemd-run when the variable is missing and that directory exists:
    without it, from cron, `--user` can't find the user's bus."""
    if environ.get("XDG_RUNTIME_DIR"):
        return []
    path = "/run/user/%d" % (os.getuid() if uid is None else uid)
    return ["env", "XDG_RUNTIME_DIR=" + path] if isdir(path) else []


def runtime_dir(environ, uid=None):
    """Where records are kept: $XDG_RUNTIME_DIR/forge-untimed, else
    /run/user/<uid>/forge-untimed."""
    base = environ.get("XDG_RUNTIME_DIR") or \
        "/run/user/%d" % (os.getuid() if uid is None else uid)
    return os.path.join(base, "forge-untimed")


def unit_part(text):
    """`text` as part of a unit name: what systemd allows, at most
    PART_MAX long, never empty."""
    part = re.sub(r"[^A-Za-z0-9_.-]+", "_", text or "").strip("_.-")
    return part[:PART_MAX] or "x"


def description(mode, agent, label):
    return "forge-untimed mode=%s agent=%s label=%s" % (
        mode, agent, " ".join((label or "").split()))


def parse_description(text):
    """(mode, agent, label) from a scope's description, or None."""
    m = DESCRIPTION_RE.match(text or "")
    if not m or m.group(1) not in MODES:
        return None
    return m.group(1), m.group(2), m.group(3)


def systemctl(environ, *args):
    return bus_env(environ) + ["systemctl", "--user"] + list(args)


def _show(text):
    """systemctl show's blocks, one dict per unit."""
    units, block = [], {}
    for line in (text or "").splitlines():
        if not line.strip():
            if block:
                units.append(block)
            block = {}
            continue
        key, _, value = line.partition("=")
        block[key] = value
    if block:
        units.append(block)
    return units


def scopes(run, environ, slice_):
    """(ours, every) for the active forge-untimed scopes: `ours`, those in
    `slice_`, as dicts {unit, mode, agent, label, freezer}; `every`, the
    names of all of them, in any slice. Nothing when systemctl fails."""
    got = run(systemctl(environ, "list-units", "--type=scope", "--all",
                        "--plain", "--no-legend", "--full",
                        PREFIX + "*"), timeout=RUN_S)
    if got.returncode != 0:
        return [], set()
    names = [line.split()[0] for line in (got.stdout or "").splitlines()
             if line.split() and line.split()[0].startswith(PREFIX)
             and line.split()[0].endswith(".scope")]
    if not names:
        return [], set()
    got = run(systemctl(environ, "show", "-p", "Id", "-p", "Description",
                        "-p", "Slice", "-p", "ActiveState", "-p",
                        "FreezerState", *names), timeout=RUN_S)
    if got.returncode != 0:
        return [], set()
    ours, every = [], set()
    for unit in _show(got.stdout):
        if unit.get("ActiveState") not in ("active", "activating",
                                           "reloading"):
            continue
        every.add(unit.get("Id", ""))
        found = parse_description(unit.get("Description"))
        if found is None or unit.get("Slice") != slice_:
            continue
        ours.append({"unit": unit["Id"], "mode": found[0], "agent": found[1],
                     "label": found[2],
                     "freezer": unit.get("FreezerState", "running")})
    return sorted(ours, key=lambda s: s["unit"]), every


def containers(run):
    """[(id, scope, state)] for every container labelled forge-untimed,
    running or paused. Nothing without docker."""
    got = run(["docker", "ps", "--filter", "label=" + LABEL, "--format",
               '{{.ID}}\t{{.Label "%s"}}\t{{.State}}' % LABEL],
              timeout=RUN_S)
    if got.returncode != 0:
        return []
    found = []
    for line in (got.stdout or "").splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0]:
            found.append(tuple(parts))
    return found


def _say_failure(got, what, out):
    if got.returncode != 0:
        out("untimed: %s failed: %s" % (what, (
            got.stderr or got.stdout or "exit %d" % got.returncode).strip()))
        return True
    return False


def _docker(run, verb, ids, out, *extra):
    if ids:
        got = run(["docker", verb] + list(extra) + list(ids),
                  timeout=RUN_S + STOP_S)
        _say_failure(got, "docker %s %s" % (verb, " ".join(ids)), out)


def hold(run, environ, slice_, holder, out):
    """What a hold does once written: freeze every `freeze` scope and
    pause its containers, stop every `stop` scope and its containers.
    The holder's own scopes are skipped. Returns the `finish` scopes'
    names, for `pending` to wait on."""
    ours, _ = scopes(run, environ, slice_)
    boxes = None
    finish = []
    for scope in ours:
        if scope["agent"] == holder:
            continue
        if scope["mode"] == "finish":
            finish.append(scope["unit"])
            continue
        if boxes is None:
            boxes = containers(run)
        mine = [cid for cid, label, state in boxes
                if label == scope["unit"] and state == "running"]
        if scope["mode"] == "freeze":
            if scope["freezer"] != "frozen":
                got = run(systemctl(environ, "freeze", scope["unit"]),
                          timeout=RUN_S)
                if not _say_failure(got, "freezing " + scope["unit"], out):
                    out("untimed: froze %s (%s)" % (scope["unit"],
                                                    scope["agent"]))
            _docker(run, "pause", mine, out)
        else:
            _docker(run, "stop", mine, out, "-t", str(STOP_S))
            got = run(systemctl(environ, "stop", scope["unit"]),
                      timeout=RUN_S + STOP_S)
            if not _say_failure(got, "stopping " + scope["unit"], out):
                out("untimed: stopped %s (%s)" % (scope["unit"],
                                                  scope["agent"]))
    return finish


def pending(run, environ, names):
    """Which of the `finish` scopes `names` are still running, or still
    have a running container."""
    if not names:
        return []
    _, every = scopes(run, environ, None)
    left = [n for n in names if n in every]
    boxes = {label for _, label, state in containers(run)
             if state == "running"}
    return sorted(set(left) | {n for n in names if n in boxes})


def frozen(run, environ, slice_):
    """The scopes in `slice_` that are frozen."""
    ours, _ = scopes(run, environ, slice_)
    return [s["unit"] for s in ours if s["freezer"] in ("frozen", "freezing")]


def thaw(run, environ, slice_, out):
    """Thaw every frozen scope in `slice_`, and unpause every paused
    container labelled with one of them, or with a scope that is gone.
    Returns how many it thawed and unpaused."""
    ours, every = scopes(run, environ, slice_)
    count = 0
    for scope in ours:
        if scope["freezer"] in ("frozen", "freezing"):
            got = run(systemctl(environ, "thaw", scope["unit"]),
                      timeout=RUN_S)
            if not _say_failure(got, "thawing " + scope["unit"], out):
                out("untimed: thawed %s (%s)" % (scope["unit"],
                                                 scope["agent"]))
                count += 1
    names = {s["unit"] for s in ours}
    paused = [cid for cid, label, state in containers(run)
              if state == "paused" and label.startswith(PREFIX)
              and (label in names or label not in every)]
    _docker(run, "unpause", paused, out)
    return count + len(paused)


# Records: what systemd can't say.

def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)


def stamp(when):
    return when.astimezone(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(text):
    try:
        return datetime.datetime.strptime(
            text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def new_record(folder, agent, label, mode, pid, now):
    """Make a record for a new run, with the lowest free <n>; returns its
    scope's name. OSError when the folder can't be written."""
    os.makedirs(folder, mode=0o700, exist_ok=True)
    stem = "%s%s-%s-" % (PREFIX, unit_part(agent), unit_part(label))
    n = 1
    while True:
        scope = "%s%d.scope" % (stem, n)
        path = os.path.join(folder, scope + ".json")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            n += 1
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"scope": scope, "agent": agent, "label": label,
                       "mode": mode, "pid": pid, "state": "waiting",
                       "since": stamp(now)}, handle)
        return scope


def update_record(folder, scope, **fields):
    """Change a record's fields; a record that can't be read or written
    is left alone."""
    path = os.path.join(folder, scope + ".json")
    try:
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
        record.update(fields)
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
        os.replace(temp, path)
    except (OSError, ValueError):
        pass


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, TypeError, OverflowError):
        return True
    return True


def records(folder, now, is_alive=alive):
    """Every record, oldest first, pruning those ended (or whose
    forge-untimed died) more than KEEP_ENDED ago."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    found = []
    for name in names:
        if not name.endswith(".scope.json"):
            continue
        path = os.path.join(folder, name)
        try:
            with open(path, encoding="utf-8") as handle:
                record = json.load(handle)
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        ended = record.get("state") == "ended" or not is_alive(
            record.get("pid"))
        when = parse_stamp(record.get("ended") or record.get("since"))
        if ended and (when is None or now - when > KEEP_ENDED):
            try:
                os.unlink(path)
            except OSError:
                pass
            continue
        found.append(record)
    return sorted(found, key=lambda r: (r.get("since") or "",
                                        r.get("scope") or ""))
