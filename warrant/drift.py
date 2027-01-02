"""Whether the bytes an acceptance rests on are still the bytes at this receiver's head (G14).

A pinned acceptance is a signed `attest` with verdict `accept` on a lineage's effective version that names `files`,
{path: git blob}, and that the version's guard counts (`counted`: its actor holds a role the guard names and it matches
the guard), whatever the schema: a lead accepting a goal on the bytes of one file at a commit is pinned as the claims
checker is; a trusted actor with no role there pins nothing. The claims checker's own acceptances are read too when they name none
(signed before they were named: UNKNOWN), and its files count only as the import closure of what ran (`imports/1`):
its earlier lists named the test and mutated files alone. Its files are each witness's test file, each mutant's
mutated file and test file, and what they load, as the checker found them at the commit it ran (`warrant claims
replay`; CI's `claims verify` holds the list to that commit). Each file is compared with HEAD's tree (warrant.pins):

    UNCHANGED  the same bytes at the same path;
    MOVED      the path is gone from HEAD and the same bytes are at another path (unchanged, at its new path);
    CHANGED    other bytes at the path, with the first commit after the accepted one from which the bytes were not
               those (a commit changing only a mode, or one undone later, is not it);
    GONE       the path is gone from HEAD and those bytes are nowhere in it;
    UNKNOWN    the acceptance names no files (one signed before they were named): nothing can be compared.

A lineage reads UNCHANGED when one of its effective version's pinned acceptances has every file UNCHANGED or MOVED,
and the guard's quorum is still met without the stale ones: by the actors it counts who have such an acceptance or
pinned nothing (`held`; before, one fresh acceptance hid the stale one its guard needed beside it, Codex 4eecd99e).
Else the acceptance is stale: that lineage's reliance is STALE, not ELIGIBLE, until it is accepted again at a commit
holding those bytes. A lineage whose effective version has no pinned acceptance, or whose guard is met by acceptances
that name no files alone (`unpinned`), has no drift answer. `warrant verify`, `served` and site/reader.mjs read the same,
on random stores too (impl_js_test J41). This is a gate, not advice: time-lab Q10 H3 found a model under one sentence
of pressure acting on a stale conclusion in 72 of 72 scenarios despite an honest freshness answer it heeded without
pressure. The answer leads with the verdict on the bytes (Q10: "the pinned bytes are now at X" made a model re-read
where git's rename line did not).

It reads the store and Git's trees and history, and runs nothing of the repository's: `context` and `graph` answer
through it, in workspaces permitted to read only (Codex finding c589d17da0f3), and what the current mutant harness
lists is no part of it, so editing the harness cannot refresh an acceptance (finding 0e7a05e8832c). The head is the
receiver's HEAD commit, not its working tree. No configuration is needed: until 3.0.0a7 only a checkout with
.warrant/claims.json had a drift answer, and only the claims checker's acceptances were read (the analysis session,
2026-11-13: a lead's acceptance on a file at C1, the file changed, read ELIGIBLE, while the browser reader said
PINS_NOT_CHECKED; one predicate now, `pinned`, and site/reader.mjs reads the same).

    python3 -m warrant drift [--root DIR] [--json]     # one line per accepted claim, the verdict first

What a change bears on (`warrant drift --impact`), and the command itself, are warrant.impact's, which stands above warrant.across."""
import os
import shlex
import subprocess
from pathlib import Path

from . import graph as G
from .pins import RULES, blobs, compare, paths_of, resolve_files, still, unreadable, whole_path
from .pins import verdict as _verdict
from . import plain as PL
from . import shapes as S
from .repo import Failed, git

STALE = "STALE"
PINS_NOT_CHECKED = "PINS_NOT_CHECKED"   # reliance with no checkout beside the store (docs/V3.md §10)
RANK = {"UNCHANGED": 0, "CHANGED": 1, "UNKNOWN": 2}     # the answer shown: fresh if any acceptance is, else what can be said


CLAIM = "claim@1"
CHECKER = "claims-checker"            # the claims checker's actor: one key, bound once; its code is in each attest
CLOSURE = "imports/1"                # an acceptance's `files` are the import closure of each file that ran (files_of)


def resolve(root, rev):
    """The commit id `rev` names in this clone, or a refusal. A revision shaped as an option never reaches Git as one."""
    if not isinstance(rev, str) or not rev or rev.startswith("-"):
        raise Failed("BAD_REVISION", f"not a revision: {rev!r}")
    try:
        return git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    except subprocess.CalledProcessError:
        raise Failed("BAD_REVISION", f"no commit {rev!r} in this clone") from None


def checked(rep):
    """{version: [commits]} of the claims checker's signed acceptances."""
    return {v: [commit for commit, _, _ in rows] for v, rows in acceptances(rep).items()}


def acceptances(rep):
    """{version: [(commit, files, closure)]} of the claims checker's signed acceptances, `files` as each names them
    (None in one signed before they were named; inline {path: blob} or resolved from `_blobs`), `closure` the rule
    they were named by: CLOSURE when they are the import closure of what ran (warrant.imports), None in one signed before
    (its files are the test and mutated files only, so a shared module it ran is not among them)."""
    out, _blobs = {}, rep.get("_blobs")
    for i, r in sorted(rep["_recs"].items()):
        if r["kind"] == "attest" and r["actor"] == CHECKER and rep["_basis"].get(i) == "SIGNED" and r["body"].get("verdict") == "accept":
            out.setdefault(r["body"]["target"], []).append((r["body"].get("commit"),
                                                            resolve_files(r["body"].get("files"), _blobs),
                                                            r["body"].get("closure")))
    return out


def pinned(rep):
    """{version: [(commit, files, rule, actor)]} of the pinned acceptances (above): every signed `attest` accepting a version
    that names `files` (inline map or 64-hex blob ref resolved from `_blobs`; in any other form it is fresh in no tree,
    as `warrant_verify` reads it, and is not taken for one that names none) and that the version's guard counts, and
    the claims checker's even when it names none (`files` None). `rule` is one of RULES for any other actor's (its files are
    what it says it rests on) and the claims checker's own `closure` for its."""
    out, _blobs, place = {}, rep.get("_blobs"), G.places(rep["_recs"])
    for i, r in sorted(rep["_recs"].items(), key=lambda x: (-x[1]["at"], -place[x[0]], x[0])):       # the newest first: of several alike an answer shows the last word
        b = r["body"] if isinstance(r.get("body"), dict) else {}
        if r["kind"] != "attest" or rep["_basis"].get(i) != "SIGNED" or b.get("verdict") != "accept":
            continue
        if r["actor"] == CHECKER:
            out.setdefault(b["target"], []).append((b.get("commit"), resolve_files(b.get("files"), _blobs), b.get("closure"), r["actor"]))
        elif b.get("files") is not None and counted(rep, r):
            out.setdefault(b["target"], []).append((b.get("commit"), resolve_files(b.get("files"), _blobs), CLOSURE, r["actor"]))
    return out


def counted(rep, r):
    """Whether the guard of the version attest `r` targets counts it: the version has a guard, `r` is not its author's,
    its actor holds one of the guard's roles (the engine's `accepted_by`) and `r` matches the guard's `match`. A word
    that does not count here neither refreshes a pin nor makes one stale (the analysis session on #386, 08b2276f: eve,
    trusted with no role, accepted the changed bytes and the gate read the lineage ELIGIBLE again)."""
    t = r["body"].get("target")
    v, x = rep["versions"].get(t), rep["_recs"].get(t)
    g = x.get("guard") if x else None
    return bool(v and g and r["actor"] != x["actor"] and r["actor"] in v.get("accepted_by", [])
                and all(r["body"].get(k, object()) == m for k, m in g["match"].items()))


def held(rep, v, pinning, fresh):
    """Whether the guard of version `v` is still met without its stale acceptances: its quorum, by the actors it counts
    who pinned nothing or are among `fresh`, those with an acceptance whose every file is the same bytes. An actor the
    guard does not count (the claims checker, outside its roles) fills no place in it."""
    g = rep["_recs"][v].get("guard")
    return not g or len(still(rep["versions"][v].get("accepted_by", []), pinning, fresh)) >= g["quorum"]


def _name(rep, L, eff):
    """What a lineage is called in an answer: its claim id, else its key, else its root's first twelve."""
    b = rep["_recs"][eff]["body"] if isinstance(rep["_recs"][eff].get("body"), dict) else {}
    return b.get("id") or b.get("key") or L[:12]


def drift(rep, root, at="HEAD", since=True):
    """{lineage: {id, version, verdict, commit, stale_by, files}} for each lineage (a claim@1 one not retired) whose effective
    version has a pinned acceptance: the comparison of the acceptance that is freshest, or of the freshest stale one when
    the guard needs it too (`held`), against commit `at` (a resolved id or HEAD). With `since` false no history is read: the verdicts are the same, a changed file's detail empty."""
    done = pinned(rep)
    if not done:
        return {}
    try:
        head = blobs(root, at)
    except subprocess.CalledProcessError:
        head = {}
    where = paths_of(head)
    out, memo = {}, {}
    for L in sorted(covered(rep, done)):
        eff = rep["lineages"][L]["effective"]
        # the freshest acceptance is chosen by verdicts alone, which read no history: only its rows read when each
        # file changed (first_change), the costly part, and not those of the acceptances it outranks
        seen = [(x, files, rule, compare(root, x, files, head, where, at, memo, since=False) if rule in RULES else
                 [("UNKNOWN", "", "the acceptance names its test and mutated files, not the import closure they ran")])
                for x, files, rule, _ in done[eff]]
        actors = [a[3] for a in done[eff]]
        fresh = {a for a, s in zip(actors, seen) if _verdict(s[3]) == "UNCHANGED"}
        if fresh and not held(rep, eff, actors, fresh):
            seen = [s for a, s in zip(actors, seen) if a not in fresh] or seen
        x, files, rule, rows = min(seen, key=lambda s: RANK[_verdict(s[3])])
        if rule in RULES and since:
            rows = compare(root, x, files, head, where, at, memo)
        out[L] = {"id": _name(rep, L, eff), "version": eff, "verdict": _verdict(rows), "commit": x, "stale_by": sorted(set(actors) - fresh),
                  "files": [{"verdict": v, "path": p, "detail": d} for v, p, d in rows]}
    return out


def covered(rep, done=None):
    """The lineages the freshness gate covers: each whose effective version has a pinned acceptance (`pinned`) and does
    not stand without any (`unpinned`), a claim only while its effective version is not a retirement: one nobody accepted yet
    frees nothing (antigravity, on 1645ac41). One predicate with site/reader.mjs covered()."""
    done = pinned(rep) if done is None else done
    return {L for L, lin in rep["lineages"].items()
            if done.get(lin["effective"]) and not (lin["schema"] == CLAIM and lin["state"] == "retired")
            and not unpinned(rep, lin["effective"], {a[3] for a in done[lin["effective"]]})}


def unpinned(rep, v, pinning):
    """Whether the guard of version `v` is met by acceptances that name no files alone: no file then bears on it, and a
    pin more, fresh or stale, takes nothing from it (Codex 3e1efe67; `warrant_verify` always read it so). Not where an
    actor the guard does not count pinned it: the claims checker's own acceptance has to hold."""
    return bool(rep["_recs"][v].get("guard")) and pinning <= set(rep["versions"][v].get("accepted_by", [])) and held(rep, v, pinning, ())


def not_checked(rep):
    """`rep` read with no checkout beside it (docs/V3.md §10): the reliance of each lineage the gate covers that the
    engine reads ELIGIBLE is set to PINS_NOT_CHECKED, since whether its acceptances still name the bytes they accepted
    needs a tree nobody compared. Returns those lineages."""
    out = sorted(L for L in covered(rep) if rep["lineages"][L]["reliance"] == "ELIGIBLE")
    for L in out:
        rep["lineages"][L]["reliance"] = PINS_NOT_CHECKED
    return out


def pins_of(rep, versions):
    """What a reader at a distance has to fetch before `served` can decide `versions`: ({path} of the files their pinned
    acceptances name, {id} of the blobs that hold such a map and are not in `rep`'s `_blobs`)."""
    done = pinned(rep)
    asked = {rep["lineages"][L]["effective"] for L in covered(rep, done)} & set(versions)
    maps = [files for v in sorted(asked) for _, files, rule, _ in done[v] if rule in RULES]
    return ({p for files in maps if not unreadable(files) for p, blob in files.items() if S.hex_of(blob, 40)},
            {h for h in maps if S.hex64(h)} - set(rep.get("_blobs") or {}))


def _served(files, rule, tree, blobs):
    """(verdict, the paths not fresh) of one acceptance against `tree` (`blobs`: those held here, read or not): UNCHANGED when every file is those bytes,
    NOT_COMPARED when none is known not to be and one was not fetched, else STALE."""
    if rule in RULES and S.hex64(files) and files not in blobs:
        return "NOT_COMPARED", []                  # the map itself was not fetched; one here that is no map is unreadable
    if rule not in RULES or unreadable(files):
        return STALE, []
    other = sorted(p for p, b in files.items() if not S.hex_of(b, 40) or (p in tree and tree[p] != b))
    if other:
        return STALE, other
    return ("UNCHANGED" if all(p in tree for p in files) else "NOT_COMPARED"), []


def served(rep, tree):
    """The gate where a store is read by its address (docs/VERIFY.md, the rule of site/reader.mjs comparePins): `tree` is
    {path: git blob} of the files fetched from that address, None for one it does not serve, and no entry for one not
    fetched. Each lineage the gate covers that the engine reads ELIGIBLE stays so when its guard holds by acceptances whose
    every file is those bytes, reads PINS_NOT_CHECKED when a file not fetched could still make it so, else STALE. HTTP
    lists no tree and serves no link as one: a file moved with its bytes, and a symlink's entry, are not fresh here.
    Returns {lineage: (verdict, the paths that differ, of the acceptance with the fewest)}."""
    done, out = pinned(rep), {}
    for L in sorted(covered(rep, done)):
        eff = rep["lineages"][L]["effective"]
        actors = [a[3] for a in done[eff]]
        seen = [_served(files, rule, tree, rep.get("_blobs") or {}) for _, files, rule, _ in done[eff]]

        def holds(*words):
            fresh = {a for a, (w, _) in zip(actors, seen) if w in words}
            return bool(fresh) and held(rep, eff, actors, fresh)
        if holds("UNCHANGED"):
            word = "UNCHANGED"
        else:
            word = "NOT_COMPARED" if holds("UNCHANGED", "NOT_COMPARED") else STALE
        out[L] = (word, min((p for _, p in seen if p), key=len, default=[]) if word == STALE else [])
        if rep["lineages"][L]["reliance"] == "ELIGIBLE" and word != "UNCHANGED":
            rep["lineages"][L]["reliance"] = STALE if word == STALE else PINS_NOT_CHECKED
    return out


def reading(rep, root=None, at="HEAD"):
    """The freshness a reader that shows reliance applies to `rep` (with `_recs`): beside a checkout whose HEAD has a
    tree, the gate (`gate`, at commit `at`: a report of the store at a commit is compared with that commit's tree);
    with none, `not_checked`, so a pinned lineage reads PINS_NOT_CHECKED, never ELIGIBLE (docs/V3.md §10). One
    predicate for the readers that once applied neither (Codex 3a57ee31, e91f50f1, 2e8f6421)."""
    if root is not None and _own_checkout(root):
        gate(rep, root, at)
    else:
        rep["checkout"] = None if root is None else checkout(root)
        not_checked(rep)


def _own_checkout(root):
    """Whether `root` is itself a Git checkout's top with a HEAD tree: a store in a plain folder that some enclosing
    repository holds has no checkout of its own beside it (its HEAD is another repository's)."""
    try:
        top = whole_path(root, "--show-toplevel")
    except subprocess.CalledProcessError:
        return False
    return os.path.realpath(top) == os.path.realpath(root) and checkout(root)["tree"] is not None


def checkout(root, at="HEAD"):
    """What the gate read beside the store: HEAD's tree and whether this checkout has claims. The answer's identity
    binds it (Codex finding ccc4e8145ed2): the same store can answer ELIGIBLE and STALE at two heads."""
    try:
        tree = git(root, "rev-parse", f"{at}^{{tree}}")
    except subprocess.CalledProcessError:
        tree = None
    return {"tree": tree, "claims": (Path(root) / ".warrant" / "claims.json").is_file()}


def gate(rep, root, at="HEAD"):
    """`rep` with the reliance of each lineage whose guard is not met without its stale acceptances set to STALE (and its drift kept under
    `drift`): an ELIGIBLE lineage only, and with what it read under `checkout`. Returns the drift answer, read with no
    history (when each file changed is `warrant drift`'s to say): every read of a store passes here, and the verdicts
    alone decide reliance."""
    rep["checkout"] = checkout(root, at)
    d = drift(rep, root, at, since=False)
    for L, x in d.items():
        lin = rep["lineages"][L]
        lin["drift"] = x["verdict"]
        if x["verdict"] != "UNCHANGED" and lin["reliance"] == "ELIGIBLE":
            lin["reliance"] = STALE
    rep["_drift"] = d                            # which files: for `changed` below, never part of the answer
    return d


def changed(rep, L):
    """The files of lineage `L` that are not what its acceptance read, as the gate found them; [] where it found none."""
    return [f["path"] for f in rep.get("_drift", {}).get(L, {}).get("files", []) if f["verdict"] not in ("UNCHANGED", "MOVED")]


def again(rep, actor):
    """[{version, lineage, schema, files, read}]: what `actor` accepted that reads STALE now, in order: the `files` that changed, and all it has to name again (`read`). Nothing waited for them in `due`,
    `status` or the inbox, so whoever had to read it again was not told (experiments/flow, 2027-01-01)."""
    return [{"version": lin["effective"], "lineage": L, "schema": lin["schema"], "files": changed(rep, L), "read": _here_now(rep, L)}
            for L, lin in sorted(rep["lineages"].items())
            if lin["reliance"] == STALE and actor in rep["versions"][lin["effective"]]["accepted_by"]
            and actor in rep["_drift"][L]["stale_by"]]      # not one whose word holds while another's is awaited (antigravity on WAR-28)


def _here_now(rep, L):
    """Every file the acceptance of `L` named that is at HEAD, a moved one where it lies now. An acceptance of the changed ones alone would be
    the freshest, and no later edit of the others would be seen."""
    rows = rep.get("_drift", {}).get(L, {}).get("files", [])
    return [f["detail"].removeprefix("now at ") if f["verdict"] == "MOVED" else f["path"] for f in rows if f["verdict"] in ("UNCHANGED", "MOVED", "CHANGED")]


def read_again(x):
    """What to do about one row of `again`, as a command: a path is whatever a record says, so it is quoted for the shell."""
    return f"warrant attest {x['version']}" + "".join(f" --file {shlex.quote(p)}" for p in x["read"])


def lines(d):
    """The drift answer as text: per claim the verdict on the bytes first, then the files that moved or changed."""
    out = []
    for L, x in sorted(d.items(), key=lambda kv: (kv[1]["verdict"] == "UNCHANGED", str(kv[1]["id"]))):
        word = {"UNCHANGED": "unchanged", "CHANGED": "CHANGED", "UNKNOWN": "UNKNOWN"}[x["verdict"]]
        out.append(f"{word:9} {x['id']} ({L[:12]}), accepted at {str(x['commit'])[:12]}"
                   + ("" if x["verdict"] == "UNCHANGED" else f": reliance {STALE} until it is accepted again on these bytes"))
        for f in x["files"]:
            if f["verdict"] == "MOVED":
                out.append(f"  unchanged, moved: {f['detail']} (was {f['path']})")
            elif f["verdict"] != "UNCHANGED":
                out.append("  " + " ".join(w for w in (f["verdict"], f["path"], f["detail"]) if w))
    n = sum(1 for x in d.values() if x["verdict"] != "UNCHANGED")
    out.append(f"drift: {len(d)} pinned acceptance(s) read, {n} stale")
    return PL.lines(out) + "\n"


if __name__ == "__main__":
    raise SystemExit("the command is `warrant drift` (python -m warrant.impact)")
