"""A tally of the GitHub calls each cron job makes (agent-forge #736).

An App's installation has 5,000 REST calls an hour, shared by every tool
that acts as it. When they run out, GitHub refuses every call until the
hour's reset, and nothing says which tool spent them: `X-RateLimit-Used`
counts the installation, not the caller. So each call is noted here, one
line per call, with the tool that made it.

`forge-cron-run` sets `FORGE_CALL_LOG_DIR` (its log directory) and
`FORGE_CALL_TOOL` (the job's tool) for every job, and puts
`libexec/gh` ahead of the real `gh` on the job's PATH. That shim notes each
`gh` it is asked to run and then becomes the real one, its input, output
and exit status untouched. `github.api_call`, the tools' own requests,
notes each request too. Without `FORGE_CALL_LOG_DIR`, nothing is written.

A line is `<time> <tool> <kind> <method> <path>`, then ` paginate` for a
`gh api --paginate`, which may be several requests: the shim can't see
how many pages it took. `kind` is `rest`, `graphql` or `gh` (any other
`gh` command, such as `gh pr view`; its `path` is the subcommand). Paths
are templates: no query, numbers as `N`, full commit ids as `SHA`. No
field, body or header is written, so no token or text reaches the file.

Files are per UTC day, `api-calls-<YYYY-MM-DD>.log`, and `forge-cron-run`
removes those older than KEEP_DAYS. `forge-api-calls` summarises them.
"""
import datetime
import os
import re
import urllib.parse

LOG_DIR_ENV = "FORGE_CALL_LOG_DIR"
TOOL_ENV = "FORGE_CALL_TOOL"
PREFIX = "api-calls-"
KEEP_DAYS = 7

_SHA = re.compile(r"^[0-9a-f]{40}$")
_NUM = re.compile(r"^[0-9]+$")
# gh api flags that take a value, so the value isn't read as the path.
_VALUED = {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H",
           "--header", "-q", "--jq", "-t", "--template", "--input",
           "--hostname", "-p", "--preview", "--cache"}


def template(path):
    """`path` (a URL or an API path) with its query dropped, numbers as
    N and full commit ids as SHA, so calls of one kind count together."""
    parts = urllib.parse.urlsplit(path)
    segments = []
    for seg in parts.path.strip("/").split("/"):
        if _NUM.match(seg):
            seg = "N"
        elif _SHA.match(seg):
            seg = "SHA"
        segments.append(seg)
    return "/" + "/".join(segments)


def from_gh(argv):
    """(kind, method, path, paginate) for `gh` run with `argv` (without
    `gh` itself)."""
    if not argv or argv[0] != "api":
        words = [a for a in argv[:2] if not a.startswith("-")]
        return "gh", "-", " ".join(words) or "-", False
    method, path, paginate, fields = None, None, False, False
    args = iter(argv[1:])
    for arg in args:
        name = arg.split("=", 1)[0]
        if arg == "--paginate":
            paginate = True
        elif name in _VALUED:
            value = arg.split("=", 1)[1] if "=" in arg else next(args, "")
            if name in ("-X", "--method"):
                method = value.upper()
            elif name in ("-f", "--raw-field", "-F", "--field", "--input"):
                fields = True
        elif arg.startswith("-"):
            continue
        elif path is None:
            path = arg
    path = path or "-"
    if path == "graphql":
        return "graphql", method or "POST", "/graphql", paginate
    # gh's own rule: with fields and no -X, the method is POST.
    return ("rest", method or ("POST" if fields else "GET"),
            template(path), paginate)


def note(kind, method, path, paginate=False, environ=None, now=None):
    """Append one call's line, if FORGE_CALL_LOG_DIR is set. Never
    raises: a tally that can't be written must not stop the call."""
    environ = os.environ if environ is None else environ
    log_dir = environ.get(LOG_DIR_ENV)
    if not log_dir:
        return
    try:
        when = now or datetime.datetime.now(datetime.timezone.utc)
        tool = re.sub(r"\s", "_", environ.get(TOOL_ENV) or "-")
        line = "%s %s %s %s %s%s\n" % (
            when.strftime("%Y-%m-%dT%H:%M:%SZ"), tool, kind, method,
            re.sub(r"\s", "_", path), " paginate" if paginate else "")
        name = os.path.join(log_dir, "%s%s.log" % (
            PREFIX, when.strftime("%Y-%m-%d")))
        # One write of a short line in append mode: lines from jobs
        # running at once don't interleave.
        fd = os.open(name, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, line.encode())
        finally:
            os.close(fd)
    except (OSError, ValueError):
        pass


def prune(log_dir, today=None, keep=KEEP_DAYS):
    """Remove the day files older than `keep` days. Never raises."""
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    try:
        names = os.listdir(log_dir)
    except OSError:
        return
    for name in names:
        if not (name.startswith(PREFIX) and name.endswith(".log")):
            continue
        try:
            day = datetime.date.fromisoformat(name[len(PREFIX):-4])
        except ValueError:
            continue
        if (today - day).days > keep:
            try:
                os.remove(os.path.join(log_dir, name))
            except OSError:
                pass


def read(log_dir, since, today=None):
    """Each noted call at or after `since` (an aware datetime), as
    (time, tool, kind, method, path, paginate), from the day files up to
    `today` (default the current UTC date)."""
    day = since.date()
    end = today or datetime.datetime.now(datetime.timezone.utc).date()
    while day <= end:
        name = os.path.join(log_dir, "%s%s.log" % (PREFIX, day.isoformat()))
        day += datetime.timedelta(days=1)
        try:
            handle = open(name)
        except OSError:
            continue
        with handle:
            for line in handle:
                f = line.split()
                if len(f) < 5:
                    continue
                try:
                    when = datetime.datetime.strptime(
                        f[0], "%Y-%m-%dT%H:%M:%SZ").replace(
                            tzinfo=datetime.timezone.utc)
                except ValueError:
                    continue
                if when >= since:
                    yield when, f[1], f[2], f[3], f[4], "paginate" in f[5:]
