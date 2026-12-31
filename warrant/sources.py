"""Sources: stores a repository reads beside its own, each the store of an actor that files there instead of here.

A repository's `.warrant/sources.json` may name sources:

    {"warrant": "sources/1",
     "sources": [{"name": "claims-checker", "ref": "refs/heads/stores/claims-checker", "actors": ["claims-checker"]}]}

Each is a Git ref of this repository whose tree holds a store (`.warrant/records.jsonl`, `.warrant/blobs/`). Reading
the repository's store reads, beside it, the records each source holds BY ITS ACTORS ONLY, at the ref's commit as
this clone has it, and assesses the union under this repository's own trust and profile, as one overlay
(warrant_agent/overlay.py) does for a reader: a source decides nothing by being read, its records count only as the
repository's receiver counts their signers. A record a source holds by any other actor is left out and named, so a
source cannot speak for another; a ref this clone does not hold is named unavailable, never read as empty.

Why: an actor that files many machine verdicts (the claims checker's acceptances, a reviewer's verdicts) files them
in its own store, with no pull request per verdict and no growth of the repository's store; the repository reads them
where they are (owner, 2026-11-17: models as stores of their own judgments, read through one multi-store graph). The
declaration is its own file, not the rules (v3.json): a source changes no trust and no role."""
import os
import re
import subprocess
from pathlib import Path

from . import jcs as C
from . import shapes as S
from . import subscriptions as SUB
from .pins import absent, linked
from .store import Refused, Snapshot, actor_of, dot_of, links_on, read_inside

NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")
REF = re.compile(r"refs/(heads|warrant)/[A-Za-z0-9._/-]{1,200}\Z")
RECORDS, BLOBS = ".warrant/records.jsonl", ".warrant/blobs/"
FORMAT = "sources/1"


def declared(doc):
    """The sources a sources/1 document names, checked; [] when it names none. A malformed declaration is refused.
    A source adds only records by keys this repository's trust already binds: who counts stays the rules' (v3.json)."""
    if doc and not (isinstance(doc, dict) and doc.get("warrant") == FORMAT and set(doc) <= {"warrant", "sources"}):
        raise Refused(f".warrant/sources.json is a {FORMAT} document {{warrant, sources}}")
    xs = doc.get("sources", []) if isinstance(doc, dict) else []
    if not isinstance(xs, list):
        raise Refused("sources is a list")
    out, seen = [], set()
    for x in xs:
        ok = (isinstance(x, dict) and set(x) == {"name", "ref", "actors"} and isinstance(x["name"], str) and NAME.match(x["name"])
              and isinstance(x["ref"], str) and REF.match(x["ref"]) and ".." not in x["ref"]
              and isinstance(x["actors"], list) and x["actors"] and all(S.is_actor(a) for a in x["actors"]))
        if not ok or x["name"] in seen:
            raise Refused(f"a source is {{name, ref, actors}} with a unique name, a refs/heads or refs/warrant ref and actor ids: {str(x)[:120]}")
        seen.add(x["name"])
        out.append(x)
    return out


def _git(root, *a):
    return subprocess.run(["git", "--no-replace-objects", "-C", str(root), *a], capture_output=True, check=True).stdout


def _objects(root, names):
    """{name: bytes} of these blobs, all read by one git process: a source holds hundreds, and a process each took most
    of the time of `warrant status` (453 blobs, 3.5 s; 0.04 s so)."""
    # NOSONAR S8705: git takes what follows -C as a directory, a leading dash included, and the names go in on stdin
    raw = subprocess.run(["git", "--no-replace-objects", "-C", str(root), "cat-file", "--batch"], capture_output=True,  # NOSONAR S8705
                         check=True, input="".join(f"{n}\n" for n in names).encode()).stdout
    out, at = {}, 0
    for n in names:
        end = raw.index(b"\n", at)
        head = raw[at:end].split()
        if len(head) != 3 or head[1] != b"blob":            # "missing": as `cat-file blob` failed on it
            raise subprocess.CalledProcessError(128, ["git", "cat-file", "--batch", n], stderr=raw[at:end])
        at = end + 1 + int(head[2]) + 1
        out[n] = raw[end + 1:at - 1]
    return out


def _origins(ref):
    """Where a clone keeps origin's copy of the branch `ref`, or None for a ref that is no branch."""
    heads = "refs/heads/"
    return "refs/remotes/origin/" + ref[len(heads):] if ref.startswith(heads) else None


def _commit(root, ref):
    """The commit `ref` names in this clone, or None. A branch a plain clone holds only as origin's remote-tracking
    ref (refs/remotes/origin/...) is read there, so `git clone` alone reads every source the origin has; so is one whose
    local branch is an ancestor of origin's, since `git fetch` moves only the latter. A local branch with commits
    origin's lacks is read itself (`parted`). Refused where a ref is here and Git cannot read its commit: the older of
    the two would be read in silence."""
    held = _tips(root, ref)
    if len(held) == 2 and _ancestor(root, *held):
        return held[1]
    return held[0] if held else None


def _tips(root, ref):
    """The commits of the branch `ref` and of origin's copy of it, those of the two that this clone has. `ref` was checked by declared
    (refs/heads or refs/warrant, no ..), and --end-of-options keeps it an argument even so."""
    if not (isinstance(ref, str) and REF.match(ref) and ".." not in ref):
        return []
    held = []
    for r in filter(None, (ref, _origins(ref))):
        try:
            _git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", r)         # the name alone: whether the ref is here
        except subprocess.CalledProcessError as e:
            if absent(root, r):
                continue
            raise _unreadable(e) from None                  # a broken ref is a branch that is here: origin's older copy is not what it says
        try:
            commit = _git(root, "rev-parse", "--verify", "--end-of-options", f"{r}^{{commit}}").decode().strip()
        except subprocess.CalledProcessError as e:
            raise _unreadable(e) from None
        if S.hex_of(commit, 40):
            held.append(commit)
    return held


def parted(root, ref):
    """Whether the branch `ref` and origin's copy of it each hold, as far as this clone shows, commits the other lacks: one alone is read."""
    held = _tips(root, ref)
    return len(held) == 2 and not _ancestor(root, *held) and not _ancestor(root, *reversed(held))


def _ancestor(root, old, new):
    """Whether commit `old` is in the history of `new`, as this clone holds it (a shallow one may not show it). Refused where Git cannot say."""
    try:
        _git(root, "merge-base", "--is-ancestor", old, new)
        return True
    except subprocess.CalledProcessError as e:
        if e.returncode != 1:
            raise _unreadable(e) from None
        return False


def _unreadable(e):
    """What a Git that failed on a source answers: the source is not read, never read as empty (Codex on #898)."""
    said = (e.stderr or b"").decode(errors="replace").strip().splitlines()
    return Refused(f"Git cannot read it here: {(said or ['it failed'])[-1][:200]}")


def _entry(root, commit, path, kind):
    """The object that is the `kind` (blob, tree) at `path` in the tree of `commit`, or None when that tree has none there. A tree Git cannot
    read raises: asked for `commit:path` at once, Git fails alike on a file that was never there and on one it cannot read."""
    row = _git(root, "ls-tree", "--full-tree", "-z", commit, "--", path).split(b"\0")[0].partition(b"\t")[0].split()
    return row[2].decode() if row and row[1] == kind.encode() else None


def _blobs(root, commit):
    """{name: bytes} of the blobs in `commit`'s store. Refused when one is not named by its hash: whoever pushes the ref
    writes the file, and other bytes in place of a migration map would say which unsigned records count."""
    tree = _entry(root, commit, BLOBS.rstrip("/"), "tree")
    rows = [] if tree is None else _git(root, "ls-tree", "-z", tree).decode(errors="replace").split("\0")
    held = {}
    for meta, _, name in (row.partition("\t") for row in rows if "\t" in row):
        kind, obj = meta.split()[1:3]
        if S.hex64(name) and kind == "blob":
            held[name] = obj
    data = _objects(root, sorted(set(held.values()))) if held else {}
    out = {name: data[obj] for name, obj in held.items()}
    bad = [h for h, b in out.items() if C.digest(b) != h]
    if bad:
        raise Refused(f"it holds blobs not named by their hash: {', '.join(h[:12] for h in sorted(bad)[:3])}")
    return out


def _held(root, commit, known=None):
    """([raw lines], {blob: bytes}) of the store at `commit`. `known`: a snapshot the same call took before, whose reading
    keeps it: a commit names its bytes, so asking whose store it is and what it holds, before a write and after, reads it once.
    Refused where Git cannot read what the commit holds."""
    stores = {} if known is None else known.reading.stores
    at = (str(root), commit)
    if isinstance(stores.get(at), Refused):                 # refused once in this call: the same bytes, the same reason
        raise Refused(str(stores[at]))
    if at not in stores:
        try:
            link = linked(root, commit)
            if link is not None:
                raise Refused(f"its {link} is a link; a store holds its files themselves")
            file = _entry(root, commit, RECORDS, "blob")
            raw = b"" if file is None else _git(root, "cat-file", "blob", file)
            stores[at] = [ln + b"\n" for ln in raw.split(b"\n") if ln], _blobs(root, commit)
        except (Refused, subprocess.CalledProcessError) as e:
            stores[at] = e if isinstance(e, Refused) else _unreadable(e)
            raise stores[at] from None
    return stores[at]


def read(root, source, known=None):
    """(commit, [raw lines by its actors], {blob: bytes}, left out) of one source at its ref in the clone at `root`;
    commit None when the ref is not here. Refused when its store holds a blob not named by its hash, or Git cannot read it."""
    commit = _commit(root, source["ref"])
    if commit is None:
        return None, [], {}, 0
    lines, blobs = _held(root, commit, known)
    mine = [ln for ln in lines if (actor_of(ln) if known is None else known.reading.actor(ln)) in source["actors"]]
    return commit, mine, blobs, len(lines) - len(mine)


def _merge_sources(doc_srcs, sub_srcs):
    """Combine `sources.json` and `store@1` source declarations without duplicating names or `(ref, actors)`; two
    records that name two identities at one ref both stand, since only one of them can be there."""
    out = list(doc_srcs)
    plain = {(s["ref"], tuple(sorted(s["actors"]))) for s in out}
    seen, names = set(), {s["name"] for s in out}
    for s in sub_srcs:
        at = (s["ref"], tuple(sorted(s["actors"])))
        if s["ref"] and (at in plain or (*at, s.get("identity")) in seen):
            continue
        seen.add((*at, s.get("identity")))
        fallback = f"store-{s['identity'][:12]}" if s.get("identity") else "source"
        name = SUB.unique_name(s["name"], names, fallback)
        out.append(dict(s, name=name))
    return out


def _other(root, source, commit, known=None):
    """Why the store at `commit` is not the one a source names by its identity, or None when it is. That identity is
    read as any store's is, under its own `.warrant/v3.json`, over every record it holds."""
    if source.get("identity") is None or commit is None:
        return None                                         # a ref not in this clone is named by its commit None
    return another(source["identity"], lambda: (_git(root, "cat-file", "blob", f"{commit}:.warrant/v3.json"),
                                                *_held(root, commit, known)), known)


def another(want, store, known=None):
    """Why the store `store()` gives (its v3.json's bytes, its raw lines, its blobs) does not have the identity `want`,
    or None when it does."""
    from . import home as H                                 # late: home reads subscriptions, as this module does
    try:
        config, lines, blobs = store()
        doc = C.parse(config)
        got = H.identity_of(None, doc["trust"], doc["profile"], snap=Snapshot(lines, blobs, sort=True, known=known))
    except Exception as e:                # NOSONAR S112: a store its own rules cannot assess shows no identity
        return f"it shows no identity ({getattr(e, 'code', type(e).__name__)}), and {want[:12]} is named"
    if got == want:
        return None
    return f"its identity is {(got or 'none')[:12]}, and {want[:12]} is named"


def all_declared(snap, doc, trust, profile):
    """The sources a store names: those of its sources/1 document `doc`, and those of the ELIGIBLE `store@1` records of
    `snap`, the store's own records and no source's, under its own rules. One with `ref` None is named and not read."""
    return _merge_sources(declared(doc), SUB.sources_from_store(snap, trust, profile))


def of(repo):
    """The sources the repository `repo` (warrant.repo.Repo) names, with a ref to read each at."""
    trust, profile = repo.config()[:2]
    return [s for s in all_declared(repo.store.snapshot(), config_doc(repo.root), trust, profile) if s["ref"]]


def fetch(ref):
    """The command that brings a source's ref into a clone without it (`git clone --depth` takes one branch), where `_commit`
    reads it. `ref` is one `declared` admitted: no character of it is the shell's."""
    return f"git fetch origin +{ref}:{_origins(ref) or ref}"


def unread(info):
    """Of `with_sources`' rows, "name (why)" of those whose records are not in the snapshot: what is assessed without them
    may wait for an acceptance, or stand against an objection, that is only there."""
    return [f"{x['name']} ({x.get('why') or 'not in this clone: `' + fetch(x['ref']) + '`'})"
            for x in info if x.get("why") or not x["commit"]]


def with_sources(root, snap, doc, *, trust=None, profile=None):
    """(snapshot, sources read) of the repository at `root`: `snap` (its own store) with each declared source's
    records by its actors and its blobs, one snapshot in canonical order; and per source {name, ref, commit, records,
    left_out} (commit None: the ref is not in this clone). When `trust` and `profile` are passed, ELIGIBLE `store@1`
    records in `snap` itself (never from any loaded source) are read beside `sources.json`; one that names an identity
    adds nothing when the ref holds another store, and none does that holds a blob not named by its hash: its row says
    `why`."""
    srcs = declared(doc) if trust is None or profile is None else all_declared(snap, doc, trust, profile)
    info = [{"name": s["name"], "ref": None, "commit": None, "records": 0, "left_out": 0, "why": s["why"]} for s in srcs if not s["ref"]]
    srcs = [s for s in srcs if s["ref"]]
    if not srcs:
        return snap, info
    lines, blobs = set(snap.raw), dict(snap.blobs)
    for s in srcs:
        commit = None
        try:
            commit = _commit(root, s["ref"])
            commit, got, b, left = read(root, s, snap)
            why = _other(root, s, commit, snap)                       # of the commit just read: the ref may move in between
        except Refused as e:
            why = str(e)
        if why:
            info.append({"name": s["name"], "ref": s["ref"], "commit": commit, "records": 0, "left_out": 0, "why": why})
            continue
        lines |= set(got)
        blobs.update(b)
        info.append({"name": s["name"], "ref": s["ref"], "commit": commit, "records": len(got), "left_out": left})
    out = Snapshot(lines, blobs, sort=True, known=snap)
    out.own = set(snap.lines)
    return out, info


def places(own, doc, rows, trust, profile):
    """[(commit, its actors, its name)] of the sources that `with_sources` read into its rows, for who reads what lies there beside the records file: its archive."""
    read = {x["name"]: x["commit"] for x in rows if x["commit"] and not x.get("why")}
    return [(read[s["name"]], set(s["actors"]), s["name"]) for s in all_declared(own, doc, trust, profile) if s["name"] in read]


def joined(root):
    """For a writer (store.Store.extend): the snapshot it would leave, with what `with_sources` reads beside it at `root` under the terms given."""
    return lambda snap, trust, profile: with_sources(root, snap, config_doc(root), trust=trust, profile=profile)[0]


def checkout_of(dot):
    """The repository whose own store `dot` is, however the path to it is written, or None: a store alone, with no sources beside it.
    Refused where the path leads through a `.warrant` that is a link, or a repository around it calls it so through one, as `dot_of` refuses
    that repository."""
    for link in links_on(dot):
        if os.path.basename(link) == ".warrant":
            raise Refused(f"{link}: a link; a repository's store is the folder .warrant itself")
    dot = Path(dot).resolve()
    for d in dot.parents:
        if (d / ".warrant").is_symlink() and (d / ".warrant").resolve() == dot:
            dot_of(d)
    return dot.parent if dot.name == ".warrant" else None


def config_doc(root):
    """The repository's .warrant/sources.json as a document, or {} when it has none (a malformed one is refused when
    read, by declared)."""
    dot = dot_of(root)
    if not (dot / "sources.json").exists():
        return {}
    try:
        return C.parse(read_inside(dot / "sources.json", dot))
    except ValueError as e:
        raise Refused(f".warrant/sources.json is not JSON: {e}") from None
