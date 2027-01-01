#!/usr/bin/env python3
"""Unified Lifecycle Envelope tests (warrant.envelope, `warrant envelope`, `show --json`, `graph op=envelope`).

    python3 tests/envelope_test.py
"""
import contextlib
import io
import json
import random
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import strangers as ST
from world import KEYS, ROLES, Repo, check, git, run_sections

from warrant import claims as CL
from warrant import cli as CLI
from warrant import drift as D
from warrant import engine as E
from warrant import envelope as EV
from warrant import graph as G
from warrant import records as R
from warrant_agent import api as AG
from warrant_agent.config import Config

TEST_PINNED = '''def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)


check("EP1 a pinned check", True)
'''


def _cli(cwd, *argv):
    out, old, env = io.StringIO(), os.getcwd(), os.environ.pop("WARRANT_REPO_ROOT", None)
    try:
        os.chdir(cwd)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            try:
                code = CLI.main(list(argv))
            except SystemExit as e:
                code = e.code
    finally:
        os.chdir(old)
        if env is not None:
            os.environ["WARRANT_REPO_ROOT"] = env
    return code, out.getvalue()


def _setup_repo_with_families(families=True):
    r = Repo(git_init=True)
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
    cfg = {"solo": {"window_hours": 0, "fuse_hours": 72}}
    if families:
        cfg["actor_families"] = {"bob": "anthropic", "carol": "openai"}
    (Path(r.root) / ".warrant" / "merge.json").write_text(json.dumps(cfg))
    return r, o, d


def _report_for(r, trust=None, profile=None):
    trust = trust or r.trust
    profile = profile or r.profile
    view = E.View(r.store.snapshot(), trust, profile)
    rep = view.report()
    rep["_recs"], rep["_basis"] = view.recs, view.basis
    D.reading(rep, Path(r.root))
    return view, rep


def provenance_cases():
    # EV1: replayed vs retold vs observed_here vs unaccepted
    r, o, d = _setup_repo_with_families()
    view, rep = _report_for(r)
    env_obs = EV.envelope_of(rep, o, view.recs, r.profile, r.root, view.basis)
    env_unacc = EV.envelope_of(rep, d, view.recs, r.profile, r.root, view.basis)

    # Retold: bob accepts d without closure/files
    r.attest("bob", d)
    view2, rep2 = _report_for(r)
    env_retold = EV.envelope_of(rep2, d, view2.recs, r.profile, r.root, view2.basis)

    # Replayed: claims-checker accepts claim@1 with closure + files
    c_id = r.entity("alice", "claim@1", {
        "state": "backed", "id": "ep.claim", "source": "SPEC.md", "section": "1",
        "text": "q", "witnesses": ["test_ep:EP1"], "mutants": []
    })
    f_test = Path(r.root) / "test_ep.py"
    f_test.write_text(TEST_PINNED)
    commit = r.commit("add test_ep")
    blob = git(r.root, "hash-object", "test_ep.py")
    trust = {"warrant": "trust/3", "keys": {**r.trust["keys"], CL.CHECKER: [KEYS["dave"].public]}}
    profile = {"warrant": "profile/3", "roles": {**r.profile["roles"], "claim/verifier": [CL.CHECKER]}}
    r.t += 1
    rec = R.record("attest", CL.CHECKER, r.t, {
        "target": c_id, "verdict": "accept", "commit": commit, "closure": "imports/1",
        "files": {"test_ep.py": blob}, "mutants": "abc"
    }, refs=[c_id], prev=None)
    r.store.append(rec, KEYS["dave"], trust)
    view_c, rep_c = _report_for(r, trust, profile)
    env_replayed = EV.envelope_of(rep_c, c_id, view_c.recs, profile, r.root, view_c.basis)

    check("EV1 provenance_tier distinguishes observed_here, unaccepted, retold, and replayed",
          env_obs["reliance"]["provenance_tier"] == "observed_here"
          and env_unacc["reliance"]["provenance_tier"] == "unaccepted"
          and env_retold["reliance"]["provenance_tier"] == "retold"
          and env_replayed["reliance"]["provenance_tier"] == "replayed",
          (env_obs["reliance"], env_unacc["reliance"], env_retold["reliance"], env_replayed["reliance"]))


def grounding_horizon_cases():
    # EV2: grounding, open_challenges, next_actions, and distinct actor_families
    r, o, d = _setup_repo_with_families()
    r.attest("bob", d, until=r.t + 1000, seen={"root": "0" * 64, "challenges": []})
    ch = r.put("dave", "challenge", {"target": d, "statement": "counterexample"}, refs=[d])
    r.attest("carol", ch, verdict="reproduces", on=d)
    view, rep = _report_for(r)
    env = EV.envelope_of(rep, d, view.recs, r.profile, r.root, view.basis)
    check("EV2 envelope surfaces open_challenges, families, non-grounded status, and answer_challenge action",
          not env["grounding"]["grounded"]
          and ch in env["grounding"]["open_challenges"]
          and env["grounding"]["attested_by"] == ["bob"]
          and env["grounding"]["families"] == ["anthropic"]
          and "answer_challenge" in env["next_actions"],
          env)

    # EV3: horizon aggregation tracks active vs expired attests and earliest_until
    r2, _, d2 = _setup_repo_with_families()
    past_until = 1_000_000_000
    future_until = 4_000_000_000
    a1 = r2.attest("bob", d2, until=past_until)
    _, rep_m = _report_for(r2)
    ch2 = r2.put("carol", "challenge", {"target": d2, "statement": "note"}, refs=[d2])
    seen_now = G.seen_of(rep_m, d2)
    a2 = r2.attest("bob", d2, until=future_until, seen=seen_now)
    view_h, rep_h = _report_for(r2)
    env_h = EV.envelope_of(rep_h, d2, view_h.recs, r2.profile, r2.root, view_h.basis)
    check("EV3 horizon aggregates earliest_until, expired_count, and active_count",
          env_h["horizon"]["earliest_until"] == past_until
          and env_h["horizon"]["expired_count"] == 1
          and env_h["horizon"]["active_count"] == 1
          and a1 != a2 and ch2 in rep_h["challenges"],
          env_h["horizon"])
    told = [EV.render_envelope(dict(env_h, horizon=dict(env_h["horizon"], **x))) for x in ({}, {"earliest_until": 10 ** 30}, {"earliest_until": None}, {"earliest_until": None, "expired_count": 0, "active_count": 0})]
    told = [next(x for x in (t if isinstance(t, list) else t.splitlines()) if "bounds" in x).strip() for t in told]
    check("EV18 the card says in words what bounds its acceptances and when the first ends; a time no calendar holds is shown as it is", told == [
        "bounds on its acceptances: 1 passed, 1 in force; the first ends " + time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(past_until)), f"bounds on its acceptances: 1 passed, 1 in force; the first ends {10 ** 30}",
        "bounds on its acceptances: 1 passed, 1 in force", "bounds on its acceptances: none named"], told)


    # EV16 (antigravity's findings on #871, 2026-12-24): the guard's match, not the word accept, says which attests count; and the clock
    # is the reader's: a date in a store is whatever its key wrote
    r3, late = Repo(roles={**ROLES, "roadmap/acceptor": ["bob"]}), 4_000_000_000
    asks = lambda **match: {"roles": ["roadmap/acceptor"], "quorum": 1, "match": match, "requires": []}  # noqa: E731
    other, more, refused = (r3.put("alice", "entity", {"state": state, "key": "G", "text": "t"}, "goal@1", guard=guard)
                   for state, guard in (("open", asks(ok=True)), ("met", asks(verdict="accept", ok=True)), ("open", asks(verdict="reject"))))
    r3.attest("bob", refused, verdict="reject")                                                 # counted, and no consent
    r3.put("bob", "attest", {"target": other, "ok": True, "until": 5}, refs=[other])            # counted, and over
    r3.attest("bob", other)                                                                     # the word, uncounted
    r3.put("bob", "attest", {"target": more, "verdict": "accept", "ok": True, "until": late}, refs=[more])
    r3.attest("bob", more, until=5)

    def cards():
        view3, rep3 = _report_for(r3)
        return [EV.envelope_of(rep3, x, view3.recs, r3.profile, r3.root, view3.basis) for x in (other, more, refused)]
    before = cards()
    r3.put("eve", "challenge", {"target": other, "statement": "far ahead"}, refs=[other], at=9 * 10 ** 9)
    r3.store.add_lines([R.line(R.record("attest", "bob", 9 * 10 ** 9, {"target": more, "verdict": "accept"}, refs=[more]), ST.MALLORY)[1]])
    ahead = cards()
    check("EV16 a horizon is that of the attests the guard matches, whatever word they use, and passes by the reader's clock: a record "
          "dated ahead, by a trusted actor or by a key no trust binds, ends nobody's acceptance; a refusal the guard matches vouches for nothing",
          [(x["horizon"]["earliest_until"], x["horizon"]["expired_count"], x["horizon"]["active_count"]) for x in before[:2]] == [(5, 1, 0), (late, 0, 1)]
          and [EV.check_provenance(x, min_tier="retold")["allowed"] for x in before] == [False, True, False]
          and before[2]["reliance"]["provenance_tier"] == "unaccepted"
          and [x["horizon"] for x in ahead] == [x["horizon"] for x in before], (before, ahead))


def refused_record_cases():
    """What the command says of a record this receiver refused: it said `blob`, and nothing of why."""
    r = Repo(git_init=True)
    i, line = R.line(R.record("entity", "alice", r.t, {"state": "met", "key": "G", "text": "t", "established": ["e"]}, "goal@1"), KEYS["alice"])
    r.store.add_lines([line])
    r.store.file.write_bytes(r.store.file.read_bytes() + b"no record at all\n")
    h, said, torn = r.blob(b"bytes"), {}, next(iter(r.store.snapshot().rejected))
    for x in (i, h, torn):
        for cmd in ("show", "envelope"):
            for how in ((), ("--json",)):
                out = io.StringIO()
                with contextlib.chdir(r.root), contextlib.redirect_stdout(out):
                    CLI.main([cmd, x, *how])
                said[x, cmd, how] = out.getvalue()
    why = _report_for(r)[1]["rejected"].get(i)
    data = {k: json.loads(v or "{}") for k, v in said.items() if k[2]}
    check("EV17 `show` and `envelope` say of a record this receiver refused, and of a line that holds none, that it is not read here, and why; a blob is a blob",
          why and [data[i, c, ("--json",)].get(m) for c in ("show", "envelope") for m in ("kind", "rejected")] == ["rejected", why] * 2
          and data[i, "show", ("--json",)]["envelope"].get("rejected") == why and all(f"not read here: {why}" in said[i, c, ()] for c in ("show", "envelope"))
          and all(data[torn, c, ("--json",)].get("kind") == "rejected" and "not read here: " in said[torn, c, ()] for c in ("show", "envelope"))
          and all(data[h, c, ("--json",)]["kind"] == "blob" and "rejected" not in data[h, c, ("--json",)] for c in ("show", "envelope")), said)


def drift_timers_cli_agent_cases():
    # EV4 & EV5: drift propagation + timers from merge.json + EV6 CLI + EV7 warrant_agent
    r = Repo(git_init=True)
    (Path(r.root) / ".warrant" / "merge.json").write_text(json.dumps({
        "actor_families": {"dave": "checker-fam"},
        "solo": {"window_hours": 12, "fuse_hours": 72},
    }))
    f_test = Path(r.root) / "test_pin.py"
    f_test.write_text(TEST_PINNED)
    commit = r.commit("pin file")
    blob = git(r.root, "hash-object", "test_pin.py")
    c_id = r.entity("alice", "claim@1", {
        "state": "backed", "id": "ep.drift", "source": "SPEC.md", "section": "1",
        "text": "q", "witnesses": ["test_pin:EP1"], "mutants": []
    })
    trust = {"warrant": "trust/3", "keys": {**r.trust["keys"], CL.CHECKER: [KEYS["dave"].public]}}
    profile = {"warrant": "profile/3", "roles": {**r.profile["roles"], "claim/verifier": [CL.CHECKER]}}
    r.t += 1
    rec = R.record("attest", CL.CHECKER, r.t, {
        "target": c_id, "verdict": "accept", "commit": commit, "closure": "imports/1",
        "files": {"test_pin.py": blob}, "mutants": "abc"
    }, refs=[c_id], prev=None)
    r.store.append(rec, KEYS["dave"], trust)
    r.trust, r.profile = trust, profile
    r.write_config()

    # Clean state: UNCHANGED + timers
    view1, rep1 = _report_for(r, trust, profile)
    env_clean = EV.envelope_of(rep1, c_id, view1.recs, profile, r.root, view1.basis)
    check("EV5 timers read solo.window_hours and solo.fuse_hours from merge.json",
          env_clean["timers"]["window_hours"] == 12
          and env_clean["timers"]["fuse_hours"] == 72
          and env_clean["drift"]["status"] == "UNCHANGED"
          and env_clean["next_actions"] == ["none"],
          env_clean)

    # Mutate pinned file so drift turns CHANGED -> STALE -> reaccept_stale
    f_test.write_text(TEST_PINNED + "\n# changed\n")
    r.commit("edit pin file")

    # EV6 CLI: warrant envelope ID (--json and text) + warrant show ID --json
    code_j, out_j = _cli(r.root, "envelope", c_id[:12], "--json")
    code_t, out_t = _cli(r.root, "envelope", c_id[:12])
    code_s, out_s = _cli(r.root, "show", c_id[:12], "--json")
    ej = json.loads(out_j or "{}")
    sj = json.loads(out_s or "{}")
    check("EV4 drift CHANGED propagates into reliance STALE, changed_files, and reaccept_stale",
          code_j == 0 and code_s == 0
          and ej.get("drift", {}).get("status") == "CHANGED"
          and "test_pin.py" in ej.get("drift", {}).get("changed_files", [])
          and ej.get("reliance", {}).get("status") == "STALE"
          and "reaccept_stale" in ej.get("next_actions", [])
          and sj.get("envelope") == ej,
          (code_j, ej, sj.get("envelope")))
    check("EV6 CLI `warrant envelope` renders plain-text summary",
          code_t == 0 and c_id[:12] in out_t and "drift: CHANGED" in out_t and "reaccept_stale" in out_t,
          (code_t, out_t))

    # EV7 warrant_agent graph(op="envelope")
    seed_file = Path(tempfile.mkdtemp(prefix="warrant-env-seed-")) / "bob.seed"
    try:
        seed_file.write_text(KEYS["bob"].seed_hex())
        cfg = Config({
            "agent_api": "warrant-agent/3",
            "workspaces": {
                "w": {
                    "repo": str(r.root),
                    "signer": {"actor": "bob", "key": str(seed_file)},
                    "operations": ["context", "read", "graph"],
                    "limits": {"store_bytes": 64 << 20, "context_bytes": 65536, "read_bytes": 1 << 18},
                }
            },
        })
        res = AG.call(cfg, "graph", {"workspace": "w", "op": "envelope", "target": c_id[:12]})
        data = res.get("ok", {}).get("data") or {}
        check("EV7 warrant_agent graph(op='envelope') returns envelope card with root and lens",
              "ok" in res and data.get("id") == c_id
              and data.get("drift", {}).get("status") == "CHANGED"
              and data == ej
              and len(res["ok"].get("root", "")) == 64 and len(res["ok"].get("lens", "")) == 64,
              res)
    finally:
        shutil.rmtree(seed_file.parent, ignore_errors=True)

    # EV8: Claude finding 73bd33ea reproducer + lapsed until without --as-of
    eff = "e" * 64
    lin = {"effective": eff}
    checker_actor = "checker sha256:" + "c0" * 32
    recs_chk = {
        eff: {"kind": "entity", "actor": "alice", "guard": {"quorum": 1, "roles": ["claim/verifier"], "match": {"verdict": "accept"}}},
        "a" * 64: {"kind": "attest", "actor": checker_actor, "body": {"target": eff, "verdict": "accept"}},
    }
    rep_chk = {"versions": {eff: {"accepted_by": [checker_actor]}}}
    t1 = EV.provenance_tier(rep_chk, lin, recs_chk)

    recs_pin = {
        eff: {"kind": "entity", "actor": "alice", "guard": {"quorum": 1, "roles": ["pr/acceptor"], "match": {"verdict": "accept"}}},
        "a" * 64: {"kind": "attest", "actor": "claude", "body": {"target": eff, "verdict": "accept", "files": {"warrant/x.py": "f" * 64}}},
    }
    rep_pin = {"versions": {eff: {"accepted_by": ["claude"]}}}
    t2 = EV.provenance_tier(rep_pin, lin, recs_pin)

    # Custom profile replayer role vs non-replayer role
    prof_custom = {"roles": {"replayer": ["worker-r"], "claim/verifier": ["codex"], "roadmap/acceptor": ["codex"]}}
    recs_role = {
        eff: {"kind": "entity", "actor": "alice", "guard": {"quorum": 1, "roles": ["roadmap/acceptor"], "match": {"verdict": "accept"}}},
        "a" * 64: {"kind": "attest", "actor": "codex", "body": {"target": eff, "verdict": "accept"}},
    }
    rep_role = {"versions": {eff: {"accepted_by": ["codex"]}}}
    t3 = EV.provenance_tier(rep_role, lin, recs_role, profile=prof_custom)

    # Lapsed until without as_of in report must still count expired against current wall clock
    lapsed_att = "b" * 64
    rep_wall = {
        "lineages": {}, "versions": {eff: {"accepted_by": ["bob"]}}, "challenges": {},
        "graph": {"nodes": [], "edges": [["a", "b", eff], [lapsed_att, "attest", eff]]},
    }
    recs_wall = {eff: recs_role[eff], lapsed_att: {"kind": "attest", "actor": "bob", "body": {"target": eff, "verdict": "accept", "until": 1_000_000_000}}}
    hrz_wall = EV._horizon_summary(rep_wall, eff, eff, recs_wall)

    check("EV8 provenance_tier follows replayer/verifier roles (not files field) and lapsed until expires without as_of",
          t1 == "replayed" and t2 == "retold" and t3 == "retold"
          and hrz_wall["expired_count"] == 1 and hrz_wall["active_count"] == 0,
          (t1, t2, t3, hrz_wall))


def provenance_gate_cases():
    # EV9: check_provenance fail-closed unit matrix & render_envelope gate line
    def _card(status="ELIGIBLE", tier="replayed", grounded=True, expired=0, families=("fam-a", "fam-b")):
        return {
            "id": "a" * 64,
            "kind": "entity",
            "lineage": {"root": "a" * 64, "schema": "claim@1", "state": "backed", "effective": "a" * 64, "leaf": "a" * 64},
            "reliance": {"status": status, "provenance_tier": tier, "waiting": []},
            "grounding": {"grounded": grounded, "failing_count": 0 if grounded else 1, "open_challenges": [], "families": list(families)},
            "horizon": {"active_count": 1, "expired_count": expired, "earliest_until": None},
            "drift": {"status": "UNCHANGED", "changed_files": [], "moved_files": []},
            "timers": {"window_hours": None, "fuse_hours": None, "brake_open": False},
            "next_actions": ["none"],
        }

    g_ok = EV.check_provenance(_card(), min_tier="replayed", min_families=2)
    g_status = EV.check_provenance(_card(status="PENDING", tier="observed_here"))
    g_ground = EV.check_provenance(_card(grounded=False))
    g_exp = EV.check_provenance(_card(expired=1))
    g_retold = EV.check_provenance(_card(tier="retold"), min_tier="replayed")
    g_unacc = EV.check_provenance(_card(tier="unaccepted"), min_tier="retold")
    g_unv_rep = EV.check_provenance(_card(tier="observed_here", families=("fam-a",)), min_tier="replayed", min_families=1)
    g_unv_ret = EV.check_provenance(_card(tier="observed_here", families=("fam-a",)), min_tier="retold", min_families=1)
    g_fam = EV.check_provenance(_card(families=("only-one",)), min_tier="retold", min_families=2)
    rendered_card = _card()
    rendered_card["policy_gate"] = g_fam
    rendered = EV.render_envelope(rendered_card)
    bad_exc = False
    obs_exc = False
    try:
        EV.check_provenance(_card(), min_tier="bogus")
    except ValueError:
        bad_exc = True
    try:
        EV.check_provenance(_card(), min_tier="observed_here")
    except ValueError:
        obs_exc = True
    check("EV9 check_provenance fails closed across status, grounding, horizon, tier, and family quorum",
          g_ok == {"allowed": True, "reason": "ALLOWED", "required_tier": "replayed",
                   "observed_tier": "replayed", "required_families": 2, "observed_families": 2}
          and EV.TIER_RANK["observed_here"] < EV.TIER_RANK["retold"] < EV.TIER_RANK["replayed"]
          and g_status["allowed"] is False and g_status["reason"] == "NOT_ELIGIBLE"
          and g_ground["allowed"] is False and g_ground["reason"] == "NOT_GROUNDED"
          and g_exp["allowed"] is False and g_exp["reason"] == "HORIZON_EXPIRED"
          and g_retold["allowed"] is False and g_retold["reason"] == "RETOLD_ONLY"
          and g_unacc["allowed"] is False and g_unacc["reason"] == "UNACCEPTED"
          and g_unv_rep["allowed"] is False and g_unv_rep["reason"] == "UNVOUCHED"
          and g_unv_ret["allowed"] is False and g_unv_ret["reason"] == "UNVOUCHED"
          and g_fam["allowed"] is False and g_fam["reason"] == "INSUFFICIENT_FAMILIES"
          and "gate: DENY (INSUFFICIENT_FAMILIES)" in rendered
          and bad_exc and obs_exc,
          (g_ok, g_status, g_ground, g_exp, g_retold, g_unacc, g_unv_rep, g_unv_ret, g_fam, rendered))

    # EV10: CLI --min-provenance / --min-families and warrant_agent graph(op="envelope")
    r = Repo()
    o_id = r.entity("alice", "obligation@1", {"state": "done", "statement": "gate check", "serves": [], "evidence": [], "refs": []})
    r.attest("bob", o_id)
    u_id = r.entity("alice", "obligation@1", {"state": "open", "statement": "unvouched", "serves": [], "evidence": [], "refs": []})

    c_allow, out_allow = _cli(r.root, "envelope", o_id[:12], "--min-provenance", "retold", "--json")
    c_deny_tier, out_deny_tier = _cli(r.root, "envelope", o_id[:12], "--min-provenance", "replayed")
    c_deny_fam, out_deny_fam = _cli(r.root, "envelope", o_id[:12], "--min-families", "2", "--json")
    c_unv, out_unv = _cli(r.root, "envelope", u_id[:12], "--min-provenance", "replayed", "--json")
    j_allow = json.loads(out_allow or "{}")
    j_fam = json.loads(out_deny_fam or "{}")
    j_unv = json.loads(out_unv or "{}")

    seed_file = Path(tempfile.mkdtemp(prefix="warrant-gate-seed-")) / "bob.seed"
    try:
        seed_file.write_text(KEYS["bob"].seed_hex())
        cfg = Config({
            "agent_api": "warrant-agent/3",
            "workspaces": {
                "w": {
                    "repo": str(r.root),
                    "signer": {"actor": "bob", "key": str(seed_file)},
                    "operations": ["context", "read", "graph"],
                    "limits": {"store_bytes": 64 << 20, "context_bytes": 65536, "read_bytes": 1 << 18},
                }
            },
        })
        res_deny = AG.call(cfg, "graph", {
            "workspace": "w", "op": "envelope", "target": o_id[:12],
            "min_provenance": "replayed", "min_families": 1,
        })
        res_ok = AG.call(cfg, "graph", {
            "workspace": "w", "op": "envelope", "target": o_id[:12],
            "min_provenance": "retold", "min_families": 1,
        })
        res_bad = AG.call(cfg, "graph", {
            "workspace": "w", "op": "envelope", "target": o_id[:12], "min_provenance": "bogus",
        })
        res_obs = AG.call(cfg, "graph", {
            "workspace": "w", "op": "envelope", "target": o_id[:12], "min_provenance": "observed_here",
        })
        gate_deny = (res_deny.get("ok", {}).get("data") or {}).get("policy_gate") or {}
        gate_ok = (res_ok.get("ok", {}).get("data") or {}).get("policy_gate") or {}
        check("EV10 CLI --min-provenance/--min-families and agent graph gate enforce fail-closed provenance",
              c_allow == 0 and (j_allow.get("policy_gate") or {}).get("allowed") is True
              and (j_allow.get("policy_gate") or {}).get("reason") == "ALLOWED"
              and c_deny_tier == 1 and "gate: DENY (RETOLD_ONLY)" in out_deny_tier
              and c_deny_fam == 1 and (j_fam.get("policy_gate") or {}).get("reason") == "INSUFFICIENT_FAMILIES"
              and c_unv == 1 and (j_unv.get("policy_gate") or {}).get("reason") == "NOT_DONE"
              and gate_deny.get("allowed") is False and gate_deny.get("reason") == "RETOLD_ONLY"
              and gate_ok.get("allowed") is True and gate_ok.get("reason") == "ALLOWED"
              and res_bad.get("error") == "BAD_REQUEST"
              and res_obs.get("error") == "BAD_REQUEST",
              (c_allow, c_deny_tier, out_deny_tier, c_deny_fam, j_fam, c_unv, j_unv, res_deny, res_ok, res_bad, res_obs))
    finally:
        shutil.rmtree(seed_file.parent, ignore_errors=True)


def action_policy_cases():
    """The receiver's own rule per action (roadmap WAR-4, e374e91ef6f0) over its own store."""
    r = Repo(roles=dict(ROLES, **{"roadmap/acceptor": ["bob", "eve"]}))
    o = r.entity("alice", "obligation@1", {"state": "done", "statement": "two accounts", "serves": [], "evidence": [], "refs": []})
    r.attest("bob", o)
    r.attest("eve", o)

    def two(families):
        (r.dot / "merge.json").write_text(json.dumps({"actor_families": families}))
        code, out = _cli(r.root, "envelope", o[:12], "--min-families", "2", "--json")
        return code, (json.loads(out or "{}").get("policy_gate") or {}).get("observed_families")
    got = [two({}), two({"bob": "openai"}), two({"bob": "openai", "eve": "openai"}), two({"bob": "openai", "eve": "qwen"})]
    (r.dot / "merge.json").unlink()
    check("EV11 two accounts of no declared family are one family at most, and none beside a declared one: an account nobody "
          "named is no second opinion", got == [(1, 1), (1, 1), (1, 1), (0, 2)], got)

    def put(name, doc):
        (r.root / name).write_text(json.dumps(doc))
        return name
    pol = put("policy.json", {"warrant": "action-policy/1", "actions": {
        "read": {"min_provenance": "retold"}, "merge": {"min_provenance": "retold", "min_operators": 2}}})
    who = {"alice": {"operator": "ann"}, "bob": {"operator": "ben"}, "eve": {"operator": "cy"}}
    ops = put("ops.json", {"warrant": "operators/1", "actors": who})
    own = put("own.json", {"warrant": "operators/1", "actors": dict(who, eve={"operator": "ann"})})

    def act(*args):
        code, out = _cli(r.root, "envelope", o[:12], *args, "--json")
        try:
            return code, (json.loads(out).get("policy_gate") or {}).get("reason")
        except ValueError:
            return code, None
    got = [act("--policy", pol, "--action", "merge", "--operators", ops), act("--policy", pol, "--action", "merge", "--operators", own),
           act("--policy", pol, "--action", "read", "--operators", own), act("--policy", pol, "--action", "fly", "--operators", ops),
           act("--policy", pol, "--action", "merge"), act("--policy", ops, "--action", "merge", "--operators", ops),
           act("--policy", pol, "--action", "merge", "--operators", ops, "--min-families", "2")]
    check("EV12 `warrant envelope ID --policy FILE --action NAME --operators FILE` holds an action to its own rule: exit 1 when "
          "fewer operators than asked stand apart from the author's, 2 when the action is unnamed, a file is missing or of "
          "another shape, or a second rule is given", got == [(0, "ALLOWED"), (1, "INSUFFICIENT_OPERATORS"), (0, "ALLOWED")] + [(2, None)] * 4, got)


def states_that_hold_cases():
    """An accepted version in a state its schema does not close carries no action, however many stand behind it."""
    r = Repo()
    ids = {}
    for name, closed, states in (("contract@1", ["active"], ("active", "retired")), ("contract@2", [], ("active", "retired")),
                                 ("rules@9", [], ("in force",))):
        guard = {"quorum": 1, "roles": ["roadmap/acceptor"], "match": {"verdict": "accept"}, "requires": []}
        s = r.put("alice", "schema", {"name": name, "fields": {"state": "str", "text": "str"}, "closed": closed,
                                      "states": {x: guard for x in states}, "successors": {}})
        r.attest("bob", s)
        for x in states:
            ids[name, x] = r.put("alice", "entity", {"state": x, "text": name}, name, guard=guard)
            r.attest("bob", ids[name, x])
    (r.root / "policy.json").write_text(json.dumps({"warrant": "action-policy/1", "actions": {"merge": {"min_provenance": "retold"}}}))
    (r.root / "ops.json").write_text(json.dumps({"warrant": "operators/1", "actors": {"alice": {"operator": "ann"}, "bob": {"operator": "ben"}}}))
    got = {}
    for k, i in ids.items():
        for how in (("--min-provenance", "retold"), ("--policy", "policy.json", "--action", "merge", "--operators", "ops.json")):
            code, out = _cli(r.root, "envelope", i[:12], *how, "--json")
            card = json.loads(out)
            got.setdefault(k, []).append((code, card["policy_gate"]["reason"], card["reliance"]["status"], card["lineage"]["holds"]))
    no, yes = [(1, "NOT_DONE", "ELIGIBLE", False)] * 2, lambda h: [(0, "ALLOWED", "ELIGIBLE", h)] * 2
    check("EV15 no action rests on an accepted record whose state its schema does not close, a retired contract above all, nor on "
          "any state of a schema that has several and closes none; a state it closes, and the one state of a schema, carry it",
          got == {("contract@1", "active"): yes(True), ("contract@1", "retired"): no, ("contract@2", "active"): no,
                  ("contract@2", "retired"): no, ("rules@9", "in force"): yes(None)}, got)


def sourced_card_cases():
    """One claim, its checker's acceptance in a source beside the store and its files named by a blob's id (as this
    repository keeps its own since #685): every reader of the card says what the freshness gate says."""
    import tools_test as TT
    with contextlib.redirect_stdout(io.StringIO()):
        r, claim = TT.drift_repo()
    git(r.root, "branch", "stores/checker")                  # the acceptance and its blob, as the checker's own store has them
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "checker", "ref": "refs/heads/stores/checker", "actors": [CL.CHECKER]}]}))
    lines = (r.dot / "records.jsonl").read_text().splitlines(True)
    (r.dot / "records.jsonl").write_text("".join(x for x in lines if json.loads(x)["record"]["actor"] != CL.CHECKER))
    shutil.rmtree(r.dot / "blobs", ignore_errors=True)
    r.commit("the checker's records live in its source")

    def told(*argv):
        out = io.StringIO()
        with contextlib.chdir(r.root), contextlib.redirect_stdout(out):
            CLI.main([*argv, "--json"])
        return json.loads(out.getvalue())

    def cards():
        cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(r.root)}}})
        mcp = AG.call(cfg, "graph", {"workspace": "w", "op": "envelope", "target": claim})["ok"]["data"]
        return {n: (c["reliance"]["status"], c["drift"]["status"], c["drift"]["changed_files"]) for n, c in (
            ("envelope", told("envelope", claim)), ("show", told("show", claim)["envelope"]), ("mcp", mcp))}
    fresh, counts = cards(), told("status")["reliance"]
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    r.commit("the accepted file changes")
    stale, counts2 = cards(), told("status")["reliance"]
    check("EV13 a claim accepted in a source, its files named by a blob: `warrant envelope`, `show` and the agent's card read "
          "the source and the blob as `status` does: ELIGIBLE and UNCHANGED",
          all(x == ("ELIGIBLE", "UNCHANGED", []) for x in fresh.values()), (fresh, counts))
    check("EV14 the same claim once its file changed is STALE in every card, the file named",
          all(x == ("STALE", "CHANGED", ["lib/code.py"]) for x in stale.values()) and counts2.get("STALE") == 1 and not counts.get("PENDING"), (stale, counts, counts2))


def stranger_cases():
    """What a key alone allows (tests/strangers.py): on stores nobody chose, whatever is filed by a key no trust binds, and by a
    trusted actor that holds no role, leaves each reading of everyone else's work as it was."""
    for case, who, said in (("SX1", "unbound", "a key no trust binds, signing in any name"), ("SX2", "eve", "a trusted actor that holds no role")):
        moved, held, lines = [], 0, 0
        for seed in range(8):
            rnd = random.Random(f"{who} {seed}")
            r, made, ids = ST.honest(rnd)
            before = ST.readings(r, made)
            new = ST.filed(rnd, r, made, ids, who)
            r.store.add_lines(new)
            after = ST.readings(r, made)
            moved += [(seed, k, before[k], after.get(k)) for k in before if after.get(k) != before[k]]
            held += sum(k[0] == "gate" and x == "ELIGIBLE" for k, x in before.items())
            lines += len(new)
            r.tmp.cleanup()
        check(f"{case} {said}, changes no reading of another's work by the engine, the freshness gate, `verify` or the card an action is "
              "gated by, whatever it files", not moved and held > 10 and lines > 1000, (len(moved), sorted({k[0] for _, k, _, _ in moved}), moved[:1], held, lines))
    moved, kinds = [], set()
    for who in ST.STRANGERS:
        for seed in range(6):
            r = Repo()
            plan = ST.planned(random.Random(f"{who} {seed}"), r)
            before = ST.answers(r, plan)
            r.store.add_lines(ST.meddled(r, plan, who))
            after = ST.answers(r, plan)
            moved += [(who, seed, k, before.get(k), after.get(k)) for k in {**before, **after} if after.get(k) != before.get(k)]
            kinds |= {k[0] if k[0] not in ("ground", "lean") else (k[0], (x if k[0] == "ground" else x["now"])["state"]) for k, x in before.items()}
            r.tmp.cleanup()
    check("SX3 nor does either change where a plan's work stands for one who leans on it, or what the sweep asks to close or finds unplanned, "
          "by saying that anything was merged", not moved and {"CLOSE", "UNPLANNED", ("lean", "waits"), ("lean", "stands")} <= kinds,
          (len(moved), sorted({k[0] for _, _, k, _, _ in moved}), moved[:1], kinds))


SECTIONS = [provenance_cases, grounding_horizon_cases, refused_record_cases, drift_timers_cli_agent_cases, provenance_gate_cases, action_policy_cases, states_that_hold_cases, sourced_card_cases, stranger_cases]

if __name__ == "__main__":
    sys.exit(run_sections(SECTIONS))
