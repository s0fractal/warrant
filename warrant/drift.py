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
    python3 -m warrant drift --impact [[BASE..]HEAD] [--across] [--json]

`--impact` answers what a change bears on: the claims whose acceptances it makes stale, the lineages of this store
that rest on them, transitively (graph `why`, from every version of the claim), and with `--across` the records of
Home's other stores that rest on them, the walk going on through every store, this one too (across.reach), the stores
not read named, and the answer's root and lens binding every store read (across.identity). Given BASE, only the claims fresh at BASE and stale at HEAD are the change's;
those already stale at BASE are listed apart, and the changed files that no acceptance names are listed too: a file
no witness reads and no mutant mutates is in no acceptance, so this answer cannot see what rests on it. It reads Git
objects and the store only, and its envelope binds the checkout it read, as `graph` does."""
import os
import subprocess
import sys
from pathlib import Path

from . import claims as C
from . import graph as G
from .pins import FRESH, RULES, blobs, compare, paths_of, resolve_files, still, unreadable, whole_path
from .pins import verdict as _verdict
from . import plain as PL
from . import shapes as S
from .repo import Failed, Repo, dump, env_root, git, main
from .store import Args

STALE = "STALE"
PINS_NOT_CHECKED = "PINS_NOT_CHECKED"   # reliance with no checkout beside the store (docs/V3.md §10)
RANK = {"UNCHANGED": 0, "CHANGED": 1, "UNKNOWN": 2}     # the answer shown: fresh if any acceptance is, else what can be said
HERE = "."                          # this checkout's store in an answer's identity when Home does not register it: no Home name


def resolve(root, rev):
    """The commit id `rev` names in this clone, or a refusal. A revision shaped as an option never reaches Git as one."""
    if not isinstance(rev, str) or not rev or rev.startswith("-"):
        raise Failed("BAD_REVISION", f"not a revision: {rev!r}")
    try:
        return git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    except subprocess.CalledProcessError:
        raise Failed("BAD_REVISION", f"no commit {rev!r} in this clone") from None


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
        if r["actor"] == C.CHECKER:
            out.setdefault(b["target"], []).append((b.get("commit"), resolve_files(b.get("files"), _blobs), b.get("closure"), r["actor"]))
        elif b.get("files") is not None and counted(rep, r):
            out.setdefault(b["target"], []).append((b.get("commit"), resolve_files(b.get("files"), _blobs), C.CLOSURE, r["actor"]))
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
    """{lineage: {id, version, verdict, commit, files}} for each lineage (a claim@1 one not retired) whose effective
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
        out[L] = {"id": _name(rep, L, eff), "version": eff, "verdict": _verdict(rows), "commit": x,
                  "files": [{"verdict": v, "path": p, "detail": d} for v, p, d in rows]}
    return out


def covered(rep, done=None):
    """The lineages the freshness gate covers: each whose effective version has a pinned acceptance (`pinned`) and does
    not stand without any (`unpinned`), a claim only while its effective version is not a retirement: one nobody accepted yet
    frees nothing (antigravity, on 1645ac41). One predicate with site/reader.mjs covered()."""
    done = pinned(rep) if done is None else done
    return {L for L, lin in rep["lineages"].items()
            if done.get(lin["effective"]) and not (lin["schema"] == C.CLAIM and lin["state"] == "retired")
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
    return d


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


def _accepted_files(rep, L):
    """Every path any pinned acceptance of lineage L's effective version names."""
    eff = rep["lineages"][L]["effective"]
    return {p for _, files, *_ in pinned(rep).get(eff, []) if isinstance(files, dict) for p in files}


def rests_on(rep, L):
    """(the roots of the lineages of `rep` that rest on lineage L, transitively, from any of its versions: a record may
    cite the version it read, not the root; whether every walk was followed to its end, not stopped at
    graph.MAX_NODES)."""
    roots, complete = set(), True
    for v in rep["lineages"][L]["versions"]:
        w = G.why(rep, v)
        roots |= {G.lineage_of(rep, n["id"]) for n in w["nodes"]}
        complete = complete and w["complete"]
    return sorted(roots - {None, L}), complete


def changed_paths(root, base, head):
    """The paths whose bytes differ between two commits, as Git's trees spell them (no rename detection)."""
    out = git(root, "diff-tree", "-r", "-z", "--no-renames", "--name-only", base, head, raw=True).decode()
    return sorted(p for p in out.split("\0") if p)


def _row(rep, L):
    lin = rep["lineages"][L]
    return {"lineage": L, "schema": lin["schema"], "state": lin["state"], "reliance": lin["reliance"]}


def impact(rep, root, head="HEAD", base=None, readings=None):
    """What a change bears on (`--impact`): the claims whose acceptances it makes stale, each with the lineages of this
    store that rest on it, and with `readings` (warrant.across, Home's stores) the records elsewhere that rest on it.
    With `readings` the walk goes through every store read, this checkout's own included (Codex finding 72595e2154fd):
    a record here may rest on the claim through a record there, and one there through one here. A store that cannot
    be read is named under `unavailable`. `head` and `base` are resolved commit ids or HEAD; `rep` is this checkout's
    report, gated at `head`."""
    from . import across as A
    gate(rep, root, head)
    # no history read (since=False): the answer is the trees at BASE and HEAD alone, which its root binds, so a clone
    # with less history gives the same bytes (Codex 609bf20e); when each file changed is `warrant drift`'s to say
    now = drift(rep, root, head, since=False)
    before = drift(rep, root, base, since=False) if base else {}
    read = [x for x in readings or [] if x.why is None]
    others = [x for x in read if (x.root is None or os.path.realpath(x.root) != os.path.realpath(root))]
    stale, already = [], []
    for L, x in sorted(now.items(), key=lambda kv: str(kv[1]["id"])):
        if x["verdict"] == "UNCHANGED":
            continue
        if base and before.get(L, {}).get("verdict") != "UNCHANGED":
            already.append({"lineage": L, "id": x["id"]})
            continue
        row = {"lineage": L, "id": x["id"], "verdict": x["verdict"], "commit": x["commit"],
               "files": [f for f in x["files"] if f["verdict"] not in FRESH]}
        if readings is None:
            roots, row["complete"] = rests_on(rep, L)
            row["rests_on_it"] = [_row(rep, R) for R in roots]
        else:
            vs = rep["lineages"][L]["versions"]
            depth, row["complete"] = A.reach([rep, *(r.rep for r in read)], vs)
            reached = set(depth) - set(vs)
            row["rests_on_it"] = [_row(rep, R) for R in sorted({G.lineage_of(rep, i) for i in reached} - {None, L})]
            row["elsewhere"] = _elsewhere(others, reached, L)
        stale.append(row)
    out = {"head": head, "base": base, "stale": stale, "affected": sorted({r["lineage"] for s in stale for r in s["rests_on_it"]}),
           "stores": sorted({e["store"] for s in stale for e in s.get("elsewhere", [])}),
           # false: a walk stopped at graph.MAX_NODES records, so more rests on a stale claim than is listed (Codex e8a6dfdd)
           "complete": all(s["complete"] for s in stale)}
    if readings is not None:
        out["unavailable"] = _unavailable(readings, root)
    if base:
        named = set().union(*(_accepted_files(rep, L) for L in now)) if now else set()
        changed = changed_paths(root, base, head)
        out.update(already_stale=already, changed=changed, in_no_acceptance=[p for p in changed if p not in named])
    return out


def _elsewhere(others, reached, L):
    """[{store, lineage, schema, state, reliance}] of the records of Home's other stores among `reached` (what rests on
    a version of claim lineage L, through every store), each read under that store's own report; an attest or a
    challenge there, which is in no lineage, as {store, record, kind, actor, lineage: null}: a foreign verdict on what
    the change makes stale rests on it too (Codex 9319a330 on G14), and so does a schema there that cites it (Codex
    692bdd73): every record reached in no lineage is listed so."""
    out = []
    for i in reached:
        for x in others:
            if i not in x.view.recs:
                continue
            if i in x.view.root_of and x.view.root_of[i] in x.rep["lineages"]:
                if x.view.root_of[i] != L:
                    lin = x.rep["lineages"][x.view.root_of[i]]
                    out.append({"store": x.name, "lineage": x.view.root_of[i], "schema": lin["schema"], "state": lin["state"],
                                "reliance": lin["reliance"]})
            else:                                   # in no lineage: an attest, a challenge, a schema (Codex 692bdd73)
                r = x.view.recs[i]
                out.append({"store": x.name, "lineage": None, "record": i, "kind": r["kind"], "actor": r["actor"]})
    return sorted({tuple(sorted(d.items())): d for d in out}.values(),
                  key=lambda d: (d["store"], d["lineage"] or "", d.get("record") or ""))


def identity(rep, root, readings, query):
    """(root, lens) of an impact answer: this checkout's report alone, as `graph` binds it, or, with Home's
    `readings`, every store read (this checkout's report, gated at the answer's head, in place of its own reading)
    and every store not read, by across.identity's form (Codex finding 72595e2154fd)."""
    if readings is None:
        g = G.answer(rep, query, None, None)
        return g["root"], g["lens"]
    from . import across as A
    mine = _mine(readings, root)
    reps = {x.name: x.rep for x in readings if x.why is None and x.name not in mine}
    shown = {x.name: x.shown() for x in readings if x.why is None and x.name in reps}
    reps[mine[0] if mine else HERE] = rep
    return A.identity(reps, _unavailable(readings, root), rep["code"], None, query, shown)


def _mine(readings, root):
    """The names Home gives this checkout (one at most: Home refuses two names for one directory)."""
    return [x.name for x in readings if x.root is not None and os.path.realpath(x.root) == os.path.realpath(root)]


def _unavailable(readings, root):
    """[{store, why}] of Home's stores that could not be read, as `across` names them; this checkout's is read here."""
    from . import across as A
    mine = _mine(readings, root)
    return [{"store": x.name, "why": A._short(x.why)} for x in sorted(readings, key=lambda x: x.name) if x.why and x.name not in mine]


def impact_lines(m, res=None):
    """The impact answer as text, the count first: `impact: 0 affected`, or claims -> lineages [-> stores]; with `res`
    (the whole answer) its last line names what binds it, as --json does: root, lens and the checkout read (Codex
    9319a330 on G14: the text once dropped them)."""
    n = len(m["stale"])
    if not n:
        head = "impact: 0 affected"
    else:
        head = f"impact: {n} stale claim(s) -> {len(m['affected'])} lineage(s) resting on them"
        head += f" -> {len(m['stores'])} other store(s)" if m["stores"] else ""
        head += "" if m.get("complete", True) else f" (PARTIAL: a walk stopped at {G.MAX_NODES} records; more rests on them)"
    out = [head]
    for s in m["stale"]:
        out.append(f"STALE {s['id']} ({s['lineage'][:12]}), accepted at {str(s['commit'])[:12]}")
        out += ["  " + " ".join(w for w in (f["verdict"], f["path"], f["detail"]) if w) for f in s["files"]]
        out += [f"  rests: {r['schema']} {r['lineage'][:12]} {r['state']} {r['reliance']}" for r in s["rests_on_it"]]
        out += [f"  rests in {e['store']}: {e['schema']} {e['lineage'][:12]} {e['state']} {e['reliance']}" if e["lineage"]
                else f"  rests in {e['store']}: {e['kind']} {e['record'][:12]} by {e['actor']}" for e in s.get("elsewhere", [])]
    out += [f"not read: {u['store']} ({u['why']}), what rests there is not seen" for u in m.get("unavailable", [])]
    if m["base"]:
        if m["already_stale"]:
            out.append(f"already stale at {m['base'][:12]}: " + ", ".join(str(a["id"]) for a in m["already_stale"]))
        out.append(f"changed since {m['base'][:12]}: {len(m['changed'])} file(s), {len(m['in_no_acceptance'])} in no acceptance"
                   + (": " + ", ".join(m["in_no_acceptance"]) if m["in_no_acceptance"] else ""))
    else:
        out.append("a file no witness reads and no mutant mutates is in no acceptance: give BASE..HEAD to list the changed ones")
    if res is not None:
        ck = res.get("checkout") or {}
        # full ids: a result names what decided it whole, in text as in JSON (Codex ca975fe9)
        out.append(f"root {res.get('root')} · lens {res.get('lens')} · checkout tree {ck.get('tree')}"
                   + (" with claims" if ck.get("claims") else " without claims"))
    return PL.lines(out) + "\n"


def run(argv=None):
    root, argv = env_root(list(sys.argv[1:] if argv is None else argv))
    ap = Args(prog="warrant drift")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--impact", nargs="?", const="HEAD", metavar="[BASE..]HEAD")
    ap.add_argument("--across", action="store_true", help="with --impact: Home's other stores too")
    a = ap.parse_args(argv)
    if a.across and a.impact is None:
        raise Failed("BAD_REQUEST", "--across goes with --impact")
    if a.impact is not None:
        base, _, head = a.impact.rpartition("..")
        head = resolve(root, head or "HEAD")
        base = resolve(root, base) if base else None
        rep = Repo(root).report()
        readings = None
        if a.across:
            from . import across as A
            from . import home as H
            readings = A.home_readings(H.load())
        m = impact(rep, root, head, base, readings)
        query = {"query": "impact", "head": head, "base": base, "across": a.across}
        r0, lens = identity(rep, root, readings, query)
        res = {"root": r0, "lens": lens, "query": query, "data": m, "checkout": rep["checkout"]}
        if a.json:
            dump(res)
        else:
            sys.stdout.write(impact_lines(m, res))
        return 1 if m["stale"] else 0
    d = drift(Repo(root).report(), root)
    if a.json:
        dump(d)
    else:
        sys.stdout.write(lines(d))
    return 1 if any(x["verdict"] != "UNCHANGED" for x in d.values()) else 0


if __name__ == "__main__":
    sys.exit(main(run))
