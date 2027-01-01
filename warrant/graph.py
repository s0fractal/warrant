"""Queries over the record graph of one assessment report (docs/V3.md §10: nodes and typed edges read
from `refs`, `lineage`, `guard.requires`, `prev` and an attest's or challenge's target, never from text).
Pure functions of reports: the agent operation `graph`, `warrant status` and the repository's tools/graph.py
call the same ones. Every state shown is the report's, never recomputed.

  around(rep, id)          a node, its lineage and its edges in and out
  path(rep, id)            what a record rests on (edges out, transitively; `prev` left out)
  why(rep, id)             what rests on a record (edges in, transitively)
  frontier(rep, profile, actor)   what waits for the actor: versions it may attest, its own pending
                           versions and its challenged lineages
  unnamed(rep, actor, now)   the findings the actor answered last that no work names as what brought it
  delta(rep0, rep1)        nodes added and removed, lineages whose state or reliance changed
  impact(rep0, rep1)       the lineages the changed records bear on, and what rests on those
  ledger(rep, recs, blobs) the witness ledger: per actor, acceptances later refuted, challenges that replayed, canaries
                           accepted and caught
  canaries(rep, recs, blobs)   versions planted with a flaw committed to before they were filed, once revealed
  behind(rep, v, named)    who stands behind a version: the operators and model families the receiver's operators/1 names
  identity(rep, snap)      the store's identity: the root of its one self-signed rules@1 lineage, or why it has none
  grounded(rep, id, recs)  whether a version stands on ground: it, and every entity version it rests on by `refs`
                           and `requires`, transitively, is the effective version of an ELIGIBLE lineage
  answer(rep, query, data, adapter)   {root, lens, query, data}: the same lens over the same root gives
                           the same bytes, so a result may be cached by (lens, root) and re-derived

`root` is the snapshot digest; `lens` the content address of everything else that decides a result:
the engine's code, the adapter's, the trust, the profile and the query."""
from . import jcs as C
from . import records as R
from . import shapes as S

WALK = ("lineage", "requires", "ref", "attest", "challenge")       # `prev` orders a writer's chain; it is no dependency
MAX_NODES = 2000


ANSWERED_WITHIN = 86400          # seconds: how long an answered challenge is offered as what brought a new piece of work (unnamed)


def unnamed(rep, actor, now):
    """[id] of the challenges `actor` answered in the last day that no work names in `serves` yet, the last answered first. An answer
    is a later version by `actor` of what was challenged, or a pull request's head that names the challenge."""
    recs, on, when = rep["_recs"], {}, {}
    for c, x in rep["challenges"].items():
        on.setdefault(x["target"], []).append(c)
    named = {x for r in recs.values() if r["kind"] == "entity" and isinstance(r["body"].get("serves"), list) for x in r["body"]["serves"] if isinstance(x, str)}
    for r in recs.values():
        if r["kind"] != "entity" or r["actor"] != actor or not r["lineage"] or not 0 <= now - r["at"] <= ANSWERED_WITHIN:
            continue
        said = r["body"].get("answers")
        for c in {*on.get(r["lineage"], ()), *(x for x in (said if isinstance(said, list) else ()) if isinstance(x, str))} & rep["challenges"].keys() - named:
            if recs[c]["at"] <= r["at"]:
                when[c] = max(when.get(c, 0), r["at"])
    return sorted(when, key=lambda c: (-when[c], c))


def index(rep):
    """({id: node}, {id: [(rel, to)]}, {id: [(rel, from)]}) of a report's graph."""
    nodes = {n[0]: {"id": n[0], "kind": n[1], "schema": n[2], "actor": n[3], "at": n[4], "basis": n[5]}
             for n in rep["graph"]["nodes"]}
    out, into = {}, {}
    for a, rel, b in rep["graph"]["edges"]:
        out.setdefault(a, []).append((rel, b))
        into.setdefault(b, []).append((rel, a))
    return nodes, out, into


def lineage_of(rep, i):
    """The root of the lineage version `i` is in, or None."""
    for root, lin in rep["lineages"].items():
        if i in lin["versions"]:
            return root
    return None


def describe(rep, nodes, i):
    n = dict(nodes.get(i) or {"id": i, "kind": "unavailable"})       # no record of it in this report: never "does not exist"
    if i in rep["versions"]:
        n["guard"] = rep["versions"][i]
        root = lineage_of(rep, i)
        lin = rep["lineages"][root]
        n["lineage"] = {"root": root, "state": lin["state"], "reliance": lin["reliance"], "leaf": lin["leaf"],
                        "effective": lin["effective"], "verdict": lin["verdict"]}
    if i in rep["challenges"]:
        n["challenge"] = rep["challenges"][i]
    return n


def around(rep, i):
    nodes, out, into = index(rep)
    return {"node": describe(rep, nodes, i), "out": sorted([r, b] for r, b in out.get(i, [])),
            "in": sorted([r, a] for r, a in into.get(i, []))}


def bounded_depth(targets, neighbors, limit):
    """Breadth-first distances in discovery order, and whether any reachable node was omitted."""
    roots = sorted(set(targets))
    depth = dict.fromkeys(roots[:limit], 0)
    if len(roots) > limit:
        return depth, False
    pending = list(depth)
    for cur in pending:
        for nxt in neighbors(cur):
            if nxt in depth:
                continue
            if len(depth) == limit:
                return depth, False
            depth[nxt] = depth[cur] + 1
            pending.append(nxt)
    return depth, True


def _walk(rep, i, edges):
    nodes, out, into = index(rep)
    adj = out if edges == "out" else into

    def neighbors(cur):
        return (nxt for rel, nxt in sorted(adj.get(cur, [])) if rel in WALK)

    # The source has its own `from` slot and does not consume a result row.
    depth, complete = bounded_depth([i], neighbors, MAX_NODES + 1)
    return {"from": i, "nodes": [describe(rep, nodes, x) for x in depth if x != i], "complete": complete}


def path(rep, i):
    return _walk(rep, i, "out")


def why(rep, i):
    return _walk(rep, i, "in")


def frontier(rep, profile, actor, recs=None):
    """What waits for `actor` in this report: `attest` the lineage leaves whose guard waits only for attests by roles
    the actor holds (no open requirement, not its own, not yet attested or challenged by it); `pending` its own
    leaves whose guard waits; `challenged` its lineages a counted challenge holds; `asked` what was asked of it
    (asked_of: it needs the records, `recs` or the report's `_recs`)."""
    roles = {r for r, actors in profile["roles"].items() if actor in actors}
    nodes, _, into = index(rep)
    acted = {b for b, ins in into.items() for rel, a in ins if rel in ("attest", "challenge") and nodes[a]["actor"] == actor}
    attest, pending = [], []
    for root, lin in sorted(rep["lineages"].items()):
        v = lin["leaf"]           # the latest version: an earlier pending one was replaced by it
        g = rep["versions"].get(v) or {"guard": None}
        if g["guard"] != "PENDING":
            continue
        if nodes[v]["actor"] == actor:
            pending.append(v)
        elif v not in acted and g["short"] and not g["open"] and roles & set(g["roles"]):
            attest.append({"version": v, "lineage": root, "schema": lin["schema"], "waiting": g["waiting"]})
    challenged = [root for root, lin in sorted(rep["lineages"].items())
                  if lin["reliance"] == "CHALLENGED" and lin["actor"] == actor]
    asked = [{"version": v, "lineage": root, "schema": rep["lineages"][root]["schema"]}
             for root, v in asked_of(rep, nodes, acted, actor, recs)]
    return {"actor": actor, "roles": sorted(roles), "attest": attest, "pending": pending, "challenged": challenged,
            "asked": asked, "declined": declined_by(rep, nodes, into, actor, recs),
            "schemas": schemas_waiting(rep, roles, nodes, acted, actor)}


def due(rep, profile, actor, schemas, recs=None):
    """What of the frontier waits for `actor`'s verdict, as one list: the leaves of lineages of `schemas` it may attest or was
    asked, by lineage, then each schema short of its quorum it may back. `asked` marks what any verdict of its answers,
    whether or not a guard counts it. The merge gate admits a verdict by this list, and the review waker wakes by it."""
    f = frontier(rep, profile, actor, recs)
    rows = {x["lineage"]: {"version": x["version"], "lineage": x["lineage"], "schema": x["schema"], **mark}
            for told, mark in ((f["asked"], {"asked": True}), (f["attest"], {})) for x in told if x["schema"] in schemas}
    return [rows[root] for root in sorted(rows)] + [
        {"version": x["version"], "lineage": x["version"], "schema": "schema", "name": x["name"], "asked": True} for x in f["schemas"]]


def stranger(rep, trust, profile, actor, recs=None):
    """Why nothing can wait for `actor` here, or None: the receiver gives it no key and no role, no record is its own, and none asks it anything.
    A mistyped name (`due --actor Claude`) reads as one with nothing to do."""
    if actor in trust.get("keys", {}) or any(actor in who for who in profile["roles"].values()) or any(n["actor"] == actor for n in index(rep)[0].values()):
        return None
    if asked_of(rep, index(rep)[0], (), actor, recs):
        return None
    return f"{actor!r} has no key and no role here and filed no record, so nothing can wait for it (known: {', '.join(sorted(trust.get('keys', {}))) or 'nobody'})"


def schemas_waiting(rep, roles, nodes, acted, actor):
    """The schema records short of their quorum (the report's `schemas_pending`) that `actor` may back: it holds
    schema/author, did not file the record and has neither attested nor challenged it. Its acceptance (an attest without a
    schema, the only one that backs it) or a challenge answers it; without this nobody was woken on a schema: rules@1
    (e8aacad8, #400) waited for its second author with no duty naming him."""
    if "schema/author" not in roles:
        return []
    return [{"version": i, "name": p["name"]} for i, p in sorted(rep.get("schemas_pending", {}).items())
            if actor not in p["backed_by"] and i not in acted and nodes[i]["actor"] != actor]


DECLINE = "decline"
BLANK = " \t\n\r\f\v"        # a reason of these alone names none: ASCII only, one rule with site/reader.mjs (Codex on #450)


def counted_against(rep, target):
    """The challenges against `target` this report counts: an actor whose challenge does not count here cannot grow
    an acceptance's horizon by filing (Codex on #457)."""
    return sorted(c for c, x in rep["challenges"].items() if x["target"] == target and x["counted"])


def stood(rep, v, recs=None):
    """{challenge: (attest, reason)} of the challenges against version `v` its author answered by standing: an attest by
    that author on `v`, {verdict: "stand", answers: the challenge, reason: why}. It is an answer as good as a new version
    and moves nothing: the challenge still counts for every receiver whose rules count it, and so does `v`'s reliance."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    out = {}
    for a, r in recs.items():
        b = r["body"]
        if r["kind"] == "attest" and b.get("target") == v and b.get("verdict") == "stand" and r["actor"] == recs[v]["actor"] \
                and isinstance(b.get("answers"), str) and isinstance(b.get("reason"), str) and b["reason"].strip():
            out[b["answers"]] = (a, b["reason"])
    return out


def seen_of(rep, target):
    """What an acceptor saw of `target` (an acceptance's `seen`, Qwen's wish 2): the root of the snapshot its report
    read and the counted challenges against `target` in it. A signer who names them accepts within that horizon, not
    over all there is; a reader holding more can say what the acceptance did not see (horizon)."""
    return {"root": rep["snapshot"], "challenges": counted_against(rep, target)}


def with_seen(rep, body):
    """`body` of an acceptance with its `seen` (seen_of its target) when it fits the record's body limit; as given when
    it names its own, or when the list would not fit: an acceptance that names no horizon says nothing of it."""
    if "seen" in body:
        return body
    out = dict(body, seen=seen_of(rep, body["target"]))
    return out if len(C.canon(out)) <= R.BODY_MAX else body


def horizon(rep, a, recs=None):
    """{root, unseen} of attest `a` that names what it saw (`seen`: {root, challenges}), `unseen` the counted challenges
    against its target in this report it does not list (filed after it, or not in its view); None when `a` names nothing: an
    acceptance with no `seen` says nothing of its horizon, which is not that it saw everything."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    body = (recs.get(a) or {}).get("body") or {}
    seen = body.get("seen")
    listed = seen.get("challenges") if isinstance(seen, dict) else None
    if not (isinstance(listed, list) and all(isinstance(c, str) for c in listed)) or not isinstance(seen.get("root"), str):
        return None
    t = body.get("target")
    return {"root": seen["root"], "unseen": [c for c in counted_against(rep, t) if c not in listed]}


def reported(view):
    """The view's report beside what it was read from: `_recs`, `_basis` and `_blobs`, which the freshness gate
    (warrant.drift) and every question here read; `bare` takes them out again for an answer that is served."""
    return dict(view.report(), _recs=view.recs, _basis=view.basis, _blobs=view.snap.blobs)


def bare(rep):
    return {k: v for k, v in rep.items() if k not in ("_recs", "_basis", "_blobs")}


def declined_by(rep, nodes, into, actor, recs=None):
    """[{version, lineage, schema, decline, reason}], sorted: each lineage's latest version whose body asks `actor`
    (`opened.for`) and whose last answer by `actor`, of its attests and challenges by `at` and then its own chain (`places`), is an attest of verdict `decline`: "I cannot",
    apart from no answer. Who declined and then answered declines no longer (antigravity, reading #450).
    Any attest or challenge answers an ask (asked_of); a decline is the answer that says it settles nothing, and with
    why (`reason`, a string with a character outside BLANK, else None: a decline that names no reason is shown as one). No guard counts it:
    a guard waits for the verdict its match names (accept, reproduces), and decline is none of them."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    out, place = [], None
    for root, lin in sorted(rep["lineages"].items()):
        v = lin["leaf"]
        if v is None or nodes[v]["actor"] == actor or opened_for((recs.get(v) or {}).get("body")) != actor:
            continue
        place = places(recs, actor) if place is None else place
        _, _, a, rel = max(((nodes[a]["at"], place.get(a, -1), a, rel) for rel, a in into.get(v, ()) if rel in ("attest", "challenge") and nodes[a]["actor"] == actor), default=(0, 0, None, None))
        body = (recs.get(a) or {}).get("body") or {}
        if rel == "attest" and body.get("verdict") == DECLINE:
            reason = body.get("reason")
            out.append({"version": v, "lineage": root, "schema": lin["schema"], "decline": a,
                        "reason": reason if isinstance(reason, str) and reason.strip(BLANK) else None})
    return out


def places(recs, actor=None):
    """{record id: its place in its actor's own chain}, of every actor's records or of `actor`'s: each record's `prev` is the one its actor signed before it (docs/V3.md §7), so
    of an actor's two words dated in one second the later is known, whatever their ids say (Codex on #914)."""
    mine = {i: r for i, r in recs.items() if actor is None or r.get("actor") == actor}
    at = {}
    for i in mine:
        path, x = [], i
        while x in mine and x not in at and mine[x].get("actor") == mine[i].get("actor"):
            path.append(x)
            x = mine[x].get("prev")
        base = at[x] if x in at and mine[x].get("actor") == mine[i].get("actor") else -1
        for y in reversed(path):
            base += 1
            at[y] = base
    return at


def opened_for(body):
    """The actor a version's body addresses (`opened.for`, a string), or None."""
    o = body.get("opened") if isinstance(body, dict) else None
    f = o.get("for") if isinstance(o, dict) else None
    return f if isinstance(f, str) and f else None


def asked_of(rep, nodes, acted, actor, recs=None):
    """[(lineage, version)], sorted: each lineage's latest version whose body addresses `actor` (`opened.for`, any
    schema, a guard or none), not its own and not yet attested or challenged by it: what was asked of it (minds Q1
    81d731d3: a question to codex, which no guard waits on and which nothing showed it)."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    out = []
    for root, lin in sorted(rep["lineages"].items()):
        v = lin["leaf"]
        if v is None or v in acted or nodes[v]["actor"] == actor:
            continue
        if opened_for((recs.get(v) or {}).get("body")) == actor:
            out.append((root, v))
    return out


def delta(rep0, rep1):
    n0, n1 = {n[0] for n in rep0["graph"]["nodes"]}, {n[0] for n in rep1["graph"]["nodes"]}
    changed = sorted(L for L, lin in rep1["lineages"].items() if L in rep0["lineages"]
                     and (rep0["lineages"][L]["state"], rep0["lineages"][L]["reliance"], rep0["lineages"][L]["leaf"])
                     != (lin["state"], lin["reliance"], lin["leaf"]))
    return {"added": sorted(n1 - n0), "removed": sorted(n0 - n1), "changed": changed,
            "lineages_added": sorted(set(rep1["lineages"]) - set(rep0["lineages"])),
            "lineages_removed": sorted(set(rep0["lineages"]) - set(rep1["lineages"]))}


def dot(graph):
    """The record graph (a report's `graph`: nodes [id, kind, schema, actor, at, basis], edges [from, rel, to]) as
    Graphviz DOT text, nodes and edges in the report's order: full ids, a label of kind and schema, the relation on
    each edge. Deterministic, as the JSON export is; labels are quoted with every `"` and `\\` escaped."""
    q = lambda x: '"' + str(x).replace("\\", "\\\\").replace('"', '\\"') + '"'  # noqa: E731
    out = ["digraph warrant {"]
    out += [f"  {q(n[0])} [label={q(' '.join(str(x) for x in n[1:3] if x))}];" for n in graph["nodes"]]
    out += [f"  {q(a)} -> {q(b)} [label={q(rel)}];" for a, rel, b in graph["edges"]]
    return "\n".join(out + ["}"]) + "\n"


def impact(rep0, rep1):
    """The lineages the records added or removed between two reports bear on (a version's own, an attest's or a
    challenge's target's), each with what rests on it in the later report (why), roots of other lineages only."""
    d = delta(rep0, rep1)
    touched = set(d["changed"]) | set(d["lineages_added"]) | set(d["lineages_removed"])
    for rep, ids in ((rep1, d["added"]), (rep0, d["removed"])):
        _, out, _ = index(rep)
        for i in ids:
            for x in [i] + [b for rel, b in out.get(i, []) if rel in ("attest", "challenge")]:
                root = lineage_of(rep, x)
                if root:
                    touched.add(root)
    out = []
    for L in sorted(touched):
        rep = rep1 if L in rep1["lineages"] else rep0
        lin = rep["lineages"][L]
        w = why(rep, L)
        rests = sorted({lineage_of(rep, n["id"]) for n in w["nodes"]} - {None, L})
        # `complete` false: the walk stopped at MAX_NODES and more rests on it than listed (Codex 78eb7170)
        out.append({"lineage": L, "schema": lin["schema"], "state": lin["state"], "reliance": lin["reliance"],
                    "gone": L not in rep1["lineages"], "rests_on_it": rests, "complete": w["complete"]})
    return {"delta": d, "lineages": out}


OPERATORS = "operators/1"


def operators_problem(doc):
    """None when `doc` is an operators/1: the receiver's own word on whose account each actor is and what model family it
    runs, {"warrant": "operators/1", "actors": {ACTOR: {"operator": NAME, "family"?: NAME, "keys"?: [public key, ...]}}};
    else why not. It is the receiver's as its profile is: a store that says its accounts are many people proves nothing by
    saying it. `keys` are the ones the receiver knows the actor by: under a trust someone else wrote a name is only a name."""
    ok = isinstance(doc, dict) and set(doc) == {"warrant", "actors"} and doc["warrant"] == OPERATORS and isinstance(doc["actors"], dict) \
        and all(S.is_actor(a) and isinstance(x, dict) and {"operator"} <= set(x) <= {"operator", "family", "keys"}
                and all(S.is_actor(n) for m, n in x.items() if m != "keys")
                and ("keys" not in x or (isinstance(x["keys"], list) and x["keys"] and all(S.hex64(k) for k in x["keys"]))) for a, x in doc["actors"].items())
    try:
        C.canon(doc if ok else None)                 # a lone surrogate in a name has no canonical bytes, so no digest
    except C.NotCanonical:
        ok = False
    return None if ok else "operators is {warrant: operators/1, actors: {actor: {operator: name, family?: name, keys?: [key]}}}"


def behind(rep, v, named, keys=None, by_key=False):
    """Who stands behind version `v`, counted by whose accounts they are: {"author": a tally of its author, "accepted":
    of the actors its guard counted, "reproduced": {challenge on it: of the replayers that reproduced it there}}. A
    tally is {"actors", "operators", "families", "unnamed"}: the actors, the distinct operators and families `named`
    gives them, and the actors it does not name. Two accounts of one operator are one operator; an unnamed actor is
    added to neither list, since nothing says it is apart from the others. It grants nothing and changes no reliance.

    `keys` is what the trust in use binds each name to: an entry with `keys` names its actor only when every key bound to
    the name is one of them. `by_key` (a trust the receiver did not write) asks that of every entry, so one without `keys`
    names nobody: a publisher may bind any name it likes to a key of its own. And an entry with `keys` names nobody for a
    record no key signed: what a migration vouches for (docs/V3.md §9) is the migrator's word that the actor said it."""
    held = keys or {}
    nodes, _, into = index(rep)
    named = {a: x for a, x in named["actors"].items()
             if (not by_key if "keys" not in x else bool(held.get(a)) and set(held[a]) <= set(x["keys"]))}

    def unsigned(a, on):
        return any(nodes[i]["actor"] == a and nodes[i]["basis"] != "SIGNED" for i in on if i in nodes)

    def tally(actors, on):
        """`on`: the ids of the records these actors are counted for."""
        who = {a: x for a, x in named.items() if a in actors and not ("keys" in x and unsigned(a, on))}
        known = [who[a] for a in actors if a in who]
        return {"actors": sorted(set(actors)), "operators": sorted({x["operator"] for x in known}),
                "families": sorted({x["family"] for x in known if "family" in x}),
                "unnamed": sorted({a for a in actors if a not in who})}
    author, said = (nodes.get(v) or {}).get("actor"), lambda i: [a for rel, a in into.get(i, ()) if rel == "attest"]  # noqa: E731
    return {"author": tally([author] if author is not None else [], [v]),
            "accepted": tally((rep["versions"].get(v) or {}).get("accepted_by") or [], said(v)),
            "reproduced": {c: tally([a for on, w, a in x["replays"] if on == v and w == "reproduces"], said(c))
                           for c, x in sorted(rep["challenges"].items()) if x["target"] == v}}


def behind_text(b):
    """A tally of acceptances in words, and what it does not show: ([known], [not known])."""
    t, own = b["accepted"], b["author"]["operators"]
    if not t["actors"]:
        return [], ["accepted by nobody"]
    n = len(t["operators"])
    yes = [f"accepted by {len(t['actors'])} actor(s) of {n} operator(s) ({', '.join(t['operators'])})"
           + (f" and {len(t['families'])} model family(ies) ({', '.join(t['families'])})" if t["families"] else "")] if n else []
    no = [f"{', '.join(t['unnamed'])} accepted it and your operators file names no operator for "
          f"{'it' if len(t['unnamed']) == 1 else 'them'} under the keys bound here: not counted as a separate operator"] if t["unnamed"] else []
    if n and set(t["operators"]) <= set(own):
        no.append(f"every operator known to have accepted it is its author's own ({own[0]})")
    return yes, no


CANARY = "canary/1"


def opening(body, flaw, salt):
    """The bytes of a canary's opening: what a version with this `body` gets wrong, sealed by `salt` (64 hex digits from
    a secure source: without it a reviewer holding the version could try guesses of `flaw` against the commitment). It
    names the body and not the version's id, which rests on the planter's chain and so on the commitment itself."""
    if not S.hex64(salt):
        raise ValueError("a canary's salt is 64 hex digits")
    return C.canon({"canary": CANARY, "body": C.doc_id(body), "flaw": flaw, "salt": salt})


def canaries(rep, recs, blobs):
    """[(version, challenge)] of the revealed canaries: versions planted with a known flaw, to see who accepts them.
    Planting one takes no new kind of record:

        1. commit    the planter files any record whose `refs` hold the id of an opening's blob; the blob stays home;
        2. plant     the version is filed, its record after the commitment in the planter's chain (or citing it);
        3. reveal    once the verdicts are in, the planter publishes the blob and challenges the version: the
                     challenge's `statement` is the flaw, word for word, its `refs` hold the blob and the challenges
                     others filed on the version.

    It is one only if the opening names this version's body and the flaw the challenge states (else "something is wrong",
    committed to with every version, would turn any later find into a plant), if the version comes after the commitment by links (`refs`,
    `prev`; never `at`, the planter's own word: a flaw found later could be passed off as planted), and if a replayer
    reproduced the challenge on it: a planter's word that a version is bad charges nobody. Who reads the store sees that
    something was committed, not what; a planter that commits only when it plants gives that away."""
    out, memo = [], {}
    for c, x in sorted(rep["challenges"].items()):
        v = x["target"]
        if v not in recs or not any(on == v and w == "reproduces" for on, w, _ in x["replays"]):
            continue
        for b in recs[c].get("refs", []):
            try:
                doc = C.loads(blobs[b]) if b in blobs else None
            except ValueError:                       # evidence that is no strict JSON, or nests too deep, is no opening
                continue
            if not isinstance(doc, dict) or doc.get("canary") != CANARY or not S.hex64(doc.get("salt")) \
                    or doc.get("body") != C.doc_id(recs[v]["body"]) or doc.get("flaw") != recs[c]["body"].get("statement"):
                continue
            if any(b in r.get("refs", []) and r["actor"] == recs[c]["actor"] and _cites(recs, v, i, memo, chain=True)
                   for i, r in recs.items()):
                out.append((v, c))
                break
    return out


def ledger(rep, recs=None, blobs=None):
    """The witness ledger, per actor: `accepted`, the versions whose guard the actor's acceptance counts toward;
    `refuted`, of those, [version, challenge] where a replayer attested `reproduces` on that challenge with `on` that
    version *later* than one of the actor's acceptances of it (an acceptance: an attest of the actor's on that version
    holding every member of the version's guard `match`, as the engine counts it; Codex challenge 049f0ec2b8c5: an
    attest short of the match was compared too). "Later" is read from citations first: the replay citing
    the acceptance, directly or through records it cites, is later whatever its date; the acceptance citing the replay
    is not; only where neither cites the other is it the dates, the acceptance's no later than the replay's (Codex
    challenge on c1cace09dd7c: an acceptance citing the refutation was read as refuted; Codex challenge caae1baae65e:
    citing a challenge not yet reproduced exempted a later refutation, and a date outranked a citation); `challenged`, the challenges the actor filed; `replayed`, of those, the
    ones a replayer reproduced on their own target; `missed` and `caught`, [version, challenge] of the canaries
    (`canaries`) the actor accepted, in a guard's role or in none, before the reveal, and those it had challenged itself
    when the reveal cites that challenge (its own date is no evidence that it came before). One that did both is in
    both; a planter and a version's author are in neither. `caught` alone rates no one: an actor that challenges
    everything catches every canary, so read it beside `challenged` and `replayed`. Read from the report (versions' accepted_by, challenges' replays,
    the graph, the records' refs and dates): it grants nothing, and no rule reads it. `at` is each filer's own word, which is
    why it orders only what no citation does. A challenge answered without a replay (a successor
    accepted) credits nobody here."""
    recs = rep.get("_recs", {}) if recs is None else recs     # {id: record}: a repository's report carries it
    blobs = rep.get("_blobs") or {} if blobs is None else blobs
    _, _, into = index(rep)
    actor = {n[0]: n[3] for n in rep["graph"]["nodes"]}
    rows, reproduced, memo = {}, {}, {}

    def before(m, r):       # acceptance m, replay id r: a citation orders them first, `at` only where none does
        if _cites(recs, r, m["id"], memo):
            return True
        if _cites(recs, m["id"], r, memo):
            return False
        return m["at"] <= recs[r]["at"]
    row = lambda a: rows.setdefault(a, {"accepted": [], "refuted": [], "challenged": [], "replayed": [],
                                         "missed": [], "caught": []})
    for c, x in sorted(rep["challenges"].items()):
        row(actor[c])["challenged"].append(c)
        if any(on == x["target"] and v == "reproduces" for on, v, _ in x["replays"]):
            row(actor[c])["replayed"].append(c)
            replayers = {a for on, v, a in x["replays"] if on == x["target"] and v == "reproduces"}
            runs = [i for rel, i in into.get(c, []) if rel == "attest" and i in recs and recs[i]["actor"] in replayers
                    and recs[i]["body"].get("verdict") == "reproduces" and recs[i]["body"].get("on") == x["target"]]
            reproduced.setdefault(x["target"], []).append((c, runs))
    for v, g in sorted(rep["versions"].items()):
        for a in g["accepted_by"]:
            row(a)["accepted"].append(v)
            match = ((recs.get(v) or {}).get("guard") or {}).get("match")
            mine = [dict(recs[i], id=i) for rel, i in into.get(v, []) if rel == "attest" and i in recs
                    and recs[i]["actor"] == a and match is not None   # an attest the guard counts: every member of its
                    and all(recs[i]["body"].get(k, _NOWHERE) == x for k, x in match.items())]   # match (engine._attested)
            row(a)["refuted"] += [[v, c] for c, runs in reproduced.get(v, [])
                                  if any(before(m, r) for m in mine for r in runs)]
    for v, c in canaries(rep, recs, blobs):
        said = [dict(recs[i], id=i) for rel, i in into.get(v, []) if rel in ("attest", "challenge") and i in recs
                and recs[i]["actor"] not in (recs[v]["actor"], recs[c]["actor"])]
        for a in sorted({r["actor"] for r in said if r["kind"] == "attest" and r["body"].get("verdict") == "accept" and before(r, c)}):
            row(a)["missed"].append([v, c])
        for a in sorted({r["actor"] for r in said if r["kind"] == "challenge" and _cites(recs, c, r["id"], memo)}):
            row(a)["caught"].append([v, c])
    return dict(sorted(rows.items()))


def refuted_keys(rep, keys, recs, blobs):
    """{public key: [[version, challenge], ...]}: the versions this receiver relied on and saw refuted, under the keys `keys`
    (its trust, {actor: [key]}) binds to whoever stood behind them: each acceptor the ledger charges (`refuted`, and a
    canary it `missed`), and the version's author. A refutation of a version nobody had accepted is a review at work and
    charges nobody: counted too, it would mark most the author whose work is read most."""
    actor, out = {n[0]: n[3] for n in rep["graph"]["nodes"]}, {}
    for a, row in ledger(rep, recs, blobs).items():
        for v, c in row["refuted"] + row["missed"]:
            for k in {k for who in (a, actor.get(v)) for k in keys.get(who) or ()}:
                out.setdefault(k, set()).add((v, c))
    return {k: [list(x) for x in sorted(vs)] for k, vs in sorted(out.items())}


_NOWHERE = object()      # a member an attest does not have equals nothing, null included


def _cites(recs, x, y, memo, chain=False):
    """Whether record `x` cites record `y`, directly or through records it cites (ids are hashes: no cycle); with
    `chain`, `prev` counts as a citation too: each record commits to its actor's chain before it."""
    key = (x, y, chain)
    if key not in memo:
        seen, todo = {x}, [x]
        while todo:
            r = recs[todo.pop()]
            for z in r.get("refs", []) + ([r["prev"]] if chain and r.get("prev") else []):
                if z == y:
                    seen = None
                    break
                if z in recs and z not in seen:
                    seen.add(z)
                    todo.append(z)
            if seen is None:
                break
        memo[key] = seen is None
    return memo[key]

RULES = "rules@1"


def identity(rep, snap):
    """A store's identity (obligation ec6d1ebe, docs/V3.md §14): the root of its one `rules@1` lineage, the genesis of
    the publisher's rules (stage 2a), a record that says whose rules these are, and signed by a key it binds to its own
    author. {"identity": id, "by": "rules@1"}, or {"identity": None, "why": ...} when the store counts no such lineage,
    or more than one, or its genesis carries no signature under its own body's binding. Not the first record by time:
    anyone may append a record dated earlier, and the store's name would move. Not the `repository` string of v3.json:
    a store gives itself that, and another can copy it. Nor the store's admission alone: v3.json's trust is self-given
    too, and a record's id does not cover its signature, so a store could copy the genesis, bind its author to a key of
    its own and re-sign it. `snap` holds the envelopes, and only the store's own records name it: a source read beside
    them (Snapshot.own) would else give a store its name, or take it away with a second genesis. A store that copies the genesis with its signature claims to
    continue those rules, as a minds chain that copies a genesis does."""
    own = snap.lines if snap.own is None else snap.own
    roots = sorted(L for L, lin in rep["lineages"].items() if lin["schema"] == RULES and L in own)
    if len(roots) != 1:
        return {"identity": None, "why": f"{len(roots)} {RULES} lineages: the store names its rules by none" if roots
                else f"no {RULES} genesis: the store is named only by where it is read"}
    root = roots[0]
    if not any(_self_signed(root, env, snap.reading.verifies) for env in snap.lines.get(root, [])):
        return {"identity": None, "why": f"the {RULES} genesis {root[:12]} is signed by no key its body binds to its "
                                         f"author: a copy re-signed elsewhere names no store"}
    return {"identity": root, "by": RULES}


def _self_signed(i, env, verifies=None, body=None):
    """Whether envelope `env` of record `i` is signed by a key that `body`, the record's own unless given, binds to its actor
    (a rules body's trust.keys) and does not end: what `body` says still counts of an ended key cannot name a record that names `body`,
    whose id it would have to hold. The signature is of the record as it is, whoever's body names the key."""
    rec, sig = env.get("record") or {}, env.get("sig")
    trust = ((rec.get("body") if body is None else body) or {}).get("trust")
    keys = trust.get("keys") if isinstance(trust, dict) else None
    keys = keys.get(rec.get("actor")) if isinstance(keys, dict) else None
    if not isinstance(sig, dict) or not isinstance(keys, list):
        return False
    ended = trust.get("ended", {})             # any JSON value: the body is read before anything says it is a trust
    if not isinstance(ended, dict):
        return False
    return any(isinstance(k, str) and k not in ended and _verifies(rec, i, sig, k, verifies) for k in keys)


def _verifies(r, i, sig, public, verifies):
    try:
        return (verifies or R.verifies)(r, i, sig, public)
    except (ValueError, TypeError, KeyError):
        return False


def _cyclic_nodes(edges):
    """Find the nodes in cycles by iterative Kosaraju, including singleton self-loops."""
    reverse = {v: [] for v in edges}
    for v, deps in edges.items():
        for dep in deps:
            reverse[dep].append(v)

    seen, finished = set(), []
    for root in edges:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(edges[root]))]
        while stack:
            v, children = stack[-1]
            dep = next(children, None)
            if dep is None:
                finished.append(v)
                stack.pop()
            elif dep not in seen:
                seen.add(dep)
                stack.append((dep, iter(edges[dep])))

    seen.clear()
    on_cycle = set()
    for root in reversed(finished):
        if root in seen:
            continue
        component = [root]
        seen.add(root)
        for v in component:
            for source in reverse[v]:
                if source not in seen:
                    seen.add(source)
                    component.append(source)
        if len(component) > 1 or root in edges[root]:
            on_cycle.update(component)
    return on_cycle


def grounded(rep, i, recs=None):
    """Whether entity version `i` is GROUNDED (minds' Grounded, proofs/Vars1/Grounded.lean, read over a Warrant report):
    it and every entity version it rests on, by `ref` and by `requires` (a required lineage through its effective
    version), transitively, is the effective version of a lineage whose reliance is ELIGIBLE. The least fixed point:
    a version on a cycle of grounds is not grounded. `failing` names each version of the closure that fails, with why:
    NOT_A_VERSION, UNAVAILABLE (no record of it here), NOT_EFFECTIVE (the version asked about is not its lineage's
    effective version, or a cited lineage has none), RELIANCE (its lineage is PENDING, CHALLENGED or FORK), CYCLE. A reference to no record of the report
    (a blob, or a record held elsewhere) is listed under `outside` and decides nothing: whether a closure's evidence
    must be present is R-EVIDENCE-PRESENCE (docs/V3.md §12). Pure, without recursion; ELIGIBLE alone does not
    propagate (a lineage is ELIGIBLE on a ground that is not), which is what this answers. `recs` ({id: record}, as
    ledger and frontier take it; else the report's `_recs`) is where an obligation's `answers` is read: a caller
    whose report carries no records must pass them (Codex f9698537 on #426: the agent's graph op did not)."""
    order, edges, failing, outside = _closure([i], rep, recs)
    return {"from": i, "grounded": not failing, "closure": len(order), "failing": [[v, failing[v]] for v in order if v in failing], "outside": sorted(outside)}


def ungrounded(rep, recs=None):
    """[{lineage, version, schema, on, why}] of the ELIGIBLE lineages whose effective version `grounded` would not call grounded, in one pass
    over the graph: `on`, the nearest version of its closure that fails (the least id of those as near), and why."""
    tops = {lin["effective"]: root for root, lin in rep["lineages"].items() if lin["reliance"] == "ELIGIBLE" and lin["effective"]}
    order, edges, failing, _ = _closure(sorted(tops), rep, recs)
    above = {}
    for v in order:
        for g in edges[v]:
            above.setdefault(g, []).append(v)
    on, near = {v: v for v in failing}, sorted(failing)
    while near:                                    # up from what fails, a step at a time
        found = {}
        for v in near:
            for u in above.get(v, ()):
                if u not in on:
                    found[u] = min(found.get(u, on[v]), on[v])
        on.update(found)
        near = sorted(found)
    return [{"lineage": tops[v], "version": v, "schema": rep["lineages"][tops[v]]["schema"], "on": on[v], "why": failing[on[v]]}
            for v in sorted(tops) if v in on]


def _closure(tops, rep, recs):
    """(versions, {version: its grounds}, {version: why it fails}, what is cited and lies outside the report) of `tops` and all they rest on."""
    nodes, out, _ = index(rep)
    lineage = {v: root for root, lin in rep["lineages"].items() for v in lin["versions"]}

    recs = recs if recs is not None else rep.get("_recs") or {}

    def grounds(v):
        """The grounds of v: each entity it cites by `ref`, or requires, read as its lineage (a lineage is named by any
        of its versions, its root as a rule): the lineage's effective version, or the version itself when none is. The
        ref that is v's own `answers` (the goal an obligation answers, which warrant.roadmap also cites) is a direction,
        not a ground: a met goal citing the obligations that answer it made each read CYCLE (minds: 88 failing on 18)."""
        gs, far = [], []
        answers = ((recs.get(v) or {}).get("body") or {}).get("answers")
        for rel, b in sorted(out.get(v, [])):
            if rel not in ("ref", "requires") or (rel == "ref" and b == answers):
                continue
            if b not in nodes:
                (far if rel == "ref" else gs).append(b)
            elif nodes[b]["kind"] == "entity":
                lin = rep["lineages"].get(lineage.get(b))
                gs.append((lin["effective"] or b) if lin else b)
        return sorted(set(gs)), far

    def local(v):
        if v not in nodes:
            return "UNAVAILABLE"
        if nodes[v]["kind"] != "entity" or v not in lineage:
            return "NOT_A_VERSION"
        lin = rep["lineages"][lineage[v]]
        if lin["effective"] != v:
            return "NOT_EFFECTIVE"
        return None if lin["reliance"] == "ELIGIBLE" else f"RELIANCE {lin['reliance']}"

    seen, order, outside, edges = set(tops), list(tops), set(), {}
    for cur in order:                              # the closure, breadth first
        gs, far = grounds(cur) if cur in nodes else ([], [])
        edges[cur] = gs
        outside |= set(far)
        for g in gs:
            if g not in seen:
                seen.add(g)
                order.append(g)
    on_cycle = _cyclic_nodes(edges)
    whys = {v: local(v) or ("CYCLE" if v in on_cycle else None) for v in order}
    return order, edges, {v: why for v, why in whys.items() if why}, outside

SAID = ("attest", "challenge")


def frame(rep, roots):
    """The frame of lineage `roots` in a report (site/reader.mjs frame(), the same predicate, held to it by vectors):
    the sorted ids reached, breadth first, from every version of each root by (a) the graph's WALK edges outwards,
    (b) an attest or a challenge onto a member (inwards) and (c) every version of a member's lineage; only ids that
    are nodes of the view. What lies in other stores ((d) of the reader) is not this store's."""
    out, into = {}, {}
    for a, rel, b in rep["graph"]["edges"]:
        if rel not in WALK:
            continue
        out.setdefault(a, []).append(b)
        if rel in SAID:
            into.setdefault(b, []).append(a)
    root_of = {v: L for L, lin in rep["lineages"].items() for v in lin["versions"]}
    seen, todo = set(), []
    def reach(x):
        if x not in seen:
            seen.add(x)
            todo.append(x)
    for L in roots:
        for v in (rep["lineages"].get(L) or {}).get("versions", []):
            reach(v)
    k = 0
    while k < len(todo):
        cur = todo[k]
        k += 1
        for b in out.get(cur, []):
            reach(b)
        for a in into.get(cur, []):
            reach(a)
        if cur in root_of:
            for v in rep["lineages"][root_of[cur]]["versions"]:
                reach(v)
    nodes = {n[0] for n in rep["graph"]["nodes"]}
    return sorted(i for i in seen if i in nodes)


def answer(rep, query, data, adapter):
    # as_of decides which records the assessment reads (engine._authentic): two cutoffs of one snapshot are two
    # answers (Codex 943a49fe); with none given it is the snapshot's latest record time, so it moves with the root
    lens = C.doc_id({"code": rep["code"], "adapter": adapter, "trust": rep["trust"], "profile": rep["profile"],
                     "as_of": rep["as_of"], "query": query, **({"checkout": rep["checkout"]} if "checkout" in rep else {})})
    return {"root": rep["snapshot"], "lens": lens, "query": query, "data": data}


def rules(snap, doc, ids=None, void=frozenset()):
    """Whether `doc`, a store's `.warrant/v3.json` as it was served, is what the store's own `rules@1` records lead to:
    {state, identity, version, number, why}. The file is signed by nobody, so whoever serves it can add a key to it, and
    under the file so changed the store's identity and every verdict still read as the publisher's. The records are
    signed: from the genesis (signed by a key its own body binds) each version is followed to the one signed, under the
    keys and the pr/acceptor role of the version before it, by an actor who held them. Nothing is read under `doc`, or a
    changed file could hide the very records that contradict it.

    CURRENT: `doc` is the last version. OLDER: an earlier one, as it was before keys or roles changed. OTHER: none of
    them. FORK, TWO: the records name no single version. UNRECORDED: there is no genesis, and `doc` is the server's word
    alone. `why` is None for CURRENT and UNRECORDED. A server that drops every rules record reads UNRECORDED, or starts
    a genesis of its own: only a reader who keeps the identity it saw notices. `ids`: the store's own records, when
    `snap` holds others. `void`: the versions a merge the gate reverted brought (warrant.gate.reverted_rules), for a reader
    with the repository's history: the lineage goes on from them, and they name no rules and no keys."""
    vs = {i: envs for i, envs in snap.lines.items() if (ids is None or i in ids) and _is_rules(envs[0].get("record"))}
    rec = {i: envs[0]["record"] for i, envs in vs.items()}
    roots = sorted(i for i in vs if rec[i].get("lineage") is None and any(_self_signed(i, env) for env in vs[i]))

    def out(state, path=(), why=None):
        return {"state": state, "identity": roots[0] if len(roots) == 1 else None, "version": path[-1] if path else None,
                "number": len(path), "why": why}
    if not set(roots) - void:
        return out("UNRECORDED")
    if len(roots) > 1:
        return out("TWO", why=f"the store holds {len(roots)} {RULES} geneses: its rules are one lineage")
    path, after = _followed(vs, rec, roots[0], void)
    if after:
        return out("FORK", path, f"{len(after)} versions of the publisher's rules follow {path[-1][:12]}")
    path = [i for i in path if i not in void]
    try:
        file = C.canon(doc)
    except ValueError:
        file = None
    same = [i for i in path if C.canon({k: v for k, v in rec[i]["body"].items() if k != "state"}) == file]
    if path[-1] in same:
        return out("CURRENT", path)
    if same:
        return out("OLDER", path, f"the rules served (.warrant/v3.json) are version {path.index(same[-1]) + 1} of the publisher's "
                                  f"own, whose records name version {len(path)}, {path[-1][:12]}")
    return out("OTHER", path, "the rules served (.warrant/v3.json) are not the ones the publisher's signed records name "
                              f"(version {len(path)}, {path[-1][:12]}): the file was changed by someone who did not sign")


def _followed(vs, rec, root, void):
    """(the versions from genesis `root` on, each signed under the rules before it; those after the last, when more than
    one claims its place)."""
    path = [root]
    while True:
        last = rec[next(i for i in reversed(path) if i not in void)]["body"]
        roles = last["profile"].get("roles") if isinstance(last.get("profile"), dict) else None
        held = roles.get("pr/acceptor") if isinstance(roles, dict) else None
        after = sorted(i for i in vs if rec[i].get("lineage") == path[-1] and isinstance(held, list) and rec[i].get("actor") in held
                       and any(_signed_under(last, i, env) for env in vs[i]))
        if len(after) != 1:
            return path, after
        path += after


def _is_rules(r):
    """Whether record `r` is a version of the rules. One with a guard is none: it says of itself that it waits, and a reader who took it for the rules in
    force would read under what one author wrote and nobody accepted."""
    b = r.get("body") if isinstance(r, dict) else None
    return isinstance(b, dict) and r.get("kind") == "entity" and r.get("schema") == RULES and b.get("state") == "in force" and r.get("guard") is None


def _signed_under(body, i, env):
    """Whether envelope `env` of record `i` is signed by a key that the rules `body` bind to the record's actor."""
    return _self_signed(i, env, body=body)
