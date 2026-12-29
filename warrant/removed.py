"""Signed records that this checkout's history held and its store holds no more (SIG-5, goal G21).

A store says nothing of a record taken out of it: `completeness` is UNATTESTED, and an acceptance cut from the middle
of its writer's chain turned an obligation from done to open while `warrant status` exited 0 without a word (2026-12-25).
The links do not tell either: 289 records of this repository name a `prev` it does not hold, all harmless (older checker
acceptances lie on a shelf, joins were dropped before their first commit), and a record at the head of a chain leaves no
gap at all. Git does tell: `.warrant/records.jsonl` only ever grows, so a commit that takes a line out of it stands
out, and its parent still holds the line.

`losses` reads the history of HEAD along first parents, `removed` what each loss took, then the file as it lies in the checkout. A line that
went is nothing to report when its record is held today, signed, by the store or one of its sources, when it lies in the
archive (`.warrant/archive/*/records.jsonl`) of a source that may speak for its actor, or when no key the receiver trusts
signed it: anyone can commit a line that names another actor and take it out again. One moved to this store's own archive
is counted apart: no reader assesses it there.

What it does not show: a record that was never committed; a removal from a history that was rewritten, or that this clone
does not hold (`shallow` says so); a record whose key the rules at hand no longer name; a record added and taken out on a side branch before its merge; what a source's own
branch lost. A log outside the repository is the witness of those: `lost` holds a file of its proofs (warrant/tlog.py) against the store."""
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import engine as E
from . import tlog as T
from .pins import absent, git, whole_path
from .store import actor_of

RECORDS = ".warrant/records.jsonl"
ARCHIVE = ".warrant/archive"
SOURCES = ".warrant/sources.json"
JOBS = 4                    # git processes at once: 615 commits of a 4 MB file take one of them 3.7 s, four about 1 s


def _lines(root, commit, path=RECORDS):
    """{raw line} of the regular file `path` at `commit`; empty when that commit holds none (a directory, a link and a
    submodule are none)."""
    return set().union(*_files(root, commit, path, lambda p: p == path.encode()))


def _files(root, commit, under, want):
    """The line sets of the regular files that `_held` reads."""
    return map(_split, _held(root, commit, under, want))


def _held(root, commit, under, want):
    """The bytes of each regular file at or under `under` in the tree of `commit` whose path `want`s. A path is bytes: Git
    holds names that are no UTF-8, and a branch of another's may hold one. No "--" after --end-of-options: it would be a path."""
    for row in git(root, "ls-tree", "-r", "-z", "--full-tree", "--end-of-options", commit, under, raw=True).split(b"\0"):
        meta, _, path = row.partition(b"\t")
        if want(path) and _regular(meta.split()[0]):
            yield git(root, "cat-file", "blob", meta.split()[2].decode(), raw=True)


def _split(data):
    return {x + b"\n" for x in data.split(b"\n") if x}


def _shrunk(root, pairs):
    """{(commit, parent)} of `pairs`, each commit once, whose step takes at least one line out of the records file, or the file itself
    out of what `_lines` reads: the two must never disagree on what a commit holds (antigravity's 9fd6ffaf on #883)."""
    given = "".join(f"{c} {p}\n" for c, p in pairs).encode()
    out = subprocess.run(["git", "--no-replace-objects", "-C", str(root), "diff-tree", "--stdin", "-r", "--raw", "--numstat", "--text",
                          "--no-renames", "--no-ext-diff", "--no-textconv", "--", RECORDS], input=given, capture_output=True, check=True).stdout
    parent, at, hit = dict(pairs), None, set()
    for row in out.split(b"\n")[:-1]:                              # bytes: a name in it need not be UTF-8, nor stay on what str calls a line
        cells = row.split(b"\t")
        if len(cells) == 1:
            at = row.decode()
        elif row.startswith(b":"):                                  # :OLD NEW ...: a link that keeps the file's bytes loses no line to
            old, new = row[1:].split()[:2]                          # numstat, and _lines reads none there
            if _regular(old) and not _regular(new):
                hit.add((at, parent[at]))
        elif cells[1] != b"0":
            hit.add((at, parent[at]))
    return hit


def _regular(mode):
    """Whether a tree's entry of this mode is a file whose lines are read here."""
    return mode in (b"100644", b"100755")


def archive_at(root, commit, actors=None):
    """The raw lines of every archive in the tree of `commit`, regular files alone: moved there as they were signed. `actors`:
    whose lines a source may hold; another's in it is a copy that speaks for nobody (warrant/sources.py)."""
    held = set().union(*_files(root, commit, ARCHIVE, lambda p: p.endswith(b"/records.jsonl")))
    return held if actors is None else {raw for raw in held if actor_of(raw) in actors}


def _place(root):
    """Where `root` lies in its Git checkout, as Git writes it ("" the top, else "a/b/"); None where there is no checkout with a commit.
    A Git that fails says neither: it raises, unless nothing here is a repository, or HEAD names a branch that is not there yet. Nor does one that
    passes over the nearest repository, which it cannot open, and answers for another around it."""
    depth = _nearest(root)
    try:
        prefix = whole_path(root, "--show-prefix")
    except (OSError, subprocess.CalledProcessError):
        if depth is not None:
            raise
        return None
    if depth not in (None, prefix.count("/")):
        raise OSError("the nearest .git is no repository it can open")
    try:
        git(root, "rev-parse", "--verify", "--quiet", "HEAD")                  # its name alone: one Git cannot read is no checkout without a commit
    except subprocess.CalledProcessError:
        if absent(root, git(root, "symbolic-ref", "--quiet", "HEAD")):
            return None
        raise
    return prefix


def _nearest(root):
    """How many directories above `root` the nearest `.git` lies, by the files alone, or None: what a Git that fails cannot be asked."""
    here = Path(os.path.realpath(root))
    return next((n for n, p in enumerate((here, *here.parents)) if os.path.lexists(p / ".git")), None)


def own_archive(root):
    """The raw lines of the archives of the store at `root` that its checkout's HEAD holds, for one that leaves their files out (a sparse
    checkout); none where there is no commit. A Git that cannot say what HEAD holds raises, as archive_at does."""
    place = _place(root)
    return set() if place is None else set().union(*_files(root, "HEAD", place + ARCHIVE, lambda p: p.endswith(b"/records.jsonl")))


def own_lines(root):
    """The raw lines of the records file of the store at `root` that its checkout's HEAD holds, as own_archive reads its archives."""
    place = _place(root)
    return set() if place is None else _lines(root, "HEAD", place + RECORDS)


def own_sources(root):
    """The bytes of the sources.json of the store at `root` that its checkout's HEAD holds, None where it holds none."""
    place = _place(root)
    path = None if place is None else place + SOURCES
    return None if path is None else next(_held(root, "HEAD", path, lambda p: p == os.fsencode(path)), None)


def is_top(root):
    """Whether `root` is the top of a Git checkout with a commit; raises where Git cannot say."""
    return _place(root) == ""


def losses(root):
    """{"hits": [(commit, parent)], "shallow": bool}: the steps along HEAD's first parents that took lines out of the records
    file, each merge held against every parent it has (a merge made from the side that lacks them drops the other's in
    silence). {"unread": why} where Git could not say, None where `root` is not the top of a checkout with a commit. Git's
    work alone, so that a caller can let it run beside its own."""
    try:
        if not is_top(root):
            return None
        if (Path(root) / ".warrant").is_symlink():          # Git keeps the link there, and the records under another name
            return {"unread": "its .warrant is a link, and the history of the file it leads to is not read"}
        # every commit with the parents it has, not Git's own choice of those that touched the file: asked for a path beside --parents,
        # it leaves out all that is older than an ancestor which a later merge takes in again
        shallow = git(root, "rev-parse", "--is-shallow-repository") == "true"
        rows = [row.split() for row in git(root, "rev-list", "--first-parent", "--parents", "HEAD").splitlines()]
        parts = []
        for n in range(1, max(map(len, rows), default=1)):
            steps = [(r[0], r[n]) for r in rows if len(r) > n]
            size = len(steps) // JOBS + 1
            parts += [steps[k:k + size] for k in range(0, len(steps), size)]
        with ThreadPoolExecutor(JOBS) as pool:
            found = {h for part in pool.map(lambda x: _shrunk(root, x), parts) for h in part}
        order = {r[0]: k for k, r in enumerate(rows)}
        return {"hits": sorted(found, key=lambda h: (order[h[0]], h[1])), "shallow": shallow}      # newest first
    except (OSError, subprocess.CalledProcessError) as e:
        return {"unread": why(e)}


def why(e):
    said = getattr(e, "stderr", None) or str(e).encode(errors="replace")
    return "git: " + (said.decode(errors="replace").strip().splitlines() or ["failed"])[-1][:200]


def removed(root, found, snap, lines, trust, sources=()):
    """{"records": [{id, kind, actor, at, commit, schema?, verdict?, target?}], "archived": n, "shallow": bool}; {"unread": why}
    where Git could not say, None where there is no history to read. `found`: what losses(root) answered. `snap`: the store with
    its sources; `lines`: the store's own, as they lie in the checkout; `sources`: [(commit, actors)]. `commit` is the one that
    took the signed record out last, None for an uncommitted change; `archived` counts what lies in HEAD's own archive.

    Held means held signed: a line whose signature was spoiled or taken off is the record gone (antigravity on #883). Signatures
    alone are read here, never a body against its schema, so a goal or a finding that went is named as an acceptance is."""
    if found is None or "unread" in found:
        return found
    try:
        gone = [(raw, None) for raw in sorted(_lines(root, "HEAD") - set(lines))]
        for commit, parent in found["hits"]:
            gone += [(raw, commit) for raw in sorted(_lines(root, parent) - _lines(root, commit))]
        if gone:
            shelved = archive_at(root, "HEAD")
            elsewhere = set().union(*(archive_at(root, c, actors) for c, actors in sources))
    except (OSError, subprocess.CalledProcessError) as e:
        return {"unread": why(e)}
    out, archived = {}, set()
    if gone:
        held = {i for i, b in E._authentic(snap, trust, None)[1].items() if b == "SIGNED"}
        ids = {snap.reading.line(raw)[1][0] for raw, _ in gone} - held          # whose signature in an archive is worth reading
        shelved, elsewhere = ({_signed(snap, trust, raw) for raw in raws if snap.reading.line(raw)[1][0] in ids} for raws in (shelved, elsewhere))
        for raw, commit in gone:                                    # newest first: the first to name a record is its last loss
            env, key, _ = snap.reading.line(raw)
            i = key[0]
            if i in held or i in out or i in elsewhere or not _signed(snap, trust, raw):
                continue
            if i in shelved:                                        # by its id: another key of its actor may have signed the copy there
                archived.add(i)
                continue
            r = env["record"]
            out[i] = _brief(i, r, commit=commit)
    return {"records": sorted(out.values(), key=lambda x: (x["at"], x["id"])), "archived": len(archived - set(out)), "shallow": found["shallow"]}


def _brief(i, r, **where):
    """What a list of lost records says of one, and `where` it was seen."""
    return {"id": i, "kind": r["kind"], "actor": r["actor"], "at": r["at"], **where, **({"schema": r["schema"]} if r["schema"] else {}),
            **{k: r["body"][k] for k in ("verdict", "target") if isinstance(r["body"].get(k), str)}}


def lost(root, rows, snap, trust, sources=(), shelf=()):
    """What a file of a log's proofs (warrant.tlog.read's `rows`) says of this store: {"held": n, "refused": [{line, record, problem}],
    "lost": [...], "archived": n}. `lost`: records a log was shown, signed under the trust, that neither the store, a source, nor a source's
    archive holds signed: a record cut at the head of its chain, and one a rewritten history hides, are seen here and nowhere else. `shelf`:
    the raw lines of the store's own archives as they lie; what HEAD holds of them counts beside, wherever in its checkout the store lies,
    unless it is no repository's store (`root` None)."""
    held = {i for i, b in E._authentic(snap, trust, None)[1].items() if b == "SIGNED"}
    for g in rows:
        if g["problem"] is None and not T.signed(g, trust):
            g["problem"] = "no key the trust binds to its actor signed the line"
    good = [g for g in rows if g["problem"] is None]
    away = {g["record"]: g for g in good if g["record"] not in held}
    out = {"held": len({g["record"] for g in good} & held), "archived": 0, "lost": [],
           "refused": [{"line": g["at"], "record": g["record"], "problem": g["problem"]} for g in rows if g["problem"]]}
    if away:
        try:
            own = {_signed(snap, trust, x) for x in {*shelf, *(() if root is None else own_archive(root))}}
            for commit, actors in sources:
                away = {i: g for i, g in away.items() if i not in {_signed(snap, trust, x) for x in archive_at(root, commit, actors)}}
            out["archived"] = len(set(away) & own)
            away = {i: g for i, g in away.items() if i not in own}
        except (OSError, subprocess.CalledProcessError) as e:
            return {"unread": why(e)}
    for i in sorted(away):
        r = away[i]["env"]["record"]
        out["lost"].append(_brief(i, r, log=away[i]["log"], index=away[i]["index"]))
    return out


def lost_rows(got):
    """The lines `warrant status` prints of it."""
    if "unread" in got:
        return [("shown", f"not read: {got['unread']}")]
    part = f"; {got['archived']} lie(s) in this store's own archive" if got["archived"] else ""
    out = [("shown", f"{got['held']} record(s) of this store are in a log" + part + ("" if got["lost"] else "; none a log was shown is missing"))]
    if got["lost"]:
        out.append(("", f"{len(got['lost'])} signed record(s) a log was shown are in no store read here:"))
    for x in got["lost"][:20]:
        out.append(("", f"{x['id'][:12]}  {_what(x)} by {x['actor']}, entry {x['index']} of {x['log']}"))
    if len(got["lost"]) > 20:
        out.append(("", f"and {len(got['lost']) - 20} more: --json lists them"))
    return out + [("", f"line {x['line']} of the proofs does not hold: {x['problem']}") for x in got["refused"][:20]]


def _what(x):
    return f"{x['verdict']} of {x['target'][:12]}" if "verdict" in x and "target" in x else x.get("schema") or x["kind"]


def _signed(snap, trust, raw):
    """The id of the record this very line holds signed, or None: an unsigned copy that came and went says nothing of when the
    record did, and one in an archive keeps nothing."""
    env, key, _ = snap.reading.line(raw)
    if env is None or env["sig"] is None:
        return None
    i, r = key[0], env["record"]
    return i if any(snap.reading.verifies(r, i, env["sig"], k) for k in E.signers(trust, r, i)) else None


def rows(got):
    """The lines `warrant status` prints of it."""
    if got is None:
        return []
    if "unread" in got:
        return [("removed", f"not read: {got['unread']}")]
    part = f"; {got['archived']} lie(s) in this store's own archive, which no reader assesses" if got["archived"] else ""
    part += " (this clone is shallow: what went before its first commit is not seen)" if got["shallow"] else ""
    if not got["records"]:
        return [("removed", f"no signed record that this branch's commits held is missing{part}")]
    out = [("removed", f"{len(got['records'])} signed record(s) this branch's commits held are in no store read here{part}")]
    for x in got["records"][:20]:
        out.append(("", f"{x['id'][:12]}  {_what(x)} by {x['actor']}, " + (f"taken out by {x['commit'][:12]}" if x["commit"] else "taken out here, not committed")))
    if len(got["records"]) > 20:
        out.append(("", f"and {len(got['records']) - 20} more: --json lists them"))
    return out
