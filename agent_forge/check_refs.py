"""The refs the check's hosts share, for checks.helpers (designs/0066).

Each host writes one ref, `refs/forge/check/<host>`: a commit with no
parent holding one JSON file, moved with `force` on every write, so it
never builds up history. The home host's holds `queue.json`, the heads
waiting in its order; a helper's holds `records.json`, its verdicts and
the heads it runs. Only the host a ref names writes it.

Everything goes through GitHub's git data API as the poster's App,
which needs *Contents: write* for the writes. A ref's commit date is
GitHub's time of its last write.
"""

import base64
import datetime
import json

from agent_forge import github

PREFIX = "refs/forge/check/"


def ref_path(repo, host):
    return "/repos/%s/git/refs/forge/check/%s" % (repo, host)


def write(token, repo, host, name, data, call=github.api_call):
    """Point `refs/forge/check/<host>` at a new parentless commit whose
    tree holds `name` with `data` as JSON. Returns (commit sha, None,
    written), `written` the commit's date (GitHub's time, or None), or
    (None, why, None) when GitHub refused a step."""
    text = json.dumps(data, sort_keys=True, indent=1) + "\n"
    status, tree = github.rest(token, "POST", "/repos/%s/git/trees" % repo, {
        "tree": [{"path": name, "mode": "100644", "type": "blob",
                  "content": text}]}, call)
    if status != 201 or not isinstance(tree, dict) or "sha" not in tree:
        return None, "tree: HTTP %s" % status, None
    status, commit = github.rest(
        token, "POST", "/repos/%s/git/commits" % repo,
        {"message": "%s from %s" % (name, host), "tree": tree["sha"],
         "parents": []}, call)
    if status != 201 or not isinstance(commit, dict) or "sha" not in commit:
        return None, "commit: HTTP %s" % status, None
    status, _ = github.rest(token, "PATCH", ref_path(repo, host),
                            {"sha": commit["sha"], "force": True}, call)
    if status in (404, 422):
        # The first write: the ref doesn't exist yet.
        status, _ = github.rest(
            token, "POST", "/repos/%s/git/refs" % repo,
            {"ref": PREFIX + host, "sha": commit["sha"]}, call)
        if status != 201:
            return None, "ref: HTTP %s" % status, None
    elif status != 200:
        return None, "ref: HTTP %s" % status, None
    return commit["sha"], None, stamp(
        (commit.get("committer") or {}).get("date"))


def listed(token, repo, call=github.api_call):
    """{host: commit sha} of every ref under refs/forge/check/, or None
    when GitHub can't be read."""
    status, refs = github.rest(
        token, "GET", "/repos/%s/git/matching-refs/forge/check/" % repo,
        None, call)
    if status != 200 or not isinstance(refs, list):
        return None
    got = {}
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        name = ref.get("ref") or ""
        sha = (ref.get("object") or {}).get("sha")
        if name.startswith(PREFIX) and sha:
            got[name[len(PREFIX):]] = sha
    return got


def head(token, repo, host, call=github.api_call):
    """The commit sha `refs/forge/check/<host>` points at, None when
    there is no such ref, or False when GitHub can't be read."""
    status, ref = github.rest(token, "GET", "/repos/%s/git/ref/forge/check/%s"
                              % (repo, host), None, call)
    if status == 404:
        return None
    if status != 200 or not isinstance(ref, dict):
        return False
    return (ref.get("object") or {}).get("sha") or False


def stamp(text):
    try:
        return datetime.datetime.strptime(
            text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def read(token, repo, commit, name, call=github.api_call):
    """(data, written) of file `name` in `commit`: its JSON, and the
    commit's date, GitHub's time of the write. (None, None) when it
    can't be read or isn't JSON."""
    status, got = github.rest(token, "GET", "/repos/%s/git/commits/%s"
                              % (repo, commit), None, call)
    if status != 200 or not isinstance(got, dict):
        return None, None
    written = stamp((got.get("committer") or {}).get("date"))
    tree = (got.get("tree") or {}).get("sha")
    status, listing = github.rest(token, "GET", "/repos/%s/git/trees/%s"
                                  % (repo, tree), None, call)
    if status != 200 or not isinstance(listing, dict):
        return None, None
    blob = next((e.get("sha") for e in listing.get("tree") or ()
                 if isinstance(e, dict) and e.get("path") == name), None)
    if not blob:
        return None, None
    status, got = github.rest(token, "GET", "/repos/%s/git/blobs/%s"
                              % (repo, blob), None, call)
    if status != 200 or not isinstance(got, dict):
        return None, None
    try:
        raw = base64.b64decode(got.get("content") or "")
        return json.loads(raw.decode()), written
    except (ValueError, UnicodeDecodeError):
        return None, None
