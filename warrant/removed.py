"""Signed records that this checkout's history held and its store holds no more (SIG-5, goal G21).

A store says nothing of a record taken out of it: `completeness` is UNATTESTED, and an acceptance cut from the middle
of its writer's chain turned an obligation from done to open while `warrant status` exited 0 without a word (2026-12-25).
The links do not tell either: 289 records of this repository name a `prev` it does not hold, all harmless (older checker
acceptances lie on a shelf, joins were dropped before their first commit), and a record at the head of a chain leaves no
gap at all. Git does tell: `.warrant/records.jsonl` only ever grows, so a commit that takes a line out of it stands
out, and its parent still holds the line.

`losses` reads the history of HEAD along first parents, `removed` what each loss took, then the file as it lies in the checkout. A line that
went is nothing to report when its record is held today by the store, by one of its sources, or by an archive beside
either (`.warrant/archive/*/records.jsonl`), or when no key the receiver trusts signed it: anyone can commit a line that
names another actor and take it out again.

What it does not show: a record that was never committed; a removal from a history that was rewritten, or that this clone
does not hold (`shallow` says so); a record whose key the rules at hand no longer name; a record added and taken out on a side branch before its merge; what a source's own
branch lost. A log outside the repository is the witness of those."""
import subprocess
from concurrent.futures import ThreadPoolExecutor

from . import engine as E
from .pins import git
from .store import Snapshot

RECORDS = ".warrant/records.jsonl"
ARCHIVE = ".warrant/archive"
JOBS = 4                    # git processes at once: 615 commits of a 4 MB file take one of them 3.7 s, four about 1 s


def _lines(root, commit, path=RECORDS):
    """{raw line} of the file `path` at `commit`; empty when that commit holds no such file."""
    if not git(root, "ls-tree", "--end-of-options", commit, "--", path):
        return set()
    return _split(git(root, "cat-file", "blob", f"{commit}:{path}", raw=True))


def _split(data):
    return {x + b"\n" for x in data.split(b"\n") if x}


def _shrunk(root, pairs):
    """[(commit, parent)] of `pairs` whose step takes at least one line out of the records file."""
    given = "".join(f"{c} {p}\n" for c, p in pairs).encode()
    out = subprocess.run(["git", "--no-replace-objects", "-C", str(root), "diff-tree", "--stdin", "-r", "--numstat", "--text",
                          "--no-renames", "--no-ext-diff", "--no-textconv", "--", RECORDS], input=given, capture_output=True, check=True).stdout.decode()
    parent, at, hit = dict(pairs), None, []
    for row in out.splitlines():
        cells = row.split("\t")
        if len(cells) == 1:
            at = row.split()[0]
        elif cells[1] != "0":
            hit.append((at, parent[at]))
    return hit


def _archived(root, commits):
    """The raw lines of every archive in the checkout and at the sources' `commits`: moved there as they were signed."""
    held = set()
    for p in sorted((root / ARCHIVE).glob("*/records.jsonl")):
        held |= _split(p.read_bytes())
    for c in commits:
        for path in git(root, "ls-tree", "-r", "--name-only", "--end-of-options", c, "--", ARCHIVE).splitlines():
            if path.endswith("/records.jsonl"):
                held |= _lines(root, c, path)
    return held


def losses(root):
    """([(commit, parent)] of the steps along HEAD's first parents that took lines out of the records file, whether the
    clone is shallow), or None where `root` is not the top of a checkout with a commit. Git's work alone, so that a
    caller can let it run beside its own."""
    try:
        if git(root, "rev-parse", "--show-prefix") or not git(root, "rev-parse", "--verify", "--quiet", "HEAD^{commit}"):
            return None
        shallow = git(root, "rev-parse", "--is-shallow-repository") == "true"
        rows = [row.split() for row in git(root, "rev-list", "--first-parent", "--parents", "HEAD", "--", RECORDS).splitlines()]
        steps = [(r[0], r[1]) for r in rows if len(r) > 1]              # newest first; the first commit took nothing out
        size = len(steps) // JOBS + 1
        with ThreadPoolExecutor(JOBS) as pool:
            parts = list(pool.map(lambda k: _shrunk(root, steps[k:k + size]), range(0, len(steps), size)))
        return [h for part in parts for h in part], shallow
    except (OSError, subprocess.CalledProcessError):
        return None


def removed(root, found, snap, lines, trust, profile, commits=()):
    """{"records": [{id, kind, actor, at, commit, verdict?, target?}], "shallow": bool}, or None where there is
    no history to read. `found`: what losses(root) answered. `snap`: the store with its sources; `lines`: the store's own, as they lie in the checkout;
    `commits`: the sources' commits. `commit` is the one that took the record out last, None for an uncommitted change."""
    if found is None:
        return None
    hits, shallow = found
    try:
        gone = {raw: None for raw in _lines(root, "HEAD") - set(lines)}
        for commit, parent in hits:
            for raw in _lines(root, parent) - _lines(root, commit):
                gone.setdefault(raw, commit)
        if gone:
            for raw in _archived(root, commits) & set(gone):
                del gone[raw]
    except (OSError, subprocess.CalledProcessError):
        return None
    view = E.View(Snapshot(sorted(gone), {}), trust, profile)
    by_id = {snap.reading.key(raw)[0]: c for raw, c in gone.items()}
    out = []
    for i in sorted(view.recs, key=lambda i: (view.recs[i]["at"], i)):
        if view.basis[i] != "SIGNED" or i in snap.lines:
            continue
        r = view.recs[i]
        out.append({"id": i, "kind": r["kind"], "actor": r["actor"], "at": r["at"], "commit": by_id[i],
                    **{k: r["body"][k] for k in ("verdict", "target") if isinstance(r["body"].get(k), str)}})
    return {"records": out, "shallow": shallow}


def rows(got):
    """The lines `warrant status` prints of it."""
    if got is None:
        return []
    part = " (this clone is shallow: what went before its first commit is not seen)" if got["shallow"] else ""
    if not got["records"]:
        return [("removed", f"no signed record that this branch's commits held is missing{part}")]
    out = [("removed", f"{len(got['records'])} signed record(s) this branch's commits held are in no store read here{part}")]
    for x in got["records"][:20]:
        what = f"{x['verdict']} of {x['target'][:12]}" if "verdict" in x and "target" in x else x["kind"]
        out.append(("", f"{x['id'][:12]}  {what} by {x['actor']}, " + (f"taken out by {x['commit'][:12]}" if x["commit"] else "taken out here, not committed")))
    if len(got["records"]) > 20:
        out.append(("", f"and {len(got['records']) - 20} more: --json lists them"))
    return out
