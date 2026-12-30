#!/usr/bin/env python3
"""Review: witnesses against histories and certificates the suite does not try.

    python3 -B tests/review_1_test.py
"""
import hashlib
import sys

from world import Repo

from warrant import delegate as D
from warrant import jcs as C
from warrant import pact as P
from warrant import records as R
from warrant import witness as W
from warrant.store import Snapshot

BAD = []


def case(name, ok, text, detail=""):
    print(f"{'ok' if ok else 'FAIL'} {name} {text}" + ("" if ok else f" -- {detail}"))
    if not ok:
        BAD.append(name)


def snap(envs, blobs=None):
    return Snapshot([C.canon(e) + b"\n" for e in envs], blobs or {}, sort=True)


repo = Repo()
trust, profile = repo.trust, repo.profile
sa, sb = (repo.seed(x).read_text().strip() for x in ("alice", "bob"))
role = sorted(r for r, a in profile["roles"].items() if "alice" in a)[0]
grant = P._sign_env(D.grant_record("alice", "carol", trust["keys"]["carol"][0], roles=[role], kinds=["attest"],
                                   not_before=0, not_after=500, max_depth=1, at=5), sa)
gid = R.rid(grant["record"])


def pact(spec):
    prop = P.make_proposal("alice", sa, parties=["alice", "bob"], commitments={
        "alice": {"gives": ["paid"]}, "bob": {"gives": ["done"], "witnesses": {"done": spec}}},
        purpose="review", expires_at=100, escrow_grants=[gid], escrow_mode="settled", at=10)
    pid = R.rid(prop["record"])
    return pid, [grant, prop, P.make_accept("alice", sa, pid, at=11), P.make_accept("bob", sb, pid, at=12),
                 P.make_fulfill("alice", sa, pid, evidence_digest="a" * 64, delivered=["paid"], at=15)]


def witness_after_expiry():
    pid, envs = pact({"verifier": "warrant-record@1", "params": {"actor": "bob"}})

    def views(at):
        rec = P._sign_env(R.record("entity", "bob", at, {"state": "open", "statement": "work", "serves": []},
                                   schema="obligation@1"), sb)
        ful = P.make_fulfill("bob", sb, pid, evidence_digest=R.rid(rec["record"]), delivered=["done"], at=20)
        s = snap(envs + [ful, rec])
        return [(P.resolve_pacts(s, trust, t)[pid]["status"],
                 D.assess_delegated(s, trust, profile, as_of=t)["grants"][gid]["status"]) for t in (120, 200)]

    control, late = views(14), views(150)
    case("F1", control[1] == ("SETTLED", "ACTIVE") and late == [("BREACHED", "ESCROW_FROZEN")] * 2,
         "a pact breached at its expiry is not settled, nor its escrow released, by a witness record dated after it",
         (control, late))


def same_digest_twice():
    blob = b"evidence"
    dig = hashlib.sha256(blob).hexdigest()
    pid, envs = pact({"verifier": "sha256-blob@1"})
    s = snap(envs + [
        P.make_fulfill("bob", sb, pid, evidence_digest=dig, delivered=["done"], at=20),
        P.make_fulfill("bob", sb, pid, evidence_digest=dig, delivered=["done"], witness_digests={"done": dig}, at=21),
    ], {dig: blob})
    r = P.resolve_pacts(s, trust, 30)[pid]
    case("F2", r["status"] == "SETTLED" and not r["equivocations"],
         "two fulfillments naming the same digest for every label are no equivocation", (r["status"], r["reason"]))


def viability(params, **over):
    body = {"schema": "vars1-coalition-viability@1", "label": "x", "live_env": True, "dead_pairs": [],
            "safe": ["0", "1", "2", "3"], "angelic_viability": ["0", "1", "2", "3"],
            "controllable_viability": ["0", "1", "2", "3"], "blocked_states": [], "sovereign_ratio": 1.0,
            "policy": {s: "act" for s in "0123"}, "policy_verified": True, "policy_info": {"verified_states": 4}}
    body.update(over)
    raw = W.canonical_json_bytes(body)
    dig = hashlib.sha256(raw).hexdigest()
    return W.verify_witness({"verifier": "vars1-coalition-viability@1", "params": params}, dig,
                            snap([], {dig: raw}), {}, 10)


def certificate_ratio():
    p = {"min_sovereign_bps": 9000}
    good = viability(p)
    low = viability(p, sovereign_ratio=0.1)
    case("F3", good[0] and not low[0], "a certificate stating sovereign_ratio 0.1 does not meet min_sovereign_bps 9000",
         (good, low))
    dup = viability(p, controllable_viability=["0"] * 4, blocked_states=["1", "2", "3"])
    case("F4", good[0] and not dup[0], "one controllable state of four listed four times does not meet 9000 bps",
         (good, dup))


def unknown_param():
    blob = b"x"
    dig = hashlib.sha256(blob).hexdigest()
    good = W.verify_witness({"verifier": "sha256-blob@1", "params": {"min_bytes": 1}}, dig, snap([], {dig: blob}), {}, 10)
    pid, envs = pact({"verifier": "sha256-blob@1", "params": {"min_size": 1000}})
    ful = P.make_fulfill("bob", sb, pid, evidence_digest=dig, delivered=["done"], at=20)
    r = P.resolve_pacts(snap(envs + [ful], {dig: blob}), trust, 30)[pid]
    case("F5", good[0] and r["status"] != "SETTLED",
         "a witness constraint the built-in verifier does not know fails closed instead of being ignored",
         (good, r["status"]))


if __name__ == "__main__":
    for f in (witness_after_expiry, same_digest_twice, certificate_ratio, unknown_param):
        f()
    sys.exit(1 if BAD else 0)
