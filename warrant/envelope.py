"""Unified Lifecycle Envelope: one additive summary card per record or lineage (G2/203f386b).

Combines engine reliance, provenance tier, transitive grounding, challenge/attestation
horizons, byte-pin drift, merge-gate timers, and actionable next steps over one report
without mutating the store."""
import subprocess
import time
from pathlib import Path

from . import claims as C
from . import jcs as J
from . import drift as D
from . import graph as G
from . import plain as PL
from . import records as R
from . import shapes as S

_ATTEST = "attest"
_ACCEPT = "accept"
_UNACCEPTED = "unaccepted"
_REPLAYED = "replayed"
_RETOLD = "retold"
_OBSERVED = "observed_here"
_ASSERTED = "asserted"                # accepted, by no actor the reader knows by key: the publisher's own word
_UNPINNED = "UNPINNED"
_REPLAY_ROLES = frozenset({"replayer", "claim/verifier"})
TIER_RANK = {
    _UNACCEPTED: 0,
    _ASSERTED: 1,
    _OBSERVED: 1,
    _RETOLD: 2,
    _REPLAYED: 3,
}
GATE_TIERS = (_RETOLD, _REPLAYED)
_DENY_TIER_REASON = {
    _UNACCEPTED: "UNACCEPTED",
    _OBSERVED: "UNVOUCHED",
    _RETOLD: "RETOLD_ONLY",
    _ASSERTED: "PUBLISHER_ONLY",
}
POLICY = "action-policy/1"
_RULE = {"min_provenance", "min_operators", "min_families", "max_refuted"}


def _merge_config(root):
    """Read `.warrant/merge.json` if present under `root`, else {}."""
    if root is None:
        return {}
    p = Path(root) / ".warrant" / "merge.json"
    if not p.is_file():
        return {}
    try:
        doc = J.parse(p.read_text())
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _counted_acceptances(rep, eff, recs):
    """The attests on version `eff` its guard counts, by the one rule of it (drift.counted): whatever else the same actor said there
    neither vouches nor bounds anything (antigravity on #871)."""
    seen = dict(rep, _recs=recs)
    return [(a, r) for a, r in sorted(recs.items()) if r.get("kind") == _ATTEST and r["body"].get("target") == eff and D.counted(seen, r)]


def _is_replay_attest(r, eff_rec, profile):
    """True when `r` was filed by a replay/verifier actor: who it is decides, never what it calls its verdict."""
    actor = r.get("actor")
    if actor in (C.CHECKER, "review-replayer"):
        return True
    if isinstance(actor, str) and actor.startswith("checker sha256:"):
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
    # a guard matches what its author wrote, `reject` too (consents): what vouches is counted and says accept
    accepts = [(a, r) for a, r in _counted_acceptances(rep, eff, recs) if r["body"].get("verdict") == _ACCEPT]
    if any(_is_replay_attest(r, eff_rec, profile) for _, r in accepts):
        return _REPLAYED
    if accepts:
        return _RETOLD
    guard = (eff_rec or {}).get("guard")
    if guard is None or (isinstance(guard, dict) and guard.get("quorum", 0) == 0):
        return _OBSERVED
    return _UNACCEPTED


def _families_for(actors, profile, merge_cfg):
    """(the names shown, how many families they are known to be) of `actors`. An actor no family is declared for is shown
    by its own name; all of them together count as one family at most, and as none beside a declared one: nothing says two
    such accounts are not one model, or one person's."""
    af = merge_cfg.get("actor_families") if isinstance(merge_cfg.get("actor_families"), dict) else {}
    if not af and isinstance(profile, dict) and isinstance(profile.get("actor_families"), dict):
        af = profile["actor_families"]
    known = {af[a] for a in actors if a in af}
    return sorted({af.get(a, a) for a in actors}), len(known) or int(bool(actors))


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
    families, distinct = _families_for(attested_by, profile, merge_cfg)
    return {
        "grounded": bool(g["grounded"]) if g else False,
        "failing_count": len(g["failing"]) if g else 0,
        "failing": g["failing"][:8] if g else [],
        "open_challenges": open_challenges,
        "attested_by": attested_by,
        "families": families,
        "distinct_families": distinct,
    }


def _resolve_horizon_now(as_of):
    """What an `until` is compared with: `as_of` when given, else the clock here, as in site/reader.mjs. Never the store's latest
    date (the report's as_of): any key dates a record as it likes, and one dated ahead would end everyone's acceptances."""
    return as_of if isinstance(as_of, int) and not isinstance(as_of, bool) else int(time.time())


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
    """Aggregate the horizons (`G.horizon` unseen challenges and `until` bounds) of the acceptances the version's guard
    counts: a word it does not count bounds nothing, or any trusted actor could hold an action by a date in the past."""
    att_ids = sorted({a for xid in {target_id, eff} - {None} for a, _ in _counted_acceptances(rep, xid, recs)})
    now = _resolve_horizon_now(as_of)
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


def _record_kind(rep, i, rec, node):
    """What `i` is here: a record's kind, `rejected` for a line this receiver refused (no word of it is read), else `blob`."""
    if rec:
        return rec["kind"]
    if i in rep["rejected"]:
        return "rejected"
    return node["kind"] if node else "blob"


def closes(body):
    """The states a schema's body closes, or None when it tells no states apart: it closes none and has one at most.
    One that has several and closes none has said of none of them that what it states is so (interdict-mesh's retired
    contracts read RELY and passed the action gate until 2026-12-22)."""
    closed = body.get("closed") or []
    return closed if closed or len(body.get("states") or {}) > 1 else None


def _holds(rep, lin, recs):
    """Whether what the lineage states holds in its state, by its counted schema's `closed`; None when that schema tells
    no states apart, or is not among the records given."""
    body = (recs.get(rep.get("schemas", {}).get(lin["schema"])) or {}).get("body")
    closed = closes(body) if isinstance(body, dict) else None
    return None if closed is None else lin["state"] in closed


def envelope_of(rep, target_id, recs=None, profile=None, root=None, basis=None, blobs=None):
    """Build the unified Lifecycle Envelope card for `target_id` over report `rep`. `blobs` ({id: bytes}, else the report's
    `_blobs`): where an acceptance that names its files by a blob's id has them."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    nodes = G.index(rep)[0]
    kind = _record_kind(rep, target_id, recs.get(target_id), nodes.get(target_id))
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
        "holds": _holds(rep, lin, recs),
    }
    reliance_card = {
        "status": reliance_status,
        "provenance_tier": provenance_tier(rep, lin, recs, target_id, profile),
        "waiting": list(ver.get("waiting") or ()) if ver else [],
    }
    grounding_card = _grounding_summary(rep, target_id, eff, recs, profile, merge_cfg)
    horizon_card = _horizon_summary(rep, target_id, eff, recs)
    drift_card = _drift_summary(rep if blobs is None else dict(rep, _blobs=blobs), lin_root, lin, recs, root, basis)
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
        **({"rejected": rep["rejected"][target_id]} if kind == "rejected" else {}),
    }


def policy_problem(doc):
    """None when `doc` is an action-policy/1: the receiver's own rule of what an action may rest on, {"warrant":
    "action-policy/1", "actions": {NAME: {"min_provenance": retold|replayed, "min_operators"?: N, "min_families"?: N,
    "max_refuted"?: N from 0}}}; else why not. An unknown member is refused: a misspelt one would silently be a weaker rule."""
    count = lambda n, least=1: type(n) is int and least <= n <= J.MAX_INT  # noqa: E731
    ok = isinstance(doc, dict) and set(doc) == {"warrant", "actions"} and doc["warrant"] == POLICY \
        and isinstance(doc["actions"], dict) and bool(doc["actions"]) and all(
            S.is_actor(n) and isinstance(r, dict) and "min_provenance" in r and set(r) <= _RULE
            and r["min_provenance"] in GATE_TIERS and all(count(v, 0 if k == "max_refuted" else 1) for k, v in r.items() if k != "min_provenance")
            for n, r in doc["actions"].items())
    return None if ok else (f"a policy is {{warrant: {POLICY}, actions: {{name: {{min_provenance: {' or '.join(GATE_TIERS)}, "
                            "min_operators?: 1 or more, min_families?: 1 or more, max_refuted?: 0 or more}}}")


def history_problem(rule, operators):
    """None when a rule's `max_refuted` can be read with this operators file, else why not: a history is kept by key."""
    bare = sorted(a for a, x in operators["actors"].items() if not x.get("keys")) if "max_refuted" in rule else []
    return f"max_refuted finds an operator's history by its keys, and the operators file states none for {', '.join(bare)}" if bare else None


def remember(gate, behind, operators, history, rule, again):
    """`gate` with the reader's own `history` (graph.refuted_keys of its own stores, joined) held against those who stand
    behind the version. Under a rule with `max_refuted` N an operator counts only while at most N versions it stood behind
    were refuted there after they were accepted; its accounts are one, and an acceptor the file does not name, whose
    history nobody can look up, counts for nothing. `again(behind)`: the gate over the smaller tally."""
    if "max_refuted" not in rule:
        return gate
    seen = {}
    for x in operators["actors"].values():
        seen.setdefault(x["operator"], set()).update(v for k in x["keys"] for v, _ in history.get(k, ()))
    t, who = behind["accepted"], operators["actors"]
    out = {o: sorted(seen[o]) for o in t["operators"] if len(seen[o]) > rule["max_refuted"]}
    left = [a for a in t["actors"] if a not in t["unnamed"] and who[a]["operator"] not in out]
    now = gate
    if gate["allowed"]:
        now = again(dict(behind, accepted={"actors": left, "unnamed": [], "operators": sorted({who[a]["operator"] for a in left}),
                                           "families": sorted({who[a]["family"] for a in left if "family" in who[a]})}))
        if out and not now["allowed"]:
            now["reason"] = "REFUTED_BEFORE"
    now.update(max_refuted=rule["max_refuted"], refuted=out)
    return now


def consents(rep, v, recs):
    """Whether every actor the guard of version `v` counted said `accept` of it, and nothing else. A guard matches what its
    author wrote: one that matches `reject` would turn a reviewer's signed refusal into a consent."""
    said = {}
    for r in recs.values():
        if r["kind"] == _ATTEST and r["body"].get("target") == v:
            said.setdefault(r["actor"], set()).add(R.word(r["body"].get("verdict")))
    return all(said.get(a) == {_ACCEPT} for a in (rep["versions"].get(v) or {}).get("accepted_by") or ())


def apart(behind):
    """The operators that accepted a version and are known not to be its author's: none when the author is not named,
    since then nothing says an acceptor is somebody else."""
    own = set(behind["author"]["operators"])
    return sorted(set(behind["accepted"]["operators"]) - own) if own else []


def check_action(env, behind, action, rule):
    """`check_provenance` by the `rule` of one `action`, its operators and families counted from `behind` (graph.behind)
    alone: what the store declares of its own accounts is not read."""
    grd = dict(env.get("grounding") or {}, families=behind["accepted"]["families"],
               distinct_families=len(behind["accepted"]["families"]))
    gate = check_provenance(dict(env, grounding=grd), rule["min_provenance"], rule.get("min_families", 0))
    ops, need = apart(behind), rule.get("min_operators", 0)
    gate.update(action=action, required_operators=need, observed_operators=len(ops))
    if gate["allowed"] and len(ops) < need:
        gate.update(allowed=False, reason="INSUFFICIENT_OPERATORS")
    return gate


def hold(card, rep, v, recs, operators, keys, action, rule, profile=None, history=None):
    """`card` (envelope_of version `v`) with `behind`, who stands behind it by the receiver's `operators`, and `policy_gate`:
    whether `action` may rest on it under its `rule`. An acceptor whom `operators` does not name counts for nothing: whose
    word it is nobody here can say, though the store's own trust binds the name to a key."""
    card["behind"] = G.behind(rep, v, operators, keys)

    def again(b):
        if v not in rep["versions"]:                       # an attest, say: nothing it is accepted as, and its card says what it is worth already
            return check_action(card, b, action, rule)
        fewer = dict(rep, versions=dict(rep["versions"], **{v: dict(rep["versions"][v], accepted_by=b["accepted"]["actors"])}))
        lin = rep["lineages"].get(G.lineage_of(rep, v))
        return check_action(dict(card, reliance=dict(card["reliance"], provenance_tier=provenance_tier(fewer, lin, recs, v, profile))), b, action, rule)
    t = card["behind"]["accepted"]
    named = dict(card["behind"], accepted=dict(t, actors=[a for a in t["actors"] if a not in t["unnamed"]]))
    card["policy_gate"] = remember(again(named), card["behind"], operators, history, rule, again)
    if card["policy_gate"]["allowed"] and not consents(rep, v, recs):
        card["policy_gate"].update(allowed=False, reason="UNACCEPTED")
    return card


def check_provenance(env, min_tier="retold", min_families=1):
    """Fail-closed Provenance Gate / Belief Firewall over an envelope card (`WAR-4`).

    Requires `reliance.status == "ELIGIBLE"`, a state its schema closes (`lineage.holds`), transitive grounding, zero expired horizons,
    provenance tier >= `min_tier`, and at least `min_families` distinct signer families."""
    if min_tier not in GATE_TIERS:
        raise ValueError(f"min_tier must be one of {GATE_TIERS}, got {min_tier!r}")
    if not isinstance(min_families, int) or isinstance(min_families, bool) or min_families < 0:
        raise ValueError(f"min_families must be an integer >= 0, got {min_families!r}")

    rel = env.get("reliance") or {}
    status = rel.get("status")
    tier = rel.get("provenance_tier") or _UNACCEPTED
    grd = env.get("grounding") or {}
    grounded = bool(grd.get("grounded"))
    families = grd.get("distinct_families", len(grd.get("families") or []))
    hrz = env.get("horizon") or {}
    expired_count = int(hrz.get("expired_count") or 0)

    allowed = False
    if status != "ELIGIBLE":
        reason = "NOT_ELIGIBLE"
    elif (env.get("lineage") or {}).get("holds") is False:
        reason = "NOT_DONE"
    elif not grounded:
        reason = "NOT_GROUNDED"
    elif expired_count > 0:
        reason = "HORIZON_EXPIRED"
    elif TIER_RANK.get(tier, 0) < TIER_RANK[min_tier]:
        reason = _DENY_TIER_REASON.get(tier, "PROVENANCE_TOO_LOW")
    elif families < min_families:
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
        "observed_families": families,
    }


def _when(at):
    """A time a record names, for a person: any integer may stand there, and one no calendar holds is shown as it is."""
    try:
        return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(at))
    except (OverflowError, ValueError, OSError):
        return str(at)


def render_envelope(env):
    """Render a Lifecycle Envelope card in concise human-readable text."""
    lines = [f"{env['id'][:12]}  {env['kind']}"]
    if "rejected" in env:
        lines.append(f"  not read here: {env['rejected']}")
    lin = env["lineage"]
    if lin:
        eff_s = str(lin["effective"])[:12] if lin["effective"] else "none"
        lines.append(
            f"  lineage {lin['root'][:12]}  {lin['schema']}  state={lin['state'] or 'none'}  effective={eff_s}"
        )
    rel = env["reliance"]
    wait_s = f"  waiting={'; '.join(rel['waiting'])}" if rel["waiting"] else ""
    other = f" (of version {eff_s}, not this one)" if lin and lin["effective"] not in (None, env["id"]) and env["id"] != lin["root"] else ""
    lines.append(f"  reliance: {rel['status']}{other}  provenance={rel['provenance_tier']}{wait_s}")
    grd = env["grounding"]
    lines.append(
        f"  grounding: {'yes' if grd['grounded'] else 'no'}  failing={grd['failing_count']}  "
        f"challenges={len(grd['open_challenges'])}  families={','.join(grd['families']) or 'none'}"
    )
    hrz = env["horizon"]
    lines.append(
        "  bounds on its acceptances: " + (f"{hrz['expired_count']} passed, {hrz['active_count']} in force" + (
            "" if hrz["earliest_until"] is None else f"; the first ends {_when(hrz['earliest_until'])}") if hrz["expired_count"] or hrz["active_count"] else "none named")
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
    return PL.lines(lines) + "\n"
