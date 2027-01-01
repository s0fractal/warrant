"""A workspace read for an answer: its store assessed under its receiver's rules, and `context`, what stands on each record asked
about. The operations (api.py) and the reader of another's store (rely.py) both stand on this."""
import json

from warrant import drift as D
from warrant import graph as G
from warrant import records as R
from warrant import shapes as S
from warrant import sources as SRC
from warrant.store import Refused

from . import AGENT_API, adapter_id
from .errors import AgentError, need


class _PinnedWorkspace:
    """A read-only workspace wrapper pinned to one snapshot assessment for the duration of a `batch` call."""

    def __init__(self, ws, snap, view, trust, profile, rep):
        self._ws = ws
        self._pinned = (snap, view, trust, profile)
        self._rep = rep

    def __getattr__(self, name):
        return getattr(self._ws, name)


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
            if lin["effective"] not in (None, i):        # the word is of the lineage: an objected closure stood beside ELIGIBLE (2027-01-01)
                cap = {"not_in_force": f"state and reliance are of version {lin['effective']}, the one in force; the version asked about is not", **cap}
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
