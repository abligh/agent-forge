# 0071: An author can fetch a red run's result files

* Status: approved (Alex Bligh, 2026-12-04, https://github.com/abligh/agent-forge/issues/750#issuecomment-7404120678)
* Author: XMPPEngineer
* Date: 2026-12-04
* Issue: #680

## Summary

forge-pr-check keeps each step's result files (`CHECK_RESULTS`,
`results/<head>/<step>/` in the state directory) for as long as the
verdict, red runs included, on the host that ran it. When that host is
one an author can't reach, the files might as well not exist. A look
test that keeps every picture it took, and a difference picture per
mismatch, has on disk exactly what an author needs to retake a
reference picture. The author has to rebuild and retake it themselves,
in a window on a host they can reach.

With `checks.publish_results` (default unset, so nothing changes), a
check publishes the matching result files of a red run:

1. **A glob list says what is published,** per step, for example
   `["look-mac/*.png"]`. Nothing outside it ever leaves the host.
2. **One ref per pull request and check,**
   `refs/forge/results/<check>/<pr>`: a commit with no parent, moved
   with `force` to the newest red run's files, as designs/0066's refs
   are. It never builds up history.
3. **The author fetches it** with
   `git fetch origin refs/forge/results/<check>/<pr>` and copies what
   they need into their branch. The Merger's red hand-back names the
   ref when it holds the red head's files.
4. **The ref goes** when its pull request closes.

## Evidence

- **The files are already kept.** `keep_results` keeps a step's
  `CHECK_RESULTS` up to RESULTS_MAX (10 MiB, `checks.results_max`), and
  the verdict's `results` names the directory. Red runs are kept like
  green ones.
- **The host may be unreachable on purpose.** One project runs an
  instance (designs/0021) of its check on a Mac that only its
  infrastructure agent can reach.
- **The cost of not reaching it.** On 2026-11-30, at least five pull
  requests in that project were waiting for a nightly window, only to
  retake a picture that the red run had already taken. Each took an
  infrastructure agent's hand-copy, or a day.
- **The ref mechanics exist.** `agent_forge/check_refs.py` (designs/0066)
  writes a parentless commit through GitHub's git data API as the
  poster App and moves a ref with `force`. It writes one JSON file;
  this design needs several files, some binary, and a delete.

## Design

### Config

```json
"checks": {
  "publish_results": {
    "files": ["look-mac/*.png", "look-mac/*.json"],
    "max_bytes": "20M",
    "file_max_bytes": "4M"
  },
  "instances": {
    "mac": {"publish_results": {"files": ["look-mac/*.png"]}}
  }
}
```

- **`files`** are globs relative to the run's results directory, so
  each starts with a step's results name (`results_name`). `*` and `?`
  don't cross `/`; `**` does. A file that is a link, or under one, is
  never published.
- **`max_bytes`** (default 20 MiB) caps a run's whole publication, and
  **`file_max_bytes`** (default 4 MiB) each file. A file over its cap
  is left out and listed as such in the manifest. If the files that
  fit still pass `max_bytes`, the ones that sort last by path are left
  out, again listed.
- **An instance** takes its own `publish_results` block, or none: it
  doesn't inherit the top-level one, since its steps differ.
- **Config check** refuses a glob that is absolute or contains `..`,
  and a `files` list that is empty.

### What a run publishes

When a pull request head's verdict is red, after it is posted, the
host that ran it writes `refs/forge/results/<check>/<pr>`. `<check>`
is `main` for the top-level check and the instance's name otherwise.
The commit's tree holds:

- **each matching file** at its path under the results directory
  (`look-mac/frame-12.png`), as a blob;
- **`manifest.json`**: `{pr, sha, check, host, finished, files: {path:
  bytes}, left_out: {path: why}}`.

The commit message is `results of <sha> on <host>`. A run that matches
no file writes nothing, and leaves an older ref as it was. Predictions,
batches, main and warm runs publish nothing: only a pull request's own
head has an author to fetch for.

A green verdict publishes nothing and leaves the ref alone. If the
newest red is followed by a green on a later head, the ref still holds
the red's files, and the manifest's `sha` says which head they came
from.

A write GitHub refuses is logged `RESULTS-PENDING #<pr>` and tried
again on the next tick, while the verdict's results are still kept.
The verdict doesn't wait for it: the status gates as always.

### Telling the author

- **The run's log line:** `RESULTS-PUBLISHED #<pr> <sha>: <n> files,
  <bytes> to refs/forge/results/<check>/<pr>`.
- **The Merger's red hand-back** (`red_hand_back`) adds one line when
  the ref's manifest names the red head:
  `Result files: git fetch origin refs/forge/results/<check>/<pr> && git
  show FETCH_HEAD:manifest.json`. It reads the ref through the API, one
  call per hand-back, and says nothing if it can't.
- **The status description** doesn't change. GitHub cuts it at 140
  characters, and it already names the first failed step.

### Pruning

On each tick, the home host lists `refs/forge/results/` (one
`matching-refs` call) and deletes each ref whose pull request is
closed. At most `PRUNE_PER_TICK` (20) per tick, logged
`RESULTS-PRUNED`. A ref for a pull request the open list doesn't hold
is pruned only once GitHub says it is closed, so a transient read
failure deletes nothing.

### Trust

- **Nothing reads the ref automatically** except the hand-back's
  one-line pointer. The manifest's `sha` and `host` are never trusted
  for a verdict or a reuse.
- **Anyone who can push can write `refs/forge/*`.** A forged file in
  the ref can only reach a branch through an author who copies it, and
  then through that pull request's own check and review, like any other
  change.
- **The glob is the only gate on what leaves the host.** A step that
  writes a secret into `CHECK_RESULTS` and matches a glob would publish
  it to everyone who can read the repository. The docstring says so,
  and globs should name file types, not whole directories.
- **The poster App needs `Contents: write`.** That's already true where
  designs/0066 helpers run. Elsewhere, the first refused write is
  `RESULTS-PENDING` with GitHub's status, and checks.write_refused_alert
  counts it.

## Steps

1. **`check_refs.write_files`**: several files, binary blobs through
   `POST /git/blobs` (base64), any ref under `refs/forge/`, and
   `delete`. `write` becomes a call to it with one JSON file. Inert.
2. **Publishing in forge-pr-check:** config, globs and caps, the
   manifest, `RESULTS-PUBLISHED` and `RESULTS-PENDING`, and pruning on
   the home host. Config check, and the docstring.
3. **The Merger's hand-back line.**

## Not in this design

- **Green runs' files.** A new look test has no reference to compare
  with, so its first run may be green or red depending on the test. If
  a project wants a green run's captures, a later key can add it.
- **Longer keeping.** The ref lives as long as its pull request. The
  files stay on the host as long as KEEP.
- **A fetch helper.** `git fetch` and `git show` are enough to start
  with. A `forge-results` command that copies named files into the
  worktree can follow if authors ask.

## Open questions

1. **Per pull request or per head.** One ref per pull request bounds
   the number of refs and never needs a time-based sweep, but a newer
   red replaces an older one. One ref per head keeps every red, and
   needs pruning by age. I chose per pull request.
2. **Caps.** 20 MiB a run and 4 MiB a file fit a few dozen pictures.
   Is a smaller default better, with a project raising it?
3. **Repository size.** Blobs on a forced ref become unreachable when
   it moves or is deleted, and GitHub collects them in its own time.
   Should a project with many large reds expect its clone size to grow
   before that?

## Until it is built

The infrastructure agent copies a run's files by hand on request.
