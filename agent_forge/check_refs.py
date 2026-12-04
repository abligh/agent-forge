"""The refs the check's hosts share, for checks.helpers (designs/0066).

Each host writes one ref, `refs/forge/check/<host>`: a commit with no
parent holding one JSON file, moved with `force` on every write, so it
never builds up history. The home host's holds `queue.json`, the heads
waiting in its order; a helper's holds `records.json`, its verdicts and
the heads it runs. Only the host a ref names writes it.

Everything goes through GitHub's git data API as the poster's App,
which needs *Contents: write* for the writes. A ref's commit date is
GitHub's time of its last write.

`write_files` and `delete` serve any ref under `refs/forge/`: designs/0071
publishes a red run's result files, some binary, to
`refs/forge/results/<check>/<pr>` the same way.
"""

import base64
import datetime
import json

from agent_forge import github

PREFIX = "refs/forge/check/"


FORGE = "refs/forge/"


def ref_path(repo, host):
    return "/repos/%s/git/refs/forge/check/%s" % (repo, host)


def write(token, repo, host, name, data, call=github.api_call):
    """Point `refs/forge/check/<host>` at a new parentless commit whose
    tree holds `name` with `data` as JSON. Returns (commit sha, None,
    written), `written` the commit's date (GitHub's time, or None), or
    (None, why, None) when GitHub refused a step."""
    text = json.dumps(data, sort_keys=True, indent=1) + "\n"
    return write_files(token, repo, PREFIX + host, {name: text},
                       "%s from %s" % (name, host), call)


def write_files(token, repo, ref, files, message, call=github.api_call):
    """Point `ref` (a full name under refs/forge/) at a new parentless
    commit whose tree holds `files`, {path: str or bytes}, and whose
    message is `message`. Text goes inline in the tree; bytes go first
    as a blob of their own, base64, since the tree's `content` takes
    only UTF-8. Returns (commit sha, None, written), `written` the
    commit's date (GitHub's time, or None), or (None, why, None) when
    GitHub refused a step. A ref outside refs/forge/ is refused here."""
    if not ref.startswith(FORGE) or not files:
        return None, "ref: not under %s, or no files" % FORGE, None
    entries = []
    for path in sorted(files):
        content = files[path]
        entry = {"path": path, "mode": "100644", "type": "blob"}
        if isinstance(content, bytes):
            status, blob = github.rest(
                token, "POST", "/repos/%s/git/blobs" % repo,
                {"content": base64.b64encode(content).decode(),
                 "encoding": "base64"}, call)
            if status != 201 or not isinstance(blob, dict) \
                    or "sha" not in blob:
                return None, "blob %s: HTTP %s" % (path, status), None
            entry["sha"] = blob["sha"]
        else:
            entry["content"] = content
        entries.append(entry)
    status, tree = github.rest(token, "POST", "/repos/%s/git/trees" % repo,
                               {"tree": entries}, call)
    if status != 201 or not isinstance(tree, dict) or "sha" not in tree:
        return None, "tree: HTTP %s" % status, None
    status, commit = github.rest(
        token, "POST", "/repos/%s/git/commits" % repo,
        {"message": message, "tree": tree["sha"], "parents": []}, call)
    if status != 201 or not isinstance(commit, dict) or "sha" not in commit:
        return None, "commit: HTTP %s" % status, None
    path = "/repos/%s/git/%s" % (repo, ref)
    status, _ = github.rest(token, "PATCH", path,
                            {"sha": commit["sha"], "force": True}, call)
    if status in (404, 422):
        # The first write: the ref doesn't exist yet.
        status, _ = github.rest(
            token, "POST", "/repos/%s/git/refs" % repo,
            {"ref": ref, "sha": commit["sha"]}, call)
        if status != 201:
            return None, "ref: HTTP %s" % status, None
    elif status != 200:
        return None, "ref: HTTP %s" % status, None
    return commit["sha"], None, stamp(
        (commit.get("committer") or {}).get("date"))


def delete(token, repo, ref, call=github.api_call):
    """Delete `ref` (a full name under refs/forge/). True when it is gone,
    including when it was never there; False when GitHub refused, or the
    ref is outside refs/forge/."""
    if not ref.startswith(FORGE):
        return False
    status, _ = github.rest(token, "DELETE", "/repos/%s/git/%s"
                            % (repo, ref), None, call)
    return status in (204, 404, 422)


def matching(token, repo, prefix, call=github.api_call):
    """{name after `prefix`: commit sha} of every ref starting with
    `prefix` (a full name under refs/forge/, ending in /), or None when
    GitHub can't be read."""
    if not prefix.startswith(FORGE):
        return None
    status, refs = github.rest(
        token, "GET", "/repos/%s/git/matching-refs/%s"
        % (repo, prefix[len("refs/"):]), None, call)
    if status != 200 or not isinstance(refs, list):
        return None
    got = {}
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        name = ref.get("ref") or ""
        sha = (ref.get("object") or {}).get("sha")
        if name.startswith(prefix) and sha:
            got[name[len(prefix):]] = sha
    return got


def listed(token, repo, call=github.api_call):
    """{host: commit sha} of every ref under refs/forge/check/, or None
    when GitHub can't be read."""
    return matching(token, repo, PREFIX, call)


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
