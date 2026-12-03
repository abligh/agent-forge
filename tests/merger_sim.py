"""A simulation of the Merger at work, for tests (docs/merger-sim.md).

The real `bin/forge-merger` `tick` runs, live, minute after simulated
minute, against:

- real git: a bare `origin` and the Merger's own checkout, so every
  tree, merge and conflict is git's own;
- `SimGitHub`, which answers what the Merger asks and does what it
  writes the way GitHub does where it matters: `update-branch` makes a
  new merge commit (a new head, with the tree the Merger predicted), a
  squash merge lands one commit on the default branch, a merged
  branch's stacked pull requests are retargeted, statuses are kept per
  commit;
- `SimCheck`, a model of the build check (`forge-pr-check`): it runs
  the Merger's batch tops and the heads no batch covers, in a few
  slots, gives each verdict after some minutes, matches and covers
  heads from green runs as the build check does, and runs a gated
  instance (`vm/mac`) in a slower queue of its own;
- a scenario: pull requests opened, approved, stacked, pushed to,
  marked urgent, some of them red, at chosen minutes.

`Monitor` checks the rules a merge queue must keep after every tick,
and `Sim.run` returns what it found with the run's figures. Nothing
reaches the network.
"""

import collections
import datetime
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import tempfile

from agent_forge import config
from tests.helpers import ROOT, example

SLUG = "example/widget"
# Where the Merger pushes: the simulation sends it to origin instead.
REMOTE = "https://github.com/%s.git" % SLUG
# What the Merger commits trains and resolutions as, when its project
# hasn't said (the Merger's own RESOLVE_IDENTITY).
IDENTITY = ("Merger", "merger@sim.invalid")
# git's subcommands that reach a remote.
NETWORK = {"push", "fetch", "pull", "clone", "ls-remote", "remote",
           "archive", "submodule"}


class NetworkUsed(AssertionError):
    """A simulated Merger gave git a remote that isn't on this host."""


def local_git(args, origin):
    """`args`, a git command, with REMOTE sent to `origin`. Raises
    NetworkUsed when any other argument of a command that reaches a
    remote names one over the network: nothing a simulation runs may
    leave the host."""
    if not args or os.path.basename(args[0]) != "git":
        return args
    args = [origin if a == REMOTE else a for a in args]
    words = [a for a in args[1:] if not a.startswith("-")]
    # `git -C <dir> ...`: the subcommand is the first word that isn't
    # the value of an option.
    i, command = 1, None
    while i < len(args):
        if args[i] in ("-C", "-c"):
            i += 2
            continue
        if not args[i].startswith("-"):
            command = args[i]
            break
        i += 1
    if command in NETWORK:
        for a in words:
            if "://" in a and not a.startswith("file://") or \
                    ("@" in a and ":" in a.split("@", 1)[1]
                     and not os.path.exists(a)):
                raise NetworkUsed("git %s to %s" % (command, a))
    return args
OWNER = "example"
REVIEWER = "reviewerwidgetagent"
AUTHOR = "leaddevwidgetagent"
POSTER = "mergerwidgetagent[bot]"
CONTEXT = "vm/build-and-test"
GATED = "vm/mac"
# checks.quick's context (designs/0055): with merge.gate_tier "train" a
# head is judged by it, and only trains merge.
QUICK = "vm/build-and-test/quick"
URGENT = "Urgent"
START = datetime.datetime(2026, 10, 7, 8, 0, 0, tzinfo=datetime.timezone.utc)


def load_merger(source=None):
    """bin/forge-merger as a module, or `source`, the text of another
    version of it (as `git show <tag>:bin/forge-merger` gives it)."""
    path = ROOT / "bin" / "forge-merger"
    if source is not None:
        handle = tempfile.NamedTemporaryFile(
            "w", suffix="-forge-merger", delete=False)
        handle.write(source)
        handle.close()
        path = handle.name
    loader = importlib.machinery.SourceFileLoader(
        "forge_merger_sim_%d" % id(source), str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    if source is not None:
        # Its tools are this installation's.
        module.BIN = str(ROOT / "bin")
        os.unlink(path)
    return module


def merger_source(tag):
    """bin/forge-merger as it was at `tag`, or None when git can't say."""
    got = subprocess.run(["git", "-C", str(ROOT), "show",
                          "%s:bin/forge-merger" % tag],
                         capture_output=True, text=True)
    return got.stdout if got.returncode == 0 else None


def project(merge=None, quick=False, tier=None, **ahead):
    """The configuration the simulation runs the Merger with: batches,
    trains, stacks and a gated instance, as a busy project has them.
    `merge` adds or replaces other `merge` keys. With `quick`, the
    quick check on heads and the train gate (designs/0055): checks.quick
    with QUICK as its context, merge.gate_tier "train" and train_merge,
    which the train gate needs; run SimCheck with `quick_minutes`.
    `tier` is the gated instance's `tier` (designs/0057), when given."""
    data = example()
    data["merge"] = {
        "merger": "Merger", "ci_workflow": "", "stall_minutes": 600,
        "gate": [], "own_head_green": True, "update_once": True,
        "test_ahead": dict({
            "depth": 12, "batch": 4, "batches": 2, "trains": "live",
            "stacks": True, "stop_spent": True, "green_batch_first": True,
            "retry_red": True, "max_age_hours": 24}, **ahead),
        "stacks": {"wait_hours": 24, "predict_restacked": True},
    }
    data["merge"].update(merge or {})
    if quick:
        data["merge"]["gate_tier"] = "train"
        data["merge"]["test_ahead"]["train_merge"] = True
        data["checks"]["quick"] = {"context": QUICK, "slots": 1}
    data.setdefault("labels", {})["urgent"] = URGENT
    data["checks"]["instances"] = {"mac": {
        "context": GATED, "poster": "Merger", "gate": True,
        "steps": [{"name": "t", "run": ["true"]}],
        "pull_requests": {"paths": ["mac/*"]}}}
    if tier is not None:
        data["checks"]["instances"]["mac"]["tier"] = tier
    return config.Project(data, None)


# Every commit the simulation makes is dated this, not by the wall
# clock, so its SHA is the same each time a day is replayed (#413). It
# is one date for all, as the wall clock's nearly was: the simulation
# runs many simulated minutes in a wall-clock second, so a commit made
# again on a later tick kept its SHA, as the Merger's own predictions
# do (AHEAD_DATE), and the simulation's results rest on that. It is
# after the simulated day, as the wall clock's dates were.
GIT_DATE = "@%d +0000" % int(datetime.datetime(
    2026, 11, 14, tzinfo=datetime.timezone.utc).timestamp())


def git_env():
    return dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
                GIT_AUTHOR_DATE=GIT_DATE, GIT_COMMITTER_DATE=GIT_DATE,
                GIT_CONFIG_NOSYSTEM="1",
                GIT_CONFIG_GLOBAL=os.devnull)


def iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(text):
    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=datetime.timezone.utc)


class Git:
    """git in one repository, raising on failure unless `check` is off."""

    def __init__(self, path):
        self.path = path

    def __call__(self, *args, check=True, env=None, input=None):
        got = subprocess.run(["git", "-C", self.path] + list(args),
                             capture_output=True, text=True,
                             env=dict(git_env(), **(env or {})), input=input)
        if check and got.returncode != 0:
            raise AssertionError("git %s: %s" % (" ".join(args), got.stderr))
        return got.stdout.strip()


class World:
    """origin, the Merger's checkout, the pull requests and GitHub's
    state of them. Pull requests are dictionaries keyed by number:
    `base`, `branch`, `head`, `version` (the author's content, bumped
    by each push of theirs), `approved` (the version the reviewer last
    approved), `mac` (whether it changes a path the gated instance
    runs on), `red` (whether its change breaks the build), `state`."""

    def __init__(self, root):
        self.root = root
        self.origin = os.path.join(root, "origin.git")
        self.work = os.path.join(root, "work")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main",
                        self.origin], check=True, env=git_env())
        subprocess.run(["git", "init", "-q", "-b", "main", self.work],
                       check=True, env=git_env())
        self.og = Git(self.origin)
        self.wg = Git(self.work)
        self.wg("remote", "add", "origin", self.origin)
        # The Merger makes its predictions in its own checkout; the
        # build check reads their trees from origin, as a host sharing
        # the objects would.
        with open(os.path.join(self.origin, "objects", "info",
                               "alternates"), "a") as handle:
            handle.write(os.path.join(self.work, ".git", "objects") + "\n")
        tree = self.write_tree(None, {"base.txt": "base\n"})
        sha = self.og("commit-tree", tree, "-m", "base")
        self.og("update-ref", "refs/heads/main", sha)
        self.wg("fetch", "-q", "origin")
        self.prs = {}
        self.statuses = collections.defaultdict(list)
        self.issues = set()
        self.ids = 0
        self.now = START
        self.events = []
        self.merges = []
        self.auto_retarget = True
        # authors_resolve: who answers a hand-back, and how fast.
        self.resolver = None
        self.scheduled = []

    # git plumbing in origin

    def write_tree(self, parent_tree, files):
        """A tree: `parent_tree` (or empty) with `files` written."""
        index = os.path.join(self.root, "index.tmp")
        env = {"GIT_INDEX_FILE": index}
        if os.path.exists(index):
            os.remove(index)
        if parent_tree:
            self.og("read-tree", parent_tree, env=env)
        for name, text in files.items():
            blob = self.og("hash-object", "-w", "--stdin", input=text)
            self.og("update-index", "--add", "--cacheinfo",
                    "100644,%s,%s" % (blob, name), env=env)
        return self.og("write-tree", env=env)

    def tree(self, sha):
        # A commit's tree never changes: asked once.
        cache = self.__dict__.setdefault("trees", {})
        if sha not in cache:
            cache[sha] = self.og("rev-parse", sha + "^{tree}")
        return cache[sha]

    def main(self):
        return self.og("rev-parse", "refs/heads/main")

    def ref(self, name):
        return self.og("rev-parse", "--verify", "-q", name, check=False)

    def needs_gate(self, number):
        """Whether #`number` changes a path the gated instance runs on,
        since it left the default branch (as the Merger asks it)."""
        pr = self.prs[number]
        main = self.main()
        cache = self.__dict__.setdefault("gates", {})
        key = (pr["head"], main)
        if key not in cache:
            base = self.og("merge-base", main, pr["head"], check=False)
            cache[key] = not base or any(
                path.startswith("mac/") for path in self.og(
                    "diff", "--name-only", base, pr["head"]).split())
        return cache[key]

    def gate_verdict(self, number):
        """The gated instance's verdict for #`number` as the Merger reads
        it: on the head, or, while that has none final, on the commit
        before each merge of the default branch, or of a merged layer's
        final head (RESTACK: its tree is a squash on main), or of an
        older head of such a layer once its final head is passed (STALE
        brought it up to date more than once), into it."""
        sha, first, layer_heads = self.prs[number]["head"], None, []

        def ancestor(a, b):
            return subprocess.run(
                ["git", "-C", self.origin, "merge-base", "--is-ancestor",
                 a, b], env=git_env()).returncode == 0
        for _ in range(20):
            state = next((s["state"] for s in self.statuses.get(sha, ())
                          if s["context"] == GATED), None)
            if state not in (None, "pending"):
                return state
            first = first or state
            parents = self.og("rev-list", "--parents", "-n", "1",
                              sha).split()
            if len(parents) != 3:
                break
            other = parents[2]
            if ancestor(other, self.main()) or any(
                    ancestor(other, h) for h in layer_heads):
                pass
            elif self.tree(other) in self.og(
                    "log", "--first-parent", "--format=%T",
                    self.main()).split():
                layer_heads.append(other)
            else:
                break
            sha = parents[1]
        return first

    def files(self, tree):
        return self.og("ls-tree", "-r", "--name-only", tree).split()

    def commit(self, parent, files, message):
        tree = self.write_tree(self.tree(parent), files)
        return self.og("commit-tree", tree, "-p", parent, "-m", message)

    def set_head(self, number, sha):
        pr = self.prs[number]
        self.og("update-ref", "refs/heads/" + pr["branch"], sha)
        self.og("update-ref", "refs/pull/%d/head" % number, sha)
        pr["head"] = sha

    def merge_tree(self, ours, theirs):
        got = subprocess.run(
            ["git", "-C", self.origin, "merge-tree", "--write-tree",
             "--no-messages", ours, theirs], capture_output=True, text=True,
            env=git_env())
        if got.returncode != 0:
            return None
        return got.stdout.split()[0]

    # the authors and the reviewer

    def note(self, what, **fields):
        self.events.append(dict(fields, at=iso(self.now), what=what))

    def review(self, number):
        pr = self.prs[number]
        self.ids += 1
        pr["reviews"].append({
            "databaseId": self.ids, "author": {"login": REVIEWER},
            "authorCanPushToRepository": True, "state": "APPROVED",
            "createdAt": iso(self.now), "submittedAt": iso(self.now),
            "body": "", "commit": {"oid": pr["head"]},
            "comments": {"totalCount": 0}})
        pr["approved"] = pr["version"]
        pr.pop("by_hand", None)
        self.note("approve", pr=number)

    def open(self, number, base=None, mac=False, red=False, urgent=False,
             approve=True, clash=None, hot=False, shared=(), contents=None,
             mac_red=False):
        """Opens #`number`, on main or on the pull request `base`, with a
        change of its own (a file of its own, so nothing conflicts), and
        a line of its own in each of the `shared` files, so that it
        conflicts with every other pull request that writes one of
        them. `clash`, a name: it is green alone, but red with the other
        pull request of that name, as two changes that each build and
        break the build together (a field one adds, an initializer
        without it in the other). `hot`: it also writes `hot.txt`, as
        every other hot one does, so each that merges makes the others
        conflict with main. `contents`, {path: text}: whole files it
        writes too (a replay's real changed lines, `merger_replay`)."""
        branch = "b%d" % number
        start = self.main() if base is None else self.prs[base]["head"]
        files = {"p%d.txt" % number: "v1\n"}
        for name in shared:
            files[name] = "#%d\n" % number
        if clash:
            files["clash-%s-%d.txt" % (clash, number)] = "v1\n"
        if hot:
            files["hot.txt"] = "#%d\n" % number
        # Whole files of its own making (a replay's real changed lines).
        files.update(contents or {})
        if mac or mac_red:
            files["mac/p%d.txt" % number] = "v1\n"
        if mac_red:
            # Green on the build check, red on the gated instance.
            files["mac/red-%d.txt" % number] = "breaks the mac build\n"
        if red:
            files["red-%d.txt" % number] = "breaks the build\n"
        sha = self.commit(start, files, "#%d" % number)
        self.prs[number] = {
            "number": number, "created": iso(self.now),
            "base": "main" if base is None else self.prs[base]["branch"],
            "branch": branch, "head": sha, "version": 1, "approved": None,
            "mac": mac or mac_red, "red": red, "state": "OPEN",
            "reviews": [], "mac_red": mac_red,
            "files": dict(files),
            "labels": [URGENT] if urgent else [], "comments": []}
        self.set_head(number, sha)
        self.note("open", pr=number, base=base, mac=mac, red=red,
                  urgent=urgent)
        if approve:
            self.review(number)

    def push(self, number):
        """The author pushes a change of their own to #`number`."""
        pr = self.prs[number]
        pr["version"] += 1
        pr["files"]["p%d.txt" % number] = "v%d\n" % pr["version"]
        sha = self.commit(pr["head"], {"p%d.txt" % number: "v%d\n"
                                       % pr["version"]}, "push")
        self.set_head(number, sha)
        self.note("push", pr=number)

    def fix(self, number):
        """The author of a red #`number` pushes its fix."""
        pr = self.prs[number]
        pr["version"] += 1
        tree = self.tree(pr["head"])
        index = os.path.join(self.root, "index.tmp")
        env = {"GIT_INDEX_FILE": index}
        if os.path.exists(index):
            os.remove(index)
        self.og("read-tree", tree, env=env)
        self.og("rm", "--cached", "-q", "--ignore-unmatch",
                "red-%d.txt" % number, env=env)
        fixed = self.og("write-tree", env=env)
        sha = self.og("commit-tree", fixed, "-p", pr["head"], "-m", "fix")
        self.set_head(number, sha)
        pr["red"] = False
        self.note("fix", pr=number)

    def authors_resolve(self, seed=0, author=(10, 40), reviewer=(5, 20)):
        """From now on authors and the reviewer answer the Merger's
        hand-backs, as agents do: an author handed back a conflict with
        main merges main into the branch by hand some `author` minutes
        later (`resolve`), and the reviewer handed back a head approves
        it some `reviewer` minutes later."""
        import random
        self.resolver = (random.Random(seed), author, reviewer)

    # The Merger's comments on pull requests: its hand-backs.
    hand_backs = 0

    def handed_back(self, number, body):
        """The Merger commented `body` on #`number`."""
        if "Left the Merger's train: " in body:
            # agent-forge #706: why it left a train, no hand-back.
            return
        self.hand_backs += 1
        if self.resolver is None or number not in self.prs:
            return
        rng, author, reviewer = self.resolver
        head = self.prs[number]["head"]
        if body.startswith("Not merging") and "conflicts with main" in body:
            self.note("conflict-hand-back", pr=number)
            self.scheduled.append((self.minute() + rng.randint(*author),
                                   "resolve", (number, head)))
        elif body.startswith("Not-a-review"):
            self.note("reviewer-hand-back", pr=number)
            self.scheduled.append((self.minute() + rng.randint(*reviewer),
                                   "review_if", (number, head)))

    def minute(self):
        return int((self.now - START).total_seconds() // 60)

    def resolve_by_hand(self, number, outside=False):
        """The author of #`number` resolves its conflict with main by
        hand now, keeping their own lines (`resolve`). With `outside`,
        the merge also changes a line of a file that merged without a
        conflict: more than a resolution."""
        self.resolve(number, self.prs[number]["head"], outside)

    def resolve(self, number, head=None, outside=False):
        """The author resolves #`number`'s conflict with main. With
        `head` (an author answering a hand-back), by hand, keeping their
        own lines: a merge of main whose tree is main's with the
        author's files, and not if it has moved on since. Without (a
        replayed resolution), by merging main and taking main's side of
        every conflict: a new head that no longer conflicts with what
        has merged."""
        pr = self.prs[number]
        if pr["state"] != "OPEN" or head not in (None, pr["head"]):
            return
        main = self.main()
        pr["version"] += 1
        if head is not None:
            if outside:
                pr["files"]["p%d.txt" % number] = "outside\n"
            tree = self.write_tree(self.tree(main), pr["files"])
            message = "Merge main, resolving by hand"
            # Its lines are the author's own: none merges until a
            # reviewer approves them (Monitor rule 6).
            pr["by_hand"] = True
        else:
            got = subprocess.run(
                ["git", "-C", self.origin, "merge-tree", "--write-tree",
                 "--no-messages", "-X", "theirs", pr["head"], main],
                capture_output=True, text=True, env=git_env())
            tree = got.stdout.split()[0] if got.returncode == 0 \
                else self.tree(main)
            message = "Merge main into %s" % pr["branch"]
        sha = self.og("commit-tree", tree, "-p", pr["head"], "-p", main,
                      "-m", message)
        self.set_head(number, sha)
        self.note("resolve", pr=number)

    def review_if(self, number, head):
        """The reviewer approves #`number`, if it is still at `head`."""
        pr = self.prs[number]
        if pr["state"] == "OPEN" and pr["head"] == head:
            self.review(number)

    def close(self, number):
        """#`number` is closed without merging."""
        pr = self.prs.get(number)
        if pr is not None and pr["state"] == "OPEN":
            pr["state"] = "CLOSED"
            self.note("close", pr=number)

    def sync(self):
        """GitHub follows a branch pushed to: a pull request's head is
        its branch's tip (the Merger pushes some merges itself)."""
        for number, pr in self.prs.items():
            if pr["state"] != "OPEN":
                continue
            tip = self.ref("refs/heads/" + pr["branch"])
            if tip and tip != pr["head"]:
                self.set_head(number, tip)


class SimGitHub:
    """What the Merger reads from and writes to GitHub, over `world`."""

    def __init__(self, world):
        self.world = world
        self.env = {"GH_TOKEN": "fake"}
        self.writes = []
        # The pull requests the Merger opened for its trains, by number:
        # `branch`, `head`, `state`, `members` (merged by it).
        self.trains = {}

    def prefetch(self, paths, workers=8):
        list(paths)

    def node(self, pr):
        return {
            "number": pr["number"], "title": "#%d" % pr["number"],
            "createdAt": pr["created"], "lastEditedAt": None,
            "isDraft": False, "baseRefName": pr["base"],
            "headRefName": pr["branch"], "headRefOid": pr["head"],
            "body": "", "author": {"login": AUTHOR},
            "labels": {"nodes": [{"name": n} for n in pr["labels"]]},
            "reviews": {"nodes": list(pr["reviews"])},
            "comments": {"nodes": list(pr["comments"])}}

    def api(self, *args):
        w = self.world
        path = args[1] if args[0] == "--paginate" else args[0]
        if path == "graphql" and any("issues(states:OPEN" in a for a in args):
            return sorted(w.issues)
        if path == "graphql":
            if any("closingIssuesReferences" in a for a in args):
                return {"data": {"repository": {"pullRequest": {
                    "closingIssuesReferences": {"nodes": []}}}}}
            return {"data": {"repository": {"pullRequests": {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": [self.node(pr) for pr in w.prs.values()
                          if pr["state"] == "OPEN"]}}}}
        prefix = "repos/%s/" % SLUG
        if not path.startswith(prefix):
            raise AssertionError("unexpected gh api %r" % (args,))
        rest = path[len(prefix):]
        if rest.startswith("issues?"):
            return sorted(w.issues)
        if rest.startswith("commits/"):
            sha = rest.split("/")[1]
            if "/check-runs" in rest:
                return {"check_runs": []}
            return list(w.statuses.get(sha, []))
        if rest.startswith("actions/runs"):
            return {"workflow_runs": []}
        if rest.startswith("pulls?state=closed"):
            branch = rest.split("head=")[1].split("&")[0].split(":", 1)[1]
            return [{"number": pr["number"], "merged_at": pr["merged_at"],
                     "base": {"ref": "main"},
                     "head": {"sha": pr["head"], "ref": pr["branch"]}}
                    for pr in w.prs.values()
                    if pr["branch"] == branch and pr.get("merged_at")]
        if rest.startswith("pulls/"):
            number = int(rest.split("/")[1])
            if number in self.trains:
                train = self.trains[number]
                return {"head": {"sha": train["head"],
                                 "ref": train["branch"],
                                 "repo": {"full_name": SLUG}},
                        "base": {"ref": "main"},
                        "merged": train["state"] == "MERGED"}
            pr = w.prs[number]
            return {"head": {"sha": pr["head"], "ref": pr["branch"],
                             "repo": {"full_name": SLUG}},
                    "base": {"ref": pr["base"]},
                    "merged": pr["state"] == "MERGED"}
        if rest.startswith("git/ref/heads/"):
            return {"object": {"sha": w.ref("refs/heads/" + rest[14:])}}
        raise AssertionError("unexpected gh api %r" % (args,))

    def create(self, path, **fields):
        if path == "repos/%s/pulls" % SLUG:
            return self.open_train(fields)
        ok, why = self.write("POST", path, **fields)
        number = 9000 + len(self.world.issues)
        if ok:
            self.world.issues.add(number)
        return (number, "") if ok else (None, why)

    def write(self, method, path, **fields):
        self.writes.append((method, path, fields))
        w = self.world
        rest = path[len("repos/%s/" % SLUG):]
        parts = rest.split("/")
        if parts[0] == "issues" and parts[2:] == ["comments"]:
            w.handed_back(int(parts[1]), fields.get("body") or "")
        if parts[0] == "pulls" and len(parts) >= 2 \
                and int(parts[1]) in self.trains:
            return self.train_write(method, int(parts[1]), parts[2:],
                                    fields)
        if parts[0] == "git" and method == "DELETE":
            w.og("update-ref", "-d", "refs/" + "/".join(parts[2:]),
                 check=False)
            return True, ""
        if parts[0] == "pulls" and len(parts) == 3:
            number, pr = int(parts[1]), w.prs[int(parts[1])]
            if parts[2] == "update-branch":
                return self.update_branch(number, pr,
                                          fields.get("expected_head_sha"))
            if parts[2] == "merge":
                return self.merge(number, pr, fields.get("sha"))
        if parts[0] == "pulls" and len(parts) == 2 and method == "PATCH":
            pr = w.prs[int(parts[1])]
            if fields.get("base") and fields["base"] != pr["base"]:
                pr["base"] = fields["base"]
                w.note("retarget", pr=pr["number"], by="merger")
            return True, ""
        if parts[0] == "merges":
            return self.restack(fields["base"], fields["head"])
        return True, ""

    def open_train(self, fields):
        """POST pulls: the train's pull request, from the branch the
        Merger pushed to origin."""
        w = self.world
        head = w.og("rev-parse", "--verify", "-q",
                    "refs/heads/" + fields["head"], check=False)
        if not head:
            return None, "Validation Failed: no branch %s" % fields["head"]
        if fields.get("base") != "main":
            return None, "Validation Failed: base %s" % fields.get("base")
        number = 8000 + len(self.trains)
        self.trains[number] = {"branch": fields["head"], "head": head,
                               "state": "OPEN", "members": []}
        w.note("train-open", pr=number)
        return number, ""

    def train_write(self, method, number, rest, fields):
        train = self.trains[number]
        if method == "PATCH" and not rest:
            if fields.get("state") == "closed" and train["state"] == "OPEN":
                train["state"] = "CLOSED"
            return True, ""
        if method == "PUT" and rest == ["merge"]:
            return self.merge_train(number, train, fields)
        raise AssertionError("unexpected %s on the train #%d: %r"
                             % (method, number, rest))

    def merge_train(self, number, train, fields):
        """PUT pulls/N/merge with merge_method "merge" on a train: a merge
        commit of its head into main. Every open pull request whose head
        is then in main is merged, at the tree of the train's commit
        that took it in (its prediction's), bottom first, as GitHub
        marks them."""
        w = self.world
        if fields.get("merge_method") != "merge":
            return False, "a train merges as a merge commit"
        if train["state"] != "OPEN":
            return False, "Pull Request is not open"
        if fields.get("sha") != train["head"]:
            return False, "Head branch was modified"
        main = w.main()
        tree = w.merge_tree(main, train["head"])
        if tree is None:
            return False, "Pull Request is not mergeable"
        sha = w.og("commit-tree", tree, "-p", main, "-p", train["head"],
                   "-m", fields.get("commit_title") or "train")
        w.og("update-ref", "refs/heads/main", sha, main)
        train["state"] = "MERGED"
        # The chain, top down: each commit's second parent is the head
        # it took in, its tree the prediction that tested it.
        took, at = [], train["head"]
        while at and at != main:
            parents = w.og("rev-list", "--parents", "-n", "1", at).split()
            if len(parents) < 3:
                break
            took.append((parents[2], w.tree(at)))
            at = parents[1]
        heads = {head: tree for head, tree in took}
        for head, tree_at in reversed(took):
            for pr in w.prs.values():
                if pr["state"] != "OPEN" or pr["head"] != head:
                    continue
                pr["state"] = "MERGED"
                pr["merged_at"] = iso(w.now)
                train["members"].append(pr["number"])
                w.merges.append({"pr": pr["number"], "tree": tree_at,
                                 "at": iso(w.now), "head": head,
                                 "train": number})
                w.note("merge", pr=pr["number"], train=number)
        # Any other open pull request whose head main now holds is merged
        # too, as GitHub would mark it, at main's tree.
        for pr in w.prs.values():
            if pr["state"] == "OPEN" and pr["head"] not in heads and \
                    subprocess.run(["git", "-C", w.origin, "merge-base",
                                    "--is-ancestor", pr["head"], sha],
                                   env=git_env()).returncode == 0:
                pr["state"] = "MERGED"
                pr["merged_at"] = iso(w.now)
                train["members"].append(pr["number"])
                w.merges.append({"pr": pr["number"], "tree": tree,
                                 "at": iso(w.now), "head": pr["head"],
                                 "train": number})
                w.note("merge", pr=pr["number"], train=number)
        if w.auto_retarget:
            merged = {n for n in train["members"]}
            for other in w.prs.values():
                if other["state"] == "OPEN" and any(
                        other["base"] == w.prs[n]["branch"] for n in merged):
                    other["base"] = "main"
                    w.note("retarget", pr=other["number"], by="github")
        return True, ""

    def update_branch(self, number, pr, expected):
        w = self.world
        if expected and expected != pr["head"]:
            return False, "expected head sha didn't match current head ref"
        main = w.main()
        tree = w.merge_tree(pr["head"], main)
        if tree is None:
            return False, "merge conflict"
        sha = w.og("commit-tree", tree, "-p", pr["head"], "-p", main, "-m",
                   "Merge branch 'main' into %s" % pr["branch"])
        w.set_head(number, sha)
        w.note("update-branch", pr=number)
        return True, ""

    def restack(self, branch, lower):
        w = self.world
        number = next(n for n, p in w.prs.items() if p["branch"] == branch
                      and p["state"] == "OPEN")
        pr = w.prs[number]
        tree = w.merge_tree(pr["head"], lower)
        if tree is None:
            return False, "merge conflict"
        sha = w.og("commit-tree", tree, "-p", pr["head"], "-p", lower, "-m",
                   "restack")
        w.set_head(number, sha)
        w.note("restack", pr=number)
        return True, ""

    def merge(self, number, pr, sha):
        w = self.world
        if sha != pr["head"]:
            return False, "Head branch was modified"
        main = w.main()
        tree = w.merge_tree(main, pr["head"])
        if tree is None:
            return False, "Pull Request is not mergeable"
        if pr["base"] != "main":
            return False, "Base is not main"
        squash = w.og("commit-tree", tree, "-p", main, "-m",
                      "#%d" % number)
        w.og("update-ref", "refs/heads/main", squash, main)
        pr["state"] = "MERGED"
        pr["merged_at"] = iso(w.now)
        w.merges.append({"pr": number, "tree": tree, "at": iso(w.now),
                         "head": pr["head"]})
        w.note("merge", pr=number)
        if w.auto_retarget:
            for other in w.prs.values():
                if other["state"] == "OPEN" and other["base"] == pr["branch"]:
                    other["base"] = "main"
                    w.note("retarget", pr=other["number"], by="github")
        return True, ""


class SimCheck:
    """A model of the build check: a few slots, a verdict after
    `minutes`, the Merger's tops first, heads matched or covered by a
    green run as forge-pr-check does, and the gated instance in a queue
    of its own with `mac_slots` slots taking `mac_minutes`. A stack's
    layer's own run (one based on another pull request's branch when it
    starts) takes `layer_minutes` (default `minutes`): longer, it shows
    what waits for layers' own runs. Any other pull request's own run
    takes `own_minutes` (default `minutes`): longer, it shows what waits
    for own runs queued behind many others.

    With `quick_minutes` (designs/0055, checks.quick with merge.gate_tier
    "train"), every head's own run is the quick check: it takes
    `quick_minutes`, and it and every other status on a head (matched,
    covered, held, queued) go to QUICK, not CONTEXT. The Merger's tops
    stay full runs. A quick verdict never covers a train, makes a top
    done, or lets the default branch take a tree (`green` counts full
    runs only); a quick run may match a full run's tree, as the real one
    does. The quick check is modelled as finding every red the full one
    does: a red only the full suite finds is not."""

    def __init__(self, world, merger_dir, slots=4, minutes=8,
                 mac_slots=1, mac_minutes=12, notice=2, later_first=None,
                 max_wait=None, stop_spent=False, background=(),
                 first_pr=None, layer_minutes=None, own_minutes=None,
                 train_slots=0, quick_minutes=None, mac_tier="head"):
        """`minutes` is a run's length, or a function of (pull request
        number, whether the run is a top) giving it. With `later_first`
        (a number), runs start in `forge-pr-check`'s order rather than
        every top first: the default branch's runs, a head that has
        waited `max_wait` minutes, the head of `first_pr()` (the pull
        request the Merger waits on), the batch's top and then
        `later_first` later tops, the other heads oldest first, and the
        remaining later tops only in a slot no head wants. With
        `stop_spent`, a top the Merger no longer predicts, and a head no
        pull request has any more, stop. `background` is other work in
        the same slots: [{"at": minute, "minutes": n, "main": bool}],
        each queued at its minute (a default-branch run first, anything
        else as an ordinary head). `layer_minutes` and `own_minutes`,
        when `minutes` is a number, are a layer's own run's and any
        other own run's length (both default `minutes`). With
        `later_first`, `train_slots` n keeps up to n slots for the
        Merger's predictions, as forge-pr-check's train_slots does: only
        as many as are running or waiting to start, and heads (and the
        background) fill only the rest."""
        self.world = world
        self.merger_dir = merger_dir
        self.slots, self.minutes = slots, minutes
        self.layer_minutes = minutes if layer_minutes is None \
            else layer_minutes
        self.own_minutes = minutes if own_minutes is None else own_minutes
        self.quick_minutes = quick_minutes
        # Where a head's statuses go: the quick check's context, or the
        # full one's.
        self.head_context = CONTEXT if quick_minutes is None else QUICK
        self.quick_runs = 0
        self.later_first, self.max_wait = later_first, max_wait
        self.stop_spent = stop_spent
        self.train_slots = train_slots
        self.background = sorted(background, key=lambda b: b["at"])
        self.first_pr = first_pr or (lambda: None)
        self.stopped = 0
        self.busy_minutes = 0
        self.background_runs = 0
        self.mac_slots, self.mac_minutes = mac_slots, mac_minutes
        # designs/0057: "train", the gated instance runs the train tops
        # the Merger publishes, not heads.
        self.mac_tier = mac_tier
        self.mac_trees = {}
        self.mac_top_runs = 0
        self.state = {"results": {}, "ahead_started": {}}
        self.running = []
        self.queue = []
        self.mac_running = []
        self.mac_queue = []
        self.mac_done = {}
        self.posted = {}
        # A head is acted on `notice` minutes after it is first seen:
        # the build check runs on its own minute, and a member's
        # "covered by batch" green comes a minute or two after the
        # Merger's update made the head.
        self.notice = datetime.timedelta(minutes=notice)
        self.seen = {}
        self.runs = 0
        self.top_runs = 0

    def post(self, sha, state, description, context=CONTEXT):
        w = self.world
        key = (sha, context)
        if self.posted.get(key) == (state, description):
            return
        self.posted[key] = (state, description)
        w.statuses[sha].insert(0, {
            "context": context, "state": state, "description": description,
            "creator": {"login": POSTER}, "created_at": iso(w.now),
            "updated_at": iso(w.now)})

    def ahead(self):
        try:
            with open(os.path.join(self.merger_dir, "ahead.json")) as handle:
                said = json.load(handle)
        except (OSError, ValueError):
            return [], []
        entries = said.get("entries") or []
        batch = said.get("batch") or {}
        size = batch.get("size") or 0
        if size < 1 or [e.get("tree") for e in entries[:size]] \
                != batch.get("trees"):
            return [], []
        # As forge-pr-check's merger_batch: a batch of one is no batch,
        # unless it is a red batch's suspects or later batches follow.
        least = 1 if batch.get("suspects") is True or said.get("later") \
            or self.quick else 2
        if size < least:
            return entries, []
        batches, at = [entries[:size]], size
        for later in said.get("later") or []:
            n = later.get("size") or 0
            if n < 1 or [e.get("tree") for e in entries[at:at + n]] \
                    != later.get("trees"):
                break
            batches.append(entries[at:at + n])
            at += n
        return entries, batches

    def verdict(self, tree):
        names = self.world.files(tree)
        clashes = collections.Counter(name.split("-")[1] for name in names
                                      if name.startswith("clash-"))
        return not any(name.startswith("red-") for name in names) \
            and all(n < 2 for n in clashes.values())

    def green(self, tree):
        """Whether a full run found `tree` green: a quick one never
        covers a train or a merge."""
        return any(r.get("ok") is True and r.get("tree") == tree
                   and not r.get("covered") and r.get("tier") != "quick"
                   for r in self.state["results"].values())

    def busy(self, sha):
        return any(r["sha"] == sha for r in self.running + self.queue)

    def top_done(self, top):
        """Whether the Merger's top `top` needs no run, as
        forge-pr-check's next_ahead judges it: it, or a run of its tree
        (a re-cut makes the same prediction under a new commit), has a
        verdict, or is running (`busy_trees`: a slot checking the tree
        now), or the top itself is queued."""
        tree = top["tree"]
        own = self.state["results"].get(top["sha"])
        # A quick run of the same commit (a train of one whose top is its
        # head) is no run of the top: forge-pr-check runs it in full.
        return (own is not None and own.get("tier") != "quick") \
            or any(r["sha"] == top["sha"] and (r["top"] or not self.quick)
                   for r in self.running + self.queue) or any(
            r.get("tree") == tree and not r.get("covered")
            and not r.get("matched") and r.get("tier") != "quick"
            for r in self.state["results"].values()) or any(
            r.get("tree") == tree for r in self.running
            if not r.get("background") and (r["top"] or not self.quick))

    @property
    def quick(self):
        return self.quick_minutes is not None

    def length(self, pr, top):
        """A run's length in minutes, as a timedelta."""
        if self.quick and not top:
            return datetime.timedelta(minutes=self.quick_minutes)
        if callable(self.minutes):
            return datetime.timedelta(minutes=self.minutes(pr, top))
        layer = not top and self.world.prs.get(
            pr, {}).get("base", "main") != "main"
        return datetime.timedelta(
            minutes=self.layer_minutes if layer
            else self.minutes if top else self.own_minutes)

    def step(self):
        if self.later_first is not None:
            return self.step_in_order()
        w = self.world
        now = w.now
        for run in [r for r in self.running if r["done"] <= now]:
            self.running.remove(run)
            self.record(run, now)
        entries, batches = self.ahead()
        for batch in batches:
            top = batch[-1]
            if not self.top_done(top):
                self.queue.insert(sum(1 for r in self.queue if r["top"]),
                                  {"sha": top["sha"], "tree": top["tree"],
                                   "pr": top["pr"], "top": True})
        self.heads(batches)
        while self.queue and len(self.running) < self.slots:
            run = self.queue.pop(0)
            run["done"] = now + self.length(run["pr"], run["top"])
            self.running.append(run)
            self.runs += 1
            if run["top"]:
                self.top_runs += 1
                self.state["ahead_started"][run["sha"]] = iso(now)
        self.mac()

    def finish(self, now):
        """Takes the runs that have ended out of their slots."""
        for run in [r for r in self.running if r["done"] <= now]:
            self.running.remove(run)
            if run.get("background"):
                continue
            self.record(run, now)

    def record(self, run, now):
        """A finished run's verdict, kept as forge-pr-check keeps it, and
        posted on a head: a quick run's carries its tier."""
        ok = self.verdict(run["tree"])
        result = {"tree": run["tree"], "ok": ok, "pr": run["pr"],
                  "ahead": run["top"], "finished": iso(now)}
        if self.quick and not run["top"]:
            result["tier"] = "quick"
            self.quick_runs += 1
        self.state["results"][run["sha"]] = result
        if not run["top"]:
            self.post(run["sha"], "success" if ok else "failure",
                      "green" if ok else "red: test", self.head_context)

    def step_in_order(self):
        """`step`, in forge-pr-check's order (see __init__)."""
        w = self.world
        now = w.now
        minute = (now - START).total_seconds() / 60
        self.finish(now)
        while self.background and self.background[0]["at"] <= minute:
            b = self.background.pop(0)
            self.queue.append({"sha": "background-%d" % id(b), "tree": None,
                               "pr": 0, "top": False, "background": True,
                               "main": bool(b.get("main")),
                               "length": b["minutes"], "queued": now})
        entries, batches = self.ahead()
        tops = [b[-1] for b in batches]
        if self.stop_spent:
            # As merger_spent: a prediction is spent when none of the
            # Merger's entries has its tree any more, not its commit.
            wanted = {e["tree"] for e in entries}
            # The top a member left mid-run (the Merger's left_top):
            # those below it merge on its green.
            try:
                with open(os.path.join(self.merger_dir,
                                       "ahead.json")) as handle:
                    kept = json.load(handle).get("left_top")
            except (OSError, ValueError):
                kept = None
            if isinstance(kept, dict) and kept.get("tree"):
                wanted.add(kept["tree"])
            heads = {p["head"] for p in w.prs.values()
                     if p["state"] == "OPEN"}
            for run in list(self.running):
                if run.get("background"):
                    continue
                if (run["top"] and run["tree"] not in wanted) or (
                        not run["top"] and run["sha"] not in heads):
                    self.running.remove(run)
                    self.stopped += 1
            self.queue = [r for r in self.queue if r.get("background")
                          or r["top"] or r["sha"] in heads]
        self.heads(batches)
        for run in self.queue:
            run.setdefault("queued", now)
        # The tops are never queued in this order: each free slot asks
        # which is next.
        self.queue = [r for r in self.queue if not r["top"]]
        while len(self.running) < self.slots:
            run = self.pick(tops, now, self.own_full(tops))
            if run is None:
                break
            if run in self.queue:
                self.queue.remove(run)
            length = run.get("length")
            run["done"] = now + (datetime.timedelta(minutes=length)
                                 if length else
                                 self.length(run["pr"], run["top"]))
            self.running.append(run)
            if run.get("background"):
                self.background_runs += 1
                continue
            self.runs += 1
            if run["top"]:
                self.top_runs += 1
                self.state["ahead_started"][run["sha"]] = iso(now)
        if getattr(self, "counted", None) != minute:
            self.counted = minute
            self.busy_minutes += len(self.running)
        self.mac()

    def own_full(self, tops):
        """Whether heads have every slot train_slots leaves them: kept,
        min(train_slots, slots - 1, the predictions running or waiting
        to start), are the predictions' alone."""
        if not self.train_slots:
            return False
        running = sum(1 for r in self.running if r["top"])
        waiting = sum(1 for t in tops if not self.top_done(t))
        kept = min(self.train_slots, self.slots - 1, running + waiting)
        own = sum(1 for r in self.running if not r["top"])
        return own >= self.slots - kept

    def pick(self, tops, now, own_full=False):
        """The next run to start, as forge-pr-check picks it, or None.
        With `own_full`, only a prediction: the heads have their share
        (train_slots)."""
        if own_full:
            for t in tops:
                if not self.top_done(t):
                    return {"sha": t["sha"], "tree": t["tree"],
                            "pr": t["pr"], "top": True}
            return None
        main = [r for r in self.queue if r.get("main")]
        if main:
            return main[0]
        heads = sorted((r for r in self.queue if not r.get("main")),
                       key=lambda r: r["queued"])
        if self.max_wait is not None:
            late = [r for r in heads if now - r["queued"]
                    >= datetime.timedelta(minutes=self.max_wait)]
            if late:
                return late[0]
        first = self.first_pr()
        own = [r for r in heads if first is not None and r["pr"] == first]
        if own:
            return own[0]
        # The batch's top, then the later tops: the first `later_first`
        # of them before an ordinary head, the rest only when no head
        # wants the slot.
        allowed = tops[:1] + (tops[1:] if not heads
                              else tops[1:1 + self.later_first])
        for t in allowed:
            if not self.top_done(t):
                return {"sha": t["sha"], "tree": t["tree"], "pr": t["pr"],
                        "top": True}
        return heads[0] if heads else None

    def heads(self, batches):
        w = self.world
        for pr in w.prs.values():
            if pr["state"] != "OPEN":
                continue
            sha = pr["head"]
            if sha in self.state["results"] or self.busy(sha):
                continue
            if w.now - self.seen.setdefault(sha, w.now) < self.notice:
                continue
            tree = w.tree(sha)
            same = [s for s, r in self.state["results"].items()
                    if r.get("tree") == tree and r.get("ok") is True
                    and not r.get("covered")]
            if same:
                self.state["results"][sha] = {"tree": tree, "ok": True,
                                              "matched": same[0]}
                self.post(sha, "success", "green: matched %s" % same[0][:10],
                          self.head_context)
                continue
            held = False
            for batch in batches:
                trees = [e["tree"] for e in batch]
                if tree not in trees:
                    continue
                top = batch[-1]
                span = "#%d..#%d" % (batch[0]["pr"], top["pr"])
                if self.green(top["tree"]):
                    self.state["results"][sha] = {
                        "tree": tree, "ok": True, "covered": span}
                    self.post(sha, "success",
                              "green: covered by batch %s (tested as %s)"
                              % (span, top["sha"][:10]), self.head_context)
                elif self.quick:
                    # With the quick check a head isn't held for its
                    # batch's top: reviewers would wait for a full run.
                    break
                else:
                    self.post(sha, "pending", "held for the Merger's batch "
                              "%s" % span, self.head_context)
                held = True
                break
            if held:
                continue
            self.post(sha, "pending", "queued", self.head_context)
            self.queue.append({"sha": sha, "tree": tree, "pr": pr["number"],
                               "top": False})

    def mac_verdict(self, tree):
        return not any(name.startswith("mac/red-")
                       for name in self.world.files(tree))

    def mac_train(self):
        """The gated instance under tier "train" (designs/0057): it runs
        the tops the Merger publishes for it, the first train's (or a
        search's prefix) first, and posts each tree's verdict on every
        top published with it, as forge-pr-check does."""
        w = self.world
        now = w.now
        for run in [r for r in self.mac_running if r["done"] <= now]:
            self.mac_running.remove(run)
            self.mac_trees[run["tree"]] = self.mac_verdict(run["tree"])
        listed = w.og("for-each-ref", "--format=%(refname) %(objectname) "
                      "%(tree)", "refs/heads/forge-train/").splitlines()
        tops = []
        for line in listed:
            ref, sha, tree = line.split()
            place = ref.rsplit("/", 1)[1]
            if "Instances: " not in w.og("log", "-1", "--format=%B", sha) \
                    or " mac" not in w.og("log", "-1", "--format=%B", sha):
                continue
            tops.append(((0 if place in ("0",) or place.startswith("s")
                          else int(place)), sha, tree))
        for _rank, sha, tree in sorted(tops):
            if tree in self.mac_trees:
                ok = self.mac_trees[tree]
                self.post(sha, "success" if ok else "failure",
                          "green" if ok else "red: mac failed", GATED)
            elif not any(r["tree"] == tree
                         for r in self.mac_running + self.mac_queue):
                self.post(sha, "pending", "queued", GATED)
                self.mac_queue.append({"sha": sha, "tree": tree})
        live = {tree for _r, _s, tree in tops}
        self.mac_queue = [r for r in self.mac_queue if r["tree"] in live]
        order = {tree: k for k, (_r, _s, tree) in enumerate(sorted(tops))}
        self.mac_queue.sort(key=lambda r: order.get(r["tree"], 99))
        while self.mac_queue and len(self.mac_running) < self.mac_slots:
            run = self.mac_queue.pop(0)
            run["done"] = now + datetime.timedelta(minutes=self.mac_minutes)
            self.mac_running.append(run)
            self.mac_top_runs += 1

    def mac(self):
        """The gated instance: one run per pull request's own content
        (a merge of main into it changes none of it), posted on the head
        it ran on; the Merger looks back past merges of main for it."""
        if self.mac_tier == "train":
            return self.mac_train()
        w = self.world
        now = w.now
        for run in [r for r in self.mac_running if r["done"] <= now]:
            self.mac_running.remove(run)
            self.mac_done[run["sha"]] = True
            self.post(run["sha"], "success", "green", GATED)
        for pr in w.prs.values():
            if pr["state"] != "OPEN" or not w.needs_gate(pr["number"]):
                continue
            if w.gate_verdict(pr["number"]) not in (None, "pending") or any(
                    r["sha"] == pr["head"]
                    for r in self.mac_running + self.mac_queue):
                continue
            self.post(pr["head"], "pending", "queued", GATED)
            self.mac_queue.append({"pr": pr["number"], "sha": pr["head"],
                                   "version": pr["version"]})
        while self.mac_queue and len(self.mac_running) < self.mac_slots:
            run = self.mac_queue.pop(0)
            run["done"] = now + datetime.timedelta(minutes=self.mac_minutes)
            self.mac_running.append(run)


class Monitor:
    """The rules a merge queue keeps, checked after every tick. Each
    break is a line in `broken`, with the minute and what the Merger did.

    1. A pull request leaves a started train only with it merged at the
       tree predicted for its place, or because the train's top was red
       (the search for the culprit), or because the scenario did
       something to it or to one ahead of it (its author pushed, it was
       re-approved) — never through the Merger's own doing.
    2. The default branch only ever takes a tree a green run tested:
       its own, or a prefix of a train whose top was green.
    3. No pull request boards a train without an approval of its
       author's latest change, nor without the gated instance's green
       on that change when it needs one.
    4. Nothing red ever reaches the default branch.
    5. A train whose top has started merges in its own order: no member
       merges while one before it in the train is still unmerged (on
       2026-11-11 a member merged on its own green ahead of an urgent
       one cut in front of it, and the green train's prediction no
       longer held).
    6. No pull request merges on its author's resolution of a conflict
       (`resolve` by hand) that no reviewer has approved. With
       merge.resolve.board_unreviewed (designs/0056 item 3) such a
       resolution may board a train (rule 3), but not merge.
    7. Under the gated instance's tier "train" (designs/0057), no pull
       request in its scope merges unless the instance found a tree
       green that it merged as, or a train's top it was a prefix of;
       rule 3's own green on the change is not asked then."""

    def __init__(self, sim):
        self.sim = sim
        self.trains = {}
        self.broken = []
        self.left = 0
        self.seen_merges = 0
        self.boarded = set()
        self.batches = {}
        self.recuts = []
        # Members that left a started train ("TRAIN-LEFT"), by place:
        # the first, a middle or the last member (designs/0056).
        self.departures = {"first": 0, "middle": 0, "last": 0}
        self.departed = set()
        # Members that left a started train, judged once it is known
        # whether they merged at the tree their train tested after all:
        # a member can be out of the predictions for a tick while its
        # train merges, and lose nothing.
        self.pending = []

    def say(self, rule, text):
        line = "%s rule %d: %s" % (iso(self.sim.world.now)[11:16], rule, text)
        if line not in self.broken:
            self.broken.append(line)

    def touched(self, number, since):
        return any(e.get("pr") == number and e["what"] in (
            "push", "approve", "fix", "resolve", "close")
            and e["at"] > since for e in self.sim.world.events)

    def why(self, number):
        """What the Merger did to or said about #`number` this tick or
        the one before, and its output lines this minute."""
        said = []
        for record in self.sim.records[-2:]:
            for d in record.get("decisions", ()):
                if d.get("pr") == number:
                    said.append("%s %s" % (record["at"][11:16],
                                           d["action"]))
            held = (record.get("held") or {}).get(str(number))
            if held:
                said.append("%s held: %s" % (record["at"][11:16], held))
        minute = iso(self.sim.world.now)[11:16]
        said += [l for l in self.sim.lines if l.startswith(minute)
                 and "TICK" not in l]
        return "; ".join(said) or "nothing said"

    def check(self):
        w, check = self.sim.world, self.sim.check
        self.count_departures()
        entries, batches = check.ahead()
        # Still predicted at the tree its train tested: aboard, though a
        # last member alone is no batch to the build check.
        aboard = {(e["pr"], e["tree"]) for e in entries}
        # Rule 3: who boards.
        for batch in batches:
            for e in batch:
                pr = w.prs.get(e["pr"])
                if pr is None or (e["pr"], pr["head"]) in self.boarded:
                    continue
                if e.get("head") and e["head"] != pr["head"]:
                    # Predicted for a head it no longer has (the
                    # Merger's own restack this tick): judged when it
                    # is predicted for this one.
                    continue
                self.boarded.add((e["pr"], pr["head"]))
                if pr["approved"] != pr["version"] and not (
                        pr.get("by_hand") and getattr(
                            self.sim.m, "BOARD_UNREVIEWED", False)):
                    self.say(3, "#%d boarded without an approval of its "
                             "latest change" % e["pr"])
                if w.needs_gate(e["pr"]) and check.mac_tier != "train" \
                        and w.gate_verdict(e["pr"]) != "success":
                    self.say(3, "#%d boarded with %s not yet green on its "
                             "change" % (e["pr"], GATED))
        # Every batch the Merger predicted: a green top covers its
        # prefixes, whoever's run found its tree green. Every prefix any
        # batch with that top had: a later, shorter batch with the same
        # top (its first members merged) doesn't uncover them.
        for batch in batches:
            self.batches.setdefault(batch[-1]["tree"], set()).update(
                e["tree"] for e in batch)
        # Trains are tracked from the minute their top starts.
        for batch in batches:
            top = batch[-1]
            if top["sha"] in check.state["ahead_started"] \
                    and top["sha"] not in self.trains:
                self.trains[top["sha"]] = {
                    "members": [(e["pr"], e["tree"]) for e in batch],
                    "since": check.state["ahead_started"][top["sha"]],
                    "tree": top["tree"], "done": False}
        # Rule 5: a started train merges in its own order.
        before = {m["pr"] for m in w.merges[:self.seen_merges]}
        for m in w.merges[self.seen_merges:]:
            for train in self.trains.values():
                if train["done"]:
                    continue
                order = [n for n, _ in train["members"]]
                if m["pr"] not in order:
                    continue
                # One its author pushed to (or that was resolved,
                # fixed or closed) after the train started has left it,
                # as rule 1 allows: no longer ahead of anyone.
                ahead = [n for n in order[:order.index(m["pr"])]
                         if n not in before
                         and not self.touched(n, train["since"])]
                if ahead:
                    self.say(5, "#%d merged ahead of #%d, before it in the "
                             "train #%d..#%d (%s)" % (
                                 m["pr"], ahead[0], order[0], order[-1],
                                 self.why(m["pr"])))
            before.add(m["pr"])
        merged = {m["pr"]: m["tree"] for m in w.merges}
        for top, train in self.trains.items():
            if train["done"]:
                continue
            result = check.state["results"].get(top)
            red = result is not None and result.get("ok") is False \
                or check.mac_trees.get(train["tree"]) is False
            for at, (number, tree) in enumerate(train["members"]):
                if merged.get(number) == tree:
                    continue
                if (number, tree) in aboard:
                    break
                train["done"] = True
                if red or any(self.touched(n, train["since"])
                              for n, _ in train["members"][:at + 1]):
                    break
                if (w.prs.get(number) or {}).get("by_hand") and getattr(
                        self.sim.m, "BOARD_UNREVIEWED", False):
                    # designs/0056 item 3: an unreviewed resolution, last
                    # in its train, waits for its review once the
                    # members ahead of it have merged.
                    break
                minute = iso(w.now)[11:16]
                if any(l.startswith((minute + " SUSPECT-RED",
                                     minute + " INSTANCE-LATE"))
                       for l in self.sim.lines):
                    # One found red on its own leaves, and the trains
                    # with or behind it change: with own_green_to_board
                    # false, a pull request boards before its own run
                    # says so.
                    break
                if any(l.startswith(minute + " TRAIN-RECUT")
                       for l in self.sim.lines):
                    # An urgent pull request goes first by design, and
                    # the trains after it are cut again: counted, not a
                    # break.
                    self.recuts.append("%s #%d" % (minute, number))
                    break
                if self.pushed_ahead(minute, train["since"]):
                    # Its author pushed to one predicted ahead of it:
                    # every prediction after that one is cut again.
                    break
                self.pending.append((number, tree, (
                    "#%d left the train #%d..#%d without merging and "
                    "through nothing done to it (%s)" % (
                        number, train["members"][0][0],
                        train["members"][-1][0], self.why(number))),
                    "%s rule 1: " % minute))
                break
            else:
                train["done"] = True
        # Rules 2 and 4: what the default branch took.
        for m in w.merges[self.seen_merges:]:
            if (w.prs.get(m["pr"]) or {}).get("by_hand"):
                self.say(6, "#%d merged a resolution nobody approved"
                         % m["pr"])
            if not check.verdict(m["tree"]):
                self.say(4, "#%d merged a red tree" % m["pr"])
            if not (check.green(m["tree"]) or self.prefix_green(m["tree"])):
                self.say(2, "#%d merged a tree no green run covered"
                         % m["pr"])
            if check.mac_tier == "train" and (w.prs.get(m["pr"]) or {}).get(
                    "mac") and not self.mac_covered(m["tree"]):
                self.say(7, "#%d merged with %s green on no train it was "
                         "in" % (m["pr"], GATED))
        self.seen_merges = len(w.merges)

    def count_departures(self):
        """Counts by place each member the Merger said this minute left
        a started train (`TRAIN-LEFT #n`), once per train."""
        minute = iso(self.sim.world.now)[11:16]
        for line in self.sim.lines:
            if not line.startswith(minute + " TRAIN-LEFT #"):
                continue
            number = int(line.split("#", 1)[1].split(":", 1)[0])
            for top, train in self.trains.items():
                order = [n for n, _ in train["members"]]
                if train["done"] or number not in order \
                        or (top, number) in self.departed:
                    continue
                self.departed.add((top, number))
                at = order.index(number)
                self.departures["first" if at == 0 else
                                "last" if at == len(order) - 1
                                else "middle"] += 1

    def pushed_ahead(self, minute, since):
        """Whether the Merger said this minute that one of its trains
        lost a member to a push, and the scenario had pushed to it."""
        for line in self.sim.lines:
            if line.startswith(minute + " TRAIN-LEFT #") \
                    and ": pushed " in line:
                number = int(line.split("#", 1)[1].split(":", 1)[0])
                if self.touched(number, since):
                    return True
        return False

    def finish(self):
        """Says the members that left a train and never merged at the
        tree it tested."""
        merged = {m["pr"]: m["tree"] for m in self.sim.world.merges}
        for number, tree, text, prefix in self.pending:
            if merged.get(number) == tree:
                continue
            self.left += 1
            line = prefix + text
            if line not in self.broken:
                self.broken.append(line)
        self.pending = []

    def mac_covered(self, tree):
        """designs/0057: whether the gated instance under tier "train"
        found `tree` green, or a top whose prefixes it is."""
        greens = {t for t, ok in self.sim.check.mac_trees.items() if ok}
        return tree in greens or any(tree in self.batches.get(t, ())
                                     for t in greens)

    def prefix_green(self, tree):
        check = self.sim.check
        return any(tree in trees and check.green(top)
                   for top, trees in self.batches.items())


Result = collections.namedtuple("Result", [
    "broken", "merged", "hours", "runs", "top_runs", "left", "events",
    "lines", "recuts"])


class Sim:
    """The Merger, the build check and a scenario, minute by minute."""

    def __init__(self, merger, root, scenario, step=1, world=None,
                 **check):
        self.m = merger
        self.root = root
        self.world = (world or World)(root)
        # Called each minute after the scenario's events: authors and
        # reviewers who answer what happens rather than a timetable.
        self.each_minute = []
        self.github = SimGitHub(self.world)
        self.state = os.path.join(root, "merger")
        os.makedirs(self.state)
        check.setdefault("first_pr", self.first_pr)
        self.check = SimCheck(self.world, self.state, **check)
        self.scenario = sorted(scenario, key=lambda e: e[0])
        self.step = step
        self.records = []
        self.lines = []
        self.monitor = Monitor(self)

    def first_pr(self):
        """The pull request the Merger acts on next, as its last tick
        said."""
        if not self.records:
            return None
        queue = self.records[-1].get("queue") or []
        return queue[0] if queue else None

    def run_tools(self, args, cwd=None, env=None):
        """The Merger's `run`: its pushes go to origin, and anything else
        bound for the network fails the run (NetworkUsed)."""
        args = local_git(list(args), self.world.origin)
        return subprocess.run(args, cwd=cwd, env=dict(env or os.environ,
                                                      **git_env()),
                              capture_output=True, text=True)

    def state_now(self):
        """What a tick reads that can change from minute to minute
        without the Merger: every pull request's state, head, base and
        approvals, main, the build check's results, its runs and
        statuses."""
        w, check = self.world, self.check
        return (w.main(), tuple(sorted(
            (n, p["state"], p["head"], p["base"], len(p["reviews"]))
            for n, p in w.prs.items())),
            len(check.state["results"]), len(check.state["ahead_started"]),
            tuple(sorted(r["sha"] for r in check.running)),
            sum(len(v) for v in w.statuses.values()))

    def run(self, minutes, whole=False, idle=0):
        """Runs `minutes` minutes of the scenario. Unless `whole`, it
        stops early once nothing is left to merge. With `idle`, a minute
        in which nothing the Merger reads has changed since a tick that
        did nothing is skipped, for at most `idle` minutes in a row: the
        same Merger, faster, for long replays."""
        w = self.world
        events = list(self.scenario)
        quiet, skipped = None, 0
        self.ticks = 0
        for minute in range(0, minutes, self.step):
            w.now = START + datetime.timedelta(minutes=minute)
            while events and events[0][0] <= minute:
                _, action, args = events.pop(0)
                getattr(w, action)(*args)
            for hook in self.each_minute:
                hook()
            self.check.step()
            if idle and quiet is not None and skipped < idle \
                    and self.state_now() == quiet:
                skipped += 1
                continue
            skipped = 0
            self.ticks += 1
            # The Merger's identity, which main() sets from the project:
            # without one it makes no train commits and no resolutions.
            identity = self.m.RESOLVE_IDENTITY
            if identity is None:
                self.m.RESOLVE_IDENTITY = IDENTITY
            try:
                record = self.m.tick(
                    self.world.work, self.state, self.github,
                    self.run_tools, lambda line: self.lines.append(
                        "%s %s" % (iso(w.now)[11:16], line)),
                    now=lambda: w.now, sleep=lambda s: None, live=True,
                    check_state=self.check.state)
            finally:
                self.m.RESOLVE_IDENTITY = identity
            self.records.append(record)
            if w.scheduled:
                events = sorted(events + w.scheduled, key=lambda e: e[0])
                w.scheduled = []
            w.sync()
            self.check.step()
            self.monitor.check()
            acted = any(d.get("action") != "WAIT"
                        for d in record.get("decisions") or ())
            quiet = None if acted else self.state_now()
            if whole:
                continue
            if not events and all(p["state"] != "OPEN" or p["red"]
                                  for p in w.prs.values()):
                break
            if not events and w.merges and w.now - datetime.datetime.strptime(
                    w.merges[-1]["at"], "%Y-%m-%dT%H:%M:%SZ").replace(
                        tzinfo=datetime.timezone.utc) \
                    > datetime.timedelta(minutes=60):
                break
        self.monitor.finish()
        hours = max((w.now - START).total_seconds() / 3600, 1 / 60)
        return Result(self.monitor.broken, len(w.merges), hours,
                      self.check.runs, self.check.top_runs,
                      self.monitor.left, w.events, self.lines,
                      self.monitor.recuts)


def day(prs=14, seed=0):
    """A scenario: plain pull requests, a stack of three whose middle
    layer needs the gated instance, gated ones on main, an urgent one, a
    red one, and an author's push mid-train with the approval after it.
    [(minute, World method, args)]."""
    s = [(0, "open", (n,)) for n in range(1, 5)]
    s += [(0, "open", (5, None, True))]
    s += [(1, "open", (20,)), (1, "open", (21, 20, True)),
          (1, "open", (22, 21))]
    s += [(3, "open", (n,)) for n in range(6, 9)]
    s += [(4, "open", (9, None, False, False, True))]
    s += [(12, "open", (10, None, False, True))]
    s += [(14, "push", (7,)), (18, "review", (7,))]
    s += [(20 + 2 * k, "open", (n,)) for k, n in enumerate(range(11, prs))]
    return s


def restacked_day():
    """`day`, with the stack's bottom layer pushed to (and approved
    again) after the layer above it was opened: once it merges, the
    middle layer, which needs the gated instance, conflicts with main
    and the Merger restacks it."""
    return sorted(day() + [(2, "push", (20,)), (3, "review", (20,))],
                  key=lambda event: event[0])


def siblings_day():
    """`day`, with a base on main that has three layers on it, side by
    side, and a layer on the second of those."""
    s = day()
    s += [(5, "open", (30,)), (6, "open", (31, 30)), (6, "open", (32, 30)),
          (6, "open", (33, 30)), (7, "open", (34, 32))]
    return sorted(s, key=lambda event: event[0])


def red_train_day():
    """A long train with two members that clash (each green alone, red
    together), so its top is red and its members are searched, while
    new pull requests keep arriving. Run with `train_merge`, a batch of
    eight and `layers_need_own_green` false, as a busy project has."""
    s = [(0, "open", (n,)) for n in range(1, 11) if n not in (3, 7)]
    s += [(0, "open", (3, None, False, False, False, True, "f")),
          (0, "open", (7, None, False, False, False, True, "f"))]
    s += [(4 + 2 * k, "open", (n,)) for k, n in enumerate(range(11, 25))]
    return sorted(s, key=lambda event: event[0])


def red_stack_day():
    """`red_train_day`, with a stack of three in the red train: its
    layers are members that are held as stacked, not candidates, and the
    search must predict them where the train had them."""
    s = [(0, "open", (30,)), (0, "open", (31, 30)),
         (0, "open", (32, 31, False, False, False, True, "f")),
         (0, "open", (3, None, False, False, False, True, "f"))]
    s += [(1, "open", (n,)) for n in range(1, 11) if n != 3]
    s += [(4 + 2 * k, "open", (n,)) for k, n in enumerate(range(11, 25))]
    return s


def hot(prs=30, seed=1, share=0.7, minutes=240):
    """A scenario where most pull requests (`share`) write the same
    file, so each merge makes the others conflict with main, and authors
    and the reviewer answer hand-backs (`World.authors_resolve`): the
    conflict hand-backs, resolutions by hand and re-reviews of a busy
    queue whose changes meet in one place. Pull requests arrive over
    `minutes`."""
    import random
    rng = random.Random(seed)
    s, at = [(0, "authors_resolve", (seed,))], 0
    for number in range(1, prs + 1):
        at += rng.randint(1, max(2, minutes // prs * 2))
        s.append((at, "open", (number, None, False, False, False, True,
                               None, rng.random() < share)))
    return s


def busy(prs=40, seed=1, minutes=360):
    """A longer scenario from a seeded random source: pull requests
    arriving over `minutes`, a fifth of them gated, one in ten red, one
    in ten urgent, a stack of two to four layers every so often, and
    authors pushing to some after approval, approved again later."""
    import random
    rng = random.Random(seed)
    s, number, at = [], 1, 0
    while number <= prs:
        at += rng.randint(1, max(2, minutes // prs * 2))
        if rng.random() < 0.15 and number + 4 <= prs:
            layers = rng.randint(2, 4)
            base = None
            for _ in range(layers):
                s.append((at, "open", (number, base, rng.random() < 0.2)))
                base, number = number, number + 1
            continue
        red = rng.random() < 0.1
        s.append((at, "open", (number, None, rng.random() < 0.2, red,
                               rng.random() < 0.1)))
        if not red and rng.random() < 0.1:
            push = at + rng.randint(3, 20)
            s += [(push, "push", (number,)),
                  (push + rng.randint(2, 15), "review", (number,))]
        number += 1
    return s
