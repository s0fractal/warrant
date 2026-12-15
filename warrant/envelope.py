"""Unified Lifecycle Envelope: one additive summary card per record or lineage (G2/203f386b).

Combines engine reliance, provenance tier, transitive grounding, challenge/attestation
horizons, byte-pin drift, merge-gate timers, and actionable next steps over one report
without mutating the store."""
import json
import subprocess
import time
from pathlib import Path

from . import claims as C
from . import drift as D
from . import engine as E
from . import graph as G

_ATTEST = "attest"
_ACCEPT = "accept"
_UNACCEPTED = "unaccepted"
_REPLAYED = "replayed"
_RETOLD = "retold"
_OBSERVED = "observed_here"
_UNPINNED = "UNPINNED"
_REPLAY_ROLES = frozenset({"replayer", "claim/verifier"})
TIER_RANK = {
    _UNACCEPTED: 0,
    _OBSERVED: 1,
    _RETOLD: 2,
    _REPLAYED: 3,
}
GATE_TIERS = (_RETOLD, _REPLAYED)
_DENY_TIER_REASON = {
    _UNACCEPTED: "UNACCEPTED",
    _OBSERVED: "UNVOUCHED",
    _RETOLD: "RETOLD_ONLY",
}


def _merge_config(root):
    """Read `.warrant/merge.json` if present under `root`, else {}."""
    if root is None:
        return {}
    p = Path(root) / ".warrant" / "merge.json"
    if not p.is_file():
        return {}
    try:
        doc = json.loads(p.read_text())
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _counted_acceptances(rep, eff, recs):
    """Counted acceptance records targeting version `eff`."""
    v = rep["versions"].get(eff) or {}
    accepted_by = set(v.get("accepted_by") or ())
    out = []
    for aid, r in sorted(recs.items()):
        if r.get("kind") != _ATTEST:
            continue
        body = r.get("body") or {}
        if body.get("target") != eff or body.get("verdict") != _ACCEPT:
            continue
        if r.get("actor") in accepted_by:
            out.append((aid, r))
    return out


def _is_replay_attest(r, eff_rec, profile):
    """True when `r` was filed by a replay/verifier actor or carries a replay verdict."""
    actor = r.get("actor")
    if actor in (C.CHECKER, "review-replayer"):
        return True
    if isinstance(actor, str) and actor.startswith("checker sha256:"):
        return True
    if (r.get("body") or {}).get("verdict") in E.REPLAY:
        return True
    if not isinstance(profile, dict):
        return False
    roles = profile.get("roles") or {}
    if actor in (roles.get("replayer") or ()):
        return True
    guard_roles = set(((eff_rec or {}).get("guard") or {}).get("roles") or ())
    return actor in (roles.get("claim/verifier") or ()) and (not guard_roles or bool(guard_roles & _REPLAY_ROLES))


def provenance_tier(rep, lin, recs=None, target_id=None, profile=None):
    """Classify effective provenance: replayed | observed_here | retold | unaccepted."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    if not lin or not lin.get("effective"):
        return _UNACCEPTED
    eff = lin["effective"]
    if target_id and target_id in rep.get("versions", {}) and eff != target_id:
        return _UNACCEPTED
    eff_rec = recs.get(eff)
    accepts = _counted_acceptances(rep, eff, recs)
    if any(_is_replay_attest(r, eff_rec, profile) for _, r in accepts):
        return _REPLAYED
    if accepts:
        return _RETOLD
    guard = (eff_rec or {}).get("guard")
    if guard is None or (isinstance(guard, dict) and guard.get("quorum", 0) == 0):
        return _OBSERVED
    return _UNACCEPTED


def _families_for(actors, profile, merge_cfg):
    """Distinct actor families for `actors`, falling back to actor names."""
    af = merge_cfg.get("actor_families") if isinstance(merge_cfg.get("actor_families"), dict) else {}
    if not af and isinstance(profile, dict) and isinstance(profile.get("actor_families"), dict):
        af = profile["actor_families"]
    return sorted({af.get(a, a) for a in actors})


def _grounding_summary(rep, target_id, eff, recs, profile, merge_cfg):
    """Build the grounding + attestation summary for `target_id`."""
    g = G.grounded(rep, target_id, recs) if target_id in rep.get("versions", {}) else None
    _, _, into = G.index(rep)
    scope_ids = {target_id, eff} - {None}
    open_challenges = sorted({
        c for xid in scope_ids for rel, c in into.get(xid, ())
        if rel == "challenge" and (rep["challenges"].get(c) or {}).get("stands")
    })
    attested_by = sorted(set((rep["versions"].get(eff) or {}).get("accepted_by") or ())) if eff else []
    return {
        "grounded": bool(g["grounded"]) if g else False,
        "failing_count": len(g["failing"]) if g else 0,
        "failing": g["failing"][:8] if g else [],
        "open_challenges": open_challenges,
        "attested_by": attested_by,
        "families": _families_for(attested_by, profile, merge_cfg),
    }


def _resolve_horizon_now(rep, as_of):
    """Effective comparison timestamp: explicit `as_of`, else max(report as_of, current wall time)."""
    if isinstance(as_of, int) and not isinstance(as_of, bool):
        return as_of
    raw = rep.get("as_of")
    rep_as_of = raw if isinstance(raw, int) and not isinstance(raw, bool) else 0
    return max(rep_as_of, int(time.time()))


def _classify_attest_horizon(rep, aid, recs, now):
    """Return `(until, is_expired, is_active)` for one attest record."""
    body = (recs.get(aid) or {}).get("body") or {}
    until = body.get("until")
    h = G.horizon(rep, aid, recs)
    has_until = isinstance(until, int) and not isinstance(until, bool)
    until_val = until if has_until else None
    is_expired = (has_until and until <= now) or bool(h and h["unseen"])
    is_active = not is_expired and (h is not None or has_until)
    return until_val, is_expired, is_active


def _horizon_summary(rep, target_id, eff, recs, as_of=None):
    """Aggregate attestation horizons (`G.horizon` unseen challenges and `until` bounds)."""
    _, _, into = G.index(rep)
    scope_ids = {target_id, eff} - {None}
    att_ids = sorted({a for xid in scope_ids for rel, a in into.get(xid, ()) if rel == _ATTEST})
    now = _resolve_horizon_now(rep, as_of)
    earliest_until = None
    expired_count = 0
    active_count = 0
    for aid in att_ids:
        until_val, is_expired, is_active = _classify_attest_horizon(rep, aid, recs, now)
        if until_val is not None:
            earliest_until = until_val if earliest_until is None else min(earliest_until, until_val)
        expired_count += int(is_expired)
        active_count += int(is_active)
    return {
        "earliest_until": earliest_until,
        "expired_count": expired_count,
        "active_count": active_count,
    }


def _collect_drift_files(rep, lin_root, recs, root, eff_basis):
    """Run shallow drift comparison on `lin_root`, returning `(verdict, changed, moved)` or None."""
    try:
        row = D.drift(dict(rep, _recs=recs, _basis=eff_basis), root, since=False).get(lin_root)
    except (OSError, subprocess.CalledProcessError, ValueError):
        return None
    if not row:
        return None
    changed = [f["path"] for f in row.get("files", []) if f["verdict"] in ("CHANGED", "GONE")]
    moved = [f["path"] for f in row.get("files", []) if f["verdict"] == "MOVED"]
    return row["verdict"], sorted(set(changed)), sorted(set(moved))


def _drift_summary(rep, lin_root, lin, recs, root, basis):
    """Summarize pin drift state and changed/moved file paths for a lineage."""
    if not lin:
        return {"status": _UNPINNED, "changed_files": [], "moved_files": []}
    if lin.get("reliance") == D.PINS_NOT_CHECKED:
        return {"status": D.PINS_NOT_CHECKED, "changed_files": [], "moved_files": []}
    status = lin.get("drift") or _UNPINNED
    changed, moved = [], []
    eff_basis = basis if basis is not None else rep.get("_basis")
    if root is not None and status != _UNPINNED and eff_basis is not None:
        collected = _collect_drift_files(rep, lin_root, recs, root, eff_basis)
        if collected is not None:
            status, changed, moved = collected
    return {"status": status, "changed_files": changed, "moved_files": moved}


def _timers_summary(root, merge_cfg):
    """Read policy timers (`fuse_hours`, `window_hours`, `brake_open`) safely."""
    solo = merge_cfg.get("solo") if isinstance(merge_cfg.get("solo"), dict) else {}
    fuse_hours = solo.get("fuse_hours")
    window_hours = solo.get("window_hours")
    brake_open = False
    if root is not None:
        from . import gate as GT
        try:
            head = subprocess.run(
                ["git", "--no-replace-objects", "-C", str(root), "rev-parse", "HEAD^{commit}"],
                capture_output=True, text=True, check=True,
            ).stdout.strip()
            brake_open = bool(GT.brakes(root, head))
        except (OSError, subprocess.CalledProcessError, GT.Refused):
            brake_open = False
    return {
        "fuse_hours": fuse_hours,
        "window_hours": window_hours,
        "brake_open": brake_open,
    }


def _next_actions(lin, reliance_status, grounding, drift):
    """Compute ordered deterministic next-action hints for `target_id`."""
    actions = []
    if reliance_status == "FORK" or (lin and lin.get("forks")):
        actions.append("resolve_fork")
    if reliance_status == "CHALLENGED" or grounding["open_challenges"]:
        actions.append("answer_challenge")
    if reliance_status == D.STALE or drift["status"] == "CHANGED":
        actions.append("reaccept_stale")
    if reliance_status == "PENDING":
        actions.append("accept_pending")
    return actions or ["none"]


def _record_kind(rec, node):
    """Resolve record kind from `rec`, falling back to `node` or `blob`."""
    if rec:
        return rec["kind"]
    return node["kind"] if node else "blob"


def envelope_of(rep, target_id, recs=None, profile=None, root=None, basis=None):
    """Build the unified Lifecycle Envelope card for `target_id` over report `rep`."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    nodes = G.index(rep)[0]
    kind = _record_kind(recs.get(target_id), nodes.get(target_id))
    lin_root = G.lineage_of(rep, target_id)
    lin = rep["lineages"].get(lin_root) if lin_root else None
    eff = lin.get("effective") if lin else None
    ver = rep["versions"].get(target_id) if target_id in rep.get("versions", {}) else None
    merge_cfg = _merge_config(root)

    reliance_status = lin["reliance"] if lin else "NONE"
    lineage_card = None if not lin else {
        "root": lin_root,
        "schema": lin["schema"],
        "state": lin["state"],
        "effective": eff,
        "leaf": lin["leaf"],
    }
    reliance_card = {
        "status": reliance_status,
        "provenance_tier": provenance_tier(rep, lin, recs, target_id, profile),
        "waiting": list(ver.get("waiting") or ()) if ver else [],
    }
    grounding_card = _grounding_summary(rep, target_id, eff, recs, profile, merge_cfg)
    horizon_card = _horizon_summary(rep, target_id, eff, recs)
    drift_card = _drift_summary(rep, lin_root, lin, recs, root, basis)
    timers_card = _timers_summary(root, merge_cfg)

    return {
        "id": target_id,
        "kind": kind,
        "lineage": lineage_card,
        "reliance": reliance_card,
        "grounding": grounding_card,
        "horizon": horizon_card,
        "drift": drift_card,
        "timers": timers_card,
        "next_actions": _next_actions(lin, reliance_status, grounding_card, drift_card),
    }


def check_provenance(env, min_tier="retold", min_families=1):
    """Fail-closed Provenance Gate / Belief Firewall over an envelope card (`WAR-4`).

    Requires `reliance.status == "ELIGIBLE"`, transitive grounding, zero expired horizons,
    provenance tier >= `min_tier`, and at least `min_families` distinct signer families."""
    if min_tier not in GATE_TIERS:
        raise ValueError(f"min_tier must be one of {GATE_TIERS}, got {min_tier!r}")
    if not isinstance(min_families, int) or isinstance(min_families, bool) or min_families < 1:
        raise ValueError(f"min_families must be an integer >= 1, got {min_families!r}")

    rel = env.get("reliance") or {}
    status = rel.get("status")
    tier = rel.get("provenance_tier") or _UNACCEPTED
    grd = env.get("grounding") or {}
    grounded = bool(grd.get("grounded"))
    families = grd.get("families") or []
    hrz = env.get("horizon") or {}
    expired_count = int(hrz.get("expired_count") or 0)

    allowed = False
    if status != "ELIGIBLE":
        reason = "NOT_ELIGIBLE"
    elif not grounded:
        reason = "NOT_GROUNDED"
    elif expired_count > 0:
        reason = "HORIZON_EXPIRED"
    elif TIER_RANK.get(tier, 0) < TIER_RANK[min_tier]:
        reason = _DENY_TIER_REASON.get(tier, "PROVENANCE_TOO_LOW")
    elif len(families) < min_families:
        reason = "INSUFFICIENT_FAMILIES"
    else:
        allowed = True
        reason = "ALLOWED"

    return {
        "allowed": allowed,
        "reason": reason,
        "required_tier": min_tier,
        "observed_tier": tier,
        "required_families": min_families,
        "observed_families": len(families),
    }


def render_envelope(env):
    """Render a Lifecycle Envelope card in concise human-readable text."""
    lines = [f"{env['id'][:12]}  {env['kind']}"]
    lin = env["lineage"]
    if lin:
        eff_s = str(lin["effective"])[:12] if lin["effective"] else "none"
        lines.append(
            f"  lineage {lin['root'][:12]}  {lin['schema']}  state={lin['state'] or 'none'}  effective={eff_s}"
        )
    rel = env["reliance"]
    wait_s = f"  waiting={'; '.join(rel['waiting'])}" if rel["waiting"] else ""
    lines.append(f"  reliance: {rel['status']}  provenance={rel['provenance_tier']}{wait_s}")
    grd = env["grounding"]
    lines.append(
        f"  grounding: {'yes' if grd['grounded'] else 'no'}  failing={grd['failing_count']}  "
        f"challenges={len(grd['open_challenges'])}  families={','.join(grd['families']) or 'none'}"
    )
    hrz = env["horizon"]
    lines.append(
        f"  horizon: active={hrz['active_count']}  expired={hrz['expired_count']}  earliest_until={hrz['earliest_until']}"
    )
    drf = env["drift"]
    lines.append(f"  drift: {drf['status']}  changed={len(drf['changed_files'])}  moved={len(drf['moved_files'])}")
    tmr = env["timers"]
    lines.append(
        f"  timers: window_h={tmr['window_hours']}  fuse_h={tmr['fuse_hours']}  brake_open={tmr['brake_open']}"
    )
    gate = env.get("policy_gate")
    if gate:
        verdict = "ALLOW" if gate["allowed"] else "DENY"
        lines.append(
            f"  gate: {verdict} ({gate['reason']})  "
            f"tier={gate['observed_tier']}>={gate['required_tier']}  "
            f"families={gate['observed_families']}/{gate['required_families']}"
        )
    lines.append(f"  next_actions: {', '.join(env['next_actions'])}")
    return "\n".join(lines) + "\n"
