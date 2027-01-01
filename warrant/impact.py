"""What a change reaches: `warrant drift --impact [BASE..]HEAD`, and the command `warrant drift` itself.

    python3 -m warrant drift --impact [[BASE..]HEAD] [--across] [--json]

warrant.drift says which acceptances name bytes the checkout no longer holds; this stands above it and warrant.across.
`--impact` answers what a change bears on: the claims whose acceptances it makes stale, the lineages of this store
that rest on them, transitively (graph `why`, from every version of the claim), and with `--across` the records of
Home's other stores that rest on them, the walk going on through every store, this one too (across.reach), the stores
not read named, and the answer's root and lens binding every store read (across.identity). Given BASE, only the claims fresh at BASE and stale at HEAD are the change's;
those already stale at BASE are listed apart, and the changed files that no acceptance names are listed too: a file
no witness reads and no mutant mutates is in no acceptance, so this answer cannot see what rests on it. It reads Git
objects and the store only, and its envelope binds the checkout it read, as `graph` does."""
import os
import sys

from . import across as A
from . import graph as G
from . import home as H
from . import plain as PL
from .drift import drift, gate, lines, pinned, resolve
from .pins import FRESH
from .repo import Failed, Repo, dump, env_root, git, main
from .store import Args


HERE = "."                          # this checkout's store in an answer's identity when Home does not register it: no Home name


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
    edited = git(root, "diff-index", "-z", "--name-only", "HEAD", "--", *sorted({f["path"] for x in d.values() for f in x["files"]}), raw=True).decode().split("\0")[:-1] if d else []
    if edited:
        print(PL.line(f"note: HEAD is what was compared; edited and not committed: {', '.join(edited)}"), file=sys.stderr)
    if a.json:
        dump(d)
    else:
        sys.stdout.write(lines(d))
    return 1 if any(x["verdict"] != "UNCHANGED" for x in d.values()) else 0


if __name__ == "__main__":
    sys.exit(main(run))
