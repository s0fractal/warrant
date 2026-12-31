"""The one backend of warrant-agent/3: `call(cfg, op, request)` -> {"ok": result} or {"error": code, ...}.

Every operation that reads records reads the store once and assesses it in process (warrant.assess)
under the workspace's trust and profile: the store is admitted by size first (the workspace's
`store_bytes`), then by the engine's LIMITS, whose nesting bound keeps the assessment off the
interpreter's stack limit. Nothing is cached and no view is kept between calls; within one, a line read again (under
the writers' lock, after the write) is not parsed again (warrant.store.Reading).

  workspace  {workspace?}                              the configuration by name and a summary of each store
  context    {workspace, targets?, actor?}             per target: its node, lineage, guard, challenges and the
                                                       attests on it; the actor's frontier (default: the signer)
  read       {workspace, target, kind?, offset?, max_bytes?}   a record's line or a blob's bytes, chunked
  graph      {workspace, op, target?, actor?}          around | path | why | grounded | frontier | ledger | export, with root and lens
  across     {query, actor?, target?, schema?, offset?, max_bytes?}   stores | actor | open | challenges | rests over
                                                       every workspace, each assessed alone (warrant.across)
  handoff    {workspace, op, targets?|package}         export the records targets rest on and the verdicts on
                                                       them; inspect a package under this receiver's terms
                                                       (alone or with its store); import one (add-only)
  prepare    {workspace, kind, schema?, body, target?, lineage?, refs?, guard?}   an unsigned record of the
                                                       signer, checked as this receiver would read it
  commit     {workspace, record}                       sign it as the configured signer and append it, a
                                                       compare-and-swap on the signer's chain head (record.prev)
  explain    {word}                                    the static glossary
  find       {workspace, schema?, kind?, actor?, where?, text?, state?, leaves?, limit?}   records by what they say
  inbox      {actor?}                                  what waits for the actor in every workspace (warrant_agent.work)
  blocked    {workspace, pr}                           why a pull request is not merged: the gate's reasons in words, who
                                                       can change each and by what act (warrant_agent.blocked)
  whatif     {workspace, without?, accept?, actor?}   what would change without some records or with acceptances
  next       {workspace, actor?, limit?}               which waiting acceptance of the actor changes the most
  remote     {url, op: status|find|context, under?, ...}   another agent's store read by its HTTPS address
                                                       (warrant_agent.remote), under its rules or a workspace's
  act        {workspace, act, ...; records?}           review-open | review-head | close | accept: the records an act
                                                       files, previewed; with `records`, all signed and appended at once

The signer is the operator's configuration: no request names a key, a path or another actor, and the
seed is read only by commit. A record the engine would reject or list as a problem, or after which it would
refuse the store, is refused at prepare and at commit, never filed: both assess the store with it (_refusals)."""
import base64
import json
import sys
import time
from pathlib import Path

from warrant import across as A
from warrant import drift as D
from warrant import engine as E
from warrant import envelope as EV
from warrant import graph as G
from warrant import jcs as C
from warrant import keys as K
from warrant import records as R
from warrant import review as RV
from warrant import rules as RU
from warrant import shapes as S
from warrant import sources as SRC
from warrant import verify as V
from warrant.repo import begun, begun_twice
from warrant.store import Inadmissible, Refused, Snapshot, _once, takes, views, weigh

from . import AGENT_API, adapter_id
from . import blocked as BL
from . import gate as GT
from . import glossary as GL
from . import lean as LN
from . import remote as RM_
from . import voices as VO
from . import whatif as WI
from . import work as W
from .config import OPERATIONS, STORE_DIR, bounds, repository_config
from .errors import CODES, AgentError, need

PACKAGE = V.PACKAGE
_this = sys.modules[__name__]
GRAPH_OPS = ("around", "path", "why", "grounded", "envelope", "frontier", "ledger", "export", "impact", "delta", "voices")
HANDOFF_OPS = ("export", "inspect", "import")
BATCH_OPS = ("context", "graph", "find", "whatif", "next")
BATCH_MAX = 16


class _PinnedWorkspace:
    """A read-only workspace wrapper pinned to one snapshot assessment for the duration of a `batch` call."""

    def __init__(self, ws, snap, view, trust, profile, rep):
        self._ws = ws
        self._pinned = (snap, view, trust, profile)
        self._rep = rep

    def __getattr__(self, name):
        return getattr(self._ws, name)


class _PinnedConfig:
    def __init__(self, cfg, pinned_ws):
        self._cfg = cfg
        self._pinned_ws = pinned_ws

    def __getattr__(self, name):
        return getattr(self._cfg, name)

    def workspace(self, name):
        if name == self._pinned_ws.name:
            return self._pinned_ws
        return self._cfg.workspace(name)


def _closed(req, required, optional=()):
    need(isinstance(req, dict), "BAD_REQUEST", "a request is a JSON object")
    extra, missing = set(req) - set(required) - set(optional) - {"workspace"}, set(required) - set(req)
    need(not extra and not missing, "BAD_REQUEST", f"unknown members {sorted(extra)} or missing {sorted(missing)}")


def _assess(ws, snap=None, known=None):
    """`known`: a snapshot this call took before; the store is read again, its lines parsed once (store.Reading)."""
    if snap is None and isinstance(ws, _PinnedWorkspace):
        return ws._pinned
    trust, profile = ws.receiver()
    missed = list(getattr(ws, "sources_not_read", ()))       # a remote store names those itself (remote.py)
    try:
        if snap is None:            # a repository's store with the sources its v3.json and store@1 records name beside it
            snap = ws.open().snapshot(known)
            if ws.repo is not None:
                snap, read = SRC.with_sources(ws.repo, snap, SRC.config_doc(ws.repo), trust=trust, profile=profile)
                missed = SRC.unread(read)
        view = snap.reading.view(snap, trust, profile)
        view.sources_not_read = missed
        return snap, view, trust, profile
    except Refused as e:
        raise AgentError("RESOURCE_LIMIT" if "limit" in str(e) else "REFUSED", str(e)) from None
    except R.Invalid as e:
        raise AgentError("RESOURCE_LIMIT" if "limit" in str(e) else "BAD_REQUEST", str(e)) from None


def _report(ws, view):
    """The view's report; in a repository's checkout, a claim whose claims checker acceptances all name other bytes
    than its head's reads STALE, not ELIGIBLE (warrant.drift, G14). A workspace of a store alone has no tree to compare
    the pins with: a lineage the gate covers reads PINS_NOT_CHECKED, never ELIGIBLE (docs/V3.md §10), unless it is read by
    its address and the files were fetched from there (Remote.fetch_files): then those are compared."""
    if isinstance(ws, _PinnedWorkspace) and view is ws._pinned[1]:
        return ws._rep
    rep = G.reported(view)
    rep["_blobs"] = {**rep["_blobs"], **getattr(ws, "pin_maps", {})}
    if getattr(ws, "tree", None) is not None:
        rep["checkout"] = None
        ws.compared = D.served(rep, ws.tree)
    else:
        D.reading(rep, ws.repo)
    return G.bare(rep)


def _resolve(snap, target):
    """A record or blob id from a full id or a unique prefix of at least 8 hex characters."""
    need(isinstance(target, str) and 8 <= len(target) <= 64 and all(c in "0123456789abcdef" for c in target),
         "BAD_REQUEST", "a target is a record or blob id, or a prefix of at least 8 lowercase hex characters")
    ids = [i for i in list(snap.lines) + list(snap.blobs) if i.startswith(target)]
    need(len(set(ids)) == 1, "NOT_FOUND", f"{target} names {len(set(ids))} records or blobs here")
    return ids[0]


def _budget(out, limit):
    data = json.dumps(out, sort_keys=True).encode()
    need(len(data) <= limit, "RESOURCE_LIMIT", f"the result is {len(data)} bytes; this workspace answers {limit} "
         "(name fewer targets, or read one)")
    return out


def _header(rep):
    return {k: rep[k] for k in ("assessment", "snapshot", "trust", "profile", "as_of", "code", "completeness",
                                "canonical", "basis")} | {"adapter": adapter_id(), "agent_api": AGENT_API,
                                                          "rejected": len(rep["rejected"]), "problems": len(rep["problems"]),
                                                          **({"checkout": rep["checkout"]} if "checkout" in rep else {})}


def _signer(ws):
    need(ws.signer is not None, "NO_SIGNER", f"workspace {ws.name!r} has no signer")
    return ws.signer[0]


# ---------------------------------------------------------------- operations

def workspace(cfg, req):
    _closed(req, (), ("workspace",))
    names = [cfg.workspace(req["workspace"]).name] if "workspace" in req else sorted(cfg.workspaces)
    out = []
    for n in names:
        ws = cfg.workspace(n)
        _, view, _, profile = _assess(ws)
        rep = view.report()
        counts = {}
        for lin in rep["lineages"].values():
            key = f"{lin['schema']} {lin['state']}"
            counts[key] = counts.get(key, 0) + 1
        out.append({"workspace": n, "signer": ws.signer[0] if ws.signer else None,
                    "operations": sorted(set(ws.operations) | {"workspace", "explain"}),
                    "roles": sorted(r for r, a in profile["roles"].items() if ws.signer and ws.signer[0] in a),
                    "schemas": rep["schemas"], "lineages": dict(sorted(counts.items())),
                    "sources_not_read": view.sources_not_read, **_header(rep)})
    gate = getattr(cfg, "gate", None)
    return {"workspaces": out, "actions": GT.rules(gate)[0] if gate else None,
            **({} if cfg.workspaces else {"note": "No workspace is configured: warrant_remote reads any public store by its address (op=status, then find, context or rely). "
                                                  "To keep records of your own, the operator runs `warrant init` in a repository and `warrant home add`, or `warrant-agent-mcp init`."})}


def context(cfg, req):
    _closed(req, ("workspace",), ("targets", "actor"))
    ws = cfg.workspace(req["workspace"])
    ws.permit("context")
    snap, view, _, profile = _assess(ws)
    rep = _report(ws, view)
    targets = req.get("targets") or []
    need(isinstance(targets, list) and len(targets) <= 64, "BAD_REQUEST", "targets is a list of at most 64 ids")
    nodes, _, into = G.index(rep)
    caps = {}
    for t in targets:
        i = _resolve(snap, t)
        cap = G.describe(rep, nodes, i)
        if i in view.recs:
            cap["record"] = view.recs[i]
        cap["attests"] = sorted(a for rel, a in into.get(i, []) if rel == "attest")
        cap["horizons"] = {a: G.horizon(rep, a, view.recs) for a in cap["attests"]}    # None: it names no horizon
        cap["challenges"] = {c: rep["challenges"][c] for rel, c in into.get(i, []) if rel == "challenge"}
        if i in rep["versions"]:          # what its reliance does not say: whether it rests on ground, and its pins
            g = G.grounded(rep, i, view.recs)
            cap["grounded"] = {"grounded": g["grounded"], "failing": g["failing"][:8], "failing_count": len(g["failing"])}
            lin = rep["lineages"][G.lineage_of(rep, i)]
            if "drift" in lin:
                cap["drift"] = lin["drift"]
        if i in rep["rejected"]:
            cap["rejected"] = rep["rejected"][i]
        caps[i] = cap
    actor = req.get("actor") or (ws.signer[0] if ws.signer else None)
    need(actor is None or S.is_actor(actor), "BAD_REQUEST", "actor is an actor id")
    out = {**_header(rep), "sources_not_read": view.sources_not_read, "targets": caps,
           "frontier": G.frontier(rep, profile, actor, view.recs) if actor else None}
    return _budget(out, ws.limits["context_bytes"])


def read(cfg, req):
    _closed(req, ("workspace", "target"), ("kind", "offset", "max_bytes"))
    ws = cfg.workspace(req["workspace"])
    ws.permit("read")
    snap = ws.open().snapshot()
    kind = req.get("kind", "record")
    need(kind in ("record", "blob"), "BAD_REQUEST", "kind is record or blob")
    i = _resolve(snap, req["target"])
    if kind == "record":
        need(i in snap.lines, "NOT_FOUND", f"{i[:12]} is not a record")
        data = b"".join(sorted({C.canon(e) + b"\n" for e in snap.lines[i]}))
    else:
        need(i in snap.blobs, "NOT_FOUND", f"{i[:12]} is not a blob")
        data = snap.blobs[i]
    off, size = req.get("offset", 0), min(req.get("max_bytes", ws.limits["read_bytes"]), ws.limits["read_bytes"])
    need(isinstance(off, int) and off >= 0 and isinstance(size, int) and size > 0, "BAD_REQUEST", "offset >= 0, max_bytes > 0")
    chunk = data[off:off + size]
    try:
        text, enc = chunk.decode(), "utf-8"
    except UnicodeDecodeError:
        text, enc = base64.b64encode(chunk).decode(), "base64"
    return {"id": i, "kind": kind, "size": len(data), "offset": off, "encoding": enc, "content": text,
            "next": off + len(chunk) if off + len(chunk) < len(data) else None, "untrusted": True}


def own_history(cfg, rule):
    """gate.history over every workspace of this server, each read under its own rules, for a rule that asks for one."""
    def stores():
        for ws in cfg.workspaces.values():
            snap, view, trust, _ = _assess(ws)
            yield _report(ws, view), trust["keys"], view.recs, snap.blobs
    return GT.history(rule, stores())


def graph(cfg, req):
    _closed(req, ("workspace", "op"),
            ("target", "actor", "range", "format", "min_provenance", "min_families", "action", "threshold", "min_shared"))
    ws = cfg.workspace(req["workspace"])
    ws.permit("graph")
    op = req["op"]
    need(isinstance(op, str) and op in GRAPH_OPS, "BAD_REQUEST", f"op is one of {list(GRAPH_OPS)}")
    need("action" not in req or op == "envelope" and not {"min_provenance", "min_families"} & set(req), "BAD_REQUEST",
         "action goes with op=envelope, and the operator's policy says its minimums")
    need(op == "envelope" or not {"min_provenance", "min_families"} & set(req), "BAD_REQUEST", "min_provenance and min_families go with op=envelope")
    need(not ({"threshold", "min_shared"} & set(req)) or op == "voices", "BAD_REQUEST",
         "threshold and min_shared go with op=voices")
    if op in ("impact", "delta"):
        return _graph_range(ws, op, req.get("range"))
    rule, operators = GT.rule_for(cfg, req["action"]) if "action" in req else (None, None)
    snap, view, trust, profile = _assess(ws)
    rep = _report(ws, view)
    if op in ("around", "path", "why", "grounded"):
        i = _resolve(snap, req.get("target"))
        data = G.grounded(rep, i, view.recs) if op == "grounded" else getattr(G, op)(rep, i)   # answers needs the records
        query = {"op": op, "target": i}
    elif op == "voices":
        threshold = req.get("threshold", 0.85)
        min_shared = req.get("min_shared", 1)
        try:
            data = VO.behavioral(view.recs, view.basis, threshold=threshold, min_shared=min_shared)
        except ValueError as e:
            raise AgentError("BAD_REQUEST", str(e)) from None
        query = {"op": op, "threshold_bps": data["threshold_bps"], "min_shared": min_shared}
    elif op == "envelope":
        i = _resolve(snap, req.get("target"))
        min_prov = req.get("min_provenance")
        min_fam = req.get("min_families")
        if min_prov is not None:
            need(isinstance(min_prov, str) and min_prov in EV.GATE_TIERS,
                 "BAD_REQUEST", "min_provenance is retold or replayed")
        if min_fam is not None:
            need(isinstance(min_fam, int) and not isinstance(min_fam, bool) and min_fam >= 1,
                 "BAD_REQUEST", "min_families is an integer >= 1")
        data = dict(EV.envelope_of(rep, i, view.recs, profile, ws.repo, view.basis, snap.blobs), sources_not_read=view.sources_not_read)
        query = {"op": op, "target": i}
        if rule is not None:
            seen = own_history(cfg, rule)
            EV.hold(data, rep, i, view.recs, operators, trust["keys"], *rule, profile, seen)
            query.update(action=rule[0], held_to=C.doc_id([rule[1], operators, seen]))      # the operator's files and what their stores refuted: in no root, and they change the answer
        if min_prov is not None or min_fam is not None:
            data["policy_gate"] = EV.check_provenance(data, min_prov or EV._RETOLD, min_fam or 1)
            if min_prov is not None:
                query["min_provenance"] = min_prov
            if min_fam is not None:
                query["min_families"] = min_fam
    elif op == "ledger":
        data, query = G.ledger(rep, view.recs, view.snap.blobs), {"op": op}
    elif op == "frontier":
        actor = req.get("actor") or _signer(ws)
        need(S.is_actor(actor), "BAD_REQUEST", "actor is an actor id")
        data, query = G.frontier(rep, profile, actor, view.recs), {"op": op, "actor": actor}
    else:
        fmt = req.get("format") or "json"
        need(fmt in ("json", "dot"), "BAD_REQUEST", "format is json or dot")
        data, query = (G.dot(rep["graph"]) if fmt == "dot" else rep["graph"]), {"op": op, "format": fmt}
    return _budget(G.answer(rep, query, data, adapter_id()), max(ws.limits["context_bytes"], ws.limits["read_bytes"]) * 16)


def _graph_range(ws, op, rng):
    """impact or delta over BASE..HEAD of the workspace's checkout, each commit's store from Git's objects, assessed
    under the workspace's receiver: the result's root names both commits."""
    need(ws.repo is not None, "BAD_REQUEST", f"workspace {ws.name!r} reads a store with no checkout: no range to read")
    need(isinstance(rng, str) and ".." in rng and len(rng) <= 200, "BAD_REQUEST", "range is BASE..HEAD")
    trust, profile = ws.receiver()
    try:
        base, head, s0, s1 = RV.range_snapshots(ws.repo, rng)
    except RV.Failed as e:
        raise AgentError("BAD_REQUEST", str(e)) from None
    reps = []
    for s, at in ((s0, base), (s1, head)):
        rep = G.reported(E.View(s, trust, profile))
        D.reading(rep, ws.repo, at)   # each end against its own commit's tree, as tools/graph.py reads it (Codex c1a49bde)
        reps.append(rep)
    data = G.impact(*reps) if op == "impact" else G.delta(*reps)
    out = G.answer(reps[1], {"op": op, "range": f"{base}..{head}"}, data, adapter_id())
    out["root"] = {"snapshot": out["root"], "base": base, "head": head}
    return _budget(out, max(ws.limits["context_bytes"], ws.limits["read_bytes"]) * 16)


def _reading(ws):
    def read():
        ws.permit("graph")
        trust, profile = ws.receiver()
        snap = A.snapshot_of(ws.open(), ws.limits["store_bytes"])
        if ws.repo is None:
            return snap, trust, profile, None
        return snap, trust, profile, repository_config(ws.repo)[2], RU.of(Path(ws.repo) / STORE_DIR, snap)
    return A.Reading(ws.name, read, ws.repo)


def across(cfg, req):
    budget = bounds(cfg)["context_bytes"]
    readings = [_reading(ws) for _, ws in sorted(cfg.workspaces.items())]
    try:
        if isinstance(req, dict) and req.get("query") == "leans":            # an agent's word, so read here and not in the core
            return LN.answer(readings, req, int(time.time()), budget, adapter_id())
        return A.answer(readings, req, budget, adapter_id())
    except A.Refusal as e:
        raise AgentError(e.code, str(e)) from None


# ---------------------------------------------------------------- handoff

def _package_of(snap, view, rep, roots):
    def rests(start):
        """`start`, what it rests on, and every version of each lineage that one of those requires closed, with what
        those rest on in turn: a requirement is met by the required lineage's closing version, which no edge of the
        requiring record names (its `requires` names the lineage's root). Observed on 9509b865: 8 of this repository's
        35 accepted obligations read PENDING from their own package, the requirement's root carried and its closure
        left behind (verify_test U47)."""
        got, todo = set(), [start]
        while todo:
            new = ({todo[-1]} | {n["id"] for n in G.path(rep, todo.pop())["nodes"]}) - got
            got |= new
            for L in sorted({L for y in new if y in view.recs for L in (view.recs[y]["guard"] or {}).get("requires", [])}):
                todo += [v for v in rep["lineages"].get(L, {}).get("versions", []) if v not in got]
        return got

    keep = set()
    for r in roots:               # a version brings its whole lineage, and everything each version rests on
        root = G.lineage_of(rep, r)
        for x in [r] + (rep["lineages"][root]["versions"] if root else []):
            keep |= rests(x)
    _, _, into = G.index(rep)
    keep |= {i for i, r in view.recs.items() if r["kind"] == "schema"}
    # A migration (docs/V3.md section 9) travels with the records it vouches for, not with every package: its attest
    # and its map decide one thing for a receiver, the basis of a record that has an unsigned line and that the map
    # lists. A package holding no such record reads the same without them (verify_test U46); this repository's map is
    # 333 KB, and 60 of 60 packages of its backed claims held nothing it vouches for (2026-11-10).
    maps = {m: {row[0] for row in E._map_rows(snap.json_blob(r["body"]["target"])) or []}
            for m, r in view.recs.items() if r["kind"] == "attest" and r["schema"] == R.MIGRATION}

    def vouchers(ids):
        unsigned = {i for i in ids if any(e["sig"] is None for e in snap.lines.get(i, []))}
        return {m for m, listed in maps.items() if listed & unsigned}
    keep |= vouchers(keep)
    # A fixpoint, not one pass: every kept record brings the attests and challenges on it, and each of those brings
    # what it rests on and, in turn, the verdicts on it (a replayer's `reproduces` on a challenge; an acceptance of a
    # schema). Bounded by the snapshot, itself within the workspace's store_bytes. (Codex AMEND 1 on #220: one pass
    # left out the replay that made a challenge count, and the receiver read CHALLENGED as ELIGIBLE.)
    todo = sorted(keep)
    while todo:
        for rel, a in into.get(todo.pop(), []):
            if rel in ("attest", "challenge") and a not in keep:
                new = rests(a) - keep
                new |= vouchers(new) - keep
                keep |= new
                todo += sorted(new)
    lines = sorted({C.canon(e).decode() for i in keep if i in snap.lines for e in snap.lines[i]})
    blobs = {h: base64.b64encode(snap.blobs[h]).decode() for i in keep if i in view.recs
             for h in view.recs[i]["refs"] if h in snap.blobs}
    blobs |= {view.recs[i]["body"]["target"]: base64.b64encode(snap.blobs[view.recs[i]["body"]["target"]]).decode()
              for i in keep if i in view.recs and view.recs[i]["schema"] == R.MIGRATION
              and view.recs[i]["body"]["target"] in snap.blobs}
    blobs |= {h: base64.b64encode(snap.blobs[h]).decode()
              for i in keep if i in view.recs and view.recs[i]["kind"] == "attest"
              and isinstance(view.recs[i]["body"].get("files"), str)
              and (h := view.recs[i]["body"]["files"]) in snap.blobs}
    return {"warrant": PACKAGE, "roots": sorted(roots), "lines": lines, "blobs": dict(sorted(blobs.items()))}


def _unpack(pkg, limit):
    """The package's lines and blobs, read by the core's one reader of the format (warrant.verify)."""
    try:
        return V.unpack(pkg, limit)
    except V.Refusal as e:
        raise _refusal(e) from None


def _refusal(e):
    if e.code == "TOO_LARGE":
        return AgentError("RESOURCE_LIMIT", "the package exceeds the workspace's store_bytes")
    return AgentError("BAD_REQUEST", str(e))


def handoff(cfg, req):
    op = req.get("op") if isinstance(req, dict) else None
    need(isinstance(op, str) and op in HANDOFF_OPS, "BAD_REQUEST", f"op is one of {list(HANDOFF_OPS)}")
    ws = cfg.workspace(req.get("workspace"))
    ws.permit("handoff")
    if op == "export":
        _closed(req, ("workspace", "op", "targets"))
        snap, view, _, _ = _assess(ws)
        rep = view.report()
        need(isinstance(req["targets"], list) and req["targets"], "BAD_REQUEST", "targets is a non-empty list")
        roots = [_resolve(snap, t) for t in req["targets"]]
        pkg = _package_of(snap, view, rep, roots)
        return {"package": pkg, "digest": Snapshot([x.encode() + b"\n" for x in pkg["lines"]],
                                                     {h: base64.b64decode(b) for h, b in pkg["blobs"].items()}).digest}
    _closed(req, ("workspace", "op", "package"), ("alone",) if op == "inspect" else ())
    lines, blobs = _unpack(req["package"], ws.limits["store_bytes"])
    try:
        pkg_snap = V.snapshot(lines, blobs)
    except V.Refusal as e:
        raise _refusal(e) from None
    if op == "import":
        st = ws.open()
        trust, profile = ws.receiver()
        joined = _beside(ws)
        try:                                    # before a blob is put: a package that would stop every reader of the store leaves it as it was
            with st.locked():
                ws.holds(st, lines, blobs)
                weigh(st.root, st.snapshot(), lines, trust, profile, joined, pkg_snap)
                for data in blobs.values():
                    st.put_blob(data)
                before = set(st.lines())
                st.add_held(lines, readable=(trust, profile, joined))
        except Refused as e:
            raise AgentError("RESOURCE_LIMIT", str(e)) from None
        return {"added": len(set(lines) - before), "blobs": len(blobs), "digest": pkg_snap.digest}
    if req.get("alone", False):
        snap = pkg_snap
    else:
        own = ws.open().snapshot()
        snap = Snapshot(own_lines(own) + lines, {**own.blobs, **blobs})
    _, view, _, _ = _assess(ws, snap)
    rep = G.reported(view)
    D.not_checked(rep)               # a package is read with no tree beside it: never ELIGIBLE on pins nobody compared
    return _budget({**_header(rep), "package": pkg_snap.digest, "roots": V.describe(rep, req["package"]["roots"]),
                    "rejected": {i: w for i, w in rep["rejected"].items() if i in pkg_snap.lines}},
                   ws.limits["context_bytes"])


def own_lines(snap):
    return sorted({C.canon(e) + b"\n" for envs in snap.lines.values() for e in envs})


# ---------------------------------------------------------------- prepare / commit

def _refusals(snap, view, trust, profile, r):
    """Why this receiver's engine would not take `r` as its actor's next record: the store with it is assessed once
    more, `r` signed by a key made for this call and bound to its actor in a copy of the trust (nothing is written,
    the key is never kept), over every raw line of the store, rejected ones included. Refused: a store the engine
    would refuse, a problem it did not have (a record it drops as INVALID is listed as one); a line it would reject
    is the write's to refuse (store.takes). Then the schema rules a pending proposal does not show yet (_schema_problems)."""
    trust, lines = W.as_signed(trust, [r])
    try:
        after = E.View(Snapshot(snap.raw + lines, snap.blobs, known=snap), trust, profile)       # every raw line, as the limits count
    except (Refused, R.Invalid) as e:
        return [f"the store with it would be refused: {e}"]
    out = [f"{c}: {d}" for c, x, d in after.problems if [c, x, d] not in view.problems]     # an INVALID record is one too
    if r["schema"] == R.MIGRATION:                          # an attest of it by whoever is no migrator lists no problem, and vouches for nothing
        out.append(f"INVALID: {R.MIGRATION} is the migration's own word (docs/V3.md section 9), which nobody files here")
    return out + (_schema_problems(view, r) if r["kind"] == "schema" else [])


def _schema_problems(view, r):
    """A schema proposal as _schemas will read it once its quorum is met (short of it, the engine lists it as
    pending, not as a problem): filed by a schema/author, and either the root of a name no counted schema has or
    the successor of its counted leaf, by the root's actor, under the same name."""
    b = r["body"]
    if E._schema_problem(b):
        return []                                       # the engine's own SCHEMA_NOT_COUNTED says why
    out = [] if view.holds(r["actor"], "schema/author") else [f"SCHEMA_NOT_COUNTED: {r['actor']!r} holds no schema/author role here"]
    if r["lineage"] is None:
        if b["name"] in view.schemas:
            out.append(f"SCHEMA_CONFLICT: {b['name']!r} is counted already; file a successor of {view.schemas[b['name']]['id'][:12]}")
        return out
    p, root = view.recs.get(r["lineage"]), view.schema_root.get(r["lineage"])
    if p is None or p["kind"] != "schema" or root is None:
        out.append("LINEAGE_BROKEN: it succeeds no counted schema")
    elif view.recs[root]["actor"] != r["actor"]:
        out.append(f"LINEAGE_NOT_AUTHOR: the schema lineage is {view.recs[root]['actor']!r}'s")
    elif view.schemas.get(p["body"]["name"], {}).get("id") != r["lineage"]:
        out.append(f"SCHEMA_CONFLICT: {r['lineage'][:12]} is not the counted leaf of {p['body']['name']!r}; a successor of it forks")
    elif b["name"] != p["body"]["name"]:
        out.append(f"a successor keeps its schema's name {p['body']['name']!r}")
    if p is not None and r["at"] < p["at"]:
        out.append("LINEAGE_BACKDATED: dated before the version it succeeds")
    return out


def _aimed(snap, view, req, body, refs):
    """(body, refs) of an attest or a challenge with its target resolved, in both; an acceptance with no schema also
    with the horizon it accepts within (graph.with_seen); a schema's closed body is left as given."""
    kind = req["kind"]
    if kind not in ("attest", "challenge"):
        return body, refs
    t = _resolve(snap, req.get("target") or body.get("target") or "")
    body = dict(body, target=t)
    if kind == "attest" and body.get("verdict") == "accept" and req.get("schema") is None:
        body = G.with_seen(view.report(), body)
    return body, refs + [t]


def prepare(cfg, req):
    _closed(req, ("workspace", "kind", "body"), ("schema", "target", "lineage", "refs", "guard", "preview"))
    preview = req.get("preview", False)
    need(isinstance(preview, bool), "BAD_REQUEST", "preview is a boolean")
    ws = cfg.workspace(req["workspace"])
    ws.permit("prepare")
    actor = _signer(ws)
    own = ws.open().snapshot()                      # the signer's chain is this store's, as commit holds it: a source may hold a branch of it
    snap, view, trust, profile = _assess(ws, known=own)
    kind, body = req["kind"], req["body"]
    need(kind in R.KINDS and isinstance(body, dict), "BAD_REQUEST", f"kind is one of {list(R.KINDS)}; body an object")
    body, refs = _aimed(snap, view, req, body, list(req.get("refs") or []))
    schema, guard = req.get("schema"), req.get("guard")
    s = view.schemas.get(schema) if isinstance(schema, str) else None
    if s is not None:
        refs += sorted(R.body_refs(s["fields"], body))
        if kind == "entity" and guard is None and isinstance(s["states"], dict):
            guard = s["states"].get(body.get("state"))            # the schema's minimal guard for the state
    lineage = req.get("lineage")
    if lineage is not None:
        lineage = _resolve(snap, lineage)
    h = E.head(own, trust, actor)
    at = max(int(time.time()), h["at"] or 0, (view.recs.get(lineage) or {}).get("at", 0))     # never backdated
    try:
        r = R.record(kind, actor, at, body, schema=schema, lineage=lineage, refs=refs, guard=guard, prev=h["id"])
        held = {i: x for v in views(ws.open().root, own, trust, profile, _beside(ws)) for i, x in v.recs.items()}
        seen = [i for i, x in held.items() if begun_twice(r, x)]          # it begins beside them knowingly: commit holds it to that (repo.begun)
        if seen:
            r = R.record(kind, actor, at, body, schema=schema, lineage=lineage, refs=[*refs, *seen], guard=guard, prev=h["id"])
    except (R.Invalid, Refused, TypeError) as e:
        raise AgentError("INVALID_RECORD", str(e)) from None
    why = _refusals(snap, view, trust, profile, r)
    need(not why, "INVALID_RECORD", "; ".join(why), problems=why)
    _taken(ws, own, view, trust, profile, [r])
    out = {"record": r, "id": R.rid(r), "bytes": len(R.line(r)[1]), "next": "commit with this record, unchanged"}
    if preview:       # as if committed: a key of this call alone signs it, trusted for the signer in this reading only
        cand_trust, lines = W.as_signed(trust, [r])
        cand_snap = Snapshot(sorted(set(snap.raw) | set(lines), key=snap.reading.key), snap.blobs, known=snap)
        before = WI._report(_this, ws, snap, trust, profile)
        after = WI._report(_this, ws, cand_snap, cand_trust, profile)
        out["preview"] = {"root": snap.digest, "changed": WI._rows(before, after), "ledger_mutated": False}
    return out


def _beside(ws):
    """What reads the sources of the workspace's repository beside a store's snapshot, whichever way the configuration names it: a write to a
    checkout's `.warrant` is held to what its sources hold too (Codex on #906). None for a store alone."""
    root = ws.repo if ws.repo is not None else SRC.checkout_of(ws.store)
    return SRC.joined(root) if root is not None else None


def _taken(ws, own, view, trust, profile, records):
    """Refused where the write would refuse `records`, one chain of the signer's, on the store `own` as it is, which with its sources reads as `view`: what is
    offered to be filed unchanged (prepare, act) can be: what it begins beside, it names (prepare). The write asks the same under the lock, on the store as it is then."""
    bound, actor = trust, records[0]["actor"]
    trust, lines = W.as_signed(bound, records)
    real = {k for k in bound["keys"].get(actor, []) if E.may_sign(bound, actor, k)}
    need(real, "SIGNER_NOT_TRUSTED", f"this workspace's trust binds to {actor!r} no key that may sign: no commit would take what it files")
    stand_in = actor, next(k for k in trust["keys"][actor] if k not in bound["keys"].get(actor, [])), real
    st = ws.open()
    ws.holds(st, lines)
    try:
        takes(st.root, own, records, lines, trust, profile, _beside(ws), stand_in=stand_in)
    except Refused as e:
        raise AgentError("INVALID_RECORD", str(e), problems=[str(e)]) from None


def _chain_since(snap, new, prev):
    """The records of the signer's chain between `prev` and `new` (which goes on from the head), or None when the chain does
    not lead back to `prev`: what was filed since is then not known."""
    out, at = [], new["prev"]
    while at != prev:
        held = snap.lines.get(at)
        if held is None:
            return None
        out.append((at, held[0]["record"]))
        at = held[0]["record"]["prev"]
    return out


def _says(r):
    """The canonical bytes of a record but for its place in the chain: in Python True == 1, and they are two statements."""
    return C.canon({k: v for k, v in r.items() if k not in ("prev", "at")})


def _not_rechained(r, since):
    """Why `r`, prepared on an earlier head, may not be filed on the present one, or None: only its place in the signer's
    chain moved, and nothing the signer filed `since` (_chain_since) says it again or takes its place."""
    if "seen" in r["body"]:
        return "it says what its signer had seen, and that was before the records filed since"
    if r["kind"] == "attest" and r["body"].get("verdict") == "accept":      # its list of what was seen did not fit (graph.with_seen), or was never made
        return "it accepts, and does not say what its signer had seen: the records filed since may bear on it"
    if since is None:
        return "its prev is not in the signer's chain"
    says = _says(r)
    for i, x in since:
        if _says(x) == says:
            return f"it is filed already, as {i}"
        if r["lineage"] is not None and x["lineage"] == r["lineage"]:
            return f"{i} succeeds {r['lineage'][:12]} already, and a second successor would fork it"
    return None


def _sign(ws, snap, trust, profile, actor, records, rechain, refusals, moved):
    """(ids, records as signed) of `records`, one chain assessed at `snap`, signed by the workspace's signer and written
    at once; under the writers' lock they are assessed again when the store or a record is no longer what was assessed.
    `refusals(snap, view, trust, profile, records)` says what the rules hold against them, `moved(now, new)` why they may
    not be filed on a head that moved."""
    try:
        key = K.Key.from_seed_hex(ws.signer[1].read_text())
    except (OSError, ValueError) as e:
        raise AgentError("NO_SIGNER", f"the signer's seed cannot be read: {type(e).__name__}") from None
    need(E.may_sign(trust, actor, key.public), "SIGNER_NOT_TRUSTED",
         f"the signer's key {key.id[:12]} is not one this workspace's trust binds to {actor!r}")
    st = ws.open()
    signed, joined = records, _beside(ws)

    def admit(now, recs):        # under the writers' lock: no other writer moves the store between this and the write
        nonlocal signed
        signed = recs
        ws.holds(st, [R.line(r, key)[1] for r in recs])
        if recs[0]["prev"] != records[0]["prev"]:      # only when asked to: without `rechain` extend has refused it by now
            why = moved(now, recs)
            if why:
                raise Refused(f"CHAIN_MOVED: the head of {actor} is {recs[0]['prev']}, and what was prepared is not chained on it: {why}")
        try:
            read = _once(joined) if joined else None
            twice = begun(records, *views(st.root, now, trust, profile, read))
            if twice:
                return [twice]
            if read is not None:                # a version may go on from one that only a source holds
                now = read(now, trust, profile)
            view = now.reading.view(now, trust, profile)
            if now.digest == snap.digest and signed == records:      # the very bytes assessed before, sources and all: the same answer
                return []
            return refusals(now, view, trust, profile, recs)
        except (Refused, R.Invalid) as e:
            return [f"the store cannot be assessed: {e}"]
    try:
        ids = st.extend(records, key, trust, expect_head=None if rechain else records[0]["prev"] or "", admit=admit, known=snap,
                               no_earlier=rechain, profile=profile, joined=joined)
    except Inadmissible as e:
        raise AgentError("INVALID_RECORD", str(e), problems=e.why) from None
    except Refused as e:
        raise AgentError("CHAIN_MOVED" if "CHAIN_MOVED" in str(e) else "REFUSED", str(e)) from None
    return ids, signed


def commit(cfg, req):
    _closed(req, ("workspace", "record"), ("rechain",))
    rechain = req.get("rechain", False)
    need(isinstance(rechain, bool), "BAD_REQUEST", "rechain is a boolean")
    ws = cfg.workspace(req["workspace"])
    ws.permit("commit")
    actor = _signer(ws)
    r = req["record"]
    try:
        R.check(r)
    except (R.Invalid, TypeError) as e:
        raise AgentError("INVALID_RECORD", str(e)) from None
    need(r["actor"] == actor, "NOT_PERMITTED", f"the signer of this workspace is {actor!r}, not {r['actor']!r}")
    snap, view, trust, profile = _assess(ws)
    why = _refusals(snap, view, trust, profile, r)
    need(not why, "INVALID_RECORD", "; ".join(why), problems=why)
    (i,), (signed,) = _sign(ws, snap, trust, profile, actor, [r], rechain, lambda *x: _refusals(*x[:4], x[4][0]),
                            lambda now, new: _not_rechained(r, _chain_since(now, new[0], r["prev"])))
    snap, view, _, _ = _assess(ws, known=snap)
    rep = _report(ws, view)          # the filed record's lineage reliance as context reads it (gate / PINS_NOT_CHECKED)
    nodes, _, _ = G.index(rep)
    out = {"id": i, "filed": G.describe(rep, nodes, i), "rejected": rep["rejected"].get(i)}
    return out if signed == r else dict(out, rechained={"prepared": R.rid(r), "prev": signed["prev"], "at": signed["at"]})


def explain(cfg, req):
    _closed(req, ("word",))
    need(isinstance(req["word"], str) and req["word"] in GL.TERMS, "NOT_FOUND", "not a status word this interface answers with; the project's other words (lens, scene, overlay, commons, voice, fragile, desk, horizon, ...) are in docs/GLOSSARY.md")
    return GL.explain(req["word"])


def find(cfg, req):
    return W.find(_this, cfg, req)


def inbox(cfg, req):
    return W.inbox(_this, cfg, req)


def blocked(cfg, req):
    return BL.blocked(_this, cfg, req)


def act(cfg, req):
    return W.act(_this, cfg, req)


def remote(cfg, req):
    return RM_.remote(_this, cfg, req)


def whatif(cfg, req):
    return WI.whatif(_this, cfg, req)


def batch(cfg, req):
    """Run multiple read-only queries against one pinned snapshot assessment of a workspace."""
    _closed(req, ("workspace", "calls"))
    ws = cfg.workspace(req["workspace"])
    calls = req["calls"]
    need(isinstance(calls, list) and 1 <= len(calls) <= BATCH_MAX, "BAD_REQUEST",
         f"calls is a list of 1 to {BATCH_MAX} read-only queries")
    validated = []
    for idx, item in enumerate(calls):
        need(isinstance(item, dict), "BAD_REQUEST", f"call[{idx}] must be an object")
        need(not (more := sorted(set(item) - {"id", "op", "args"})), "BAD_REQUEST", f"call[{idx}] has unknown members {more}")
        op = item.get("op")
        need(isinstance(op, str) and op in BATCH_OPS, "BAD_REQUEST",
             f"batch op is read-only, one of {list(BATCH_OPS)}")
        args = item.get("args", {})
        need(isinstance(args, dict), "BAD_REQUEST", f"call[{idx}].args must be an object")
        need("workspace" not in args or args["workspace"] == ws.name, "BAD_REQUEST",
             "batch calls stay within the batch workspace")
        cid = item.get("id", str(idx))
        need(isinstance(cid, str) and cid not in {x[0] for x in validated}, "BAD_REQUEST",
             f"call[{idx}].id is a string no other call has: an answer is found by it")
        validated.append((cid, op, dict(args, workspace=ws.name)))

    snap, view, trust, profile = _assess(ws)
    rep = _report(ws, view)
    pinned_ws = _PinnedWorkspace(ws, snap, view, trust, profile, rep)
    pinned_cfg = _PinnedConfig(cfg, pinned_ws)
    results = []
    for cid, op, sub_req in validated:
        try:
            res = OPERATIONS_[op](pinned_cfg, sub_req)
            results.append({"id": cid, "op": op, "ok": res})
        except AgentError as e:
            results.append({"id": cid, "op": op, "error": e.code, "message": e.message})
    return {"workspace": ws.name, "root": snap.digest, "count": len(results), "results": results}


def next_(cfg, req):
    return WI.next_(_this, cfg, req)


OPERATIONS_ = {"workspace": workspace, "context": context, "read": read, "graph": graph, "across": across,
               "handoff": handoff, "prepare": prepare, "commit": commit, "explain": explain,
               "find": find, "inbox": inbox, "blocked": blocked, "act": act, "remote": remote,
               "whatif": whatif, "next": next_, "batch": batch}
# across asks each workspace for `graph`; find, inbox and blocked for `context`; act for `prepare`, and `commit` to file
assert set(OPERATIONS_) == set(OPERATIONS) | {"workspace", "explain", "across", "find", "inbox", "blocked", "act", "remote",
                                              "whatif", "next", "batch"}
assert set(GL.TERMS) >= set(CODES) | set(A.REFERENCE_STATES)


def call(cfg, op, req):
    try:
        need(op in OPERATIONS_, "BAD_REQUEST", f"operation is one of {sorted(OPERATIONS_)}")
        return {"ok": OPERATIONS_[op](cfg, req if req is not None else {})}
    except AgentError as e:
        return e.to_json()
