"""Pins: the bytes an acceptance names, compared with a Git tree of the receiver's (G14).

An acceptance names its `files`, {path: git blob} (a symlink's as `link:<blob>`). Each is compared with one commit's
tree:

    UNCHANGED  the same bytes at the same path;
    MOVED      the path is gone from the tree and the same bytes are at another path;
    CHANGED    other bytes at the path, with the first commit after the accepted one from which the bytes were not
               those (a commit changing only a mode, or one undone later, is not it);
    GONE       the path is gone from the tree and those bytes are nowhere in it;
    UNKNOWN    the acceptance names no files, or not as {path: blob}: nothing can be compared.

`warrant drift` (warrant.drift) reads a repository's claims through this, and `warrant verify` (warrant.verify) the
acceptances behind a package's roots. It reads Git's trees and history and runs nothing of the repository's; the
paths and commits come from records, so only a full commit id reaches Git and a path is literal."""
import os
import subprocess

from . import jcs as C
from . import shapes as S

FRESH = ("UNCHANGED", "MOVED")


# how a claims checker's acceptance named its `files` (docs/V3.md §15): the import closure of each file that ran, or the
# files a declared runner ran alone with. An acceptance under any other word may leave out a file its witness read
RULES = ("imports/1", "alone/1")


def git(root, *a, raw=False, stdin=None):
    # NOSONAR S8705: every option is a caller's literal; a commit or object id read from a record is checked as a full
    # hex id before it reaches Git (shapes.hex_of), and a path follows "--". A path is a name, never a pattern: Git takes a colon at the
    # head of one for a magic word, and a directory may be called so (Codex on #898)
    out = subprocess.run(["git", "--no-replace-objects", "--literal-pathspecs", "-C", str(root), *a], input=stdin, capture_output=True, check=True).stdout  # NOSONAR S8705
    return out if raw else out.decode().strip()


def whole_path(root, what):
    """The path `rev-parse` answers `what` (--show-prefix, --show-toplevel) with, whole: Git ends it with one newline, and a directory's own
    name may begin or end with one, or with a space."""
    return os.fsdecode(git(root, "rev-parse", what, raw=True).removesuffix(b"\n"))


def absent(root, ref):
    """Whether Git says that no ref of the full name `ref` is here: false of one it cannot read, whose name `rev-parse` fails on alike."""
    ask = lambda *a: subprocess.run(["git", "--no-replace-objects", "-C", str(root), *a], capture_output=True, check=False)  # noqa: E731  # NOSONAR S8705
    code = ask("show-ref", "--exists", ref).returncode
    if code == 129:                                         # a Git from before 2.43 knows no --exists: it warns of a broken ref where it lists them
        said = ask("for-each-ref", "--format=%(refname)", ref)
        return said.returncode == 0 and not said.stderr and ref.encode() not in said.stdout.split()
    return code == 2


def blobs(root, commit):
    """{path: git blob} of `commit`'s whole tree, a symlink's as `link:<blob>`: its blob is its target's name, and the
    same id as a regular file holding that name would read other bytes (Codex finding ea6300ecf5d5)."""
    rows = git(root, "ls-tree", "-r", "-z", "--full-tree", commit, raw=True).decode().split("\0")
    return {r.split("\t", 1)[1]: ("link:" if r.startswith("120000 ") else "") + r.split()[2] for r in rows if r}


def linked(root, commit):
    """The first path of the store `.warrant` in the tree of `commit` that is a link, `.warrant` itself among them, or None: such a store is refused
    there as `store.unlinked` refuses the folder a checkout makes of it (V3 §8)."""
    rows = git(root, "ls-tree", "-r", "-z", "--full-tree", commit, "--", ".warrant", raw=True).split(b"\0")
    return next((os.fsdecode(row.partition(b"\t")[2]) for row in rows if row.startswith(b"120000 ")), None)


def mended(root, rev, *how):
    """{commit: its committer's time} of the commits in the history of `rev` that take a link out of the store, `how` that history is walked:
    the first such commit after which the store is read again may change nothing else in it (Codex e0a7a8e0 on #906)."""
    out, at = {}, None
    for row in git(root, "log", "-m", *how, "--raw", "--no-renames", "--format=%H %ct", rev, "--", ".warrant", raw=True).split(b"\n"):
        if row.startswith(b":120000 "):
            out[at[0].decode()] = int(at[1])
        elif row and not row.startswith(b":"):
            at = row.split()
    return out


def paths_of(head):
    """{blob: path} of a tree's {path: blob}: where a blob is now, the first of its paths in order."""
    return {b: p for p, b in sorted(head.items(), reverse=True)}


def resolve_files(files, blobs=None):
    """Resolve an acceptance's `files` member: a dict inline as before, or a 64-hex content-addressed blob id in
    `blobs` holding canonical JSON for that map; returns `files` unchanged otherwise (so `unreadable` refuses a
    missing or corrupt blob)."""
    if isinstance(files, str) and S.hex64(files) and blobs and files in blobs:
        try:
            doc = C.parse(blobs[files].decode("utf-8"))
            return doc if isinstance(doc, dict) else files
        except (UnicodeDecodeError, ValueError):
            return files
    return files


def unreadable(files):
    """Why an acceptance's `files` cannot be compared with any tree, or None."""
    if not files:
        return "the acceptance names no files"
    if not (isinstance(files, dict) and all(isinstance(b, str) for b in files.values())):
        return "the acceptance's files are not {path: blob}"
    return None


def fresh(tree, path, blob):
    """Whether a tree ({path: blob}, as blobs spells it) holds an accepted file's bytes: at its path, or, the path
    gone, at another (moved). Only the bytes count: a commit changing a file's mode alone changes nothing here."""
    now = tree.get(path)
    return now == blob or (now is None and blob in tree.values())


def first_change(root, commit, path, blob, head="HEAD", memo=None):
    """The commit since which `path` has not held `blob` (`fresh`), on the way from `commit` to `head`: of the commits
    that changed the path or the number of copies of those bytes in the tree, the first after the last one at which the
    file read fresh again (deleted then restored, moved with its bytes), and never one that changed only its mode
    (Codex finding e895d8cad992). None when none is found: the commit is not in this clone, or a merge brought the
    bytes. `commit`, `path` and `blob` come from a record: only a commit id and an object id reach Git, and the path
    is literal. `memo`, one answer's (one `head`): each range's commits and each commit's tree read once."""
    memo = {} if memo is None else memo
    if not S.hex_of(commit, 40):
        return None
    oid = blob[len("link:"):] if blob.startswith("link:") else blob
    try:
        if ("order", commit) not in memo:
            memo["order", commit] = git(root, "rev-list", "--reverse", "--topo-order", f"{commit}..{head}").splitlines()
        order = memo["order", commit]
        # --full-history -m: a merge that brings the bytes back, and a commit that restored them on a line a merge
        # then left out, are both candidates; Git's default simplification drops them (Codex ce0721c1)
        touched = set(git(root, "log", "--full-history", "-m", "--format=%H", f"{commit}..{head}",
                          "--", path).splitlines())
        if S.hex_of(oid, 40):
            touched |= set(git(root, "log", "--full-history", "-m", "--format=%H", f"--find-object={oid}",
                               f"{commit}..{head}").splitlines())
        since = None
        for c in reversed([c for c in order if c in touched]):
            if ("tree", c) not in memo:
                memo["tree", c] = blobs(root, c)
            if fresh(memo["tree", c], path, blob):
                break
            since = c
    except subprocess.CalledProcessError:
        return None
    return since


def compare(root, commit, files, head, where, at="HEAD", memo=None, since=True):
    """[(verdict, path, detail)] of an acceptance's `files` against HEAD (`head`, {path: blob}; `where`, {blob: path}).
    `memo`, one answer's: first_change once per (commit, path, blob), however many claims name them. With `since`
    false the history is not read and a changed or gone file's detail is empty: the verdicts are the same."""
    memo = {} if memo is None else memo
    why = unreadable(files)
    if why:
        return [("UNKNOWN", "", why)]
    out = []
    for p, blob in sorted(files.items()):
        now = head.get(p)
        if now == blob:
            out.append(("UNCHANGED", p, ""))
        elif now is None and blob in where:
            out.append(("MOVED", p, f"now at {where[blob]}"))
        else:
            out.append(_stale(root, commit, p, blob, now, at, memo, since))
    return out


def _stale(root, commit, p, blob, now, at, memo, since):
    """The row of an accepted file other bytes are at (CHANGED) or gone from (GONE), with the commit since which it
    has been so when `since`, from `memo` once per (commit, path, blob)."""
    if not since:
        return ("CHANGED", p, "") if now else ("GONE", p, "")
    key = (str(commit), p, blob)                # a record's `commit` may be any JSON value, a list among them
    if key not in memo:
        memo[key] = first_change(root, commit, p, blob, at, memo)
    x = memo[key]
    when = f"since {x[:12]}" if x else f"since {str(commit)[:12]}"
    return ("CHANGED", p, when) if now else ("GONE", p, f"not at HEAD, {when}")


def verdict(rows):
    """One acceptance's verdict from its rows: UNCHANGED when every file is fresh, UNKNOWN when nothing could be
    compared, else CHANGED."""
    words = {v for v, _, _ in rows}
    if words <= set(FRESH):
        return "UNCHANGED"
    return "UNKNOWN" if words == {"UNKNOWN"} else "CHANGED"


def still(accepted, pinning, fresh):
    """The actors of `accepted`, those a guard counts, whose word holds in the tree compared: each pinned nothing (is not
    among `pinning`) or has an acceptance whose every file is those bytes (is among `fresh`)."""
    return set(accepted) - (set(pinning) - set(fresh))
