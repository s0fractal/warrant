"""Merge eligibility and due-for-review of a pull request (one predicate, read from Git data only), and the
GitHub side of the merge gate. An owner path (.warrant/merge.json): what decides merging.

`assess` reads a pull request ({number, state, draft, base, head, labels, branch, head_repo}, as GitHub
reports it) against a base commit, in the Git repository at `root`, and returns an Assessment holding two
verdicts computed from the same facts:

  merge-eligible  every one of these holds (`reasons` is empty):
    - no global hold (the repository variable WARRANT_MERGE_GATE=hold) and, where merge.json has a hold_label, not
      that label;
    - the pull request is open, not a draft, and into the base branch merge.json names;
    - the head's store is read from the head commit's tree as Git objects (nothing checked out, nothing of it
      run): .warrant/records.jsonl and .warrant/blobs/<hex64>, each a regular file, every blob named by its
      hash (STORE_ENTRY); assessed under the BASE's .warrant/v3.json trust and profile (never the head's), it
      has no rejected line and no problem (STORE_PROBLEMS), in canonical order (STORE_NOT_CANONICAL);
    - the head's store holds one pr-head@1 lineage of this pull request (root body {repository: the base's
      repository, pr: N}); it does not fork (HEAD_FORK); its leaf is a `head` version naming a commit X,
      canonical, with the tree it names (HEAD_COMMIT), an ancestor of the pull request's head
      (HEAD_NOT_ANCESTOR);
    - the head's tree differs from X's only by lines added to .warrant/records.jsonl (none removed) and
      blobs added under .warrant/blobs/ (TAIL_CHANGES); when the head merged base commits after X, it is compared
      with X's clean merge with the newest base commit it holds instead (caught_up: what the base brings is the
      base's, merged already; a merge that conflicts is compared with X, so its resolution needs a review); every blob added is cited by a record added
      (TAIL_BLOB_UNCITED); every record added is a verdict (an attest or a challenge by a pr/acceptor of the
      base's profile), a version of this pull request's lineage or a record about one of its versions (a
      finding, a merge observation), or a replay result (an attest by a replayer of the base's profile on a
      finding@1 challenge): else TAIL_RECORD_UNREVIEWED. The required check `test` runs the head's own
      checks, code byte-identical to X's since the tail touches nothing else;
    - the leaf's guard is MET by a pr/acceptor of the base's profile (never the version's own actor: the
      engine's rule) (NO_ACCEPT), and no counted challenge stands against it (OPEN_FINDING);
    - or, for a pull request with no lineage of its own, it carries verdicts only: from its merge base with
      the base, a tail as above whose records are each an attest or a challenge by a roadmap/acceptor of the
      base's profile, each new (VERDICT_NOT_NEW), each on a version the base's roadmap names as due for that
      actor (VERDICT_NOT_DUE), its head a branch of this repository (VERDICTS_FORK) under codex/verdicts/
      (VERDICTS_BRANCH), and every blob it adds cited (TAIL_BLOB_UNCITED);
    - it changes none of the base's merge.json owner_paths (OWNER_PATHS: the owner merges those), nor a path the
      interpreter could load one of the listed Python files' modules from instead, nor adds a module, a package, a
      link or a directory to a directory the interpreter searches for them, nor changes a .gitattributes (owner_paths);
    - merged by silence (`solo`), it takes nothing out of the store and passes no finding over: no record or blob of the
      base or of a commit of its branch, whoever filed it, is gone from the head (RECORDS_REMOVED), and every finding on
      an earlier head version is named in a later one's `answers`, or another family accepted one after it (FINDING_UNANSWERED);
    - every required check merge.json names is green at the head: the latest GitHub Actions check run of that
      name whose workflow run is the named workflow file concluded success, and none of that name comes from
      another workflow (CHECK_MISSING, CHECK_PENDING, CHECK_RED, CHECK_AMBIGUOUS).

  due-for-review  the same facts and shared refusals, and no verdict at the head yet: no acceptance and no
    counted challenge of the leaf. A required check that is red because it waits for the verdict keeps nobody from being
    asked when the head version names it in `residual` (AWAITS); the merge still waits for it to be green. A pull request of verdicts only is never due.
    One whose head version says AWAITS_FAMILY is due as ever and merges by no silence, only on another family's word.

The gate (`gate`) merges at most one eligible pull request per run, reading the pull request and the base
branch again just before (TOCTOU), giving GitHub the assessed head (it refuses the merge when the head
moved), and then dispatches the required workflows on the base branch (a GITHUB_TOKEN merge starts none)."""
import base64
import calendar
import contextlib
import contextvars
import difflib
import importlib.machinery
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import PurePosixPath

from . import engine as E
from . import graph as G
from . import jcs as C
from . import shapes as S
from .store import Args, Reading, Snapshot, _line_id

GATE = "warrant-review/gate@1"
GATE_FIELDS = ("gate", "base", "required", "owner_paths")
HOLD_LABEL = "hold_label"  # optional: a GitHub label that stops a merge with no ground given; without it none does
WATCHED = "watched"     # optional: {paths, window_hours, solo_window_hours, families, veto_role?, fuse_hours?}: what models merge by a quorum or a window
WATCHED_FIELDS = {"paths", "window_hours", "solo_window_hours", "families"}
# optional in each tier and in solo: a role whose challenge stops a merge counted or not. Without it no word stops one by
# whose it is: a challenge that counts does (a reviewer's, or anyone's a replayer reproduced), any other is a hypothesis.
VETO_ROLE = "veto_role"
FUSE_HOURS = "fuse_hours"
# optional, beside `watched`: the same policy, plus `notify` (GitHub logins), for what decides merging and trust (the
# rules, the receiver, the gate itself), with windows no shorter than watched's; the gate comments once when one opens
CONSTITUTIONAL = "constitutional"
TIERS = (WATCHED, CONSTITUTIONAL)
SOLO = "solo"           # optional: {window_hours, veto_role?, fuse_hours?}: one family merges a change to no listed path after the window
SOLO_FIELDS = {"window_hours"}
ACTOR_FAMILIES = "actor_families"  # optional: {actor: family}: collapses multiple model accounts into one quorum voice
FAMILY_NAME = re.compile(r"[a-z][a-z0-9-]{0,39}\Z")
# optional: [{workflow, paths?}]: what the gate starts on the base after its own merge, as it starts the required
# workflows (a merge with GITHUB_TOKEN starts no push workflow, and GitHub drops most scheduled runs): each workflow
# when the merge changed a path under one of `paths` (every merge without them), never after a merge of verdicts only
AFTER = "after_merge"
ACCEPTOR = "pr/acceptor"   # the role whose verdicts the gate counts
# the states a pull request's head version is filed in: by the actor who opened its lineage, or, `carried`, by a holder
# of pr/acceptor who takes another's pull request on (f40d1945; warrant/review.py)
HEADS = ("head", "carried")
# A line of a head version's `residual`: this required check is red until the verdict is there (interdict-mesh ADR-0041: what
# a change takes back of the pinned witnesses waits for a second family's acceptance). Without it nobody would ever be asked.
AWAITS = "awaits a verdict: "
# The line that shuts the way by silence alone: the reviewer is asked as ever, and only the acceptance of another model
# family merges it. A draft was the one way to say so, and no reviewer is offered a draft (warrant#881, 2026-12-25).
AWAITS_FAMILY = "awaits another model family's acceptance"
# optional: {login, days, since}: the owner is present when a merge into the base on GitHub is his (author login, the
# committer GitHub's web-flow) since `since` and within `days`; agents never merge under his login (AGENTS.md rule 1).
# Present, a tier's change merges with no window before it, and the brake acts after it (brakes, open_revert).
PRESENCE = "presence"
PRESENCE_FIELDS = {"login", "days", "since"}
# optional, in place of `presence`: "after": the brake comes after a tier's merge, whoever is there. A constitutional
# change one family stands behind still waits its solo window first: its author alone never changes the rules at once. A
# watched one waits what an ordinary change waits, `solo.window_hours`, and has its brake after that: the core is not
# merged sooner than a README, before a second family was even asked.
BRAKE_WHEN, AFTER_MERGE = "brake", "after"
FOLLOW_UP = ("P2", "P3")    # a finding of these severities on a merged head is repaired by a next change, not a revert
BRAKE = re.compile(r"warrant-gate brake until (\d{1,12}): #(\d{1,9}) head version (\w+)")       # a whole line (fullmatch)
REVERT = re.compile(r"warrant-gate revert of (\w+)")
REVERT_BRANCH = "gate/revert/"
# PEP 440's pre-releases (aN, bN, rcN, optionally .devN; or .devN alone), by the whole string: released with brakes
# open (owner, 2026-11-13: «в нас нема клієнтів — ми обслуговуємо своє майбутнє»); a stable release waits for them
_N = r"(?:0|[1-9][0-9]*)"
PRERELEASE = re.compile(rf"{_N}(?:\.{_N})*(?:(?:a|b|rc){_N}(?:\.post{_N})?(?:\.dev{_N})?|\.dev{_N})")
BRAKE_MARK = "<!-- warrant-gate brake -->"
AWAY = "<!-- warrant-gate presence ended {until} -->"
WEB_FLOW = "web-flow"                       # GitHub's committer of a merge made on GitHub
STAMP = "%Y-%m-%dT%H:%M:%SZ"                # GitHub's UTC time stamps
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}\Z")
NOTICE = "<!-- warrant-gate constitutional window {x} -->"
MARKS = ("<!-- warrant-gate constitutional window ", "<!-- warrant-gate brake -->")    # the gate's own comments
ROLE = re.compile(r"[a-z][a-z0-9-]{0,39}/[a-z][a-z0-9-]{0,39}\Z")
REPOSITORY_DOC = "repository/3"
RECORDS, BLOBS = ".warrant/records.jsonl", ".warrant/blobs/"
RULES_FILE = ".warrant/v3.json"             # the publisher's rules, the projection of its rules@1 lineage
REGULAR = "100644"
LINK = "120000"
FILE_MODES = (REGULAR, "100755", "000000")      # a regular file, an executable one, none (deleted): never a link or a submodule
# Every ending a module's file can have: this interpreter's own list (FileFinder tries extension modules first, then
# source, then bytecode), with the endings other builds use, so that the answer does not move with the runner.
MODULE_SUFFIXES = tuple(sorted({*importlib.machinery.all_suffixes(), ".py", ".pyc", ".pyw", ".pyd", ".so"}))
ATTRIBUTES = ".gitattributes"                   # it decides the bytes a checkout writes for a path (encoding, eol, ident, filters)
BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,99}\Z")
WORKFLOW = re.compile(r"\.github/workflows/[A-Za-z0-9._-]+\.ya?ml\Z")
CHECK = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ()._/-]{0,99}\Z")
OWNER_PATH = re.compile(r"(?!.*\.\.)[A-Za-z0-9._-][A-Za-z0-9._/-]{0,199}\Z")
REPO_NAME = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}\Z")
ACTIONS_APP = "github-actions"
VERDICT_BRANCH = "codex/verdicts/"
# the claims checker's acceptances, made on a runner after a merge (.github/workflows/claims-replay.yml): CI re-executes
# each at the commit it names (claims verify) before the gate merges them
CLAIMS_CHECKER, CLAIMS_BRANCH = "claims-checker", "claims/verdicts/"
HOLDS = ("GATE_HOLD", "PR_HOLD")          # refusals of a merge only; the rest of pr_reasons refuse both verdicts
REF = "refs/warrant-gate/pull/{n}"


class Refused(Exception):
    def __init__(self, msg, code):
        super().__init__(msg)
        self.code = code


# ---------------------------------------------------------------- Git data

# The only options any caller passes; every other argument is an operand and may not look like an option.
GIT_OPTIONS = {"-r", "-z", "-l", "-q", "-C", "-n", "--quiet", "--verify", "--end-of-options", "--full-tree", "--no-renames",
               "--no-commit-id", "--name-only", "--is-ancestor", "--batch", "--no-tags", "--detach", "--force", "--check",
               "--parents", "--write-tree", "--stdin", "--no-messages", "--first-parent", "--all", "-", "--"}


def git(root, *args, stdin=None, attributes=None):
    """Git at `root`, refused when an argument that is no known option starts with "-" (a ref, a path or a remote
    named by a caller must never be read as an option). `attributes`: the commit whose .gitattributes hold."""
    bad = [a for a in args if str(a).startswith("-") and a not in GIT_OPTIONS]
    if bad:
        raise Refused(f"git arguments that look like options: {bad[:3]}", "GATE_INPUT")
    r = subprocess.run(["git", "--no-replace-objects", *([f"--attr-source={attributes}"] if attributes else []), *map(str, args)], cwd=os.path.realpath(root), input=stdin, capture_output=True, check=False)
    if r.returncode:
        raise subprocess.CalledProcessError(r.returncode, args, r.stdout, r.stderr)
    return r.stdout


def canonical(root, rev):
    """(commit id, tree id) of `rev`, refused unless it is the full lowercase id of a commit resolving to itself."""
    if not S.hex_of(rev, 40):
        raise Refused(f"{str(rev)[:50]!r} is not a full commit id", "HEAD_COMMIT")
    try:
        got = git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}").decode().strip()
        tree = git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{tree}}").decode().strip()
    except subprocess.CalledProcessError:
        raise Refused(f"{rev[:12]} is not a commit here", "HEAD_COMMIT") from None
    if got != rev:
        raise Refused(f"{rev[:12]} resolves to {got[:12]}", "HEAD_COMMIT")
    return got, tree


def entries(root, commit, path):
    """[(mode, type, object id, path)] of the tree of `commit` under `path` (recursive)."""
    out = []
    for e in git(root, "ls-tree", "-r", "-z", "--full-tree", commit, "--", path).decode().split("\0"):
        if e:
            meta, p = e.split("\t", 1)
            mode, typ, oid = meta.split()
            out.append((mode, typ, oid, p))
    return out


def objects(root, oids):
    """{object id: bytes} read by one `git cat-file --batch`."""
    oids = list(dict.fromkeys(oids))
    if not oids:
        return {}
    data = git(root, "cat-file", "--batch", stdin="".join(f"{o}\n" for o in oids).encode())
    out, i = {}, 0
    for o in oids:
        nl = data.index(b"\n", i)
        head = data[i:nl].decode().split()
        if len(head) != 3 or head[0] != o:
            raise Refused(f"{o[:12]} is not a readable object", "GIT_OBJECT")
        n = int(head[2])
        out[o] = data[nl + 1:nl + 1 + n]
        i = nl + 1 + n + 1
    return out


def files_at(root, commit, paths):
    """{path: bytes} of the regular files `paths` at `commit` (an absent one left out; any other mode refused)."""
    if RECORDS in paths:
        _admit(root, commit)
    rows = {p: (m, t, o) for m, t, o, p in entries(root, commit, ".") if p in paths}
    for p, (m, t, _) in rows.items():
        if (m, t) != (REGULAR, "blob"):
            raise Refused(f"{p} at {commit[:12]} is mode {m}, not a regular file", "BASE_CONFIG")
    data = objects(root, [o for _, _, o in rows.values()])
    return {p: data[o] for p, (_, _, o) in rows.items()}


def lines_of(data):
    return [x + b"\n" for x in data.split(b"\n") if x]


def store_entries(root, commit):
    """entries() of the store in the tree of `commit`; refused, before a byte of it is read, where one is a link (V3 §8)."""
    rows = entries(root, commit, ".warrant")
    link = next((p for mode, _, _, p in rows if mode == LINK), None)
    if link is not None:
        raise Refused(f"{link} at {commit[:12]} is a link; a store holds its files themselves", "STORE_ENTRY")
    return rows


_KEPT = contextvars.ContextVar("kept", default=None)       # what `reading_once` keeps


class NotAdmitted(Exception):
    """A store that the caller of `reading_once` does not read: no reason against a pull request and no defect of the gate, so nothing here answers for it."""


class _Kept:
    def __init__(self, admit):
        self.admit, self.admitted, self.stores, self.reading = admit, set(), {}, Reading()


@contextlib.contextmanager
def reading_once(admit=None):
    """Under it each commit's store is read once (a commit's bytes do not change), and a line that several commits hold is decoded and its signature checked once: for a caller
    that asks the gate about one pull request at several moments (docs/V3.md §13). `admit(root, commit)` is asked of each commit, or tree, once before a record of it is read,
    and raises NotAdmitted for one that the caller does not take."""
    token = _KEPT.set(_Kept(admit))
    try:
        yield
    finally:
        _KEPT.reset(token)


def store_at(root, commit):
    """`_store_at`, or what it said of the same commit before under `reading_once`."""
    kept = _KEPT.get()
    if kept is None:
        return _store_at(root, commit)
    at = str(root), commit
    if at not in kept.stores:
        _admit(root, commit)
        kept.stores[at] = _store_at(root, commit, known=kept)
    return kept.stores[at]


def _admit(root, commit):
    kept = _KEPT.get()
    if kept is not None and kept.admit is not None and (str(root), commit) not in kept.admitted:
        kept.admit(root, commit)
        kept.admitted.add((str(root), commit))


def _record_id(raw):
    """The id of the record object that a stored line holds, in whatever spelling and signed or not (the head's own rejected lines refuse it elsewhere), or None for a line that
    holds none; decoded once under `reading_once`."""
    return (kept.reading if (kept := _KEPT.get()) else Reading()).key(raw)[0] or None


def _store_at(root, commit, known=None):
    """(Snapshot, problems) of .warrant/records.jsonl and .warrant/blobs/ in the tree of `commit`, from Git objects
    only. An entry that is not a regular file, or a blob not named by its hash, is a problem and left out."""
    problems, want = [], []
    for mode, typ, oid, p in store_entries(root, commit):
        if p == RECORDS or (p.startswith(BLOBS) and S.hex64(p[len(BLOBS):])):
            if (mode, typ) != (REGULAR, "blob"):
                problems.append(("STORE_ENTRY", f"{p} is mode {mode} {typ}, not a regular file"))
            else:
                want.append((p, oid))
        elif p.startswith(BLOBS):
            problems.append(("STORE_ENTRY", f"{p} is not named by a hash"))
    data = objects(root, [o for _, o in want])
    lines, blobs = [], {}
    for p, oid in want:
        if p == RECORDS:
            lines = lines_of(data[oid])
        elif C.digest(data[oid]) == p[len(BLOBS):]:
            blobs[p[len(BLOBS):]] = data[oid]
        else:
            problems.append(("STORE_ENTRY", f"{p} is not named by its hash"))
    return Snapshot(lines, blobs, known=known), problems


def tail(root, x, head):
    """(changes beyond the records-only tail, record lines added, blob names added) from commit `x` to `head`:
    the tail is lines added to .warrant/records.jsonl (none removed; order free) and blobs added under
    .warrant/blobs/, each a regular file. Renames read as delete and add."""
    raw = git(root, "diff-tree", "-r", "-z", "--no-renames", "--no-commit-id", x, head).decode().split("\0")
    extra, blobs, lines_changed = [], [], False
    for meta, path in zip(raw[0::2], raw[1::2]):
        old_mode, new_mode, _, _, status = meta.lstrip(":").split()
        if path == RECORDS and status == "M" and old_mode == new_mode == REGULAR:
            lines_changed = True
        elif path.startswith(BLOBS) and S.hex64(path[len(BLOBS):]) and status == "A" and new_mode == REGULAR:
            blobs.append(path[len(BLOBS):])
        else:
            extra.append((path, f"{status} {old_mode}->{new_mode}"))
    added = []
    if lines_changed:
        f = files_at(root, x, [RECORDS])
        g = files_at(root, head, [RECORDS])
        before, after = set(lines_of(f.get(RECORDS, b""))), set(lines_of(g.get(RECORDS, b"")))
        if before - after:
            extra.append((RECORDS, f"{len(before - after)} line(s) removed"))
        added = sorted(after - before)
    return extra, added, sorted(blobs)


def caught_up(root, x, head, base):
    """What the head is held to after the reviewed commit `x`: the tree of x's clean three-way merge with B, the
    newest commit of `base` that `head` holds (git merge-tree, with the merge attributes B holds, as a local `git merge`
    of the base applies them; never those of the checkout asked, since a mirror has none and read every such merge as a
    conflict: myc#69 was called for no review): x's own tree when the head merged no base commit after x (B is then an
    ancestor of x); `x` when that merge conflicts (a resolution is new content: a review must see it)."""
    try:
        b = git(root, "merge-base", head, base).decode().split()[0]
        return git(root, "merge-tree", "--write-tree", "--no-messages", x, b, attributes=b).decode().split()[0]
    except (subprocess.CalledProcessError, IndexError):
        return x


def owner_paths(root, base, x, listed):
    """The paths changed from the merge base of `base` and `x` to `x` that are the owner's to merge: those `listed`
    names (an entry ending in / names a directory) and those the interpreter could load a listed Python file's module
    from in its place (loadable), names compared folded; or None when they have no merge base. Read from the diffs of
    trees: nothing of `x` is checked out, imported or run. Two branches that took each other in have several merge bases:
    a path is changed when `x` differs from any of them there and from the base (one `x` holds as the base does, the
    merge leaves; myc#60: a change of the owner's that main already held was read as the pull request's)."""
    try:
        bases = git(root, "merge-base", "--all", base, x).decode().split()
    except subprocess.CalledProcessError:
        return None
    if not bases:
        return None
    modules, searched = import_roots(listed)
    # A directory was there only when the merge base and the base both hold it: one the base has dropped since is added again.
    held = {folded(d): set.intersection(*(set(subdirectories(root, c, d)) for c in (base, *bases))) for d in searched}
    modules = {folded(d): {folded(n) for n in names} for d, names in modules.items()}
    listed = [folded(e) for e in listed]
    differs = lambda c: git(root, "diff-tree", "-r", "-z", "--no-renames", "--no-commit-id", c, x).decode().split("\0")
    unlike = set(differs(base)[1::2])
    out = set()
    for meta, path in (row for c in bases for raw in [differs(c)] for row in zip(raw[0::2], raw[1::2])):
        _, mode, _, _, status = meta.lstrip(":").split()
        if path not in unlike:
            continue
        p = folded(path)
        if any(p == e or (e.endswith("/") and p.startswith(e)) for e in listed) or loadable(p, path, status, mode, modules, held):
            out.add(path)
    return sorted(out)


def folded(path):
    """`path` as a file system that folds case and normalizes names compares it (APFS, NTFS; Unicode's canonical
    caseless match): a checkout there writes two paths of one folded name to one file, so the bytes at a listed path
    can be another path's."""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", path).casefold())


def import_roots(listed):
    """({directory: module names}, [searched directories]) that the listed Python files tell of: `D/N.py` is module N
    of directory D, and the directory the interpreter searches to reach it is D, or the one above D while D is a listed
    package (`D/__init__.py`). In this repository `warrant/` is reached through the root ("") and `tools/gate.py`, a
    script, puts `tools` on the path: whatever module either holds comes before the standard library's."""
    modules = {}
    for e in listed:
        if e.endswith(".py"):
            d, _, f = e.rpartition("/")
            modules.setdefault(d, set()).add(f[:-len(".py")])
    searched = set()
    for d in modules:
        while d and "__init__" in modules.get(d, ()):
            d = d.rpartition("/")[0]
        searched.add(d)
    return modules, sorted(searched)


def subdirectories(root, commit, d):
    """The names of the directories directly in directory `d` ("": the root) of `commit`; none when it has no such
    directory."""
    try:
        rows = git(root, "ls-tree", "-z", f"{commit}:{d}").decode().split("\0")
    except subprocess.CalledProcessError:
        return set()
    return {r.split("\t", 1)[1] for r in rows if r and r.split()[1] == "tree"}


def _in(path, d):
    """`path` relative to directory `d`, or None when it is not in it."""
    return path if not d else path[len(d) + 1:] if path.startswith(d + "/") else None


def _module_file(name, module):
    """Whether the file name `name` is one the interpreter could load `module` from: the module's name and an ending
    of the import system, or any ending that starts with a dot (every build's do, but a Windows debug build's)."""
    rest = name[len(module):]
    return name.startswith(module) and (rest.startswith(".") or rest in MODULE_SUFFIXES)


def loadable(path, written, status, mode, modules, held):
    """Whether a change to `path` (folded; `written` as the tree spells it; its status and new mode in the diff) can
    change the bytes the interpreter loads when the gate runs, though no listed path names it; `modules` is {directory:
    listed module names} and `held` {searched directory: the directories that were in it}. Three rules, each wider
    than what one interpreter does:

    1. beside a listed module `D/N.py`: `D/N` itself and everything in it (a package of that name is preferred to the
       file, and a link or a submodule there is whatever it leads to), a file `D/N` with another ending (an extension
       module is preferred to the source), and `D/__pycache__` (bytecode there is loaded in place of the source);
    2. in a searched directory, where any module shadows the standard library's and the installed ones (a name the
       library only tries, as `msvcrt`, too): a module file added, an `__init__` added to a directory, a directory
       added, and an entry that is a link or a submodule. A file changed there was there, under the name it has;
    3. `.gitattributes`, in any directory: the checkout writes other bytes than the blob's where it says so."""
    if path.rpartition("/")[2] == ATTRIBUTES:
        return True
    for d, names in modules.items():
        first, _, deeper = (_in(path, d) or "").partition("/")
        if first == "__pycache__" or first in names or (not deeper and any(_module_file(first, n) for n in names)):
            return True
    for d, were in held.items():
        first, _, deeper = (_in(path, d) or "").partition("/")
        if not first:
            continue
        if not deeper and (mode not in FILE_MODES or (status == "A" and first.endswith(MODULE_SUFFIXES))):
            return True
        # Whether the directory was there is asked of its name as written: where nothing is folded, another case of it is
        # another directory. Every other comparison here is of folded names, and so refuses more.
        if deeper and (written.split("/")[d.count("/") + 1 if d else 0] not in were
                       or (status == "A" and "/" not in deeper and _module_file(deeper, "__init__"))):
            return True
    return False


def is_ancestor(root, a, b):
    """Whether `a` is an ancestor of `b`; False also when Git cannot say (an object missing here): every caller that
    reads False as a refusal is on the safe side. One that would read it as "it does not hold" uses ancestry()."""
    return ancestry(root, a, b) is True


def ancestry(root, a, b):
    """True or False when Git establishes whether `a` is an ancestor of `b`; None when it cannot (an object not in
    this clone: merge-base exits 128, not 1) (Codex on #376: a tag's commit not fetched read as "not published")."""
    try:
        git(root, "merge-base", "--is-ancestor", a, b)
        return True
    except subprocess.CalledProcessError as e:
        return False if e.returncode == 1 else None


# ---------------------------------------------------------------- the base

def gate_config(doc):
    ok = _gate_shape(doc)
    why = policy_problem(doc) if ok else None
    if not ok or why:
        raise Refused(f".warrant/merge.json members are {list(GATE_FIELDS)} and optionally {[*TIERS, SOLO]}: gate {GATE!r}, a "
                      "branch name, a non-empty list of distinct {check, workflow} and a list of paths"
                      + (f"; {why}" if why else ""), "BASE_CONFIG")
    return doc


def _gate_shape(doc):
    req = doc.get("required") if isinstance(doc, dict) else None
    return bool(isinstance(doc, dict) and set(GATE_FIELDS) <= set(doc) <= set(GATE_FIELDS) | {*TIERS, SOLO, PRESENCE, AFTER, ACTOR_FAMILIES, HOLD_LABEL, BRAKE_WHEN} and doc["gate"] == GATE
                and isinstance(doc["base"], str) and BRANCH.match(doc["base"]) and isinstance(req, list) and req
                and all(isinstance(c, dict) and set(c) == {"check", "workflow"} and isinstance(c["check"], str)
                        and CHECK.match(c["check"]) and isinstance(c["workflow"], str) and WORKFLOW.match(c["workflow"]) for c in req)
                and len({c["check"] for c in req}) == len(req)
                and (HOLD_LABEL not in doc or (isinstance(doc[HOLD_LABEL], str) and CHECK.match(doc[HOLD_LABEL])))
                and isinstance(doc["owner_paths"], list) and all(isinstance(x, str) and OWNER_PATH.match(x) for x in doc["owner_paths"]))


def actor_families_problem(af):
    """None when `af` maps valid actor ids to valid family names (`[a-z][a-z0-9-]*`); else why not."""
    ok = isinstance(af, dict) and all(isinstance(a, str) and S.is_actor(a) and isinstance(f, str) and FAMILY_NAME.match(f)
                                      for a, f in af.items())
    return None if ok else "actor_families is {actor: family}"


def actor_family(gate, actor):
    """The model family for `actor` under `gate`'s `actor_families` map, defaulting to `actor` itself."""
    return (gate.get(ACTOR_FAMILIES) or {}).get(actor, actor)


def policy_problem(doc):
    """None when the optional tiers and the solo rule are a policy: `watched` (watched_problem); `constitutional`
    (constitutional_problem); `solo` (solo_problem); `actor_families` (actor_families_problem). Else why not."""
    w = doc.get(WATCHED)
    why = watched_problem(w, doc["owner_paths"]) if WATCHED in doc else None
    if why is None and CONSTITUTIONAL in doc:
        why = constitutional_problem(doc[CONSTITUTIONAL], w, doc["owner_paths"])
    if why is None and SOLO in doc:
        why = solo_problem(doc[SOLO], w)
    if why is None and PRESENCE in doc:
        why = presence_problem(doc[PRESENCE], w)
    if why is None and BRAKE_WHEN in doc and (doc[BRAKE_WHEN] != AFTER_MERGE or w is None or PRESENCE in doc):
        why = 'brake is "after", read beside watched and in place of presence'
    if why is None and AFTER in doc:
        why = after_problem(doc[AFTER])
    if why is None and ACTOR_FAMILIES in doc:
        why = actor_families_problem(doc[ACTOR_FAMILIES])
    return why


def after_problem(after):
    """`after_merge` is a list of distinct {workflow: a workflow file, paths?: a non-empty list of paths}."""
    ok = (isinstance(after, list) and all(
        isinstance(x, dict) and set(x) in ({"workflow"}, {"workflow", "paths"}) and isinstance(x["workflow"], str)
        and WORKFLOW.match(x["workflow"]) and (isinstance(x.get("paths", ["x"]), list) and x.get("paths", ["x"])
                                               and all(isinstance(p, str) and OWNER_PATH.match(p) for p in x.get("paths", ["x"])))
        for x in after) and len({x["workflow"] for x in after}) == len(after))
    return None if ok else "after_merge is a list of distinct {workflow, paths?}"


def presence_problem(p, w):
    """`presence` only beside `watched`: {login: a GitHub login, days: 1..90, since: seconds since the epoch}."""
    if w is None:
        return "presence is read beside watched"
    ok = (isinstance(p, dict) and set(p) == PRESENCE_FIELDS and isinstance(p["login"], str) and LOGIN.match(p["login"])
          and type(p["days"]) is int and 1 <= p["days"] <= 90 and type(p["since"]) is int and p["since"] >= 0)
    return None if ok else "presence is {login: a GitHub login, days: 1..90, since: seconds since the epoch}"


def constitutional_problem(c, w, owner):
    """`constitutional` only beside `watched`: a watched policy with `notify` whose paths are neither owner nor watched
    paths and whose windows are no shorter than watched's (a rule that let the constitution change faster than the
    core would invert the tiers)."""
    if w is None:
        return "constitutional is a tier beside watched"
    if not (isinstance(c, dict) and isinstance(c.get("notify"), list)
            and all(isinstance(x, str) and LOGIN.match(x) for x in c["notify"])):
        return "constitutional.notify is a list of GitHub logins"
    why = watched_problem({k: v for k, v in c.items() if k != "notify"}, owner + w["paths"], CONSTITUTIONAL)
    if why is None and (c["window_hours"] < w["window_hours"] or c["solo_window_hours"] < w["solo_window_hours"]):
        why = "a constitutional window is no shorter than the watched one"
    if why is None and FUSE_HOURS in c and FUSE_HOURS in w and c[FUSE_HOURS] < w[FUSE_HOURS]:
        why = "a constitutional fuse is no shorter than the watched one"
    return why


def solo_problem(solo, w):
    """`solo` is {window_hours: 0..watched's solo window (720 without one), veto_role?: a role, fuse_hours?: 1..720}."""
    top = w["solo_window_hours"] if w else 720
    ok = (isinstance(solo, dict) and SOLO_FIELDS <= set(solo) <= (SOLO_FIELDS | {VETO_ROLE, FUSE_HOURS})
          and type(solo["window_hours"]) is int and 0 <= solo["window_hours"] <= top
          and _veto_role_ok(solo)
          and (FUSE_HOURS not in solo or (type(solo[FUSE_HOURS]) is int and 1 <= solo[FUSE_HOURS] <= 720)))
    return None if ok else f"solo is {{window_hours: 0..{top}, veto_role?, fuse_hours?: 1..720}}"


def _veto_role_ok(w):
    """`veto_role`, where a tier or the solo rule has one, is a role; `fuse_hours` is read only beside it."""
    return (isinstance(w[VETO_ROLE], str) and bool(ROLE.match(w[VETO_ROLE]))) if VETO_ROLE in w else FUSE_HOURS not in w


def watched_problem(w, owner, name=WATCHED):
    """None when `w` is a watched policy: {paths: a non-empty list of paths none of which is an owner path,
    window_hours: 1..720, solo_window_hours: window_hours..720, families: 2..5, veto_role?: a role, fuse_hours?: 1..720}; else why not."""
    if not (isinstance(w, dict) and WATCHED_FIELDS <= set(w) <= (WATCHED_FIELDS | {VETO_ROLE, FUSE_HOURS})):
        return f"{name} is {{{', '.join(sorted(WATCHED_FIELDS | ({'notify'} if name == CONSTITUTIONAL else set())))}}}"
    if not (isinstance(w["paths"], list) and w["paths"] and all(isinstance(x, str) and OWNER_PATH.match(x) for x in w["paths"])):
        return f"{name}.paths is a non-empty list of paths"
    if set(w["paths"]) & set(owner):
        return f"a {name} path is not an owner path" + (" or a watched path" if name == CONSTITUTIONAL else "")
    if not (type(w["window_hours"]) is int and 1 <= w["window_hours"] <= 720):
        return f"{name}.window_hours is an integer of 1..720"
    if not (type(w["solo_window_hours"]) is int and w["window_hours"] <= w["solo_window_hours"] <= 720):
        return f"{name}.solo_window_hours is an integer of window_hours..720"
    if not (type(w["families"]) is int and 2 <= w["families"] <= 5):
        return f"{name}.families is an integer of 2..5"
    if not _veto_role_ok(w):
        return f"{name}.veto_role is a role, and fuse_hours is read beside one"
    if FUSE_HOURS in w and not (type(w[FUSE_HOURS]) is int and 1 <= w[FUSE_HOURS] <= 720):
        return f"{name}.{FUSE_HOURS} is an integer of 1..720"
    return None


class Base:
    """What the base commit says: the gate's configuration (.warrant/merge.json) and the receiver's
    (.warrant/v3.json: the repository, the trust and the profile every head is assessed under)."""

    FILES = (".warrant/merge.json", RULES_FILE)

    def __init__(self, root, commit):
        self.root, self.commit = root, commit
        try:
            store_entries(root, commit)
            files = files_at(root, commit, self.FILES)
        except UnicodeDecodeError:          # Git holds paths as bytes: a base tree with one that is no UTF-8 is refused, not a crash
            raise Refused(f"a path of the base {commit[:12]}'s tree is not UTF-8", "BASE_CONFIG") from None
        docs = {}
        for p in self.FILES:
            try:
                docs[p] = C.parse(files[p])
            except (KeyError, ValueError) as e:
                raise Refused(f"{p} at the base {commit[:12]}: {type(e).__name__} {e}", "BASE_CONFIG") from None
        self.gate = gate_config(docs[".warrant/merge.json"])
        v3 = docs[RULES_FILE]
        if not (isinstance(v3, dict) and set(v3) == {"warrant", "repository", "trust", "profile"} and v3["warrant"] == REPOSITORY_DOC
                and isinstance(v3["repository"], str) and REPO_NAME.match(v3["repository"])
                and E.trust_problem(v3["trust"]) is None and E.profile_problem(v3["profile"]) is None):
            raise Refused(f"{RULES_FILE} at the base is not a {REPOSITORY_DOC} document", "BASE_CONFIG")
        self.repository, self.trust, self.profile, self.v3 = v3["repository"], v3["trust"], v3["profile"], v3

    def holders(self, role):
        return set(self.profile["roles"].get(role, []))

    def claims_due(self, snap):
        """{version ids} the claims checker may accept: the leaf of each claim@1 lineage at the base whose leaf is
        `backed`. Whether it holds is CI's re-execution (claims verify), a required check of the pull request."""
        rep = assess_snapshot(self, snap)
        return {lin["leaf"] for lin in rep["lineages"].values() if lin["schema"] == "claim@1" and lin["leaf"]
                and rep["_recs"][lin["leaf"]]["body"].get("state") == "backed"}

    def roadmap_due(self, actor):
        """{version ids} the base's own records hold due for `actor`'s verdict: the leaf of a goal@1, obligation@1 or obligation@2
        lineage whose guard waits only for attests by a role the actor holds (no open requirement), not its own,
        neither attested nor challenged by it, a version that asks it, and a schema short of its quorum it may back
        (the waker's `roadmap.py due`)."""
        snap, problems = store_at(self.root, self.commit)
        if problems:
            return set()
        rep = assess_snapshot(self, snap)
        return {x["version"] for x in due_for(rep, self.profile, actor, ("goal@1", "obligation@1", "obligation@2"))
                + schemas_due(rep, self.profile, actor)}


def due_for(rep, profile, actor, schemas):
    """The versions of `schemas` waiting for `actor`'s verdict in report `rep` (warrant.graph.frontier's
    rule, stated here again so that the gate's decision rests on no file outside the owner paths): each leaf whose
    guard waits for a role the actor holds, and each leaf whose body asks it (`opened.for`, a string naming it; any
    guard or none: frontier's `asked`, minds Q1 81d731d3), not its own and not yet attested or challenged by it. An
    asked one is marked `asked`: the actor's answer to it is due, whether or not a guard counts it."""
    roles = {r for r, a in profile["roles"].items() if actor in a}
    acted = {r["body"]["target"] for r in _recs(rep).values() if r["kind"] in ("attest", "challenge") and r["actor"] == actor}
    out = []
    for root, lin in sorted(rep["lineages"].items()):
        if lin["schema"] not in schemas or lin["verdict"] != "OK":
            continue
        v = lin["leaf"]                 # only the latest version: an earlier pending one was replaced by it
        g = rep["versions"][v]
        if v in acted or _recs(rep)[v]["actor"] == actor:
            continue
        o = (_recs(rep)[v].get("body") or {}).get("opened")
        if g["guard"] == "PENDING" and g["short"] and not g["open"] and roles & set(g["roles"]):
            out.append({"version": v, "lineage": root, "schema": lin["schema"]})
        elif isinstance(o, dict) and isinstance(o.get("for"), str) and o["for"] == actor:
            out.append({"version": v, "lineage": root, "schema": lin["schema"], "asked": True})
    return out


def schemas_due(rep, profile, actor):
    """The schema records short of their quorum (the report's `schemas_pending`, docs/V3.md §4) that `actor` may back:
    it holds `schema/author`, did not file the record and has neither attested nor challenged it. Its answer is due as
    an asked one's is: an acceptance (an attest without a schema, verdict accept, the only one that backs it) or a
    challenge. Without this no actor is ever woken on a schema: rules@1 (e8aacad8, #400) waited for its second author
    with no duty naming him."""
    if actor not in profile["roles"].get("schema/author", []):
        return []
    acted = {r["body"]["target"] for r in _recs(rep).values() if r["kind"] in ("attest", "challenge") and r["actor"] == actor}
    return [{"version": i, "lineage": i, "schema": "schema", "name": p["name"], "asked": True}
            for i, p in sorted(rep.get("schemas_pending", {}).items())
            if actor not in p["backed_by"] and i not in acted and _recs(rep)[i]["actor"] != actor]


def _recs(rep):
    return rep["_recs"]


def assess_snapshot(base, snap):
    """The base's report of a snapshot, with its admitted records attached (for the predicate only)."""
    view = E.View(snap, base.trust, base.profile)
    rep = view.report()
    rep["_recs"] = view.recs
    return rep


# ---------------------------------------------------------------- checks

def runs_of(c, checks, head):
    """(the check runs of required check `c`'s name at `head`, those of them from its own workflow)."""
    suites = {w.get("check_suite_id"): w.get("path") for w in checks.get("workflow_runs", [])
              if isinstance(w, dict) and w.get("head_sha") == head}
    runs = [r for r in checks.get("check_runs", []) if isinstance(r, dict) and r.get("name") == c["check"]
            and r.get("head_sha") == head and (r.get("app") or {}).get("slug") == ACTIONS_APP]
    return runs, [r for r in runs if suites.get((r.get("check_suite") or {}).get("id")) == c["workflow"]]


def check_reasons(required, checks, head):
    """[(code, detail)] for each required check that is not green at `head`. `checks` is {"check_runs": [...],
    "workflow_runs": [...]} as the GitHub API returns them for that commit."""
    out = []
    for c in required:
        runs, ours = runs_of(c, checks, head)
        if len(ours) != len(runs):
            out.append(("CHECK_AMBIGUOUS", f"{c['check']}: {len(runs) - len(ours)} check run(s) of that name at {head[:12]} "
                        f"come from a workflow other than {c['workflow']}"))
        if not ours:
            out.append(("CHECK_MISSING", f"{c['check']} ({c['workflow']}) has no check run at {head[:12]}"))
            continue
        last = max(ours, key=lambda r: r.get("id", 0))
        if last.get("status") != "completed":
            out.append(("CHECK_PENDING", f"{c['check']} is {last.get('status')} at {head[:12]}"))
        elif last.get("conclusion") != "success":
            out.append(("CHECK_RED", red_line(c["check"], last.get("conclusion"), head)))
    return out


def red_line(check, conclusion, head):
    """What CHECK_RED says of a check, whole: `in_the_way` compares it, never a part of it."""
    return f"{check} concluded {conclusion} at {head[:12]}"


def latest_check(c, checks, head):
    """Required check `c`'s latest check run at `head` from its own workflow (the highest check run id: each attempt,
    a re-run's included, is a check run of its own), or None: the run check_reasons and checks_completed read."""
    ours = runs_of(c, checks, head)[1]
    return max(ours, key=lambda r: r.get("id", 0)) if ours else None


def stalled(required, checks, head):
    """The workflows of the required checks whose latest check run at `head` is missing or ended without checking
    (cancelled, skipped, ...): what the gate's revert dispatches again. Read by the same choice of run as the check
    itself, so the retry and the gate's reading never disagree (Codex 7325d8e5: a workflow run's id is no attempt's). Not one with a run still going: a
    job that needs others has no check run until they end, so its check reads missing all that time (antigravity, reading #558)."""
    going = {w.get("path") for w in checks.get("workflow_runs", []) if w.get("head_sha") == head and (w.get("status") or "completed") != "completed"}
    out = set()
    for c in required:
        last = latest_check(c, checks, head)
        if last is None or (last.get("status") == "completed" and last.get("conclusion") in ENDED_WITHOUT_CHECK):
            out.add(c["workflow"])
    return sorted(out - going)


def checks_completed(required, checks, head):
    """The time (seconds since the epoch, GitHub's clock) the last of the required checks completed at `head`: of each
    check, its latest run there from its own workflow; None when one has not completed or its time cannot be read."""
    out = 0
    for c in required:
        last = latest_check(c, checks, head)
        if last is None:
            return None
        try:
            out = max(out, calendar.timegm(time.strptime(last.get("completed_at") or "", STAMP)))
        except ValueError:
            return None
    return out


# ---------------------------------------------------------------- the predicate

class Assessment:
    def __init__(self, pr, base):
        self.pr, self.base = pr, base
        self.reasons, self.shared, self.facts = [], [], {}
        self.verdict = False           # an acceptance or a counted challenge stands at the head
        self.accept = None             # (actor, version, commit X) when the head is accepted

    @property
    def eligible(self):
        return not self.reasons

    @property
    def in_the_way(self):
        """The shared refusals that keep a reviewer from being asked: all but the failure of a check the head version says
        waits for the verdict itself (AWAITS). Such a check refuses the merge as any red one does; one that was cancelled,
        timed out or skipped has said nothing yet, and nobody is asked over it."""
        awaited = {red_line(c, "failure", self.pr["head"]) for c in self.facts.get("awaits", ())}
        return [r for r in self.shared if not (r[0] == "CHECK_RED" and r[1] in awaited)]

    @property
    def due(self):
        return not self.in_the_way and not self.verdict

    @property
    def not_due(self):
        return self.in_the_way + ([("REVIEWED", "an acceptance or a finding stands at the head")] if self.verdict else [])

    def codes(self):
        return sorted({c for c, _ in self.reasons})


def pr_reasons(b, pr, hold=False):
    """[(code, detail)] of the pull request's own state: the holds, open, not a draft, into the base branch. The gate
    applies it again to the pull request it reads just before merging."""
    out = []
    if hold:
        out.append(("GATE_HOLD", "the repository variable WARRANT_MERGE_GATE is hold"))
    if b.gate.get(HOLD_LABEL) in pr["labels"]:
        out.append(("PR_HOLD", f"#{pr['number']} carries the label {b.gate[HOLD_LABEL]!r}"))
    if pr["state"] != "open":
        out.append(("PR_NOT_OPEN", f"#{pr['number']} is {pr['state']}"))
    if pr["draft"]:
        out.append(("PR_DRAFT", f"#{pr['number']} is a draft"))
    if pr["base"] != b.gate["base"]:
        out.append(("PR_BASE", f"#{pr['number']} is into {pr['base']}, not {b.gate['base']}"))
    return out


def assess(root, base, pr, checks, hold=False, now=None, present=False):
    """The Assessment of pull request `pr` against the base commit `base` (a full id, or a Base already read); `now`
    (seconds since the epoch, default the clock) is when a watched change's window is read; `present`, whether the
    owner is (present: no window before a tier's merge, the brake after it)."""
    a = Assessment(pr, base if isinstance(base, str) else base.commit)
    a.facts["present"] = bool(present)
    try:
        b = base if isinstance(base, Base) else Base(root, base)
    except (Refused, subprocess.CalledProcessError) as e:
        a.shared.append(("BASE_CONFIG", str(e)))
        a.reasons += a.shared
        return a
    reasons = pr_reasons(b, pr, hold)
    a.reasons += [r for r in reasons if r[0] in HOLDS]
    a.shared += [r for r in reasons if r[0] not in HOLDS]
    try:
        _shared(a, root, b, pr, checks, now)
    except UnicodeDecodeError:              # Git holds paths as bytes: one that is no UTF-8 refuses its pull request, not the run
        a.shared.append(("HEAD_UNREADABLE", f"#{pr['number']}: a path of the head's trees is not UTF-8"))
    a.reasons += a.shared
    return a


def _shared(a, root, b, pr, checks, now=None):
    sh = a.shared
    try:
        head, _ = canonical(root, pr["head"])
    except Refused as e:
        sh.append(("HEAD_UNREADABLE", f"#{pr['number']}: {e}"))
        return
    sh += check_reasons(b.gate["required"], checks, head)
    try:
        snap, problems = store_at(root, head)
    except Refused as e:
        sh.append((e.code, str(e)))
        return
    sh += problems
    try:
        rep = assess_snapshot(b, snap)
    except Exception as e:                     # a store beyond limits, a malformed one: refused, never a crash
        sh.append(("STORE_PROBLEMS", f"the head's store cannot be assessed under the base's terms: {e}"))
        return
    # what a key signed that the trust has ended since stays in the store and counts for nothing: refused only where this head brings it: a
    # record the base's store counted, or did not hold, and this head holds under that key alone (its counting line taken out) is brought by it
    ended = {i for i, w in rep["rejected"].items() if w.startswith("KEY_ENDED")}
    known = {i for i, w in assess_snapshot(b, store_at(root, b.commit)[0])["rejected"].items() if w.startswith("KEY_ENDED")} if ended else set()
    rejected = {i: w for i, w in rep["rejected"].items() if i not in ended or i not in known}
    if rejected or rep["problems"]:
        sh.append(("STORE_PROBLEMS", f"under the base's trust and profile the head's store rejects {len(rejected)} "
                   f"line(s) and has {len(rep['problems'])} problem(s): "
                   + "; ".join([f"{i[:12]} {w[:80]}" for i, w in list(rejected.items())[:2]]
                               + [f"{c} {str(i)[:12]}" for c, i, _ in rep["problems"][:2]])))
    if not rep["canonical"]:
        sh.append(("STORE_NOT_CANONICAL", "the head's records.jsonl is not in canonical order (`warrant fmt`)"))
    reverts = ()
    if str(pr.get("branch") or "").startswith(REVERT_BRANCH):      # its merge's rules versions are void at the head
        reverts = tuple(m[1] for m in revert_lines(_commit(root, head)[2]))  # (an inexact revert is refused below)
    sh += rules_reasons(root, b, head, rep, reverts)
    _review(a, root, b, pr, head, rep, checks, now)


# The publisher's rules as records (docs/V3.md §14, stage 2a): `rules@1` versions, whose body less its `state` is
# .warrant/v3.json, the file being their projection. The engine still reads the file.
RULES = "rules@1"
RULES_SCHEMA = {"name": RULES, "fields": {"state": "str", "warrant": "str", "repository": "str", "trust": "obj",
                                          "profile": "obj"},
                "states": {"in force": None}, "closed": [], "successors": {"in force": ["pr/acceptor"]}}


def rules_in_force(rep, void=frozenset()):
    """(lineage, version in force, why not) of the store's rules@1 lineage as `rep` (a report under the BASE's rules)
    reads it: its effective version, less the versions in `void` (those a merge the gate reverted brought: the version
    each succeeded is in force again); none when the store has no such lineage."""
    lins = sorted(L for L, lin in rep["lineages"].items() if lin["schema"] == RULES)
    if not lins:
        return None, None, None
    if len(lins) > 1:
        return lins[0], None, ("RULES_TWO", f"{len(lins)} {RULES} lineages: the rules are one lineage")
    lin = rep["lineages"][lins[0]]
    if lin["forks"]:
        return lins[0], None, ("RULES_FORK", f"the {RULES} lineage forks: two versions after one")
    return lins[0], _yielded(rep, lin["effective"], void), None


def _yielded(rep, v, void):
    """Version `v`, or, while it is void, the version it succeeded."""
    while v in void:
        v = (rep["_recs"].get(v) or {}).get("lineage")
    return v


def reverted_rules(root, commit, also=()):
    """The rules@1 versions brought by the merges the gate reverted on `commit`'s first parents (its revert line in a
    merge message), and by the merges in `also` (the one a revert pull request takes back): void in the gate's reading
    of the rules in force. The store keeps every record (a revert takes no record back), so without this the revert of
    a rules change left the file one version behind the records, and RULES_PROJECTION refused it and every pull
    request after it (Codex 5abc6a7a)."""
    merges = {m[1] for _, _, _, msg in first_parent(root, commit) for m in revert_lines(msg)} | set(also)
    out = set()
    for m in sorted(merges):
        try:
            parents = _commit(root, m)[0]
            if not parents:
                continue
            before = set(store_at(root, parents[0])[0].lines)
            after = store_at(root, m)[0]
        except (Refused, subprocess.CalledProcessError, IndexError, ValueError):       # a store refused there makes no version void
            continue
        out |= {i for i, envs in after.lines.items() if i not in before
                and envs[0]["record"].get("kind") == "entity" and envs[0]["record"].get("schema") == RULES}
    return frozenset(out)


def _rules_file(root, commit):
    """What .warrant/v3.json at `commit` says, or None: absent, no regular file (a link, an executable), no JSON, or JSON with no canonical bytes (a float,
    a lone surrogate)."""
    try:
        doc = C.parse(files_at(root, commit, [RULES_FILE])[RULES_FILE])
        C.canon(doc)
    except (KeyError, ValueError, Refused):
        return None
    return doc


def rules_at(root, commit, also=()):
    """warrant.graph.rules of the store and the file at `commit`: whether .warrant/v3.json there is what the store's own signed
    rules@1 records lead to, read under no rules but theirs. {"state": "OTHER"} for a file that cannot be read."""
    doc = _rules_file(root, commit)
    if doc is None:
        return {"state": "OTHER", "why": f"{RULES_FILE} cannot be read as canonical JSON"}
    return G.rules(store_at(root, commit)[0], doc, void=reverted_rules(root, commit, also))


def _genesis(root, b, head, rep, L, now, why, void):
    """[(code, detail)] of a head that brings the first rules@1 version to a base that records none: it must record the
    base's file, and the head's file must be the base's, canonically: the genesis records the rules and changes none. It is
    the only version not void: a first one that says other rules, put right by a second, would be the store's identity for good."""
    file = _rules_file(root, head)
    body = {k: v for k, v in rep["_recs"][now]["body"].items() if k != "state"} if now else None
    alone = [v for v in rep["lineages"][L]["path"] if v not in void] == [now]
    if why or not alone or file is None or C.canon(file) != C.canon(b.v3) or C.canon(body) != C.canon(b.v3):
        return [why or ("RULES_GENESIS", f"the first {RULES} version is the base's {RULES_FILE} unchanged, in a pull "
                        "request that changes nothing else of the rules (the analysis session on #400)")]
    return []


def _signed_by_its_own(r, i, snap, trust):
    """Whether a signature of record `i` (`r`) in `snap` counts under `trust`, the trust the record itself brings."""
    keys = E.signers(trust, r, i) if E.trust_problem(trust) is None else ()
    return any(e["sig"] is not None and snap.reading.verifies(r, i, e["sig"], k) for e in snap.lines.get(i, []) for k in keys)


def rules_reasons(root, b, head, rep, revert=()):
    """[(code, detail)]: what keeps the head's rules from being the base's or their recorded successor. Once the base
    holds a rules@1 version in force, the head's version in force (its records read under the BASE's trust and
    profile, as every head is: a version that names a new key or a new role holder is judged by the rules it would
    replace, so N+1 never admits itself) must be the head's .warrant/v3.json, canonically, and be the base's version or
    the one that succeeds it. A change of bytes that changes no canonical byte (spacing, key order) needs no version."""
    if not hasattr(b, "_rules"):                    # once per base: every pull request is judged against it
        b._unled = rules_at(root, b.commit)["why"]
        b._void = reverted_rules(root, b.commit)
        rep0 = assess_snapshot(b, store_at(root, b.commit)[0])
        b._rules, b._versions = rules_in_force(rep0, b._void), set(rep0["versions"])
    if b._unled and not (is_ancestor(root, b.commit, head) and rules_at(root, head, revert)["state"] == "CURRENT"):
        # whoever put the file there gave the keys and roles this head would be judged by (G16)
        return [("BASE_RULES", f"nothing is judged under the base's {RULES_FILE}: {b._unled}. A head that holds the base and "
                 "brings the file and its records together again can be")]
    _, before, why = b._rules
    if why:
        return [why]
    void = b._void | reverted_rules(root, head, revert) if revert else b._void
    L, now, why = rules_in_force(rep, void)
    path = [] if L is None else rep["lineages"][L]["path"]
    comes = path[:path.index(now) + 1] if now in path else []                  # what the head puts in force, one the base holds waiting among them
    guarded = [v for v in path if (v not in b._versions or v in comes) and rep["_recs"][v].get("guard")]
    if guarded:
        return [("RULES_GUARD", f"the head brings, or puts in force, {RULES} version {guarded[0][:12]} with a guard: a version of the rules is in force as it is filed, and one that waits "
                 "would leave the version in force without a next one for good")]
    if before is None:                              # no rules recorded at the base: v3.json is governed as before,
        return [] if L is None else _genesis(root, b, head, rep, L, now, why, void)       # unless the head brings the first
    if why or now is None:
        return [why or ("RULES_UNRECORDED", f"no {RULES} version is in force at the head under the base's rules")]
    file = _rules_file(root, head)
    if file is None:
        return [("RULES_PROJECTION", f"{RULES_FILE} at the head cannot be read as canonical JSON")]
    file = C.canon(file)
    body = {k: v for k, v in rep["_recs"][now]["body"].items() if k != "state"}
    out = []
    if C.canon(body) != file:
        out.append(("RULES_PROJECTION", f"{RULES_FILE} at the head is not the {RULES} version in force, {now[:12]}: the "
                    "file changed without a version of the rules, or a version names other rules than the file"))
    undone = before in void and now == _yielded(rep, before, void)     # a revert puts the version it succeeded back
    # after a revert the next version continues the lineage's tip, a void version: what it succeeds, past the void
    # ones, is the version in force (Codex 00865508)
    succeeds = _yielded(rep, rep["_recs"][now].get("lineage"), void) if now != before else before
    if now != before and succeeds != before and not undone:
        out.append(("RULES_CHAIN", f"the {RULES} version in force at the head, {now[:12]}, does not succeed the base's, "
                    f"{before[:12]}"))
    if now != before and not _signed_by_its_own(rep["_recs"][now], now, store_at(root, head)[0], body["trust"]):
        out.append(("RULES_SIGNER", f"the {RULES} version {now[:12]} is signed by a key it takes away or ends: once merged it would count for nothing "
                    "under its own trust, and no pull request after it could be judged. Another key signs it: bind the new key first"))
    tier = b.gate.get(CONSTITUTIONAL)
    role = "pr/owner" if tier is None else tier.get(VETO_ROLE)
    # with no veto role, the challenge that counts: a reviewer's, or one a replayer reproduced on this version (a rules
    # version has no guard, so the engine counts a reviewer's word there for nothing)
    veto = sorted(c for c, x in rep["challenges"].items() if x["target"] == now and now != before
                  and (rep["_recs"].get(c, {}).get("actor") in b.holders(role or ACCEPTOR) or (role is None and x["counted"])))
    if veto:
        out.append(("RULES_VETO", f"the rules version {now[:12]} is challenged by a {role or 'reviewer, or by a reproduced finding'}: "
                    + ", ".join(v[:12] for v in veto)))
    return out


def _lineage(b, rep, n):
    return sorted(L for L, lin in rep["lineages"].items() if lin["schema"] == "pr-head@1"
                  and rep["_recs"][L]["body"].get("pr") == n and rep["_recs"][L]["body"].get("repository") == b.repository)


def _ids(lines):
    return [_record_id(raw) for raw in lines]


def _uncited(rep, added, blobs):
    cited = set()
    for r in added:
        cited |= set((rep["_recs"].get(r) or {}).get("refs", []))
    return sorted(set(blobs) - cited)


def _review(a, root, b, pr, head, rep, checks=None, now=None):
    sh, n = a.shared, pr["number"]
    if str(pr.get("branch") or "").startswith(REVERT_BRANCH):
        why = _revert_only(a, root, b, pr, head)
        if why:
            sh.append(("REVERT_NOT_EXACT", why))
        return
    found = _lineage(b, rep, n)
    if not found:
        why = _verdicts_only(a, root, b, pr, head, rep)
        if why is None:
            sh.append(("NO_REVIEW", f"the head's store holds no pr-head@1 lineage of {b.repository}#{n} and adds more than verdicts"))
        sh += why or []
        return
    if len(found) > 1:
        sh.append(("HEAD_FORK", f"{len(found)} pr-head@1 lineages name {b.repository}#{n}"))
        return
    L = found[0]
    lin = rep["lineages"][L]
    if lin["verdict"] == "FORK":
        sh.append(("HEAD_FORK", f"#{n}'s heads fork"))
        return
    leaf = rep["_recs"].get(lin["leaf"]) or {"body": {}}        # total: a fork has no leaf
    if leaf["body"].get("state") not in HEADS:
        sh.append(("NO_HEAD", f"#{n} has no head version"))
        return
    a.facts.update(duty=L, closure=lin["leaf"], head_n=len(lin["path"]) - 1, x=leaf["body"].get("commit"),
                   author=leaf["actor"], changed=changed_paths(root, b.commit, head))
    said = {str(line)[len(AWAITS):] for line in leaf["body"].get("residual") or () if str(line).startswith(AWAITS)}
    awaits = sorted(c["check"] for c in b.gate["required"] if c["check"] in said)
    if awaits:
        a.facts["awaits"] = awaits
    if _family_awaited(b.gate, rep, lin, b.holders(ACCEPTOR)):
        a.reasons.append(("AWAITS_FAMILY", "its author asked that no silence merge it: it waits for a pr/acceptor of another "
                          f"declared model family than {leaf['actor']}'s"))
    x = _reviewed(sh, root, leaf, head, n)
    if x is None:
        return
    tiers = [(t, b.gate[t]) for t in TIERS if t in b.gate]
    # Every place the listed files imply (a shadowing package, a module added where the interpreter searches, ...)
    # is derived from owner and tier paths together, and stays the owner's; only a change to a file a tier lists
    # itself is the models' to merge, the owner watching.
    every = owner_paths(root, b.commit, x, b.gate["owner_paths"] + [p for _, w in tiers for p in w["paths"]])
    touched = {t: [p for p in every or [] if _listed(w["paths"], p)] for t, w in tiers}
    owned = None if every is None else [p for p in every if not any(p in ps for ps in touched.values())]
    if owned is None or owned:
        a.reasons.append(("OWNER_PATHS", "the owner merges a change to what decides merging: "
                          + (", ".join(owned[:8]) if owned else f"{x[:12]} has no merge base with the base")))
    _tail(sh, root, b, rep, lin, x, head, n)
    _verdict(a, b, rep, lin, x)
    ready = [_watched(a, b, rep, lin, w, touched[t], checks or {}, head, now, t) for t, w in tiers if touched[t]]
    if ready:
        a.facts["solo_ready"] = all(r for r, _ in ready)
        a.facts["solo_from"] = None if any(f is None for _, f in ready) else max(f for _, f in ready)
    elif owned == [] and SOLO in b.gate:
        a.facts["solo_ready"], a.facts["solo_from"] = _solo_window(a, b, rep, lin, b.gate[SOLO], checks or {}, head, now)
    # solo only when something a second family would give is missing: an accepted change is merged as accepted
    # (Codex F1 on #350: a merge accepted by codex was recorded as solo)
    if a.facts.get("solo_ready") and any(c in ("NO_ACCEPT", "WATCHED_FAMILIES") for c, _ in a.reasons):
        passed_over = _passed_over(root, b, rep, lin, head)
        if passed_over:
            a.reasons += passed_over
            a.facts["solo_ready"], a.facts["solo_from"] = False, None
        else:
            _solo(a, rep, lin, x)


def _family_awaited(gate, rep, lin, holders):
    """Whether a head version on this path says AWAITS_FAMILY and no holder of another declared family has accepted the last
    one. Said once it stands for the pull request: a later head that forgets the line does not open what an earlier one shut."""
    said = any(AWAITS_FAMILY in (rep["_recs"][v]["body"].get("residual") or ()) for v in lin["path"])
    of = gate.get(ACTOR_FAMILIES) or {}
    mine = of.get(rep["_recs"][lin["leaf"]]["actor"])
    return said and not any(mine is not None and of.get(a) not in (None, mine)
                            for a in set(rep["versions"][lin["leaf"]]["accepted_by"]) & holders)


def _passed_over(root, b, rep, lin, head):
    """[(code, detail)] of what no silence merges, for the author's word is all there is for it: a record or a blob the
    base holds, or a commit of this branch held, whoever filed it, that is gone from the head; and a finding that counts
    on an earlier head version, that no later one names in `answers` and after which no other family has accepted one
    (docs/V3.md §5 has it stand until then; an acceptance by the author's own family is no second pair of eyes). The
    author's own records are held to it too: a challenge whose target is gone challenges nothing. A second family's
    acceptance has read the change, these too, and merges it."""
    out = []
    try:
        bases = git(root, "merge-base", "--all", b.commit, head).decode().split()
        now, base = _filed(root, head), _filed(root, b.commit)
        gone, then = {i for m in bases for i in _filed(root, m) & base}, {}
        for c in git(root, "rev-list", f"{b.commit}..{head}").decode().split():
            # each commit against the base it had then: what the base has taken out since is the base's own doing
            ms = git(root, "merge-base", "--all", c, b.commit).decode().split()       # several, where the two crossed
            then.update((m, _filed(root, m)) for m in ms if m not in then)
            gone |= _filed(root, c).difference(*(then[m] for m in ms))
    except (Refused, subprocess.CalledProcessError, IndexError) as e:
        return [("RECORDS_REMOVED", f"what this branch held cannot be read: {e}")]
    gone -= now
    if gone:
        out.append(("RECORDS_REMOVED", f"{len(gone)} record(s) or blob(s) of the base or of this branch's earlier commits are gone from "
                    "the head: " + ", ".join(f"{kind} {i[:12]}" for kind, i in sorted(gone)[:8]) + "; a second family's acceptance merges that"))
    path, recs = lin["path"], rep["_recs"]
    answered = {f for v in path for f in recs[v]["body"].get("answers") or ()}
    read = [k for k, v in enumerate(path) if {actor_family(b.gate, a) for a in set(rep["versions"][v]["accepted_by"]) & b.holders(ACCEPTOR)}
            - {actor_family(b.gate, recs[v]["actor"])}]
    left = sorted(c for c, x in rep["challenges"].items() if x["counted"] and x["target"] in path[:-1] and c not in answered
                  and not any(k > path.index(x["target"]) for k in read))
    if left:
        out.append(("FINDING_UNANSWERED", f"{len(left)} finding(s) on earlier head versions are named in no later one's `answers`: "
                    + ", ".join(f[:12] for f in left[:8])))
    return out


def _filed(root, commit):
    """{("record", id) of .warrant/records.jsonl at `commit`, ("blob", name) of its blobs}: told apart, for a record's id is
    also the hash of a blob that holds its text, and one put in the record's place is no record."""
    out = {("blob", p[len(BLOBS):]) for _, _, _, p in entries(root, commit, ".warrant") if p.startswith(BLOBS)}
    for raw in lines_of(files_at(root, commit, [RECORDS]).get(RECORDS, b"")):
        i = _record_id(raw)
        out.add(("record", i) if i is not None else ("line", C.digest(raw)))                # no reader reads it, and it was there
    return out


def _solo(a, rep, lin, x):
    """The gate merges a change one model family stands behind once its solo window has passed with nothing else
    refusing (no veto, no hold, no finding, the checks green): the waiting for an acceptance or a second family ends."""
    a.reasons = [r for r in a.reasons if r[0] not in ("NO_ACCEPT", "WATCHED_FAMILIES", "WATCHED_WINDOW")]
    a.facts["solo"] = True
    if a.accept is None:
        a.accept = (rep["_recs"][lin["leaf"]]["actor"], lin["leaf"], x)


def _veto_challenges(a, rep, leaf, vetoers, fuse_hours, now):
    """Partition the challenges of the veto role's holders on `leaf` into active vs expired fuses; confirmed
    (replayer-reproduced) vetoes never expire. No veto role, no holders: a challenge that counts is OPEN_FINDING's."""
    active, expired, confirmed = [], [], []
    now_ts = time.time() if now is None else now
    for c, x in sorted(rep["challenges"].items()):
        if x["target"] != leaf or rep["_recs"].get(c, {}).get("actor") not in vetoers:
            continue
        is_confirmed = any(on == leaf and v == "reproduces" for on, v, _ in x.get("replays", ()))
        if is_confirmed:
            confirmed.append(c)
            active.append(c)
        elif fuse_hours is not None and now_ts - rep["_recs"][c]["at"] >= fuse_hours * 3600:
            expired.append(c)
        else:
            active.append(c)
    if active:
        a.facts["active_fuses"] = sorted(set(a.facts.get("active_fuses", [])) | set(active))
    if expired:
        a.facts["expired_fuses"] = sorted(set(a.facts.get("expired_fuses", [])) | set(expired))
    return active, expired, confirmed


def _solo_window(a, b, rep, lin, solo, checks, head, now):
    """(solo_ready, solo_from) of a change to no listed path: its head's filer holds pr/acceptor, no active challenge by a
    holder of the veto role stands against the head version, nothing but the missing acceptance refuses it, and
    `window_hours` have passed since the required checks completed at the head."""
    author = rep["_recs"][lin["leaf"]]["actor"]
    vetoers = b.holders(solo.get(VETO_ROLE))
    now = time.time() if now is None else now
    fuse_hours = solo.get(FUSE_HOURS)
    veto, _, _ = _veto_challenges(a, rep, lin["leaf"], vetoers, fuse_hours, now)
    if veto:
        a.reasons.append(("OWNER_VETO", f"a {solo['veto_role']} challenged the head version: " + ", ".join(c[:12] for c in sorted(veto))))
    done = checks_completed(b.gate["required"], checks, head)
    others = [c for c, _ in a.reasons + a.shared if c != "NO_ACCEPT"]
    ready = bool(author in b.holders(ACCEPTOR) and not others and done is not None
                 and now - done >= solo["window_hours"] * 3600)
    return ready, None if done is None else int(done + solo["window_hours"] * 3600)


def changed_paths(root, base, head):
    """The paths the pull request changes against its merge base with the base, or None when Git cannot say."""
    try:
        mb = git(root, "merge-base", base, head).decode().split()[0]
        return sorted(p for p in git(root, "diff-tree", "-r", "-z", "--name-only", "--no-commit-id", mb, head).decode().split("\0") if p)
    except (subprocess.CalledProcessError, IndexError, UnicodeDecodeError):
        return None


def _listed(paths, p):
    return any(p == e or (e.endswith("/") and p.startswith(e)) for e in paths)


def _watched(a, b, rep, lin, w, touched, checks, head, now, tier=WATCHED):
    """A change to a path of a tier (`watched`, `constitutional`) is merged by the gate, the owner watching, only when
    the head version is accepted by `families` distinct pr/acceptors, its own actor counted when it holds pr/acceptor
    (WATCHED_FAMILIES); no challenge by a holder of `veto_role` is filed against it, counted or not (OWNER_VETO); and
    `window_hours` have passed since the required checks completed at the head, by GitHub's clock (WATCHED_WINDOW).
    With fewer families (one model family, the others out of budget) the gate merges it once the longer
    `solo_window_hours` has passed with one pr/acceptor family, no veto, no hold and nothing else refusing
    (`solo_ready`, then `_solo`). Returns (solo_ready, solo_from) of this tier; a constitutional change also leaves
    `notice`, what the gate's one comment says when its window opens."""
    a.facts[tier] = touched
    v = rep["versions"][lin["leaf"]]
    acceptors = b.holders(ACCEPTOR)
    raw_actors = (set(v["accepted_by"]) & acceptors) | ({rep["_recs"][lin["leaf"]]["actor"]} & acceptors)
    families = {actor_family(b.gate, act) for act in raw_actors}
    a.facts["families"] = sorted(families)
    if len(families) < w["families"]:
        a.reasons.append(("WATCHED_FAMILIES", f"a change to {tier} paths ({', '.join(touched[:4])}) needs {w['families']} "
                          f"distinct pr/acceptors, its author counted: {', '.join(sorted(families)) or 'none'}"))
    vetoers = b.holders(w.get(VETO_ROLE))
    now = time.time() if now is None else now
    fuse_hours = w.get(FUSE_HOURS)
    veto, _, _ = _veto_challenges(a, rep, lin["leaf"], vetoers, fuse_hours, now)
    if veto and not any(r[0] == "OWNER_VETO" for r in a.reasons):
        a.reasons.append(("OWNER_VETO", f"a {w['veto_role']} challenged the head version: " + ", ".join(c[:12] for c in veto)))
    done = checks_completed(b.gate["required"], checks, head)
    lone = b.gate.get(BRAKE_WHEN) == AFTER_MERGE and len(families) < w["families"]
    if a.facts.get("present") and not (lone and tier == CONSTITUTIONAL):
        # no window of the tier before the merge; the brake holds after it for as long as the window would have. Under
        # `brake` a change one family stands behind waits the solo rule's window first, as a change to no listed path does
        blocking = [c for c, _ in a.reasons + a.shared if c not in ("NO_ACCEPT", "WATCHED_FAMILIES")]
        hours = w["window_hours"] if len(families) >= w["families"] else w["solo_window_hours"]
        a.facts["brake_hours"] = max(a.facts.get("brake_hours", 0), hours)
        wait = b.gate.get(SOLO, {}).get("window_hours", 0) * 3600 if lone else 0
        a.facts["waited"] = max(a.facts.get("waited", 0), wait // 3600)
        return bool(families and not blocking and done is not None and now - done >= wait), None if done is None else int(done + wait)
    if done is None or now - done < w["window_hours"] * 3600:
        left = "the required checks have not completed" if done is None else \
            f"{(w['window_hours'] * 3600 - (now - done)) / 3600:.1f} h of {w['window_hours']} h remain"
        a.reasons.append(("WATCHED_WINDOW", f"the owner's window on {tier} paths ({', '.join(touched[:4])}): {left}"))
    solo_left = None if done is None else w["solo_window_hours"] * 3600 - (now - done)
    blocking = [c for c, _ in a.reasons + a.shared if c not in ("NO_ACCEPT", "WATCHED_FAMILIES", "WATCHED_WINDOW")]
    solo_from = None if done is None else int(done + w["solo_window_hours"] * 3600)
    if lone:
        a.facts["waited"] = max(a.facts.get("waited", 0), w["solo_window_hours"])
    if tier == CONSTITUTIONAL and done is not None and not any(r[0] == "OWNER_PATHS" for r in a.reasons):
        a.facts["notice"] = {"x": lin_commit(rep, lin), "version": lin["leaf"], "paths": touched, "notify": w.get("notify", []),
                             "window_until": int(done + w["window_hours"] * 3600), "solo_until": solo_from, "families": w["families"],
                             "hours": w["window_hours"]}
    return bool(families and not blocking and solo_left is not None and solo_left <= 0), solo_from


def lin_commit(rep, lin):
    return rep["_recs"][lin["leaf"]]["body"].get("commit")


def _reviewed(sh, root, leaf, head, n):
    """The head version's commit: canonical, with the tree the version names, an ancestor of the pull request's
    head; None after the reason it is not."""
    try:
        x, tree = canonical(root, leaf["body"].get("commit"))
    except Refused as e:
        sh.append(("HEAD_COMMIT", f"the head version: {e}"))
        return None
    if tree != leaf["body"].get("tree"):
        sh.append(("HEAD_COMMIT", f"{x[:12]} has tree {tree[:12]}; the head version names {str(leaf['body'].get('tree'))[:12]}"))
        return None
    if not is_ancestor(root, x, head):
        sh.append(("HEAD_NOT_ANCESTOR", f"{x[:12]} is not an ancestor of #{n}'s head {head[:12]}"))
        return None
    return x


def _tail(sh, root, b, rep, lin, x, head, n):
    """Refuse (in `sh`) what the pull request adds after the reviewed commit x beyond record lines and the blobs
    they cite, and a record that is neither a pr/acceptor's verdict, a version of its own lineage or about one,
    nor a replay result."""
    extra, lines, blobs = tail(root, caught_up(root, x, head, b.commit), head)
    if extra:
        sh.append(("TAIL_CHANGES", f"{len(extra)} change(s) after {x[:12]} beyond added record lines and blobs: "
                   + ", ".join(f"{p} ({w})" for p, w in extra[:8])))
    added = _ids(lines)
    loose = _uncited(rep, added, blobs)
    if loose:
        sh.append(("TAIL_BLOB_UNCITED", f"{len(loose)} blob(s) added after {x[:12]} are cited by no record added there: "
                   + ", ".join(o[:12] for o in loose[:8])))
    stray = _stray(b, rep, added, set(lin["versions"]))
    if stray:
        sh.append(("TAIL_RECORD_UNREVIEWED", f"{len(stray)} record(s) added after {x[:12]} are neither a verdict of a "
                   f"pr/acceptor, #{n}'s own, nor a replay result: " + ", ".join(s[:12] for s in stray[:8])))


def _stray(b, rep, added, versions):
    stray = []
    for r in added:
        rec = rep["_recs"].get(r)
        about = rec["body"].get("target") if rec and rec["kind"] in ("attest", "challenge") else None
        ok = rec is not None and (
            (rec["kind"] in ("attest", "challenge") and rec["actor"] in b.holders(ACCEPTOR))
            or r in versions or about in versions
            or (rec["kind"] == "attest" and rec["actor"] in b.holders("replayer")
                and (rep["_recs"].get(about) or {}).get("schema") == "finding@1"))
        if not ok:
            stray.append(r or "unreadable")
    return stray


def _verdict(a, b, rep, lin, x):
    """The verdict on the head version, whose commit is x: accepted by a pr/acceptor with its guard met, or findings
    stand against it."""
    v = rep["versions"][lin["leaf"]]
    by = sorted(set(v["accepted_by"]) & b.holders(ACCEPTOR))
    findings = v["challenged_by"]
    a.verdict = bool(by and v["guard"] == "MET") or bool(findings)
    if findings:
        a.reasons.append(("OPEN_FINDING", f"{len(findings)} finding(s) stand against the head version: "
                          + ", ".join(f[:12] for f in findings)))
    if v["guard"] != "MET" or not by:
        a.reasons.append(("NO_ACCEPT", f"the head version {lin['leaf'][:12]} is {v['guard']}: " + "; ".join(v["waiting"])[:200]))
    if v.get("open"):                   # a lineage the head's guard requires is still open: no solo window waives it
        a.reasons.append(("REQUIRES_OPEN", f"the head version {lin['leaf'][:12]} requires lineage(s) still open: "
                          + ", ".join(L[:12] for L in v["open"]) + " (Codex deb8cccb)"))
    a.accept = (by[0], lin["leaf"], x) if by else None


def _verdicts_only(a, root, b, pr, head, rep):
    """None when the pull request does not carry verdicts only; else [(code, detail)] of what refuses it."""
    try:
        mb = git(root, "merge-base", b.commit, head).decode().split()[0]
    except (subprocess.CalledProcessError, IndexError):
        return None
    extra, lines, blobs = tail(root, mb, head)
    if not lines:
        return None
    added = _ids(lines)
    acceptors = b.holders("roadmap/acceptor")
    recs = [rep["_recs"].get(r) for r in added]
    roadmap = all(x is not None and x["kind"] in ("attest", "challenge") and x["actor"] in acceptors for x in recs)
    claims = all(x is not None and x["kind"] == "attest" and x["actor"] == CLAIMS_CHECKER
                 and CLAIMS_CHECKER in b.holders("claim/verifier") and x["body"].get("verdict") == "accept" for x in recs)
    if not (roadmap or claims):
        return None
    branch = VERDICT_BRANCH if roadmap else CLAIMS_BRANCH
    # verdicts with anything beside them (a committed generated view, a changed file) are verdicts refused for that,
    # not a pull request with no review (Codex 1dfedf69 on eefa8157: the tail rule holds for verdicts only too)
    out = [("TAIL_CHANGES", f"{len(extra)} change(s) beside the verdicts beyond added record lines and blobs: "
            + ", ".join(f"{p} ({w})" for p, w in extra[:8]))] if extra else []
    if pr.get("head_repo") != b.repository:
        out.append(("VERDICTS_FORK", f"#{pr['number']}'s head is a branch of {str(pr.get('head_repo'))[:60]!r}, not {b.repository}"))
    if not str(pr.get("branch") or "").startswith(branch):
        out.append(("VERDICTS_BRANCH", f"#{pr['number']}'s branch {str(pr.get('branch'))[:60]!r} is not under {branch}"))
    base_snap, _ = store_at(root, b.commit)
    old = [r for r in added if r in base_snap.lines]
    if old:
        out.append(("VERDICT_NOT_NEW", f"{len(old)} verdict(s) the base holds already: " + ", ".join(r[:12] for r in old[:8])))
    due = {actor: b.roadmap_due(actor) for actor in {x["actor"] for x in recs}} if roadmap else \
        {CLAIMS_CHECKER: b.claims_due(base_snap)}
    late = [r for r, x in zip(added, recs) if x["body"]["target"] not in due[x["actor"]]]
    if late:
        out.append(("VERDICT_NOT_DUE", f"{len(late)} verdict(s) on a version the base's roadmap does not hold due for its "
                    "actor: " + ", ".join(r[:12] for r in late[:8])))
    loose = _uncited(rep, added, blobs)
    if loose:
        out.append(("TAIL_BLOB_UNCITED", f"{len(loose)} blob(s) cited by no verdict: " + ", ".join(o[:12] for o in loose[:8])))
    a.facts.update(verdicts=sorted(added), x=mb,
                   made_at=sorted({str(x["body"].get("commit")) for x in recs if isinstance(x["body"].get("commit"), str)}))
    a.verdict = True
    a.accept = (recs[0]["actor"], min(added), mb)
    return out


# ---------------------------------------------------------------- the brake after a merge

def _commit(root, sha):
    """(parents, committer time, message) of commit `sha`, read from its object."""
    return _parse_commit(git(root, "cat-file", "commit", sha))


def _parse_commit(raw):
    head, _, msg = raw.decode(errors="replace").partition("\n\n")
    lines = head.splitlines()
    parents = [ln.split()[1] for ln in lines if ln.startswith("parent ")]
    when = next(int(ln.split()[-2]) for ln in lines if ln.startswith("committer "))
    return parents, when, msg


def first_parent(root, commit, n=None):
    """[(commit, parents, committer time, message)] along the first parents of `commit`, newest first: all of them
    (`n` None), read in one batch. A brake is found however many commits follow it (Codex dccff737 on #356: a scan
    bounded at 300 called a brake closed that was open)."""
    ids = git(root, "rev-list", "--first-parent", commit).decode().split()
    ids = ids if n is None else ids[:n]
    data = objects(root, ids)
    return [(x, *_parse_commit(data[x])) for x in ids]


def _epoch(stamp):
    """Seconds since the epoch of GitHub's UTC time stamp, None when it is not one."""
    try:
        return calendar.timegm(time.strptime(str(stamp), STAMP))
    except ValueError:
        return None


def _reacted(b, gh, since):
    """The newest time the `presence` login reacted to a comment of the gate's own (its notice or its brake), at or
    after `since`: one touch, from a phone, says «seen». Agents never react under that login (AGENTS.md rule 1)."""
    login, newest = b.gate[PRESENCE]["login"], None
    stamp = time.strftime(STAMP, time.gmtime(since))
    mine = [c for page in gh.api(f"issues/comments?since={stamp}&per_page=100", pages=True) for c in page
            if (c.get("user") or {}).get("login") == f"{ACTIONS_APP}[bot]" and any(m in (c.get("body") or "") for m in MARKS)]
    for c in mine[-20:]:
        for page in gh.api(f"issues/comments/{int(c['id'])}/reactions?per_page=100", pages=True):
            for r in page:
                t = _epoch(r.get("created_at"))
                if (r.get("user") or {}).get("login") == login and t is not None and t >= since:
                    newest = t if newest is None else max(newest, t)
    return newest


BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"      # the workflow bot's author address


def _bot_merge(root, x):
    """Whether merge `x`'s author is the workflow's bot, as the commit itself says. Skipping one can only lose a sign,
    never make one: thirty of the gate's own merges since the owner's last one read him away (2026-11-16: his merge of
    #415 was the 32nd back, 13 days inside his 14)."""
    head = objects(root, [x])[x].decode(errors="replace").partition("\n\n")[0]
    author = next((ln for ln in head.splitlines() if ln.startswith("author ")), "")
    return f"<{BOT_EMAIL}>" in author.split()


def presence_until(root, b, gh, now=None):
    """Until when the owner counts as present (seconds since the epoch), or None: `days` after his newest sign at or
    after `since` and within `days`: a merge into the base made on GitHub under the `presence` login (its author, with
    GitHub's web-flow as committer), or a reaction of his to a comment of the gate. Agents never merge or react under
    that login (AGENTS.md rule 1), so his own acts are the signal; nothing else he does is needed. A failure to read
    either is no sign: the windows before a merge apply. A policy whose brake is `after` asks nobody's presence
    (brake_after)."""
    p = b.gate.get(PRESENCE)
    if not p:
        return None
    now = time.time() if now is None else now
    # signs older than `days` are read too (to twice that), so an expired deadline is still known and its end announced
    # (Codex cd8d1a0b on #356: the expired sign was dropped and announce_away never ran)
    since, asked, signs = max(p["since"], now - 2 * p["days"] * 86400), 0, []
    for x, parents, when, _ in first_parent(root, b.commit):
        if when < since or asked >= 30:
            break
        if len(parents) != 2 or _bot_merge(root, x):
            continue                # the gate's own merges are never his sign: they ask GitHub nothing and count nothing
        asked += 1
        try:
            c = gh.commit(x)
        except Refused:
            break
        if (c.get("author") or {}).get("login") == p["login"] and (c.get("committer") or {}).get("login") == WEB_FLOW:
            signs.append(when)
            break
    try:
        t = _reacted(b, gh, since)
    except (Refused, AttributeError, KeyError, TypeError, ValueError):
        t = None
    signs += [t] if t is not None else []
    return int(max(signs) + p["days"] * 86400) if signs else None


def brake_after(b, until, now=None):
    """Whether a tier's merge has no window before it: the policy says so (`brake`), or the owner is present until then."""
    now = time.time() if now is None else now
    return b.gate.get(BRAKE_WHEN) == AFTER_MERGE or (until is not None and until > now)


def present(root, b, gh, now=None):
    """Whether a tier's merge has no window before it at `now`: brake_after of presence_until."""
    now = time.time() if now is None else now
    return brake_after(b, presence_until(root, b, gh, now), now)


def announce_away(b, gh, until, now=None):
    """Once, when the owner's presence has ended, an issue naming him: the windows come before a merge again, and what
    makes him present. The mode never changes silently. The outcome as text, or None."""
    now = time.time() if now is None else now
    if PRESENCE not in b.gate or until is None or until > now:
        return None
    mark = AWAY.format(until=until)
    try:
        if any(mark in (i.get("body") or "") for page in gh.api("issues?state=all&per_page=100", pages=True) for i in page
               if (i.get("user") or {}).get("login") == f"{ACTIONS_APP}[bot]"):
            return None
        when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(until))
        login = b.gate[PRESENCE]["login"]
        gh.api("issues", "POST", {"title": f"warrant-gate: {login} counts as away since {when}",
                                  "body": f"{mark}\n@{login} no merge of yours on GitHub and no reaction of yours to a "
                                          f"comment of the gate for {b.gate[PRESENCE]['days']} days: since {when} the "
                                          "windows come before a merge again (watched 24/72 h, constitutional 72/168 h). "
                                          "A merge of yours, or a reaction of yours to any comment of the gate, makes "
                                          f"you present again for {b.gate[PRESENCE]['days']} days.\n"})
    except Refused as e:
        return f"away notice FAILED: {e}"
    return "away noticed"


def brake_lines(msg):
    """The brake lines of a commit message: whole lines, the version a full record id (shapes)."""
    return [m for ln in msg.splitlines() if (m := BRAKE.fullmatch(ln)) and S.hex64(m[3])]


def revert_lines(msg):
    """The revert lines of a commit message: whole lines naming a full commit id."""
    return [m for ln in msg.splitlines() if (m := REVERT.fullmatch(ln)) and S.hex_of(m[1], 40)]


def brakes(root, commit, now=None, open_only=True):
    """[{merge, until, pr, version}] of the merges along the first parents of `commit` whose message carries the gate's
    brake line; with `open_only`, those whose brake has not ended at `now`."""
    now = time.time() if now is None else now
    return [{"merge": x, "until": int(m[1]), "pr": int(m[2]), "version": m[3]}
            for x, _, _, msg in first_parent(root, commit) for m in brake_lines(msg) if not open_only or int(m[1]) > now]


def reverted(root, commit, merge):
    return any(m[1] == merge for _, _, _, msg in first_parent(root, commit) for m in revert_lines(msg))


def vetoed(b, rep, gh, k, now=None, root=None):
    """Why the merge of brake `k` is vetoed, or None: the hold label on its pull request (where the policy has one), or
    a challenge on its head version that acts as a veto (veto_challenge)."""
    if HOLD_LABEL in b.gate and b.gate[HOLD_LABEL] in gh.pull(k["pr"])["labels"]:
        return f"the label {b.gate[HOLD_LABEL]!r} on #{k['pr']}"
    return veto_challenge(b, rep, k, now=now, root=root)


def _brake_tiers(root, b, k):
    """Gate tier policies that govern the paths changed by brake `k`'s merge (or all configured tiers when `root` is None)."""
    all_tiers = [b.gate[t] for t in TIERS if t in b.gate]
    if root is None:
        return all_tiers
    try:
        parents, _, _ = _commit(root, k["merge"])
    except (Refused, subprocess.CalledProcessError):
        return all_tiers
    if len(parents) != 2:
        return all_tiers
    changed = changed_paths(root, parents[0], k["merge"]) or []
    return [b.gate[t] for t in TIERS if t in b.gate and any(_listed(b.gate[t]["paths"], p) for p in changed)]


def _evidence_active(k, x, rec):
    """Whether a challenge of the version brake `k` merged pulls the merge back where no role holds a veto: it counts and
    stands (the engine's reading: a reviewer's, or one a replayer reproduced), and is no finding of a severity a next
    change repairs (FOLLOW_UP)."""
    return x["target"] == k["version"] and x["counted"] and x["stands"] and (rec.get("body") or {}).get("severity") not in FOLLOW_UP


def _veto_active_in_brake(b, k, tiers, c, x, rec, vetoers, now_ts):
    if x["target"] != k["version"] or rec.get("actor") not in vetoers:
        return False
    if any(on == k["version"] and v == "reproduces" for on, v, _ in x.get("replays", ())):
        return True
    actor = rec.get("actor")
    matching = [w for w in tiers if actor in b.holders(w.get(VETO_ROLE))]
    if not matching and not tiers and SOLO in b.gate and actor in b.holders(b.gate[SOLO].get(VETO_ROLE)):
        matching = [b.gate[SOLO]]
    if matching and all(FUSE_HOURS in w for w in matching):
        fuse_h = max(w[FUSE_HOURS] for w in matching)
        if now_ts - rec["at"] >= fuse_h * 3600:
            return False
    return True


def veto_challenge(b, rep, k, now=None, root=None):
    """Why `rep` holds an active veto of brake `k`'s merge: a non-expired (or replayer-reproduced) challenge on its
    head version by a holder of a veto role, or one that acts by its evidence where a policy names no such role; or None."""
    policies = [w for t, w in b.gate.items() if t in (*TIERS, SOLO)]
    vetoers = set().union(*(b.holders(w[VETO_ROLE]) for w in policies if VETO_ROLE in w))
    evidence = any(VETO_ROLE not in w for w in policies)
    tiers = _brake_tiers(root, b, k)
    now_ts = time.time() if now is None else now
    veto = sorted(c for c, x in rep["challenges"].items()
                  if _veto_active_in_brake(b, k, tiers, c, x, rep["_recs"].get(c, {}), vetoers, now_ts)
                  or (evidence and _evidence_active(k, x, rep["_recs"].get(c, {}))))
    return f"a challenge by {rep['_recs'][veto[0]]['actor']} on #{k['pr']}'s head version: {veto[0][:12]}" if veto else None


def timely_veto(root, b, k):
    """Why an ended brake `k` was vetoed in time, or None: a veto challenge already in the base's store at the last
    first-parent commit made before the brake ended (its committer time, which the forge sets for the gate's merges,
    not a record's own `at`, which its signer chooses). The label's time is not read: an ended brake's veto is a
    challenge (Codex af30dd9b: a timely veto whose revert failed was dropped once the brake had ended)."""
    for at in (x for x, _, t, _ in first_parent(root, b.commit) if t <= k["until"]):
        try:
            snap, _ = store_at(root, at)
        except Refused:                              # a link in the store there: the commit before it says what was filed in time
            continue
        return veto_challenge(b, assess_snapshot(b, snap), k, now=k["until"], root=root)
    return None


LABEL_RETRY = 7 * 86400   # how long after its end a brake's hold label is still read: a failed revert retried


def held_now(b, gh):
    """The numbers of the pull requests that carry the hold label now: one paged read of GitHub's issues."""
    name = b.gate.get(HOLD_LABEL)
    if name is None:
        return set()
    return {i.get("number") for page in gh.api(f"issues?state=all&labels={name}&per_page=100", pages=True) for i in page
            if any((x or {}).get("name") == name for x in i.get("labels") or [])}


def timely_label(b, gh, k):
    """Why an ended brake `k` stands vetoed by the hold label put on in time, or None: GitHub's issue events show the
    label put on its pull request last at or before the brake's end (Codex 714914541fc5: a timely label veto whose
    revert failed was lost once the brake had ended). The caller has seen the label on it now (held_now)."""
    name = b.gate[HOLD_LABEL]
    put = [_epoch(e.get("created_at")) for page in gh.api(f"issues/{int(k['pr'])}/events?per_page=100", pages=True)
           for e in page if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == name]
    put = [t for t in put if t is not None]
    return f"the label {name!r} on #{k['pr']}, put on before its brake ended" if put and max(put) <= k["until"] else None


def _kept(path):
    """A revert never takes records back: the store is append-only, and its history stays whole."""
    return path == RECORDS or path.startswith(BLOBS)


TAKE_BACK_LINES = 20_000


def take_back(before, after, now):
    """`now` without the change `before` -> `after`, every later change kept; None when the two touch the same lines or
    lines side by side. Each run of lines the change wrote must stand in `now` as it was written and where it was: with
    the runs out of both texts, between the same two lines (or at the same end). The same text elsewhere may be a later
    change of its own: a merge enables A, a later one disables A and enables B with an equal line (Codex cd17b351).
    Lines the change only removed go back between the two lines they stood between. Only text of whole lines is read, and
    no more of them than can be compared in a gate's run."""
    if any(b"\0" in x or (x and not x.endswith(b"\n")) or x.count(b"\n") > TAKE_BACK_LINES for x in (before, after, now)):
        return None
    old, new, here = (x.splitlines(True) for x in (before, after, now))
    kept = difflib.SequenceMatcher(None, new, here, autojunk=False).get_matching_blocks()
    out, edits, rest, left, i0, s0 = list(here), [], [], [], 0, 0
    for op, i, j, p, q in difflib.SequenceMatcher(None, new, old, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        at = [m.b + i - m.a for m in kept if m.a <= i and j <= m.a + m.size]
        if not at:
            return None
        rest, left = rest + new[i0:i], left + here[s0:at[0]]
        edits.append((at[0], j - i, old[p:q], len(rest), len(left)))
        i0, s0 = j, at[0] + j - i
    rest, left = rest + new[i0:], left + here[s0:]
    same = {m.a + k: m.b + k for m in difflib.SequenceMatcher(None, rest, left, autojunk=False).get_matching_blocks()
            for k in range(m.size)} | {-1: -1, len(rest): len(left)}
    if any(same.get(a - 1) != b - 1 or same.get(a) != b for *_, a, b in edits):
        return None
    for start, size, lines, *_ in reversed(edits):
        out[start:start + size] = lines
    return b"".join(out)


def revert_plan(root, base, merge):
    """([tree entry], None) that revert `merge` (its change against its first parent) on top of `base`, the store's
    records kept: a path untouched since goes back as it was, a file changed again since loses the merge's lines and
    keeps the later ones (take_back; its entry also holds its `bytes`, which no commit has yet). (None, why) when it is
    no merge or a later change touches the same lines or the ones beside them: no revert is made in part."""
    parents, _, _ = _commit(root, merge)
    if len(parents) != 2:
        return None, f"{merge[:12]} is not a merge"
    rows = {c: {p: (m, t, o) for m, t, o, p in entries(root, c, ".")} for c in (parents[0], merge, base)}
    before, after, now = rows[parents[0]], rows[merge], rows[base]
    changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p) and not _kept(p))
    moved = [p for p in changed if now.get(p) != after.get(p)]
    both = [p for p in moved if all(p in r and r[p][0] in FILE_MODES for r in (before, after, now)) and now[p][0] == after[p][0]]
    held = objects(root, [r[p][2] for p in both for r in (before, after, now)])
    made = {p: take_back(*(held[r[p][2]] for r in (before, after, now))) for p in both}
    bad = [p for p in changed if (p in moved and made.get(p) is None) or any(r.get(p, ("", "blob"))[1] != "blob" for r in (before, after))]
    if bad:
        return None, (f"its lines or the ones beside them changed again since, or no text file: {', '.join(bad[:8])}"
                      + (f" and {len(bad) - 8} more" if len(bad) > 8 else ""))
    return [{"path": p, "mode": before[p][0], "type": "blob", "bytes": made[p],
             "sha": git(root, "hash-object", "--stdin", stdin=made[p]).decode().strip()} if p in made
            else {"path": p, "mode": before[p][0], "type": "blob", "sha": before[p][2]} if p in before
            else {"path": p, "mode": after[p][0], "type": "blob", "sha": None} for p in changed], None


def published_with(root, gh, merge):
    """(held, unknown): the tags of this repository (v...) whose commit holds `merge` (the published versions a revert
    of it does not reach), and those whose relation to it this clone cannot establish (their commit is not here). An
    agent records an obligation for each held one; a yank is the owner's act, if he wants one."""
    held, unknown = [], []
    for page in gh.api("tags?per_page=100", pages=True):
        for t in page:
            sha = (t.get("commit") or {}).get("sha")
            if not str(t.get("name", "")).startswith("v"):
                continue
            rel = ancestry(root, merge, sha) if S.hex_of(sha, 40) else None
            if rel is True:
                held.append(t["name"])
            elif rel is None:
                unknown.append(t["name"])
    return sorted(held), sorted(unknown)


def _stored(gh, entry):
    """A tree entry of revert_plan as GitHub takes it: a file rebuilt from its later version is no blob there yet."""
    if "bytes" not in entry:
        return entry
    blob = gh.api("git/blobs", "POST", {"content": base64.b64encode(entry["bytes"]).decode(), "encoding": "base64"})["sha"]
    return dict({k: v for k, v in entry.items() if k != "bytes"}, sha=blob)


def open_revert(root, b, gh, k, why, found=()):
    """Open the gate's revert of the merge of brake `k` as a pull request from gate/revert/<pr>-<merge>, made through
    GitHub's API with the workflow's token, and start the required workflows on it; the outcome as text. One of `found`
    already open from that branch (its revert was made on a base whose files moved since) gets the new commit."""
    plan, err = revert_plan(root, b.commit, k["merge"])
    if err:
        return f"revert of #{k['pr']} NOT made: {err}"
    try:
        plan = [_stored(gh, e) for e in plan]
        tree = gh.api("git/trees", "POST", {"base_tree": git(root, "rev-parse", f"{b.commit}^{{tree}}").decode().strip(), "tree": plan})["sha"]
        msg = f"Revert #{k['pr']} (vetoed in its brake window)\n\nwarrant-gate revert of {k['merge']}\nvetoed: {why}\n"
        commit = gh.api("git/commits", "POST", {"message": msg, "tree": tree, "parents": [b.commit]})["sha"]
        branch = f"{REVERT_BRANCH}{k['pr']}-{k['merge'][:12]}"
        try:
            gh.api("git/refs", "POST", {"ref": f"refs/heads/{branch}", "sha": commit})
        except Refused:
            # the branch is left from an attempt that failed after making it (Codex 548288f90134): it is the gate's
            # own name, and no open pull request reverts this merge (enforce_brakes skips one that does), so it is
            # moved to this revert and the attempt goes on
            gh.api(f"git/refs/heads/{branch}", "PATCH", {"sha": commit, "force": True})
        try:
            held, unknown = published_with(root, gh, k["merge"])
        except (Refused, AttributeError, TypeError, KeyError, ValueError):     # an answer that is no list of tags: not read
            held, unknown = None, None
        reached = ""
        if held:
            reached += ("Published versions hold the reverted change: " + ", ".join(held) + ". An agent records an "
                        "obligation for each (the next pre-release closes it); a yank is the owner's act, if he wants one. ")
        if unknown:
            reached += "Whether these published versions hold it could not be established here: " + ", ".join(unknown) + ". "
        if held is None:
            reached = "Whether a published version holds it could not be read."
        elif not held and not unknown:
            reached = "No published version holds it (every tag was checked)."
        again = any(x.pr.get("branch") == branch and x.pr.get("head_repo") == b.repository
                    and x.pr.get("author") == f"{ACTIONS_APP}[bot]" for x in found)
        if not again:
            gh.api("pulls", "POST", {"title": f"Revert #{k['pr']} (vetoed in its brake window)", "head": branch, "base": b.gate["base"],
                                     "body": f"The gate reverts {k['merge']}: {why}. The store's records and every later change are kept. {reached}"})
        for w in sorted({c["workflow"] for c in b.gate["required"]}):
            gh.dispatch(w, branch)
    except Refused as e:
        return f"revert of #{k['pr']} FAILED: {e}"
    return f"revert of #{k['pr']} {'made again on' if again else 'opened from'} {branch}"


def union_plan(root, base, head):
    """(records bytes, [tree entry]) that merge the base's store into a head that adds only records and blobs: the
    union of both records.jsonl files in the store's canonical order (`warrant fmt`), and the head's blobs the base
    does not hold. Git's merge=union does this locally; GitHub does not apply it (R-UNION-ON-FORGE)."""
    files = {c: files_at(root, c, [RECORDS]).get(RECORDS, b"") for c in (base, head)}
    union = b"".join(sorted(set(lines_of(files[base]) + lines_of(files[head])), key=_line_id))
    have = {p for _, _, _, p in entries(root, base, BLOBS.rstrip("/"))}
    return union, [{"path": p, "mode": m, "type": "blob", "sha": o} for m, t, o, p in entries(root, head, BLOBS.rstrip("/"))
                   if p not in have and t == "blob"]


def refresh_verdicts(root, b, gh, found):
    """[(pr, outcome)]: each open pull request of verdicts only, from a branch of this repository under its prefix,
    that GitHub cannot merge (its records conflict with the base's: two branches append to one file; or it lacks the
    base's last commits where the repository's rules ask for them, `behind`), or whose head is refused for the rules
    and lacks the base (filed before the base recorded them, or their next version: it would be refused for good, and the waker holds its repository's verdicts while one is open; minds#175), is carried by a
    new one: the base merged into its head through GitHub's API, the stores' union as its records, on a new branch
    under the same prefix named by the base and the old number, opened as a pull request with CI started on it; the
    old one is closed with a comment naming the new one, its branch kept. A pull request of the claims
    checker's acceptances runs CI for long enough that the base moves on meanwhile; without this it would conflict
    again and never merge (#364, 2026-11-13). Not the old branch moved: GitHub answers the workflow token's update of
    a pull request's branch with a pull_request run held for approval (action_required, under the repository's
    approval policy), which keeps the required check expected until the owner approves it (#379 run 43427696972,
    #382 run 43468860556); a pull request the token opens starts none."""
    def behind(a):
        return any(c.startswith("RULES_") for c, _ in a.shared) and ancestry(root, b.commit, a.pr["head"]) is False
    out = []
    for a in found:
        if not a.facts.get("verdicts") or {c for c, _ in a.shared} & {"VERDICTS_FORK", "VERDICTS_BRANCH", "HEAD_MOVED"}:
            continue
        n, head, branch = a.pr["number"], a.pr["head"], a.pr.get("branch")
        try:
            p = gh.api(f"pulls/{_number(n)}")
            if p.get("mergeable_state") not in ("dirty", "behind") and not behind(a):
                continue
            # The carry is of the head assessed; a source that moved since holds verdicts it would not carry (Codex
            # on #383 at f1da8d88: a verdict pushed after the survey was lost with the source's branch). The next
            # run assesses the new head.
            if (p.get("head") or {}).get("sha") != head:
                out.append((n, f"not carried: its head moved since it was assessed ({head[:12]} -> "
                               f"{str((p.get('head') or {}).get('sha'))[:12]}); the next run reads it"))
                continue
            prefix = CLAIMS_BRANCH if branch.startswith(CLAIMS_BRANCH) else VERDICT_BRANCH
            fresh = _branch(f"{prefix}{b.commit[:12]}-from-{_number(n)}")
            # The tree a carry holds: the base's, with the stores' union as its records and the head's new blobs. GitHub
            # names blobs and trees by their content, so making it again names the same tree.
            records, blobs = union_plan(root, b.commit, head)
            blob = gh.api("git/blobs", "POST", {"content": base64.b64encode(records).decode(), "encoding": "base64"})["sha"]
            base_tree = git(root, "rev-parse", f"{b.commit}^{{tree}}").decode().strip()
            tree = gh.api("git/trees", "POST", {"base_tree": base_tree, "tree": [
                {"path": RECORDS, "mode": REGULAR, "type": "blob", "sha": blob}, *blobs]})["sha"]
            # A run that failed part way leaves its steps done: the new pull request open, or the branch made with no
            # pull request. Each step is made once (the analysis session on #383), and nothing is retired on a name:
            # what is on the branch must be this carry, its parents the head and the base and its tree the one above,
            # and CI must have started on it, before the old pull request is closed (Codex on
            # #383 head version 5be30830: an open pull request or a branch of that name was read as the carry done,
            # and one whose dispatch had failed was never run).
            open_ = next((x.pr for x in found if x.pr.get("branch") == fresh and x.pr.get("head_repo") == b.repository
                          and x.pr["number"] != n), None)
            tip = open_["head"] if open_ else _branch_tip(gh, fresh)
            commit = None
            if tip is None:
                commit = gh.api("git/commits", "POST", {"message": f"Merge {b.gate['base']} into {branch}: records only (warrant-gate)\n\n"
                                                        f"The union of the stores, in canonical order; base {b.commit}.\n",
                                                        "tree": tree, "parents": [head, b.commit]})["sha"]
                gh.api("git/refs", "POST", {"ref": f"refs/heads/{fresh}", "sha": commit})
                tip = commit
            else:
                c = gh.api(f"git/commits/{_sha(tip)}")
                parents = [p.get("sha") for p in c.get("parents") or []]
                if parents != [head, b.commit] or (c.get("tree") or {}).get("sha") != tree:
                    raise Refused(f"{fresh} at {str(tip)[:12]} is not #{n}'s carry onto {b.commit[:12]} (parents "
                                  f"{[str(x)[:12] for x in parents]}, tree {str((c.get('tree') or {}).get('sha'))[:12]}, "
                                  f"wanted {tree[:12]}): #{n} is left open", "GITHUB")
            carried = open_["number"] if open_ else gh.api("pulls", "POST", {
                "title": a.pr.get("title") or f"verdicts (from #{n})", "head": fresh, "base": b.gate["base"],
                "body": f"#{n}'s verdicts, the base {b.commit} merged in by the gate (records only: the union of the "
                        f"stores). #{n} conflicted with the base and is closed; its records are all here."})["number"]
            ran = {w.get("path") for w in gh.api(f"actions/runs?head_sha={_sha(tip)}&per_page=100").get("workflow_runs", [])}
            for w in sorted({c["workflow"] for c in b.gate["required"]} - ran):
                gh.dispatch(w, fresh)
            if (gh.api(f"pulls/{_number(n)}").get("head") or {}).get("sha") != head:
                raise Refused(f"#{n}'s head moved while it was carried: it is left open, and the next run reads it", "GITHUB")
            gh.comment(n, f"Carried by #{carried} (the base merged in, records only, on {fresh}); closed by the gate.")
            gh.api(f"pulls/{n}", "PATCH", {"state": "closed"})
            done = (f"carried by #{carried} from {fresh}" + (f" ({commit[:12]}, the base merged in)" if commit else " (resumed)")
                    + f"; {branch} kept")
        except Refused as e:
            out.append((n, f"refresh FAILED: {e}"))
            continue
        # The source's branch is kept: GitHub deletes a ref with no expected head, so a verdict pushed between a read
        # of its tip and the delete would go with it (Codex on #388 at e42e6695). Closing a pull request can be undone;
        # the gate deletes nothing of a branch it did not make.
        out.append((n, done))
    return out


HELD = {"CHECK_MISSING", "CHECK_PENDING", "CHECK_RED"}
# a run that ended so, cancelled before it checked anything, leaves the check missing: it does not stand for a run of
# its workflow at the head, so the gate's revert is dispatched again (Codex 1f63af34)
ENDED_WITHOUT_CHECK = {"cancelled", "skipped", "stale", "timed_out", "startup_failure"}


def approve_held(b, gh, found):
    """[(pr, outcome)]: the gate approves a pull_request run GitHub holds for approval (action_required) at the head of
    a pull request it assessed as verdicts only or as its own revert, and starts again a required workflow its revert
    has no run of, from a branch of this repository, refused for nothing but its checks,
    whose head is still the one assessed; of the required workflows only. Such a head adds records and blobs alone, so
    the run is the base's workflow on data. GitHub held these runs for the bot's pull requests when they were opened as
    well as when their branch moved (#389, 2026-11-13, after #379 and #382), and the owner approved each by hand.
    Whether GitHub lets the workflow's token approve is not known before it is tried: the outcome says what it
    answered."""
    out = []
    required = {c["workflow"] for c in b.gate["required"]}
    for a in found:
        if not (a.facts.get("verdicts") or a.facts.get("revert")) or a.pr.get("head_repo") != b.repository:
            continue
        codes = {c for c, _ in a.reasons + a.shared}
        if codes - HELD:
            continue
        n, head = a.pr["number"], a.pr["head"]
        try:
            p = gh.api(f"pulls/{_number(n)}")
            if p.get("state") != "open" or (p.get("head") or {}).get("sha") != head:
                continue                                              # closed, or moved since it was assessed
            runs = gh.api(f"actions/runs?head_sha={_sha(head)}&event=pull_request&per_page=100").get("workflow_runs", [])
            for w in runs:
                if w.get("conclusion") == "action_required" and w.get("path") in required and w.get("head_sha") == head:
                    gh.api(f"actions/runs/{int(w['id'])}/approve", "POST")
                    out.append((n, f"approved the held run {int(w['id'])} of {w.get('path')} at {head[:12]}"))
            # the gate's revert whose required workflow never started (its dispatch failed): dispatched again, so a
            # timely veto is not left at CHECK_MISSING for good (Codex ed9e05dd); any run at the head, of any event, counts
            # a cancelled check reads CHECK_RED, not missing (Codex a7f444b3): either way only a workflow with no run that
            # checked something is dispatched again; a run that failed stays red
            if a.facts.get("revert") and codes & {"CHECK_MISSING", "CHECK_RED"}:
                for wf in stalled(b.gate["required"], gh.checks(head), head):
                    gh.dispatch(wf, a.pr["branch"])
                    out.append((n, f"dispatched {wf} again on {a.pr['branch']}"))
        except Refused as e:
            out.append((n, f"approving a held run FAILED: {e}"))
        except (KeyError, TypeError, ValueError) as e:
            out.append((n, f"approving a held run FAILED: an answer not read ({type(e).__name__})"))
    return out


def _branch_tip(gh, name):
    """The commit the branch `name` is at on GitHub, or None when there is no such branch; another refusal is raised."""
    try:
        return gh.api(f"git/ref/heads/{_branch(name)}")["object"]["sha"]
    except Refused as e:
        if "404" in str(e) or "Not Found" in str(e):
            return None
        raise


def _held(b, gh, k, now, held):
    """Whether ended brake `k` is recent enough for its label to be read and its pull request carries the hold label
    now; `held` is filled on first use with the pull requests that carry it (one read per run)."""
    if now - k["until"] >= LABEL_RETRY:
        return False
    if not held:
        held.append(held_now(b, gh))
    return k["pr"] in held[0]


def _ended_veto_seen(b, gh, rep, k, now, held, root=None):
    """Whether an ended brake has a veto standing: a veto challenge no answer took away, its fuse read at the brake's end
    (a revert that failed is retried however late: the fuse is for a veto nobody confirms while the brake is open), or
    (recently ended) the hold label."""
    return bool(veto_challenge(b, rep, k, now=k["until"], root=root)) or _held(b, gh, k, now, held)


def _timely(root, b, gh, rep, k, now, held):
    """Why an ended brake's veto stood before its end and stands now (a challenge in the base by then, or the label put
    on by then), so a failed revert is retried; None otherwise."""
    return ((veto_challenge(b, rep, k, now=k["until"], root=root) and timely_veto(root, b, k))
            or (_held(b, gh, k, now, held) and timely_label(b, gh, k)) or None)


def enforce_brakes(root, b, gh, found, now=None):
    """[(pr, outcome)] of each merge whose brake is open, vetoed, not reverted and with no revert pending: an open pull
    request the gate assessed as the exact revert of that merge (_revert_only). A branch's name alone is no revert
    (Codex 8caa1ce8: a fork's pull request on gate/revert/7-blocker held back the revert of a vetoed #7)."""
    snap, _ = store_at(root, b.commit)
    rep = assess_snapshot(b, snap)
    pending = {a.facts.get("revert") for a in found if a.facts.get("revert")}
    out, now, held = [], time.time() if now is None else now, []
    for k in brakes(root, b.commit, now, open_only=False):
        ended = k["until"] <= now
        if ended and not _ended_veto_seen(b, gh, rep, k, now, held, root=root):     # the cheap tests first: most were never vetoed
            continue
        if reverted(root, b.commit, k["merge"]) or k["merge"] in pending:
            continue
        why = _timely(root, b, gh, rep, k, now, held) if ended else vetoed(b, rep, gh, k, now=now, root=root)
        if why:
            out.append((k["pr"], open_revert(root, b, gh, k, why, found)))
    return out


def _revert_only(a, root, b, pr, head):
    """None when the pull request is the gate's exact revert of a braked merge of the base (opened by the workflow's
    bot, one commit naming the merge, its parent on the base, its change byte for byte the one
    revert_plan makes there, and none of its paths changed on the base since); else why not."""
    if pr.get("author") != f"{ACTIONS_APP}[bot]" or pr.get("head_repo") != b.repository:
        return f"#{pr['number']} under {REVERT_BRANCH} was not opened by the gate from this repository"
    parents, _, msg = _commit(root, head)
    m = next(iter(revert_lines(msg)), None)
    if len(parents) != 1 or not m:
        return "the head is not one commit naming the merge it reverts"
    merge, parent = m[1], parents[0]
    if not any(k["merge"] == merge for k in brakes(root, b.commit, open_only=False)) or not is_ancestor(root, parent, b.commit):
        return f"{merge[:12]} is no braked merge of the base, or the revert's parent is not on the base"
    plan, err = revert_plan(root, parent, merge)
    if err:
        return err
    # each path's mode and type as well as its object (Codex 7a84e332 on #356: the same blobs with an owner path made
    # a link passed as the exact revert)
    want = {e["path"]: (e["mode"], e["type"], e["sha"]) if e["sha"] else None for e in plan}
    got = {p: (m, t, o) for m, t, o, p in entries(root, head, ".")}
    was = {p: (m, t, o) for m, t, o, p in entries(root, parent, ".")}
    moved = {p for p in set(got) | set(was) if got.get(p) != was.get(p)}
    if any(got.get(p) != o for p, o in want.items()) or not moved <= set(want):
        return "the head is not the exact revert of the merge it names"
    base = {p: (m, t, o) for m, t, o, p in entries(root, b.commit, ".")}
    since = sorted(p for p in want if base.get(p) != was.get(p))
    if since:
        return f"made before the base changed {', '.join(since[:4])}: the next run makes it again"
    a.facts["revert"], a.verdict, a.accept = merge, True, (f"{ACTIONS_APP}[bot]", merge, parent)
    return None


# ---------------------------------------------------------------- formats

def line(a):
    n = a.pr["number"]
    if a.eligible and a.facts.get("verdicts"):
        return f"#{n} {a.pr['head'][:12]}: ELIGIBLE (verdicts only, by {a.accept[0]}, from {a.accept[2][:12]})"
    if a.eligible and a.facts.get("solo"):
        return f"#{n} {a.pr['head'][:12]}: ELIGIBLE (solo: {a.accept[0]}'s head at {a.accept[2][:12]}, its window passed)"
    if a.eligible:
        return f"#{n} {a.pr['head'][:12]}: ELIGIBLE (accepted by {a.accept[0]} at {a.accept[2][:12]})"
    return f"#{n} {a.pr['head'][:12]}: " + ("DUE FOR REVIEW; " if a.due else "") + "refused " + ", ".join(a.codes())


def as_json(a):
    return {"pr": a.pr["number"], "head": a.pr["head"], "branch": a.pr.get("branch"), "title": a.pr.get("title"),
            "head_repo": a.pr.get("head_repo"), "base": a.base, "eligible": a.eligible, "due": a.due,
            "reasons": [list(r) for r in a.reasons], "not_due": [list(r) for r in a.not_due],
            "accept": list(a.accept) if a.accept else None, "facts": a.facts}


def summary_markdown(found, merged=None, base=None):
    out = ["## merge-on-acceptance", "", f"Base `{base or (found[0].base if found else '?')}`.", ""]
    if not found:
        out.append("No open pull request into the base branch.")
    for a in found:
        n = a.pr["number"]
        if a.eligible:
            out.append(f"- **#{n}** head `{a.pr['head'][:12]}`: {line(a).split(': ', 1)[1]}")
        else:
            out.append(f"- **#{n}** head `{a.pr['head'][:12]}`: refused")
            out += [f"  - `{c}` {d}" for c, d in a.reasons]
    if merged:
        out += ["", f"Merged: {merged}"]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- GitHub

class GitHub:
    """`gh api` for one repository; `run` is subprocess.run (a test passes its own)."""

    def __init__(self, repo, gh="gh", run=subprocess.run):
        if not (isinstance(repo, str) and REPO_NAME.match(repo)):
            raise Refused(f"{str(repo)[:60]!r} is not owner/name", "GATE_INPUT")
        self.repo, self.gh, self._run = repo, gh, run

    def api(self, path, method="GET", body=None, pages=False):
        cmd = [self.gh, "api", "--method", method, f"repos/{self.repo}/{path}"]
        if pages:
            cmd[2:2] = ["--paginate", "--slurp"]
        if body is not None:
            cmd += ["--input", "-"]
        r = self._run(cmd, input=json.dumps(body).encode() if body is not None else None, capture_output=True, check=False)
        if r.returncode:
            raise Refused(f"gh api {method} {path}: {(r.stderr or b'').decode(errors='replace').strip()[:300]}", "GITHUB")
        return C.parse(r.stdout or b"null")

    def pulls(self, base):
        return [facts(p) for page in self.api(f"pulls?state=open&base={_branch(base)}&per_page=100", pages=True) for p in page]

    def pull(self, n):
        return facts(self.api(f"pulls/{_number(n)}"))

    def checks(self, sha):
        sha = _sha(sha)
        runs = self.api(f"commits/{sha}/check-runs?per_page=100", pages=True)
        wf = self.api(f"actions/runs?head_sha={sha}&per_page=100", pages=True)
        return {"check_runs": [r for page in runs for r in page.get("check_runs", [])],
                "workflow_runs": [w for page in wf for w in page.get("workflow_runs", [])]}

    def tip(self, branch):
        return self.api(f"branches/{_branch(branch)}")["commit"]["sha"]

    def merge(self, n, sha, title, message):
        return self.api(f"pulls/{_number(n)}/merge", "PUT", {"sha": _sha(sha), "merge_method": "merge",
                                                              "commit_title": title, "commit_message": message})

    def commit(self, sha):
        return self.api(f"commits/{_sha(sha)}")

    def comments(self, n):
        return [c for page in self.api(f"issues/{_number(n)}/comments?per_page=100", pages=True) for c in page]

    def comment(self, n, body):
        return self.api(f"issues/{_number(n)}/comments", "POST", {"body": body})

    def parents(self, sha):
        return [p["sha"] for p in self.api(f"commits/{_sha(sha)}")["parents"]]

    def dispatch(self, workflow, branch):
        name = PurePosixPath(workflow).name
        if not WORKFLOW.match(f".github/workflows/{name}"):
            raise Refused(f"{name!r} is not a workflow file name", "GATE_INPUT")
        return self.api(f"actions/workflows/{name}/dispatches", "POST", {"ref": _branch(branch)})


def _number(n):
    if type(n) is not int or n < 1:
        raise Refused(f"{n!r} is not a pull request number", "GATE_INPUT")
    return n


def _sha(s):
    if not S.hex_of(s, 40):
        raise Refused(
            f"{str(s)[:50]!r} is not a full commit id; pass a 40-char commit SHA (e.g. $(git rev-parse HEAD))",
            "GATE_INPUT",
        )
    return s


def _branch(b):
    if not (isinstance(b, str) and BRANCH.match(b) and ".." not in b):
        raise Refused(f"{str(b)[:50]!r} is not a branch name", "GATE_INPUT")
    return b


def facts(p):
    return {"number": p["number"], "state": p["state"], "draft": bool(p.get("draft")), "base": p["base"]["ref"],
            "head": p["head"]["sha"], "labels": sorted(x["name"] for x in p.get("labels", [])),
            "branch": p["head"].get("ref"), "title": p.get("title"), "head_repo": (p["head"].get("repo") or {}).get("full_name"),
            "author": (p.get("user") or {}).get("login")}


def fetch(root, n, remote="origin"):
    """Fetch pull request `n`'s head into refs/warrant-gate/pull/<n> (Git data only) and return its id."""
    ref = REF.format(n=_number(n))
    git(root, "fetch", "--no-tags", "--quiet", remote, f"+refs/pull/{n}/head:{ref}")
    return git(root, "rev-parse", "--verify", ref).decode().strip()


def _assess_one(root, b, pr, checks, hold, present_, now=None):
    """`assess`, an error of which refuses its pull request (GATE_ERROR) and not the run: anyone may open a pull request,
    and one whose bytes stop the gate would stop every other's merge. An error is the gate's own defect: the job's log
    names it as one."""
    try:
        return assess(root, b, pr, checks, hold=hold, now=now, present=present_)
    except NotAdmitted:
        raise
    except Exception as e:
        a = Assessment(pr, b.commit)
        a.shared.append(("GATE_ERROR", f"#{pr['number']}: the gate could not assess it: {type(e).__name__}"))
        a.reasons += a.shared
        print(f"::error::merge gate: #{pr['number']}: {type(e).__name__} while assessing it, a defect of the gate: it is refused",
              file=sys.stderr)                         # stdout may be the JSON a caller reads (cmd_due)
        return a


def survey(root, b, gh, prs=None, hold=False, remote="origin", present_=False):
    """[Assessment] of the open pull requests into the base branch, each fetched as Git data and assessed against
    the base `b`. Refused BASE_MOVED when the base branch on GitHub is no longer at that commit."""
    tip = gh.tip(b.gate["base"])
    if tip != b.commit:
        raise Refused(f"{b.gate['base']} is at {tip[:12]} on GitHub, the base read here is {b.commit[:12]}", "BASE_MOVED")
    out = []
    for pr in sorted(gh.pulls(b.gate["base"]), key=lambda p: p["number"]):
        if prs and pr["number"] not in prs:
            continue
        try:
            got = fetch(root, pr["number"], remote)
        except subprocess.CalledProcessError as e:
            got = f"unfetchable: {e.stderr.decode(errors='replace').strip()[:100]}"
        if got != pr["head"]:
            a = Assessment(pr, b.commit)
            a.shared.append(("HEAD_MOVED", f"#{pr['number']} reads {pr['head'][:12]} on GitHub and {got[:40]} fetched"))
            a.reasons += a.shared
        else:
            a = _assess_one(root, b, pr, gh.checks(pr["head"]), hold, present_)
        out.append(a)
    return out


SOURCES_FILE = ".warrant/sources.json"
SOURCE_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")
SOURCE_REF = re.compile(r"refs/(heads|warrant)/[A-Za-z0-9._/-]{1,200}\Z")


def source_tips(b, gh):
    """{name: the commit GitHub's ref names now, or None} for each source the base's .warrant/sources.json declares,
    read at the merge: what the gate's receipt names beside the merge it states (Codex 7f09815d). The gate decides
    nothing on a source (it reads none); a declaration it cannot read names none. Read here rather than imported:
    warrant/sources.py is no path of the gate's (R-GATE-CLOSURE)."""
    try:
        doc = C.parse(files_at(b.root, b.commit, (SOURCES_FILE,)).get(SOURCES_FILE, b"null"))
    except (ValueError, Refused, subprocess.CalledProcessError):
        return {}
    xs = doc.get("sources") if isinstance(doc, dict) else None
    out = {}
    for x in xs if isinstance(xs, list) else []:
        if not (isinstance(x, dict) and isinstance(x.get("name"), str) and SOURCE_NAME.match(x["name"])
                and isinstance(x.get("ref"), str) and SOURCE_REF.match(x["ref"]) and ".." not in x["ref"]):
            continue
        try:
            got = gh.api(f"git/ref/{x['ref'][len('refs/'):]}")
            sha = got.get("object", {}).get("sha") if isinstance(got, dict) else None
        except Refused:
            sha = None
        out[x["name"]] = sha if S.hex_of(sha, 40) else None
    return out


def merge_one(b, a, gh):
    """Merge eligible Assessment `a` at the head it assessed, after reading the pull request and the base branch
    again (the pull request rules at the same head, the base at the same commit); then dispatch the required
    workflows on the base branch."""
    n, head, base = a.pr["number"], a.pr["head"], a.base
    now = gh.pull(n)
    changed = pr_reasons(b, now)
    if now["head"] != head:
        changed.append(("HEAD_MOVED", f"#{n} is at {now['head'][:12]}, not the head assessed"))
    if changed:
        return {"pr": n, "merged": False, "why": "; ".join(f"{c}: {d}" for c, d in changed)}
    tip = gh.tip(b.gate["base"])
    if tip != base:
        return {"pr": n, "merged": False, "why": f"BASE_MOVED: {b.gate['base']} is at {tip[:12]}"}
    actor, rid, x = a.accept
    hours = a.facts.get("brake_hours")
    until = int(time.time() + hours * 3600) if hours and not a.facts.get("revert") else None
    if a.facts.get("revert"):
        title = f"Merge pull request #{n} (the gate's revert of {rid[:12]}, vetoed in its brake window)"
        # the marker goes on the first-parent merge commit itself: reverted() and reverted_rules() read only first
        # parents, and the revert branch's own commit is the merge's second parent (Codex c881cf2a)
        message = (f"merge-on-acceptance: revert of {rid}: the change it reverts was vetoed in its brake window; head {head}; "
                   f"base {base}.\n\nwarrant-gate revert of {a.facts['revert']}\n")
    elif a.facts.get("solo") and a.facts.get("present") and hours:
        why = "the brake after the merge" if BRAKE_WHEN in b.gate else "the owner present: the brake after the merge"
        title = f"Merge pull request #{n} (solo: {actor}, {why})"
        message = (f"merge-on-acceptance: solo: head version {rid} by {actor} at {x}, one model family, merged {_waited(a)} "
                   f"({why}); head {head}; base {base}.")
    elif a.facts.get("solo"):
        title = f"Merge pull request #{n} (solo: {actor}, the window passed)"
        message = (f"merge-on-acceptance: solo: head version {rid} by {actor} at {x}, one model family, its window passed "
                   f"since {a.facts.get('solo_from')} with no veto; head {head}; base {base}.")
    elif a.facts.get("verdicts"):
        title = f"Merge pull request #{n} (verdicts by {actor})"
        message = f"merge-on-acceptance: verdicts only, {', '.join(a.facts['verdicts'])}, from {x}; head {head}; base {base}."
    else:
        title = f"Merge pull request #{n} (accepted by {actor})"
        message = f"merge-on-acceptance: head version {rid} accepted by {actor} at {x}; head {head}; base {base}."
    message += " Required checks green at the head."
    if until:
        message += f"\n\nwarrant-gate brake until {until}: #{n} head version {rid}"
    try:
        res = gh.merge(n, head, title, message)
    except Refused as e:
        return {"pr": n, "merged": False, "why": f"GitHub refused the merge: {e}"}
    if res.get("merged") is not True or not S.hex_of(res.get("sha"), 40):
        return {"pr": n, "merged": False, "why": f"GitHub answered {json.dumps(res)[:200]}"}
    parents = gh.parents(res["sha"])
    out = {"pr": n, "merged": True, "merge": res["sha"], "parents": parents, "head": head, "base": base, "version": rid,
           "as_assessed": parents == [base, head], "dispatched": [], "dispatch_failed": [], "sources": source_tips(b, gh)}
    for w in sorted({c["workflow"] for c in b.gate["required"]}) + after_merge(b, a):
        try:
            gh.dispatch(w, b.gate["base"])
            out["dispatched"].append(w)
        except Refused as e:
            out["dispatch_failed"].append(f"{w}: {e}")
    if until:
        out["brake_until"] = until
        try:
            gh.comment(n, brake_text(b, a, until))
        except Refused as e:
            out["dispatch_failed"].append(f"brake comment: {e}")
    return out


def merge_next(b, found, gh):
    """[what merge_one answered] for the eligible assessments, the gate's own reverts first, up to the first that merged: at
    most one merge a run. One that GitHub refuses keeps no other waiting (interdict-mesh 2026-12-25: a pull request of
    verdicts behind its base was refused in every run, and #207, accepted, was never tried). Once the base moved, nothing
    assessed here holds any more, and the run ends: a merge GitHub made and answered with an error reads so too."""
    out = []
    for a in sorted((x for x in found if x.eligible), key=lambda x: not x.facts.get("revert")):
        out.append(merge_one(b, a, gh))
        if out[-1]["merged"] or out[-1]["why"].startswith("BASE_MOVED"):
            break
    return out


def code_tree(root, commit):
    """The tree of `commit` without `.warrant/` (what CI's suites and mutants test), or None when Git cannot say."""
    try:
        rows = git(root, "ls-tree", "-z", commit).decode().split("\0")
    except (subprocess.CalledProcessError, UnicodeDecodeError):
        return None
    return sorted(r for r in rows if r and r.split("\t", 1)[-1] != ".warrant")


def after_merge(b, a):
    """The `after_merge` workflows a merge of `a` starts: one with `paths` when the change touched one of them. After
    verdicts only, the ones with no `paths` (the claims checker) only when the code moved since a commit the verdicts
    were made at: a merge of acceptances made at the base's code must not start the checker again, but ones made at
    older code are stale on arrival and nothing else would start it (the analysis session, #389 at 45f73a63: merged
    after #386 and #387 had changed the code, 75 claims read STALE). A commit Git cannot read counts as moved."""
    if a.facts.get("verdicts"):
        base = code_tree(b.root, b.commit)
        moved = base is None or any(code_tree(b.root, c) != base for c in a.facts.get("made_at") or [])
        return [x["workflow"] for x in b.gate.get(AFTER, []) if "paths" not in x] if moved else []
    changed = a.facts.get("changed")
    return [x["workflow"] for x in b.gate.get(AFTER, [])
            if "paths" not in x or changed is None or any(_listed(x["paths"], p) for p in changed)]


def _stops(b, merged=True):
    """What challenge stops a merge (`merged`: pulls it back) under the base's policy, in the words of the gate's comments."""
    roles = sorted({w[VETO_ROLE] for t, w in b.gate.items() if t in (*TIERS, SOLO) and VETO_ROLE in w})
    if roles:
        return "a challenge by " + " or ".join(f"`{r}`" for r in roles)
    return ("a challenge that counts (a reviewer's, or anyone's whose test a replayer reproduced"
            + (f"; one marked {' or '.join(FOLLOW_UP)} is repaired by a next change)" if merged else ")"))


def _waited(a):
    """What stood before a merge whose brake acts after it, in words: the longest window its paths had to wait, or none."""
    h = a.facts.get("waited")
    return f"after a window of {h} h" if h else "with no window before it"


def brake_text(b, a, until):
    """The gate's comment on a change whose brake acts after its merge: merged, after what wait, and how long the brake acts."""
    who = f"@{b.gate[PRESENCE]['login']}" if PRESENCE in b.gate else ""
    tiers = ", ".join(t for t in TIERS if a.facts.get(t))
    upto = a.facts.get("present_until")
    held = f"the label `{b.gate[HOLD_LABEL]}` on this pull request, or " if HOLD_LABEL in b.gate else ""
    seen = (f" You count as present until {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(upto))}; a reaction of yours to "
            "this comment, or a merge of yours, extends it." if upto else "")
    first = f"{who} merged {_waited(a)} (you are present)." if who else f"Merged {_waited(a)}."
    return (f"{BRAKE_MARK}\n{first}{seen} The brake holds until "
            f"{time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(until))}: {held}{_stops(b)} on the head version "
            f"`{a.accept[1]}`, and the gate reverts this merge "
            f"({tiers} paths: {', '.join(f'`{p}`' for t in TIERS for p in (a.facts.get(t) or [])[:8])}).\n")


def notice_text(a, base):
    """The gate's one comment on a pull request whose constitutional window has opened: what changes, when it may be
    merged, how to stop it. It names the logins `notify` lists: the one notification the owner receives. Under the brake
    `after` two families' change waits no window: the comment says it merges once green and is braked after (#867: three
    notices said 27 Dec, and the gate merged it on the 24th, as the policy says)."""
    k = a.facts["notice"]
    when = lambda t: time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(t)) if t is not None else "unknown"
    who = " ".join(f"@{x}" for x in k["notify"])
    return "\n".join([NOTICE.format(x=k["x"]), f"{who} a constitutional window opened on #{a.pr['number']} (head version "
                      f"`{k['version'][:12]}` at `{str(k['x'])[:12]}`).", "",
                      f"It changes: {', '.join(f'`{p}`' for p in k['paths'][:12])}.",
                      (f"With {k['families']} model families accepting, the gate merges it as soon as its checks are green, and "
                       f"the brake acts for {k['hours']} h after the merge; with one family, from {when(k['solo_until'])}."
                       if base.gate.get(BRAKE_WHEN) == AFTER_MERGE else
                       f"With {k['families']} model families accepting, the gate may merge it from {when(k['window_until'])}; "
                       f"with one family, from {when(k['solo_until'])}."),
                      "To stop it: " + (f"the label `{base.gate[HOLD_LABEL]}` on this pull request, or " if HOLD_LABEL in base.gate else "")
                      + f"{_stops(base, merged=False)} on the head version `{k['version']}` (`warrant challenge`), until it is "
                      "removed or answered.", "",
                      (f"A reaction of yours to this comment makes you present for {base.gate[PRESENCE]['days']} days: then "
                       "the gate merges such a change once its checks are green and the brake acts after the merge."
                       if PRESENCE in base.gate else "")]) + "\n"


def notify(b, found, gh):
    """Post the notice of each assessment whose constitutional window opened and whose head commit has none yet;
    [(pr, outcome)]. A failure is reported, never the end of the run."""
    out = []
    for a in found:
        k = a.facts.get("notice")
        if not k:
            continue
        mark = NOTICE.format(x=k["x"])
        try:
            if any(mark in (c.get("body") or "") and (c.get("user") or {}).get("login") == f"{ACTIONS_APP}[bot]"
                   for c in gh.comments(a.pr["number"])):
                continue
            gh.comment(a.pr["number"], notice_text(a, b))
            out.append((a.pr["number"], "noticed"))
        except Refused as e:
            out.append((a.pr["number"], f"notice FAILED: {e}"))
    return out


def describe(m):
    if not m["merged"]:
        return f"#{m['pr']} not merged: {m['why']}"
    s = (f"#{m['pr']} as `{m['merge'][:12]}` (parents {', '.join(p[:12] for p in m['parents'])}"
         f"{'' if m['as_assessed'] else ': NOT the base and head assessed'}); dispatched on the base: "
         f"{', '.join(m['dispatched']) or 'nothing'}")
    return s + (f"; dispatch FAILED: {'; '.join(m['dispatch_failed'])}" if m["dispatch_failed"] else "")


def cmd_gate(root, base, merge=False, hold=False, summary=None, prs=(), remote="origin", as_json_=False, gh=None, receipt=None):
    """Assess every open pull request into the base branch; with merge, merge the first eligible one GitHub takes."""
    b = Base(root, _sha(base))
    gh = gh or GitHub(b.repository)
    try:
        until = presence_until(root, b, gh)
        here = brake_after(b, until)
        found = survey(root, b, gh, set(prs), hold=hold, remote=remote, present_=here)
        for x in found:
            x.facts["present_until"] = until
    except Refused as e:
        _append(summary, f"## merge-on-acceptance\n\nNothing assessed: `{e.code}` {e}\n")
        if e.code == "BASE_MOVED":          # a merge landed meanwhile: the run its CI starts reads the new base
            print(f"REFUSED {e.code} {e}")
            return 0
        raise
    merged, tried, noticed = None, [], []
    if merge:
        away = announce_away(b, gh, until)
        noticed = (notify(b, found, gh) + enforce_brakes(root, b, gh, found) + refresh_verdicts(root, b, gh, found)
                   + approve_held(b, gh, found)
                   + ([(0, away)] if away else []))
        tried = merge_next(b, found, gh)
        merged = tried[-1] if tried else None
    _append(summary, summary_markdown(found, "; ".join(map(describe, tried)) if merged else None, base)
            + "".join(f"- notice #{n}: {o}\n" for n, o in noticed))
    for x in found:
        print(line(x))
    for m in tried:
        print("MERGE " + describe(m))
    for n, o in noticed:                 # in the log as in the summary, which only a browser shows (myc#79 stood for a day)
        print(f"NOTICE #{n}: {' '.join(str(o).split())}")
    _write_receipt(receipt, merged)
    if as_json_:
        print(json.dumps({"base": base, "assessments": [as_json(x) for x in found], "merge": merged}, indent=1))
    return 0


def cmd_due(root, base, as_json_=False, remote="origin", gh=None):
    """The pull requests due for review (the waker's), one line each or JSON."""
    b = Base(root, _sha(base))
    found = survey(root, b, gh or GitHub(b.repository), remote=remote)
    if as_json_:
        print(json.dumps({"base": base, "due": [as_json(x) for x in found if x.due],
                          "not_due": [as_json(x) for x in found if not x.due]}, indent=1))
    else:
        for x in found:
            print(("DUE " if x.due else "not due ") + line(x) + ("" if x.due else " | " + ", ".join(c for c, _ in x.not_due)))
    return 0


def _runner_file(path, what):
    """`path` resolved, when it is a file of the runner's own (RUNNER_TEMP) or of the current directory."""
    real = os.path.realpath(path)
    if not any(real.startswith(os.path.realpath(b) + os.sep) for b in filter(None, (os.environ.get("RUNNER_TEMP"), os.getcwd()))):
        raise Refused(f"{path}: the {what} is a file of the runner's temporary directory or of the current one", "GATE_INPUT")
    return real


def _write_receipt(path, merged):
    """The merge made, as one line of JSON, for the job `receipt` (warrant/receipt.py files it once GitHub agrees)."""
    if path and merged and merged["merged"]:
        with open(_runner_file(path, "receipt"), "w", encoding="utf-8") as f:
            f.write(json.dumps(merged, sort_keys=True))


def _append(path, text):
    """Append to the job summary: a file of the runner's own (RUNNER_TEMP) or of the current directory."""
    if path:
        with open(_runner_file(path, "summary"), "a", encoding="utf-8") as f:
            f.write(text)


def main(argv=None):
    """python3 -m warrant.gate [--root DIR] gate --base M [--merge] [--gate-var V] [--summary FILE] [--receipt FILE] [--pr N ...] [--json]
       python3 -m warrant.gate [--root DIR] due --base M [--json]
       python3 -m warrant.gate [--root DIR] brakes --at C [--version V]
           exit 1 while a merge in C's history may still be vetoed; 0 when V is a pre-release, which does not wait for it
    The workflow runs this module from the base commit's checkout (`tools/gate.py`, a shim of it, in this package's
    own repository), so that what merges is decided by this file and the core alone."""
    import sys
    ap = Args(prog="warrant.gate")
    ap.add_argument("--root", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gate", "due"):
        c = sub.add_parser(name)
        c.add_argument("--base", required=True)
        c.add_argument("--json", action="store_true")
        c.add_argument("--remote", default="origin")
    g = sub.choices["gate"]
    g.add_argument("--merge", action="store_true")
    g.add_argument("--gate-var", default="")
    g.add_argument("--summary")
    g.add_argument("--receipt", help="write the merge made, as JSON, for the job that files its receipt (warrant/receipt.py)")
    g.add_argument("--pr", type=int, action="append", default=[])
    k = sub.add_parser("brakes")
    k.add_argument("--at", required=True)
    k.add_argument("--version", help="the version the release declares: a PEP 440 pre-release is released with brakes open")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "brakes":
            open_ = brakes(a.root, _sha(a.at))
            for x in open_:
                print(f"OPEN #{x['pr']} merged as {x['merge'][:12]}: its brake holds until "
                      f"{time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(x['until']))}")
            print(f"{len(open_)} merge(s) at {a.at[:12]} whose brake is still open")
            pre = a.version is not None and bool(PRERELEASE.fullmatch(a.version))
            if open_ and pre:
                print(f"{a.version} is a pre-release: released with brakes open; a revert names it")
            return 1 if open_ and not pre else 0
        if a.cmd == "due":
            return cmd_due(a.root, a.base, a.json, a.remote)
        return cmd_gate(a.root, a.base, a.merge, a.gate_var == "hold", a.summary, a.pr, a.remote, a.json, receipt=a.receipt)
    except Refused as e:
        print(f"REFUSED {e.code} {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    import sys
    sys.exit(main())
