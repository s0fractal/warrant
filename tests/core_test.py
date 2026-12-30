#!/usr/bin/env python3
"""Warrant 3 core (docs/V3.md): one case per rule, on snapshots built in memory.

    python3 tests/core_test.py
"""
import hashlib
import json
import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from warrant import jcs as C                # noqa: E402
from warrant import keys as K               # noqa: E402
from warrant import bootstrap as B          # noqa: E402
from warrant import engine as E             # noqa: E402
from warrant import records as R            # noqa: E402
from warrant.store import LIMITS, Snapshot, Store   # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": {detail}"))
    if not ok:
        FAILS.append(name)


class World:
    """Actors with keys, a line list, a trust and a profile: records are appended in memory."""

    def __init__(self, roles=None):
        self.keys = {a: K.Key.from_seed_hex(f"{i + 1:02x}" * 32) for i, a in enumerate(("alice", "bob", "carol", "eve"))}
        self.lines, self.blobs, self.heads, self.t = [], {}, {}, 100
        self.trust = {"warrant": "trust/3", "keys": {a: [k.public] for a, k in self.keys.items()}}
        self.roles = roles or {"schema/author": ["alice"], "claim/verifier": ["bob"], "roadmap/acceptor": ["bob"],
                               "pr/acceptor": ["bob"], "replayer": ["carol"], "roadmap/owner": ["carol"]}
        for s in B.SCHEMAS:
            self.put("alice", "schema", s)

    def put(self, actor, kind, body, schema=None, lineage=None, refs=(), guard=None, signed=True, at=None):
        self.t += 1
        r = R.record(kind, actor, self.t if at is None else at, body, schema, lineage, refs, guard,
                     prev=self.heads.get(actor) if signed else None)
        i, line = R.line(r, self.keys[actor] if signed else None)
        if signed:
            self.heads[actor] = i
        self.lines.append(line)
        return i

    def attest(self, actor, target, **body):
        return self.put(actor, "attest", dict({"verdict": "accept"}, **body, target=target), refs=[target])

    def claim(self, actor="alice", state="backed", lineage=None, guard="default", text="x"):
        g = B.SCHEMAS[0]["states"][state] if guard == "default" else guard
        body = {"state": state, "id": "SPEC-1-1", "source": "SPEC.md", "section": "1", "text": text,
                "witnesses": ["a_test"], "mutants": ["M1"]}
        return self.put(actor, "entity", body, "claim@1", lineage, guard=g)

    def report(self, roles=None, as_of=None):
        prof = {"warrant": "profile/3", "roles": roles or self.roles}
        return E.assess(Snapshot(self.lines, self.blobs), self.trust, prof, as_of)


def ended_cases():
    """A key the trust has ended (docs/V3.md §10): the records it names still count, and nothing else the key signs, whatever its date."""
    w = World()
    first, second = w.claim(), w.claim(text="y")
    good = w.attest("bob", first)
    old, new = w.keys["bob"], K.Key.from_seed_hex("0b" * 32)
    before = w.report()
    w.trust = dict(w.trust, keys=dict(w.trust["keys"], bob=sorted([old.public, new.public])), ended={old.public: [good]})
    rep = w.report()
    check("EK1 what an ended key signed and the trust names still counts", before["lineages"][first]["reliance"] == rep["lineages"][first]["reliance"] == "ELIGIBLE"
          and rep["rejected"] == before["rejected"] == {}, rep["rejected"])
    thief = w.put("bob", "attest", {"verdict": "accept", "target": second}, refs=[second], at=1)
    late = w.put("bob", "attest", {"verdict": "accept", "target": second, "note": "now"}, refs=[second])
    rep = w.report()
    check("EK2 a record it signs that the trust does not name is KEY_ENDED, dated before the end or after it, and counts for nothing",
          rep["lineages"][second]["reliance"] == "PENDING" and all(rep["rejected"].get(i, "").startswith("KEY_ENDED") for i in (thief, late)), rep["rejected"])
    check("EK3 the actor's chain goes on from the last record that counts, not from what the ended key added",
          E.head(Snapshot(w.lines, {}), w.trust, "bob")["id"] == good, E.head(Snapshot(w.lines, {}), w.trust, "bob"))
    w.keys["bob"], w.heads["bob"] = new, good
    w.attest("bob", second)
    rep = w.report()
    check("EK4 the key that replaced it signs on for the same actor", rep["lineages"][second]["reliance"] == "ELIGIBLE" and not rep["chains"]["forks"], rep["lineages"][second])
    again = R.line(next(json.loads(x)["record"] for x in w.lines if R.rid(json.loads(x)["record"]) == late), new)[1]
    w.lines.append(again)
    check("EK5 a record the ended key signed counts once its actor signs it with a key that counts", late not in w.report()["rejected"] and thief in w.report()["rejected"], w.report()["rejected"])
    lone = K.Key.from_seed_hex("0c" * 32)
    me = f"key:{lone.public}"
    w.keys[me] = lone
    objection = w.put(me, "challenge", {"target": first, "statement": "no"}, refs=[first])
    heard = objection not in w.report()["rejected"]
    w.trust = dict(w.trust, ended=dict(w.trust["ended"], **{lone.public: []}))
    check("EK6 a key that a challenge names itself by is ended in the same way, and an empty list leaves a key nothing", heard and w.report()["rejected"].get(objection, "").startswith("KEY_ENDED"),
          w.report()["rejected"])
    t = {"warrant": "trust/3", "keys": {"bob": [old.public]}}
    a, b = sorted([good, late])
    shapes = [{}, {old.public: []}, {old.public: [a, b]}, None, [], {"bob": []}, {old.public.upper(): []}, {old.public: [b, a]}, {old.public: [a, a]}, {old.public: ["x"]}, {old.public: None}, {old.public: a}]
    check("EK7 `ended` is {public hex: [sorted record ids]}", [E.trust_problem(dict(t, ended=x)) is None for x in shapes] == [True] * 3 + [False] * 9,
          [E.trust_problem(dict(t, ended=x)) for x in shapes])
    check("EK8 a new record may be signed by a key that is bound and not ended", [E.may_sign(w.trust, who, k.public) for who, k in (("bob", new), ("bob", old), ("eve", new))] == [True, False, False], None)


def ended_writer_cases():
    from warrant.store import Refused, Store
    with tempfile.TemporaryDirectory() as d:
        st, k = Store(d).init(), K.Key.from_seed_hex("0b" * 32)
        t = {"warrant": "trust/3", "keys": {"bob": [k.public]}, "ended": {k.public: []}}
        try:
            got = st.append(R.record("schema", "bob", 1, B.SCHEMAS[0]), k, t)
        except Refused as e:
            got = str(e)
        check("EK9 the store takes no new record under a key its writer's trust has ended, whichever tool writes", got.startswith("KEY_ENDED") and st.lines() == [], got)


def lineage_cases():
    w = World()
    c1 = w.claim()
    rep = w.report()
    check("L1 a guarded version is PENDING until a role holder attests",
          rep["versions"][c1]["guard"] == "PENDING" and rep["lineages"][c1]["reliance"] == "PENDING")
    w.attest("alice", c1)
    self_verifier = dict(w.roles, **{"claim/verifier": ["alice", "bob"]})
    check("L2 the version's own actor never meets its guard, even holding the role",
          w.report(roles=self_verifier)["versions"][c1]["guard"] == "PENDING")
    w.attest("bob", c1, verdict="reject")
    check("L3 an attest whose body misses the match does not count", w.report()["versions"][c1]["guard"] == "PENDING")
    w.attest("bob", c1)
    rep = w.report()
    check("L4 an attest by a role holder with the match meets it",
          rep["versions"][c1]["guard"] == "MET" and rep["lineages"][c1]["state"] == "backed"
          and rep["lineages"][c1]["reliance"] == "ELIGIBLE", rep["versions"][c1])
    other = w.report(roles=dict(w.roles, **{"claim/verifier": ["carol"]}))
    check("L5 same bytes, another receiver's roles: another verdict", other["versions"][c1]["guard"] == "PENDING")
    c2 = w.claim(lineage=c1, text="y")
    rep = w.report()
    check("L6 a pending successor leaves the earlier version effective",
          rep["lineages"][c1]["leaf"] == c2 and rep["lineages"][c1]["effective"] == c1)
    c3 = w.claim(lineage=c1, text="z")
    rep = w.report()
    check("L7 two successors of one version are a FORK; nothing is excluded",
          rep["lineages"][c1]["verdict"] == "FORK" and rep["lineages"][c1]["leaf"] is None
          and {c2, c3} <= set(rep["lineages"][c1]["versions"]) and rep["lineages"][c1]["reliance"] == "FORK")
    # Found by the JavaScript port at 7de4413d: against a version of a forked lineage, a counted challenge read
    # `stands: false`, though no version after it is effective (§5): a fork hid every objection to its versions.
    held = w.put("alice", "challenge", {"target": c1, "statement": "c1 is wrong"}, refs=[c1])
    rep = w.report()
    check("L15 a counted challenge against a version of a forked lineage stands: no version after it is effective",
          rep["challenges"][held]["counted"] and rep["challenges"][held]["stands"] and rep["versions"][c1]["challenged_by"] == [held],
          (rep["challenges"][held], rep["versions"][c1]["challenged_by"]))
    w2 = World()
    a = w2.claim()
    e = w2.claim(actor="eve", lineage=a)
    rep = w2.report()
    check("L8 a successor by another actor without a successors role is excluded (LINEAGE_NOT_AUTHOR)",
          e not in rep["versions"] and ["LINEAGE_NOT_AUTHOR", e] in [p[:2] for p in rep["problems"]])
    weak = w2.claim(guard=None)
    rep = w2.report()
    check("L9 a guard weaker than the schema's for its state makes the record INVALID",
          weak in rep["rejected"] and weak not in rep["versions"])
    least = {"quorum": 1, "roles": ["a", "b"], "match": {"verdict": "accept"}, "requires": []}
    asks = [dict(least, quorum=2), dict(least, roles=["a"]), dict(least, match={"verdict": "accept", "on": "x"})]
    lacks = [dict(least, quorum=0), dict(least, roles=["a", "c"]), dict(least, match={})]
    check("L16 a guard that asks for more is not weaker: a larger quorum, fewer roles, more members",
          [E._weaker(g, least) for g in [least] + asks + lacks] == [False] * 4 + [True] * 3)
    needs = dict(least, requires=["ab" * 32])
    nobody = dict(least, quorum=0)
    check("L17 what a minimal guard names must be there and equal: a match member, a requires; at quorum 0 no roles are compared",
          [E._weaker(g, m) for g, m in ((dict(least, match={"verdict": "refuse"}), least), (least, needs), (needs, needs),
                                        (needs, least), (dict(nobody, roles=["c"]), nobody), (dict(nobody, match={}), nobody))]
          == [True, True, False, False, False, True])
    broken = w2.put("alice", "entity", {"state": "unbacked", "id": "S", "source": "s", "section": "1", "text": "t",
                                        "witnesses": [], "mutants": []}, "claim@1", lineage="ab" * 32)
    check("L10 a successor of a record not in the view is excluded (LINEAGE_BROKEN)",
          broken not in w2.report()["versions"])
    goal = w2.put("alice", "entity", {"state": "open", "key": "G1", "text": "g"}, "goal@1")
    other = w2.put("alice", "entity", {"state": "unbacked", "id": "S", "source": "s", "section": "1", "text": "t",
                                       "witnesses": [], "mutants": []}, "claim@1", lineage=goal)
    rep = w2.report()
    check("L14 a successor of a version of another schema is excluded (LINEAGE_BROKEN)",
          other not in rep["versions"] and any(p[0] == "LINEAGE_BROKEN" and p[1] == other for p in rep["problems"]))


def release_cases():
    w = World()
    o = w.put("alice", "entity", {"state": "open", "statement": "o", "serves": []}, "obligation@1")
    b = w.put("alice", "entity", {"state": "open", "statement": "b", "serves": []}, "obligation@1", guard=R.guard(requires=[o]))
    rel = w.put("carol", "entity", {"state": "released", "statement": "o", "serves": []}, "obligation@1", o)
    rep = w.report()
    check("L11 the owner alone releases an obligation it is owed (Codex #2)",
          rel in rep["versions"] and rep["lineages"][o]["state"] == "released", rep["problems"])
    bd = w.put("alice", "entity", {"state": "done", "statement": "b", "serves": []}, "obligation@1", b, guard=B.SCHEMAS[2]["states"]["done"])
    w.attest("bob", bd)
    check("L12 a release is not delivery: what requires it stays pending", w.report()["versions"][bd]["guard"] == "PENDING")
    w2 = World()
    o2 = w2.put("alice", "entity", {"state": "open", "statement": "o", "serves": []}, "obligation@1")
    self_rel = w2.put("alice", "entity", {"state": "released", "statement": "o", "serves": []}, "obligation@1", o2)
    rep = w2.report()
    check("L13 the holder cannot release its own obligation", self_rel not in rep["versions"] and rep["lineages"][o2]["state"] == "open")


def pin_cases():
    """§4, `pinned` (G15, time-lab's N1): the root of a lineage fixes the match of whatever closes it."""
    w = World()
    guard = {"quorum": 1, "roles": ["claim/verifier"], "match": {"verdict": "reproduces"}, "requires": []}
    sch = {"name": "prediction@9", "fields": {"state": "str", "closes_by": "obj?"}, "states": {"open": None, "decided": guard},
           "closed": ["decided"], "successors": {}, "pinned": "closes_by"}
    w.put("alice", "schema", sch)
    D, O = {"verdict": "reproduces", "code": "D"}, {"verdict": "reproduces", "code": "O"}
    pinned = w.put("alice", "entity", {"state": "open", "closes_by": {"code": "D"}}, "prediction@9")

    def close(root, match, body=None):
        return w.put("alice", "entity", {"state": "decided", **(body or {})}, "prediction@9", root, guard=dict(guard, match=match))
    good, other, bare = close(pinned, D), close(pinned, O), close(pinned, {"verdict": "reproduces"})
    restated = close(pinned, O, {"closes_by": {"code": "O"}})
    free = w.put("alice", "entity", {"state": "open"}, "prediction@9")
    any_match = close(free, O)
    junk = w.put("alice", "entity", {"state": "open", "closes_by": "D"}, "prediction@9")
    rep = w.report()
    rej = rep["rejected"]
    check("P1 a closing version whose guard matches what the lineage's root pinned counts", good not in rej and pinned not in rej and any_match not in rej)
    check("P2 a closing version with another value, without the member, or restating its own pin is INVALID",
          all(x in rej and "INVALID" in rej[x] for x in (other, bare, restated)))
    check("P3 a pinned value in a root that is not an object is INVALID", junk in rej)
    for name, bad in (("no such member", dict(sch, name="p@2", pinned="nothing")), ("not an object member", dict(sch, name="p@3", pinned="state")),
                      ("not a name", dict(sch, name="p@4", pinned=["closes_by"])), ("an unknown member", dict(sch, name="p@5", more=1))):
        w.put("alice", "schema", bad)
    names = w.report()["schemas"]
    check("P4 pinned names a member of type obj or obj?; a schema with anything else is not counted",
          not {"p@2", "p@3", "p@4", "p@5"} & set(names) and "prediction@9" in names)
    # Codex challenge 2c1ebd61: an empty pin was read by its truth, so a closure beside it needed no attest.
    w = World()
    w.put("alice", "schema", dict(sch, name="prediction@7", states={"open": None, "decided": None}))
    empty = w.put("alice", "entity", {"state": "open", "closes_by": {}}, "prediction@7")
    unguarded = w.put("alice", "entity", {"state": "decided"}, "prediction@7", empty)
    nobody = w.put("alice", "entity", {"state": "decided"}, "prediction@7", empty, guard=dict(guard, quorum=0, match={}))
    second = w.put("alice", "entity", {"state": "open", "closes_by": {}}, "prediction@7")
    asks = w.put("alice", "entity", {"state": "decided"}, "prediction@7", second, guard=dict(guard, match={}))
    still = w.put("alice", "entity", {"state": "open", "closes_by": {}}, "prediction@7")
    plain = w.put("alice", "entity", {"state": "open"}, "prediction@7")
    unpinned = w.put("alice", "entity", {"state": "decided"}, "prediction@7", plain)
    rep = w.report()
    check("P8 an empty object is a pin too: a closing version whose guard is absent or asks for no attest is INVALID under it, "
          "one whose guard asks for an attest of any match waits, an open version and a root that pins nothing are as before",
          all("needs no attest" in rep["rejected"].get(x, "") for x in (unguarded, nobody))
          and not {asks, still, plain, unpinned} & set(rep["rejected"])
          and rep["versions"][asks]["guard"] == "PENDING" and rep["lineages"][plain]["state"] == "decided", rep["rejected"])
    # Codex challenge of 360a77d7 (observed at 8eed7191): the empty string is a member name a schema may pin, and the
    # pin was read by its truth, so `pinned: ""` was admitted and then never enforced.
    w = World()
    w.put("alice", "schema", dict(sch, name="prediction@8", fields={"state": "str", "": "obj?"}, pinned=""))
    root = w.put("alice", "entity", {"state": "open", "": {"code": "D"}}, "prediction@8")
    weak = w.put("alice", "entity", {"state": "decided"}, "prediction@8", root, guard=guard)
    w.attest("bob", weak, verdict="reproduces", code="O")
    rep = w.report()
    check("P5 a pinned member named by the empty string pins as any other: a closure matching less is INVALID and closes nothing",
          "prediction@8" in rep["schemas"] and "INVALID" in rep["rejected"].get(weak, "") and rep["lineages"][root]["state"] == "open",
          (rep["rejected"].get(weak), rep["lineages"][root]["state"], rep["versions"].get(weak, {}).get("guard")))
    kept = w.put("alice", "entity", {"state": "decided"}, "prediction@8", root, guard=dict(guard, match=D))
    w.attest("bob", kept, **D)
    rep = w.report()
    check("P6 ... and the closure that matches the pin still counts", kept not in rep["rejected"] and rep["lineages"][root]["state"] == "decided",
          (rep["rejected"].get(kept), rep["lineages"][root]["state"]))
    # Found reviewing 63c83869: where the schema sets no minimal guard for the closed state, a closure whose guard matches
    # the pin with quorum 0 was met with no attest at all, so the pin fixed nothing.
    w = World()
    w.put("alice", "schema", dict(sch, name="prediction@7", states={"open": None, "decided": None}))
    root = w.put("alice", "entity", {"state": "open", "closes_by": D}, "prediction@7")
    free = w.put("alice", "entity", {"state": "decided"}, "prediction@7", root, guard=dict(guard, quorum=0, match=D))
    rep = w.report()
    check("P7 under a pin, a closing version's guard needs at least one attest: quorum 0 is INVALID and closes nothing",
          "INVALID" in rep["rejected"].get(free, "") and rep["lineages"][root]["state"] == "open",
          (rep["rejected"].get(free), rep["lineages"][root]["state"]))


def schema_cases():
    w = World()
    w.put("eve", "schema", dict(B.SCHEMAS[0], name="evil@1", states={"backed": None}))
    x = w.put("eve", "entity", {"state": "backed"}, "evil@1")
    check("S1 a schema by an actor without schema/author does not count; its records are INVALID",
          "evil@1" not in w.report()["schemas"] and x in w.report()["rejected"])
    w.put("alice", "schema", dict(B.SCHEMAS[1]))
    rep = w.report()
    check("S2 two schema lineages naming one name: SCHEMA_CONFLICT", "goal@1" not in rep["schemas"]
          and "SCHEMA_CONFLICT" in [p[0] for p in rep["problems"]])
    w = World()
    bad = w.put("alice", "entity", {"state": "unbacked", "id": "S", "text": "t"}, "claim@1")
    check("S3 a body missing schema members is INVALID", bad in w.report()["rejected"])
    bad = w.put("alice", "entity", {"state": "nope", "id": "S", "source": "s", "section": "1", "text": "t",
                                    "witnesses": [], "mutants": []}, "claim@1")
    check("S4 a state the schema does not list is INVALID", bad in w.report()["rejected"])
    loose = w.put("alice", "entity", {"state": "open", "statement": "s", "serves": ["ab" * 32]}, "obligation@1")
    check("S8 a reference-typed body member that is not in refs makes the record INVALID", loose in w.report()["rejected"])
    w = World()
    two = dict(w.roles, **{"schema/author": ["alice", "bob"]})
    c = w.claim(state="unbacked", guard=None)
    rep = E.assess(Snapshot(w.lines, {}), w.trust, {"warrant": "profile/3", "roles": two, "quorum": {"schema/author": 2}})
    check("S5 with a schema quorum of 2, one author's schemas do not count; nothing of theirs is valid",
          not rep["schemas"] and c in rep["rejected"] and len(rep["schemas_pending"]) == len(B.SCHEMAS))
    for i in list(rep["schemas_pending"]):
        w.attest("eve", i)
        w.attest("alice", i)
    rep = E.assess(Snapshot(w.lines, {}), w.trust, {"warrant": "profile/3", "roles": two, "quorum": {"schema/author": 2}})
    check("S6 neither an attest by an actor outside schema/author nor the filer's own makes up the quorum", not rep["schemas"])
    for i in list(rep["schemas_pending"]):
        w.attest("bob", i)
    rep = E.assess(Snapshot(w.lines, {}), w.trust, {"warrant": "profile/3", "roles": two, "quorum": {"schema/author": 2}})
    check("S7 a second schema author's accept completes the quorum", len(rep["schemas"]) == len(B.SCHEMAS) and c in rep["versions"])
    w = World()
    two = {"warrant": "profile/3", "roles": dict(w.roles, **{"schema/author": ["alice", "bob"]}), "quorum": {"schema/author": 2}}
    ids = {R.rid(C.loads(x.rstrip(b"\n"))["record"]): C.loads(x.rstrip(b"\n"))["record"]["body"]["name"] for x in w.lines}
    for i, n in sorted(ids.items()):
        if n != "claim@1":
            w.attest("bob", i)
    claim_id = next(i for i, n in ids.items() if n == "claim@1")
    bad = w.put("bob", "attest", {"target": claim_id, "verdict": "accept"}, "goal@1", refs=[claim_id])
    rep = E.assess(Snapshot(w.lines, {}), w.trust, two)
    check("S9 an attest the body check drops (INVALID) never makes up a schema's quorum (6d6bb700: it counted claim@1)",
          bad in rep["rejected"] and "claim@1" not in rep["schemas"] and claim_id in rep["schemas_pending"]
          and "goal@1" in rep["schemas"], (sorted(rep["schemas"]), list(rep["schemas_pending"])))
    note = w.put("alice", "schema", {"name": "note@1", "fields": {"text": "str"}, "states": None, "closed": [], "successors": {}})
    junk = w.put("alice", "schema", {"name": "junk@1"})
    rep = E.assess(Snapshot(w.lines, {}), w.trust, two)
    probs = [p[:2] for p in rep["problems"]]
    check("S10 a valid schema awaiting its quorum is pending, not a problem of the store; a malformed one is a problem "
          "(6d6bb700: both were SCHEMA_NOT_COUNTED)",
          note in rep["schemas_pending"] and ["SCHEMA_NOT_COUNTED", note] not in probs and ["SCHEMA_NOT_COUNTED", junk] in probs
          and junk not in rep["schemas_pending"] and rep["schemas_pending"][note]["backed_by"] == ["alice"], (probs, rep["schemas_pending"]))
    w = World()
    mig = w.put("alice", "entity", {"state": "open"}, R.MIGRATION)
    try:
        rep = w.report()
        ok = mig in rep["rejected"] and mig not in rep["versions"] and ["INVALID", mig] in [p[:2] for p in rep["problems"]]
    except KeyError:
        ok, rep = False, "KeyError"
    check("S11 an entity of the reserved migration@1 is INVALID, never a crash (6d6bb700: KeyError in the guard)", ok, rep)
    # Found beside P5 (at 9509b865): `closed` was looked up among the states before it was known to hold names, so one
    # signed record of any actor whose `closed` holds a list or an object made every assessment of the store raise.
    w = World()
    odd = [w.put("eve", "schema", {"name": f"odd@{n}", "fields": {"state": "str"}, "states": {"a": None}, "closed": [x], "successors": {}})
           for n, x in enumerate(([], {}, None, 1))]
    c = w.claim()
    try:
        rep = w.report()
        got = [i for i in odd if ["SCHEMA_NOT_COUNTED", i] in [p[:2] for p in rep["problems"]]], c in rep["versions"]
    except Exception as e:      # the case fails on its assertion, whatever the engine raised
        got = f"raised {type(e).__name__}: {e}"
    check("S12 a schema whose closed holds a value that is no state name is not counted, and the store is still assessed",
          got == (odd, True), got)



def guard_cases():
    w = World()
    o1 = w.put("alice", "entity", {"state": "open", "statement": "first", "serves": []}, "obligation@1")
    g = R.guard(1, ["roadmap/acceptor"], B.ACCEPT)
    o2 = w.put("alice", "entity", {"state": "open", "statement": "second", "serves": []}, "obligation@1", guard=R.guard(requires=[o1]))
    d2 = w.put("alice", "entity", {"state": "done", "statement": "second", "serves": []}, "obligation@1", o2,
               guard=R.guard(1, ["roadmap/acceptor"], B.ACCEPT))
    w.attest("bob", d2)
    rep = w.report()
    check("G1 requires are inherited down a lineage and hold a closing version",
          rep["versions"][d2]["guard"] == "PENDING" and any(o1 in x for x in rep["versions"][d2]["waiting"]), rep["versions"][d2])
    # The twin of P5 in rule 1 of section 6: a member an attest does not have was read as null, so a guard matching
    # {"code": null} was met by an attest that says nothing of `code`.
    w2 = World()
    c = w2.claim(guard=R.guard(1, ["claim/verifier"], {"verdict": "accept", "code": None}))
    w2.attest("bob", c)
    silent = w2.report()["versions"][c]["guard"]
    w2.attest("carol", c, code=None)
    said = w2.report(roles=dict(w2.roles, **{"claim/verifier": ["bob", "carol"]}))["versions"][c]
    check("G8 a match member whose value is null is met by an attest that has the member as null, not by one without it",
          silent == "PENDING" and said["guard"] == "MET" and said["accepted_by"] == ["carol"], (silent, said))
    d1 = w.put("alice", "entity", {"state": "done", "statement": "first", "serves": []}, "obligation@1", o1, guard=g)
    w.attest("bob", d1)
    rep = w.report()
    check("G2 ... and admit it once the required lineage is closed",
          rep["versions"][d2]["guard"] == "MET" and rep["lineages"][o2]["state"] == "done", rep["versions"][d2])
    w = World()
    w.put("alice", "schema", {"name": "simple@1", "fields": {"state": "str"}, "states": {"open": None, "done": None},
                              "closed": ["done"], "successors": {}})
    a = w.put("alice", "entity", {"state": "open"}, "simple@1")
    b = w.put("alice", "entity", {"state": "open"}, "simple@1", guard=R.guard(requires=[a]))
    bd = w.put("alice", "entity", {"state": "done"}, "simple@1", b)
    rep = w.report()
    check("G3 requires hold a closing version that has no guard (Codex #3)",
          rep["versions"][bd]["guard"] == "PENDING" and rep["lineages"][b]["state"] == "open", rep["versions"][bd])
    w = World()
    two = w.put("alice", "entity", {"state": "open", "statement": "two", "serves": []}, "obligation@1",
                guard=R.guard(2, ["roadmap/acceptor"], B.ACCEPT))
    w.attest("bob", two)
    w.attest("bob", two)
    check("G6 a quorum of 2 needs two distinct actors: one actor's two attests are one",
          w.report()["versions"][two]["guard"] == "PENDING")
    seen, done = {}, B.SCHEMAS[2]["states"]["done"]
    for k in range(64):          # vary a body member until both id orders of v11 and L2 occur
        w = World()
        l10 = w.put("alice", "entity", {"state": "done", "statement": f"L1 {k}", "serves": []}, "obligation@1", guard=done)
        w.attest("bob", l10)
        L2 = w.put("alice", "entity", {"state": "done", "statement": f"L2 {k}", "serves": []}, "obligation@1",
                   guard=dict(done, requires=[l10]))
        w.attest("bob", L2)
        v11 = w.put("alice", "entity", {"state": "done", "statement": f"L1 {k}", "serves": []}, "obligation@1", l10,
                    guard=dict(done, requires=[L2]))
        w.attest("bob", v11)
        a = w.put("alice", "entity", {"state": "open", "statement": f"A {k}", "serves": []}, "obligation@1")
        b = w.put("alice", "entity", {"state": "done", "statement": f"B {k}", "serves": []}, "obligation@1",
                  guard=dict(done, requires=[a]))
        a1 = w.put("alice", "entity", {"state": "done", "statement": f"A {k}", "serves": []}, "obligation@1", a,
                   guard=dict(done, requires=[b]))        # A closes only if B is closed, and B only if A is
        w.attest("bob", b)
        w.attest("bob", a1)
        rep = w.report()
        V, Lg = rep["versions"], rep["lineages"]
        verdict = (V[l10]["guard"], V[v11]["guard"], V[L2]["guard"], Lg[l10]["effective"] == v11, Lg[L2]["effective"] == L2,
                   V[b]["guard"], V[a1]["guard"], Lg[b]["effective"] is None, Lg[a]["effective"] == a)
        consistent = all((Lg[L]["effective"] is None and not any(V[v]["guard"] in ("NONE", "MET") for v in Lg[L]["path"]))
                         or (Lg[L]["effective"] is not None and V[Lg[L]["effective"]]["guard"] in ("NONE", "MET")
                             and not any(V[v]["guard"] in ("NONE", "MET") for v in Lg[L]["path"][Lg[L]["path"].index(Lg[L]["effective"]) + 1:]))
                         for L in Lg)
        seen.setdefault(v11 < L2, (verdict, consistent))
        if len(seen) == 2:
            break
    want = ("MET", "MET", "MET", True, True, "PENDING", "PENDING", True, True)
    check("G7 a requires cycle resolves alike in either id order: what a closed version outside the cycle grounds is met, "
          "and the guards agree with the effective versions; a cycle nothing grounds is PENDING "
          "(6d6bb700: v11 MET with L1 effective at l10 in one order, v11 PENDING with L2 effective None in the other)",
          len(seen) == 2 and all(x == (want, True) for x in seen.values()), seen)


def challenge_cases():
    w = World()
    h = w.put("alice", "entity", {"state": "open", "pr": 1}, "pr-head@1")
    h1 = w.put("alice", "entity", {"state": "head", "commit": "c" * 40, "tree": "d" * 40}, "pr-head@1", h,
               guard=B.SCHEMAS[3]["states"]["head"])
    f = {"statement": "P2 x", "severity": "P2", "what": "x", "where": [], "commit": "c" * 40, "tree": "d" * 40, "target": h1}
    thesis = w.put("eve", "challenge", dict(f), "finding@1", refs=[h1])
    counted = w.put("bob", "challenge", dict(f, what="y", statement="P2 y"), "finding@1", refs=[h1])
    outsider = K.Key.from_seed_hex("0a" * 32)
    me, impostor = f"key:{outsider.public}", f"key:{w.keys['eve'].public}"
    w.keys[me], w.keys[impostor] = outsider, outsider
    own = w.put(me, "challenge", dict(f, what="z", statement="P2 z"), "finding@1", refs=[h1])
    forged = w.put(impostor, "challenge", dict(f, what="v", statement="P2 v"), "finding@1", refs=[h1])
    w.keys["key:zz"] = outsider
    shapeless = w.put("key:zz", "challenge", dict(f, what="u", statement="P2 u"), "finding@1", refs=[h1])
    entity = w.put(me, "entity", {"state": "open", "pr": 2}, "pr-head@1")
    accept = w.attest(me, h1)
    rep = w.report()
    check("KN1 a challenge under its own key's name is read with no key bound, and stays a thesis until reproduced",
          me not in w.trust["keys"] and own not in rep["rejected"] and not rep["challenges"][own]["counted"])
    check("KN2 a record under a key's name signed by another key is BAD_SIGNATURE",
          "BAD_SIGNATURE" in rep["rejected"].get(forged, "") and "BAD_SIGNATURE" in rep["rejected"].get(shapeless, ""))
    check("KN3 only a challenge names its actor by its key: an entity or an attest under such a name is BAD_SIGNATURE",
          "BAD_SIGNATURE" in rep["rejected"].get(entity, "") and "BAD_SIGNATURE" in rep["rejected"].get(accept, ""))
    w.attest("carol", own, verdict="reproduces", on=h1)
    w.attest("carol", thesis, verdict="reproduces", on=h1)
    rep = w.report()
    check("KN4 a challenge whose key no trust binds counts once a replayer reproduces it",
          rep["challenges"][own]["counted"] and rep["challenges"][own]["why"] == "reproduced by a replayer")
    check("C1 a stranger's challenge is a thesis until a replayer reproduces it at its target",
          rep["challenges"][thesis]["counted"] and rep["challenges"][thesis]["why"] == "reproduced by a replayer")
    check("C2 a challenge by a role of the target's guard counts", rep["challenges"][counted]["counted"])
    w.attest("bob", h1)
    rep = w.report()
    check("C3 a standing challenge makes reliance CHALLENGED, never the guard verdict",
          rep["versions"][h1]["guard"] == "MET" and rep["lineages"][h]["reliance"] == "CHALLENGED")
    h2 = w.put("alice", "entity", {"state": "head", "commit": "e" * 40, "tree": "f" * 40, "answers": [counted]},
               "pr-head@1", h1, refs=[counted], guard=B.SCHEMAS[3]["states"]["head"])
    w.attest("bob", h2)
    rep = w.report()
    check("C4 an effective successor answers the challenges against its predecessor",
          not rep["challenges"][counted]["stands"] and rep["lineages"][h]["reliance"] == "ELIGIBLE")
    h3 = w.put("alice", "entity", {"state": "head", "commit": "a" * 40, "tree": "b" * 40, "answers": []},
               "pr-head@1", h2, guard=B.SCHEMAS[3]["states"]["head"])
    later = w.put("bob", "challenge", dict(f, target=h3), "finding@1", refs=[h3])
    rep = w.report()
    check("C5 a challenge that stands against a later version still waiting leaves reliance on the effective one",
          rep["challenges"][later]["stands"] and rep["lineages"][h]["effective"] == h2
          and rep["lineages"][h]["reliance"] == "ELIGIBLE", (rep["challenges"][later], rep["lineages"][h]))
    w.attest("bob", h3)
    rep = w.report()
    check("C6 ... and lowers it once that version is effective",
          rep["lineages"][h]["effective"] == h3 and rep["lineages"][h]["reliance"] == "CHALLENGED", rep["lineages"][h])
    first = w.claim()
    against = w.put("alice", "challenge", dict(f, target=first), "finding@1", refs=[first])
    rep = w.report()
    check("C7 nothing effective is PENDING, whatever stands against what waits",
          rep["challenges"][against]["stands"] and rep["lineages"][first]["reliance"] == "PENDING", rep["lineages"].get(first))


def misread_cases():
    """What readers of docs/V3.md took wrongly (experiments/strangers-read) and no assessed store showed: each world is
    a vector too (impl-js/vectors), so another implementation that reads the rule so disagrees (impl_js_test J42)."""
    for quorum, roles, bad in ((1, ["a"], False), (1, ["a", "b"], False), (1, ["a", "c"], True), (1, ["c"], True),
                               (1, [], False), (0, ["c"], False), (0, [], False)):
        w = World()
        w.put("alice", "schema", {"name": "least@1", "fields": {"state": "str"}, "closed": [], "successors": {},
                                  "states": {"in": R.guard(quorum, ["a", "b"], B.ACCEPT)}})
        v = w.put("alice", "entity", {"state": "in"}, "least@1", guard=R.guard(quorum, roles, B.ACCEPT))
        rep = w.report()
        check(f"L18 a guard of roles {roles} for a minimal one of a and b at quorum {quorum} is "
              + ("weaker: a role it does not name" if bad else "not weaker"),
              (v in rep["rejected"]) == bad and (v in rep["versions"]) != bad, rep["rejected"])
    w = World()
    c1 = w.claim()
    c2 = w.claim(lineage=c1, text="y")
    said = {}
    for who, on in (("alice", c1), ("carol", c2), ("carol", c1)):
        x = w.put("eve", "challenge", {"target": c1, "statement": f"{who} {on == c1}"}, refs=[c1])
        w.attest(who, x, verdict="reproduces", on=on)
        said[who, on == c1] = w.report()["challenges"][x]["counted"]
    check("C8 a stranger's challenge counts when a replayer reproduces it on its target: not when another actor says so, "
          "nor when a replayer does so on another version",
          said == {("alice", True): False, ("carol", False): False, ("carol", True): True}, said)
    w = World()
    first = w.attest("bob", "ab" * 32)
    w.heads["eve"] = first
    x = w.attest("eve", "cd" * 32)
    check("K3 a record whose prev names another actor's record is not chained", x in w.report()["chains"]["unanchored"])


def unseen_cases():
    """Rules a small change of an implementation broke with every vector still agreeing (2026-12-23: generated changes of
    impl-js/warrant.mjs): each is a world here, so a vector, and the changes stand in tests/misreadings.py."""
    w = World()
    ref = w.claim()
    types = {"s": "str", "i": "int", "b": "bool", "l": "strs", "r": "ref", "m": "refs", "o": "obj"}
    good = {"s": "", "i": -1, "b": False, "l": ["z", "a", "a"], "r": ref, "m": [ref], "o": [1, None]}
    bad = {"s": 1, "i": True, "b": 0, "l": ["a", 1], "r": ref[:-1], "m": ref}
    w.put("alice", "schema", {"name": "needs@1", "fields": dict(types, state="str"), "states": {"open": None}, "closed": [], "successors": {}})
    w.put("alice", "schema", {"name": "may@1", "fields": dict({k: t + "?" for k, t in types.items()}, state="str"), "states": {"open": None},
                              "closed": [], "successors": {}})
    want, ids = {}, {}
    for schema, full in (("needs@1", good), ("may@1", {})):
        for what, body, ok in ([("good", good, True)] + [(f"{k} null", dict(full, **{k: None}), schema == "may@1" or k == "o") for k in types]
                               + [(f"{k} wrong", dict(full, **{k: v}), False) for k, v in bad.items()]
                               + [(f"{k} missing", {x: v for x, v in good.items() if x != k}, schema == "may@1") for k in types]):
            i = w.put("alice", "entity", dict(body, state="open"), schema, refs=[ref])
            ids[i], want[schema, what] = (schema, what), ok
    rep = w.report()
    got = {k: i in rep["versions"] for i, k in ids.items()}
    check("S13 each field type takes its own values alone; `?` adds null and leaving the member out, and nothing else does", got == want,
          [k for k in want if got[k] != want[k]])

    shape = {"name": "x@1", "fields": {"state": "str", "o": "obj", "l": "strs?"}, "states": {"open": None, "done": R.guard(1, ["a"], B.ACCEPT)},
             "closed": ["done"], "successors": {"done": ["a", "b"]}}
    odd = {"a member too many": {"x": 1}, "a name that is empty": {"name": ""}, "a name of 101 characters": {"name": "n" * 101},
           "the core's own name": {"name": R.MIGRATION}, "a name that is a number": {"name": 1}, "fields a list": {"fields": ["state"]},
           "an unknown type": {"fields": {"state": "str", "o": "obj", "x": "float"}}, "a type that is a number": {"fields": {"state": "str", "o": 1}},
           **{f"no {k}": {k: None} for k in shape},
           "states and no state field": {"fields": {"o": "obj"}}, "a state field that may be null": {"fields": {"state": "str?"}},
           "states a list": {"states": ["open", "done"]}, "a guard that is none": {"states": {"open": None, "done": {"quorum": 1}}},
           "closed unsorted": {"closed": ["open", "done"]}, "closed names no state": {"closed": ["done", "gone"]},
           "successors a list": {"successors": ["done"]}, "successors of no state": {"successors": {"done": ["a"], "gone": ["a"]}},
           "successors unsorted": {"successors": {"done": ["b", "a"]}}, "a role that is empty": {"successors": {"done": [""]}},
           "pinned to no field": {"pinned": "x"}, "pinned to a list": {"pinned": "l"}, "pinned null": {"pinned": None}}
    fine = {"as it is": {}, "a name of 100 characters": {"name": "\U0001F600" * 100}, "states null": {"states": None, "closed": [], "successors": {}},
            "pinned": {"pinned": "o"}, "nothing closes": {"closed": []}}
    got = {}
    for what, change in {**odd, **fine}.items():
        w = World()
        i = w.put("alice", "schema", {k: v for k, v in {**shape, **change}.items() if what != f"no {k}"})
        rep = w.report()
        got[what] = (["SCHEMA_NOT_COUNTED", i] in [p[:2] for p in rep["problems"]], i in rep["schemas"].values())
    check("S14 a schema record whose body departs from a schema body in one place is not counted, and one that only looks odd is",
          got == {**{k: (True, False) for k in odd}, **{k: (False, True) for k in fine}}, got)

    w = World()
    w.roles = dict(w.roles, **{"schema/author": ["alice", "bob"]})
    base = {"name": "mine@1", "fields": {"state": "str"}, "states": {"open": None}, "closed": [], "successors": {}}
    m = w.put("alice", "schema", base)
    b = w.put("bob", "schema", dict(base, closed=["open"]), lineage=m)
    rep = w.report()
    check("S15 a schema is changed by its root's actor alone: another author's successor is not used",
          rep["schemas"]["mine@1"] == m and ["LINEAGE_NOT_AUTHOR", b] in [p[:2] for p in rep["problems"]], rep["problems"])
    m2 = w.put("alice", "schema", dict(base, closed=["open"]), lineage=m)
    check("S16 its actor's own successor is", w.report()["schemas"]["mine@1"] == m2)
    w.put("alice", "schema", dict(base, successors={"open": ["a"]}), lineage=m)
    rep = w.report()
    check("S17 a forked schema lineage is SCHEMA_CONFLICT and counts for nothing",
          "mine@1" not in rep["schemas"] and ["SCHEMA_CONFLICT", m] in [p[:2] for p in rep["problems"]], rep["problems"])

    need = "ab" * 32
    least = R.guard(1, ["a"], {"verdict": "accept", "on": "x"}, [need])
    w = World()
    w.put("alice", "schema", {"name": "least@1", "fields": {"state": "str"}, "closed": [], "successors": {}, "states": {"in": least}})
    got = [w.put("alice", "entity", {"state": "in", }, "least@1", guard=dict(least, **g))
           for g in ({}, {"match": {"verdict": "accept", "on": "x", "more": 1}}, {"requires": sorted([need, "cd" * 32])},
                     {"match": {"verdict": "accept"}}, {"match": {"verdict": "accept", "on": "y"}}, {"requires": []}, {"requires": ["cd" * 32]})]
    rep = w.report()
    check("L19 every match member and every requires of the minimal guard must be there and equal, and more may be",
          [i in rep["versions"] for i in got] == [True] * 3 + [False] * 4, rep["rejected"])

    w = World()
    either = w.put("alice", "entity", {"state": "open", "statement": "x", "serves": []}, "obligation@1",
                   guard=R.guard(1, ["claim/verifier", "replayer"], B.ACCEPT))
    w.attest("carol", either)
    check("G9 one of a guard's roles is enough: an actor who holds the second and not the first meets it",
          w.report()["versions"][either]["accepted_by"] == ["carol"])

    w = World()
    first = w.put("alice", "entity", {"state": "open", "statement": "1", "serves": []}, "obligation@1", at=500)
    same = w.put("alice", "entity", {"state": "open", "statement": "2", "serves": []}, "obligation@1", first, at=500)
    before = w.put("alice", "entity", {"state": "open", "statement": "3", "serves": []}, "obligation@1", same, at=499)
    late = [p[1] for p in w.report()["problems"] if p[0] == "LINEAGE_BACKDATED"]
    check("L20 a version of the same second as the one it succeeds is in order; one dated before it is LINEAGE_BACKDATED", late == [before], late)

    w = World()
    w.put("alice", "schema", {"name": "two@1", "fields": {"state": "str"}, "states": {"open": None, "done": None}, "closed": ["done"], "successors": {}})
    x, y = (w.put("alice", "entity", {"state": "open"}, "two@1", at=n) for n in (300, 301))
    v1 = w.put("alice", "entity", {"state": "done"}, "two@1", guard=R.guard(requires=sorted([x, y])))
    v2 = w.put("alice", "entity", {"state": "open"}, "two@1", v1)
    v = w.put("alice", "entity", {"state": "done"}, "two@1", guard=R.guard(requires=sorted([x, y])))
    u = w.put("alice", "entity", {"state": "done"}, "two@1", guard=R.guard(1, ["replayer"], B.ACCEPT, [x]))
    none = w.report()
    w.put("alice", "entity", {"state": "done"}, "two@1", x)
    one = w.report()
    w.put("alice", "entity", {"state": "done"}, "two@1", y)
    both = w.report()
    check("G10 a closing version waits for every lineage it requires and for its attests, not for one of them",
          [r["versions"][v1]["guard"] for r in (none, one, both)] == ["PENDING", "PENDING", "MET"]
          and [r["versions"][u]["guard"] for r in (none, one, both)] == ["PENDING"] * 3
          and [r["lineages"][v]["effective"] for r in (none, one, both)] == [None, None, v]
          and [r["lineages"][u]["effective"] for r in (none, one, both)] == [None] * 3, [r["versions"][v1] for r in (none, one, both)])
    check("G11 a version met after a later one is effective does not take its place",
          both["lineages"][v1]["effective"] == v2 and both["lineages"][v1]["state"] == "open", both["lineages"][v1])
    z = w.put("alice", "entity", {"state": "open"}, "two@1")
    f = w.put("alice", "entity", {"state": "done"}, "two@1", guard=R.guard(requires=[z]))
    for _ in range(2):
        w.put("alice", "entity", {"state": "open"}, "two@1", f)
    w.put("alice", "entity", {"state": "done"}, "two@1", z)
    rep = w.report()
    check("G12 a requirement met in a forked lineage leaves it with no effective version",
          rep["versions"][f]["guard"] == "MET" and rep["lineages"][f]["effective"] is None and rep["lineages"][f]["reliance"] == "FORK",
          rep["lineages"][f])

    w = World()
    w.lines = []
    w.heads = {}
    zero = w.put("bob", "attest", {"target": "ab" * 32, "verdict": "x"}, refs=["ab" * 32], at=0)
    room = R.BODY_MAX - len(C.canon({"target": "ab" * 32, "verdict": ""}))
    full = w.put("bob", "attest", {"target": "ab" * 32, "verdict": "x" * room}, refs=["ab" * 32])
    try:
        rep = E.assess(Snapshot(w.lines, {}), w.trust, {"warrant": "profile/3", "roles": w.roles, "quorum": {"schema/author": 1}})
    except R.Invalid as e:
        rep = {"rejected": str(e)}
    check("K4 what is at a bound is within it: a record at second 0, a body of 16384 bytes, a quorum of 1",
          not rep["rejected"] and {n[0] for n in rep["graph"]["nodes"]} == {zero, full}, rep["rejected"])

    w = World()
    w.lines = []
    i = w.put("bob", "attest", {"target": "ab" * 32, "verdict": "x"}, refs=["ab" * 32])
    w.put("carol", "attest", {"target": "cd" * 32, "verdict": "x"}, refs=["cd" * 32])
    r = C.loads(w.lines[0].rstrip(b"\n"))["record"]
    copies = sorted(R.line(r, w.keys[a])[1] for a in ("bob", "eve"))          # one record under two signatures: two lines of one id
    one = sorted(copies + w.lines[1:], key=lambda x: (R.rid(C.loads(x.rstrip(b"\n"))["record"]), x))
    turned = [copies[1 - copies.index(x)] if x in copies else x for x in one]
    got = {}
    for what, lines in {"in order": one, "reversed": one[::-1], "copies of one record turned": turned, "a line twice": one + one[-1:],
                        "a line that is none": one + [b"x\n"], "such a line first": [b"x\n"] + one}.items():
        rep = E.assess(Snapshot(lines, {}), w.trust, {"warrant": "profile/3", "roles": w.roles})
        got[what] = (rep["canonical"], rep["basis"]["SIGNED"], i in rep["rejected"])
    check("K5 a store is canonical when its lines stand by id, then by their bytes, each once, with nothing else; any order says the same",
          got == {k: (k == "in order", 2, False) for k in got}, got)

    row = ["ab" * 32, ["11" * 32], []]
    got = {}
    for what, rows in {"whole": [row], "empty": [], "a row of two": [row, row[:2]], "a row that is text": [row, "abc"], "no id": [row, ["x", [], []]],
                       "an object": {"0": row}}.items():
        w = World()
        w.roles["migrator"] = ["carol"]
        blob = C.canon({"map": rows})
        h = __import__("hashlib").sha256(blob).hexdigest()
        w.blobs[h] = blob
        i = w.put("carol", "attest", {"target": h, "verdict": "migrated"}, R.MIGRATION, refs=[h])
        got[what] = ["MIGRATION_MAP", i] in [p[:2] for p in w.report()["problems"]]
    check("M7 a migration map with one row that is no row is no map", got == {k: k not in ("whole", "empty") for k in got}, got)


def store_cases():
    w = World()
    c = w.claim()
    base = w.report()
    shuffled = list(reversed(w.lines)) + [w.lines[0], w.lines[3]]
    rep = E.assess(Snapshot(shuffled, {}), w.trust, {"warrant": "profile/3", "roles": w.roles})
    check("T1 a union merge's order and duplicate lines change nothing but `canonical`",
          rep["lineages"] == base["lineages"] and rep["versions"] == base["versions"] and not rep["canonical"])
    canon = sorted(set(w.lines), key=lambda x: R.rid(C.loads(x.rstrip(b"\n"))["record"]))
    check("T2 distinct lines sorted by id are canonical", Snapshot(canon, {}).canonical)
    check("T3 the snapshot digest ignores line order and duplicates", Snapshot(canon, {}).digest == Snapshot(shuffled, {}).digest)
    import json
    env = json.loads(w.lines[-1])
    env["sig"] = {"key": w.keys["eve"].id, "ed25519": w.keys["eve"].sign(R.SIG_DOMAIN + bytes.fromhex(c))}
    rep = E.assess(Snapshot(w.lines + [C.canon(env) + b"\n"], {}), w.trust, {"warrant": "profile/3", "roles": w.roles})
    check("T4 two lines of one id: authentic if one verifies, listed as a duplicate",
          c in rep["versions"] and c in rep["duplicates"])
    rep = E.assess(Snapshot([b'{"record":1}\n', b"not json\n"] + w.lines, {}), w.trust, {"warrant": "profile/3", "roles": w.roles})
    check("T5 a malformed line is listed, never aborts the read", len(rep["rejected"]) == 2 and c in rep["versions"])
    forged = json.loads(w.lines[-1])
    forged["sig"]["ed25519"] = "00" * 64
    one = E.assess(Snapshot(w.lines[:-1] + [C.canon(forged) + b"\n"], {}), w.trust, {"warrant": "profile/3", "roles": w.roles})
    check("T6 a bad signature rejects the record", c in one["rejected"])
    prof = {"warrant": "profile/3", "roles": w.roles}
    good = Snapshot(w.lines, {})
    first = E.assess(good, w.trust, prof)
    after = E.assess(Snapshot(w.lines[:-1] + [C.canon(forged) + b"\n"], {}, known=good), w.trust, prof)
    owner = one["rejected"] and json.loads(w.lines[-1])["record"]["actor"]
    other = dict(w.trust, keys=dict(w.trust["keys"], **{owner: [w.keys["eve"].public]}))
    moved = E.assess(Snapshot(w.lines, {}, known=good), other, prof)
    check("RD4 a snapshot that goes on with an earlier one's reading assesses as one read anew: the same record under a bad signature is "
          "rejected, and so is a good signature once the trust binds another key", c in first["versions"] and after == one
          and c in moved["rejected"] and moved == E.assess(Snapshot(w.lines, {}), other, prof))
    deep = b'{"record":' + b"[" * 30000 + b"]" * 30000 + b',"sig":null}\n'
    try:
        snap = Snapshot([deep] + w.lines + [w.lines[-1]], {})
        rep = E.assess(snap, w.trust, {"warrant": "profile/3", "roles": w.roles})
        ok = len(rep["rejected"]) == 1 and c in rep["versions"] and not rep["canonical"]
    except RecursionError:
        ok = False
    check("T9 a line nested too deep to parse is listed, never aborts the read (nor the canonical order check)", ok)
    check("T10 an identical duplicate line is counted once", rep["basis"]["SIGNED"] == base["basis"]["SIGNED"]
          and c not in rep["duplicates"], rep["basis"])
    with tempfile.TemporaryDirectory() as d:
        st = Store(d).init()
        (st.blobs / ("ab" * 32)).write_bytes(b"not these bytes")
        try:
            st.snapshot()
            ok = False
        except ValueError as e:
            ok = "not named by their hash" in str(e)
    check("T12 a blob whose bytes do not hash to its name refuses the whole read", ok)
    canon = sorted(set(w.lines), key=lambda x: R.rid(C.loads(x.rstrip(b"\n"))["record"]))
    spaced = Snapshot([b"{  " + canon[0][1:]] + canon[1:], {})
    try:
        odd = Snapshot([b'{"record":1,"sig":null}\n', b'{"record":[{}],"sig":null}\n', b"[]\n"] + canon, {})
        with tempfile.TemporaryDirectory() as d:
            st = Store(d).init()
            st.write_lines([b'{"record":"x","sig":null}\n'] + canon)
            written = st.snapshot()
        ok = not odd.canonical and len(odd.rejected) == 3 and not written.canonical and len(written.rejected) == 1
    except Exception as e:                  # noqa: BLE001 - any escape is the failure
        ok, odd = False, f"{type(e).__name__}: {e}"
    check("T13 `canonical` is false when any line is rejected, wherever it sorts; a line whose record is no object is "
          "rejected, never an exception (6d6bb700: a line with extra white space left `canonical` true)",
          ok and spaced.rejected and not spaced.canonical, (spaced.canonical, odd))
    with tempfile.TemporaryDirectory() as d:
        st = Store(d).init()
        k = w.keys["alice"]
        refs = sorted(f"{n:064x}" for n in range(1100))
        try:
            st.append(R.record("attest", "alice", 5, {"target": refs[0], "verdict": "x"}, refs=refs), k, w.trust)
            ok = False
        except ValueError as e:
            ok = "more than" in str(e)
        check("T14 a writer refuses a record whose line its reader would reject as too long", ok and st.lines() == [])
    chain, prev = World(), None
    for n in range(200):         # each obligation's `done` requires the previous one's lineage
        prev = chain.put("alice", "entity", {"state": "done", "statement": f"o{n}", "serves": []}, "obligation@1",
                         guard=R.guard(1, ["roadmap/acceptor"], {"verdict": "accept"}, [prev] if prev else []))
    try:
        chain.report()
        ok = False
    except R.Invalid as e:
        ok = "require lineages" in str(e)
    except RecursionError:
        ok = False
    check("T11 requires nested beyond the limit refuse the store, never exhaust the stack", ok)
    # Found by the JavaScript port at 7de4413d: LIMITS["depth"] was never checked; the lineage walk stopped at 4096
    # versions, so in a deeper lineage which versions came out LINEAGE_BROKEN depended on how record ids sort.
    deep, cur = World(), None
    OPEN = next(x for x in B.SCHEMAS if x["name"] == "obligation@1")["states"]["open"]
    for n in range(LIMITS["depth"] + 1):     # LIMITS["depth"] links: at the bound
        cur = deep.put("alice", "entity", {"state": "open", "statement": f"v{n}", "serves": []}, "obligation@1", cur, guard=OPEN)
    at_bound = deep.report()
    deep.put("alice", "entity", {"state": "open", "statement": "one more", "serves": []}, "obligation@1", cur, guard=OPEN)
    try:
        deep.report()
        past = "assessed"
    except R.Invalid as e:
        past = str(e)
    except RecursionError:
        past = "RecursionError"
    root = next(L for L in at_bound["lineages"])
    check("T16 a lineage of LIMITS['depth'] links is assessed whole; one link more refuses the store before it is assessed",
          len(at_bound["lineages"]) == 1 and len(at_bound["lineages"][root]["versions"]) == LIMITS["depth"] + 1
          and not any(p[0] == "LINEAGE_BROKEN" for p in at_bound["problems"]) and "links deep" in past,
          (len(at_bound["lineages"]), past))
    with tempfile.TemporaryDirectory() as d:
        st = Store(d).init()
        k = w.keys["alice"]
        a1 = st.append(R.record("schema", "alice", 5, B.SCHEMAS[0]), k, w.trust)
        a2 = st.append(R.record("schema", "alice", 6, B.SCHEMAS[1]), k, w.trust)
        recs = {R.rid(C.loads(x)["record"]): C.loads(x)["record"] for x in st.file.read_bytes().split(b"\n") if x}
        check("T7 append takes prev from the actor's head", recs[a2]["prev"] == a1 and recs[a1]["prev"] is None)
        try:
            st.append(R.record("schema", "alice", 7, B.SCHEMAS[2]), k, w.trust, expect_head=a1)
            ok = False
        except ValueError:
            ok = True
        check("T8 --expect-head is a compare-and-swap", ok)


def chain_cases():
    w = World()
    one = World()
    ids = [one.put("bob", "attest", {"target": f"{n:02x}" * 32, "verdict": "x"}, refs=[f"{n:02x}" * 32], at=500)
           for n in range(6)]
    canon = Snapshot(sorted(one.lines, key=lambda x: R.rid(C.loads(x.rstrip(b"\n"))["record"])), {})     # file order: by id
    check("K2 the head follows the chain through records filed in one second", E.head(canon, one.trust, "bob")["id"] == ids[-1],
          E.head(canon, one.trust, "bob"))
    w.put("bob", "attest", {"target": "ab" * 32, "verdict": "x"}, refs=["ab" * 32])
    w.heads["bob"] = None
    w.put("bob", "attest", {"target": "cd" * 32, "verdict": "y"}, refs=["cd" * 32])
    check("K1 two genesis records of one actor are a chain fork, listed", any(f[0] == "bob" for f in w.report()["chains"]["forks"]))


def migration_cases():
    w = World(roles=None)
    w.roles["migrator"] = ["carol"]
    body = {"state": "unbacked", "id": "SPEC-1-1", "source": "SPEC.md", "section": "1", "text": "x",
            "witnesses": ["a_test"], "mutants": ["M1"]}
    r = R.record("entity", "bob", 50, body, "claim@1")
    mid, line = R.line(r, None)
    w.lines.append(line)
    rep = w.report()
    check("M1 an unsigned record no migration vouches for is rejected", mid in rep["rejected"])
    blob = C.canon({"map": [[mid, ["11" * 32], []]]})
    h = __import__("hashlib").sha256(blob).hexdigest()
    w.blobs[h] = blob
    w.put("carol", "attest", {"target": h, "verdict": "migrated"}, R.MIGRATION, refs=[h])
    rep = w.report()
    check("M2 a migration by a migrator vouches for the records its map lists, basis MIGRATED",
          mid in rep["versions"] and rep["basis"]["MIGRATED"] == 1, rep["rejected"].get(mid))
    rep = w.report(roles={k: v for k, v in w.roles.items() if k != "migrator"})
    check("M3 ... only for a receiver whose profile accepts the migrator", mid in rep["rejected"])
    env = json.loads(line)
    env["sig"] = {"key": w.keys["eve"].id, "ed25519": w.keys["eve"].sign(R.SIG_DOMAIN + bytes.fromhex(mid))}
    for lines in (w.lines + [C.canon(env) + b"\n"], [C.canon(env) + b"\n"] + w.lines):
        rep = E.assess(Snapshot(lines, w.blobs), w.trust, {"warrant": "profile/3", "roles": w.roles})
        check("M4 a bad-signature variant of a vouched record never revokes its basis (Codex #1), in either order",
              mid in rep["versions"] and rep["basis"]["MIGRATED"] == 1, rep["rejected"].get(mid))
    rep = E.assess(Snapshot([C.canon(env) + b"\n"] + w.lines[:-2] + w.lines[-1:], w.blobs), w.trust, {"warrant": "profile/3", "roles": w.roles})
    check("M5 ... and a bad signature alone is still no basis", mid in rep["rejected"])
    big = b'{"map":[[' + b"9" * 5000 + b"]]}"       # JSON, but past CPython's int-digit limit: json.loads raises ValueError
    hb = __import__("hashlib").sha256(big).hexdigest()
    w2 = World(roles=None)
    w2.roles["migrator"] = ["carol"]
    w2.blobs[hb] = big
    m = w2.put("carol", "attest", {"target": hb, "verdict": "migrated"}, R.MIGRATION, refs=[hb])
    try:
        rep, crash = w2.report(), None
    except Exception as e:                       # noqa: BLE001  the case is that no blob makes assess raise
        rep, crash = {}, repr(e)
    check("M6 a migration map blob a JSON reader cannot hold (an integer of 5,000 digits) is MIGRATION_MAP, not a crash of "
          "every receiver's assessment (found by the JavaScript port)",
          crash is None and ["MIGRATION_MAP", m] in [[p[0], p[1]] for p in rep.get("problems", [])], (crash, rep.get("problems")))


def canon_cases():
    """jcs.canon's one-call path (json.dumps over a value it checked first) writes the bytes its token-by-token path
    writes, on a seeded sample of the domain and on the cases where the two could part: a key outside the Basic
    Multilingual Plane beside one in U+E000..U+FFFF (code point order and UTF-16 order disagree there), a lone
    surrogate, an integer past ±(2^53-1), a float, a key that is no string, nesting past MAX_DEPTH."""
    import random

    def tokens(v):
        out, st = [], [("v", v, 0)]
        while st:
            tag, x, d = st.pop()
            if tag == "s":
                out.append(x)
                continue
            if d > C.MAX_DEPTH:
                raise C.NotCanonical("nested too deep")
            t = C._scalar(x)
            if t is not None:
                out.append(t)
            else:
                if isinstance(x, (list, dict)) and d >= C.MAX_DEPTH:
                    raise C.NotCanonical("nested too deep")
                C._push_container(st, x, d)
        return "".join(out).encode("utf-8")

    def both(v):
        def one(f):
            try:
                return f(v)
            except C.NotCanonical:
                return "refused"
            except Exception as e:               # anything else is a crash, which the token path never gives
                return ("crash", type(e).__name__)
        return one(C.canon), one(tokens)

    rng = random.Random(7)
    chars = ["a", "Z", "\u00e9", "\u2028", "\x00", "\x1f", '"', "\\", "\ue000", "\uffff", "\U0001f600", "\U00010000", "/"]

    def text():
        return "".join(rng.choice(chars) for _ in range(rng.randint(0, 4)))

    def value(d=0):
        k = rng.randint(0, 5 if d < 4 else 2)
        return [lambda: rng.randint(-2**53 + 1, 2**53 - 1), text, lambda: rng.choice([True, False, None]),
                lambda: rng.randint(-3, 3), lambda: [value(d + 1) for _ in range(rng.randint(0, 3))],
                lambda: {text(): value(d + 1) for _ in range(rng.randint(0, 4))}][k]()
    sample = [value() for _ in range(3000)]
    deep = 0
    for _ in range(C.MAX_DEPTH + 1):
        deep = [deep]
    empty256, empty257 = [], []
    for _ in range(C.MAX_DEPTH - 1):
        empty256 = [empty256]
    empty257 = [empty256]
    edges = [{"\U00010000": 1, "\ue000": 2, "\uffff": 3, "a": 4}, {"\ue000": {"\U0001f600": [1]}}, "\ud800",
             {"\udc00": 1}, 2**53, -(2**53), 1.0, {1: 2}, (1, 2), deep, empty256, empty257, {"a": empty256},
             [True, 1, "1"], {"": None}]
    objects = {}
    for _ in range(C.MAX_DEPTH):                      # the 257th an object
        objects = {"a": objects}
    edges.append(objects)
    parted = [v for v in sample + edges if both(v)[0] != both(v)[1]]
    check("K40 canon's one-call path writes what its token path writes: 3000 seeded values and each edge (a key outside "
          "the BMP beside U+E000..U+FFFF ones, a lone surrogate as text or key, an integer past 2^53-1, a float, a key "
          "that is no string, a tuple, nesting past MAX_DEPTH) give the same bytes or the same refusal",
          not parted and both(edges[0])[0] == tokens(edges[0]), parted[:3])

    def under(n, f):                                  # `f` asked from `n` frames down
        return under(n - 1, f) if n else f()
    had, deepest = [], empty256
    for left in (450, 200):                           # what the interpreter still allows where it is asked
        try:
            had.append(under(sys.getrecursionlimit() - left, lambda: C.canon(deepest) == tokens(deepest)))
        except RecursionError:
            had.append("stack")
    check("K47 the bytes of a value nested to the limit do not hang on how deep the caller stands (antigravity, reading #519)", had == [True, True], had)


STEP = {"name": "step@1", "fields": {"state": "str", "n": "int"}, "states": {"open": None, "done": None}, "closed": ["done"],
        "successors": {}}


def engine_clause_cases():
    """Clauses of the engine no case held by itself on 2026-12-25: each world parts the engine from one without the clause."""
    def world(**more):
        w = World()
        w.roles.update(more)
        w.put("alice", "schema", STEP)
        return w

    def said(fn, *args):
        try:
            return fn(*args)
        except Exception as e:                   # noqa: BLE001  a crash is no answer: the case fails by it
            return f"crash: {e!r}"

    def step(w, n, state="open", lineage=None, requires=(), **more):
        g = R.guard(0, (), {}, requires) if requires else None
        return w.put("alice", "entity", {"state": state, "n": n}, "step@1", lineage, guard=g, **more)

    early = []
    for n in range(16):                          # sixteen worlds: in about half the ids have the later closure met second
        w = world()
        first, other, still = step(w, n), step(w, 100 + n), step(w, 200 + n)
        one = step(w, n, "done", first)
        step(w, n, "done", one, requires=[other])
        step(w, 100 + n, "done", other)
        user = step(w, 300 + n, "done", requires=[first, still])
        rep = w.report()
        v, lin = rep["versions"][user], rep["lineages"][user]
        if (v["guard"], v["waiting"], lin["effective"], lin["reliance"]) != ("PENDING", [f"requires {still} closed"], None, "PENDING"):
            early.append((n, v, lin))
    check("EC1 a lineage closed twice over counts once for who requires it: what waits for two lineages is not met by one of "
          "them closing, and closing again", not early, early[:2])

    w = world(migrator=["carol"])
    lone, line = R.line(R.record("entity", "bob", 50, {"state": "open", "n": 1}, "step@1"), None)
    w.lines.append(line)
    blob = C.canon({"map": [[lone, [], []]]})
    h = C.digest(blob)
    w.blobs[h] = blob
    w.put("carol", "entity", {"target": h, "verdict": "migrated"}, R.MIGRATION, refs=[h])
    w.put("carol", "challenge", {"target": h, "verdict": "migrated"}, R.MIGRATION, refs=[h])
    w.put("carol", "attest", {"target": h, "verdict": "accept"}, refs=[h])
    before = w.report()
    rows = [said(E._map_rows, {"map": [x]}) for x in (7, None, {"0": lone, "1": [], "2": []})]
    w.put("carol", "attest", {"target": h, "verdict": "migrated"}, R.MIGRATION, refs=[h])
    check("EC2 only a migration's own attest vouches for unsigned records: no entity or challenge under its name, and no plain "
          "attest on the map; and a map with a row that is no list is no map", lone in before["rejected"]
          and lone in w.report()["versions"] and rows == [None] * 3, (before["rejected"].get(lone), rows))

    w = World()
    two = {"warrant": "profile/3", "roles": dict(w.roles, **{"schema/author": ["alice", "bob"]}), "quorum": {"schema/author": 2}}
    mine = w.put("alice", "schema", STEP)
    assess = lambda: E.assess(Snapshot(w.lines, {}), w.trust, two)["schemas"]
    w.attest("bob", mine, verdict="reject")
    refused = assess()
    w.attest("bob", mine)
    check("EC3 a schema's quorum is made up of acceptances: a schema author who refused it does not stand behind it",
          (refused, list(assess())) == ({}, ["step@1"]), refused)

    w = world()
    w.put("alice", "schema", dict(STEP, name="note@1", states=None, closed=[]))
    note = w.put("alice", "entity", {"state": "open", "n": 1}, "note@1")
    w.roles["challenger"] = ["eve"]
    away = w.put("eve", "challenge", {"target": "ab" * 32, "statement": "x"}, refs=["ab" * 32])
    root = step(w, 1)
    here = w.put("eve", "challenge", {"target": root, "statement": "x"}, refs=[root])
    for verdict in ("accept", "reproduces"):
        w.attest("carol", here, verdict=verdict, on=root)
    rep = said(w.report)
    check("EC4 an entity under a schema without states is INVALID, no crash; a counted challenge of a record not in the view "
          "stands against nothing; and a challenge's replays are its replays, no other word of a replayer",
          isinstance(rep, dict) and rep["rejected"].get(note, "").startswith("INVALID: state") and rep["challenges"][away]["counted"]
          and not rep["challenges"][away]["stands"] and rep["challenges"][here]["replays"] == [[root, "reproduces", "carol"]],
          rep if isinstance(rep, str) else (rep["rejected"].get(note), rep["challenges"][away], rep["challenges"][here]))

    w = world()
    good = step(w, 1)
    back = step(w, 2, at=5)                      # chained to `good` and dated before it
    rep, at = w.report(), E.head(Snapshot(w.lines, {}), w.trust, "alice")
    check("EC5 a record dated before the one it follows is unanchored, and no head to go on from",
          at["id"] != back and rep["chains"]["unanchored"] == [back] and good in rep["versions"], (at, rep["chains"]["unanchored"]))

    w = world()
    chain = [step(w, 0)]
    for n in range(1, 12):
        chain.append(step(w, n, lineage=chain[-1], at=300 - n))
    told = [p[1] for p in w.report()["problems"] if p[0] == "LINEAGE_BACKDATED"]
    check("EC6 what is wrong with a version is said once, wherever its id sorts among its lineage's",
          sorted(told) == sorted(chain[2:]), (len(told), len(chain)))

    keys, roles = World().trust["keys"], World().roles
    trusts = [[], dict(keys, alice=keys["alice"] * 2), dict(keys, alice="ab" * 32), dict(keys, alice=["AB" * 32]), {"": keys["alice"]}]
    parts = [{"roles": []}, {"roles": dict(roles, x=["b", "a"])}, {"roles": dict(roles, x="bob")}, {"roles": dict(roles, x=[""])},
             {"roles": {1: ["bob"]}}, *({"quorum": q} for q in ([], {"r": 0}, {"r": True}, {"r": "1"}))]
    told = [said(E.trust_problem, {"warrant": "trust/3", "keys": k}) for k in trusts] \
        + [said(E.profile_problem, dict({"warrant": "profile/3", "roles": roles}, **x)) for x in parts]
    fine = [E.trust_problem({"warrant": "trust/3", "keys": keys}), E.profile_problem({"warrant": "profile/3", "roles": roles, "quorum": {"r": 1}})]
    check("EC7 each part of a trust and of a profile has its shape or the whole is refused: an actor's name, its sorted keys, a "
          "role's sorted actors, a quorum of at least 1", all(x and not x.startswith("crash") for x in told) and fine == [None, None], told)


def store_clause_cases():
    """Clauses of the store's reader and writer no case held by itself on 2026-12-25."""
    from warrant import store as ST
    key = K.Key.from_seed_hex("01" * 32)

    def line_of(size):
        """A signed record's line of exactly `size` bytes: references fill it, the schema's name the rest."""
        make = lambda refs, name: R.line(R.record("entity", "alice", 5, {"x": 1}, name, refs=refs), key)[1]
        n = (size - len(make([], "s"))) // 67
        refs = [f"{i:064x}" for i in range(n)]
        return make(refs, "s" * (1 + size - len(make(refs, "s"))))
    at, past = line_of(R.LINE_MAX), line_of(R.LINE_MAX + 1)
    got = Snapshot([at, past], {})
    check("SR1 a line of the longest length is read, one byte more is refused by its length",
          (len(at), len(past)) == (R.LINE_MAX, R.LINE_MAX + 1) and len(got.lines) == 1
          and list(got.rejected.values()) == [f"line: line longer than {R.LINE_MAX} bytes"], list(got.rejected.values()))

    env = json.loads(R.line(R.record("entity", "alice", 5, {"x": 1}, "thing@1"), key)[1])
    sig = env["sig"]
    odd = [[], 7, None, "x", ["record", "sig"], {"record": env["record"]}, dict(env, more=1), dict(env, sig=7), dict(env, sig=[]), dict(env, sig={}),
           dict(env, sig=dict(sig, more=1)), dict(env, sig={"key": sig["key"]}), dict(env, sig=dict(sig, key="x")), dict(env, sig=dict(sig, key=7)),
           dict(env, sig=dict(sig, ed25519="x")), dict(env, sig=dict(sig, ed25519=None))]
    read = Snapshot([C.canon(x) + b"\n" for x in odd], {})
    why = set(read.rejected.values())
    check("SR2 a line is {record, sig} and its sig null or {key, ed25519}, each of its shape: sixteen others are refused for that, and stop no reader",
          len(read.rejected) == len(odd) and not read.lines
          and why == {"line: a line is {record, sig}", "line: sig is null, {key, ed25519} or {key, dsse}"}, why)

    w = World()
    snap = Snapshot(w.lines, {})
    lines = snap.raw
    ids = lambda s: [R.rid(C.loads(x.rstrip(b"\n"))["record"]) for x in s.raw]
    ordered = Snapshot(sorted(lines, key=lambda x: R.rid(C.loads(x.rstrip(b"\n"))["record"]), reverse=True), {}, sort=True)
    check("SR3 lines read as a union of stores are put in order, and then are canonical", ids(ordered) == sorted(ids(snap)) and ordered.canonical)

    keep, size = dict(LIMITS), sum(map(len, lines))

    def fits(records, size, blobs):
        LIMITS.update(records=records, bytes=size)
        try:
            return len(Snapshot(lines, blobs).lines) == len(lines)
        except ST.Refused:
            return False
        finally:
            LIMITS.update(keep)
    n = len(lines)
    held = [fits(*x) for x in ((n, size, {}), (n - 1, size, {}), (n, size - 1, {}), (n, size + 3, {"h": b"abc"}), (n, size + 2, {"h": b"abc"}))]
    check("SR4 a store at its limits is read, and one record or one byte more is refused, its blobs' bytes among them",
          held == [True, False, False, True, False] and LIMITS == keep, held)

    trust, prof = w.trust, {"warrant": "profile/3", "roles": w.roles}
    other = Snapshot(lines, {}, known=snap)
    other.own = {"x"}
    one, two = snap.reading.view(snap, trust, prof), snap.reading.view(other, trust, prof)
    check("SR5 one assessment serves two reads of the same bytes, and each has the snapshot it asked for: which records are a store's "
          "own is the read's", one.snap is snap and two.snap is other and one.recs is two.recs)

    with tempfile.TemporaryDirectory() as d:
        base = Path(d) / "base"
        (base / "in").mkdir(parents=True)
        (Path(d) / "base2").mkdir()

        def lies(p):
            try:
                return ST.confined(p, base) == str(p.resolve())
            except ST.Refused:
                return False
        where = [lies(p) for p in (base, base / "in", Path(d) / "base2", Path(d), base / ".." / "base2")]
        check("SR6 a path is in a directory when it is that directory or under it, and not when its name only begins alike",
              where == [True, True, False, False, False], where)

        st = Store(Path(d) / "st").init()
        rec = lambda at, n: R.record("entity", "alice", at, {"x": n}, "thing@1")

        def put(r, **more):
            i = st.append(r, key, w.trust, **more)
            return st.snapshot().lines[i][0]["record"]["at"]
        dated = [put(rec(50, 1)), put(rec(50, 2)), put(rec(40, 3), no_earlier=True), put(rec(60, 4), no_earlier=True)]
        before = st.lines()
        try:
            put(rec(70, 5), admit=lambda snap, chained: ["not this one"])
            told = None
        except ST.Inadmissible as e:
            told = e.why
        check("SR7 with `no_earlier` a record dated before the head is dated as the head, a later one keeps its date; and what the "
              "caller's admission refuses is not written", dated == [50, 50, 50, 60] and told == ["not this one"] and st.lines() == before,
              (dated, told))


def pin_clause_cases():
    """The comparison of an acceptance's files with a tree (warrant/pins.py), clause by clause."""
    import subprocess
    from warrant import pins as P

    def said(fn, *args, **more):
        try:
            return fn(*args, **more)
        except Exception as e:                   # noqa: BLE001  a crash is no answer: the case fails by it
            return f"crash: {e!r}"
    x, y, h = "a" * 40, "b" * 40, "c" * 64
    tree = {"kept": x, "other": y}
    truth = {("kept", x): True, ("kept", y): False, ("gone", x): True, ("gone", "d" * 40): False}
    got = {k: P.fresh(tree, *k) for k in truth}
    rows = P.compare(".", x, {"kept": x, "gone": x, "other": x, "lost": "d" * 40}, tree, P.paths_of(tree), since=False)
    want = [("MOVED", "gone", "now at kept"), ("UNCHANGED", "kept", ""), ("GONE", "lost", ""), ("CHANGED", "other", "")]
    check("PC1 a file is fresh with its bytes at its path, or its path gone and its bytes elsewhere; other bytes at the path are a "
          "change, wherever the old ones are", got == truth and rows == want, (got, rows))
    words = {("UNCHANGED",): "UNCHANGED", ("UNCHANGED", "MOVED"): "UNCHANGED", ("UNKNOWN",): "UNKNOWN", ("MOVED", "GONE"): "CHANGED",
             ("UNCHANGED", "UNKNOWN"): "CHANGED"}
    told = {k: P.verdict([(v, "", "") for v in k]) for k in words}
    check("PC2 an acceptance is UNCHANGED when every file is fresh, a moved one beside a kept one too", told == words, told)
    whole = C.canon({"f": x})
    asked = [({"f": x}, None), (h, {h: whole}), (h, None), (h, {}), (h, {"e" * 64: whole}), (h, {h: b"[1]"}), (h, {h: b"\xff"}), (h, {h: b"{"}), ("name", {"name": whole}), (7, {7: whole})]
    files = [said(P.resolve_files, f, b) for f, b in asked]
    odd = [None, {}, h, [x], 7, {"f": 7}, {"f": x, "g": None}]
    check("PC3 files named by a blob are read from it only by a full id, where the blob is held and holds a map; what is no "
          "{path: blob} is said not to be one", files == [{"f": x}, {"f": x}, *[h] * 6, "name", 7]
          and [said(P.unreadable, f) for f in odd] == ["the acceptance names no files"] * 2 + ["the acceptance's files are not {path: blob}"] * 5
          and P.unreadable({"f": x}) is None, files)

    with tempfile.TemporaryDirectory() as d:
        def git(*a):
            return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *a],
                                  capture_output=True, text=True, check=True).stdout.strip()
        git("init", "-q")
        commits = []
        for text in ("one", "two", "one", "three", "four"):
            (Path(d) / "f").write_text(text)
            git("add", "f")
            git("commit", "-qm", text)
            commits.append(git("rev-parse", "HEAD"))
        blob = P.blobs(d, commits[0])["f"]
        since = [P.first_change(d, commits[0], "f", blob), P.first_change(d, commits[0], "f", "no object"),
                 P.first_change(d, commits[0], "f", blob, head=commits[2]), P.first_change(d, "e" * 40, "f", blob)]
        real, called = P.git, []
        P.git = lambda *a, **k: called.append(a) or real(*a, **k)
        try:
            for c in ("HEAD", commits[0][:12], "--all", None, ["x"]):
                since.append(said(P.first_change, d, c, "f", blob))
        finally:
            P.git = real
        check("PC4 a file changed at the first commit after the last one that held its bytes; bytes that are no object's id, a "
              "commit not here: no crash; and what is no full commit id never reaches Git",
              since == [commits[3], commits[1], None, None] + [None] * 5 and called == [], (since, commits, called))


def strict_reader_cases():
    """The strict reader's own edges, each with the reason its author is told, and the two ends of canon's bounds."""
    def told(raw):
        try:
            return C.loads(raw)
        except C.NotCanonical as e:
            return str(e)
        except Exception as e:                   # noqa: BLE001  a crash is no refusal
            return ("crash", type(e).__name__)
    n, top = C.MAX_DEPTH, 2**53 - 1
    wide, quoted, after_quote = b"[" + b",".join([b"[]"] * 5 * n) + b"]", b'"' + b"[" * 5 * n + b'"', b'"\\"' + b"[" * 5 * n + b'"'
    full = b"[" + b"[]," * 5 * n + b"[" * (n - 1) + b"]" * (n - 1) + b"]"            # as deep as the line above, with brackets enough to be counted
    split = b'["\\\\",' + b",".join([b"[]"] * 5 * n) + b"]"
    refused = {b'{"a":1,"a":1}': 'duplicate member "a"', '"a"'.encode("utf-16-le"): "not JSON: JSONDecodeError",
               b"\xef\xbb\xbf1": "not JSON: JSONDecodeError", b"1.5": "floats are not admitted", b"NaN": "not JSON: NaN",
               b'"\xff"': "not JSON: UnicodeDecodeError", b"": "not JSON: JSONDecodeError", b" 1": "bytes are not canonical",
               b'"\\ud800"': "lone surrogate", str(top + 1).encode(): "integer outside ±(2^53-1)",
               str(-top - 1).encode(): "integer outside ±(2^53-1)", b"[" * (n + 2) + b"]" * (n + 2): "nested too deep",
               b"[" * (n + 1) + b"]" * (n + 1): "nested too deep", b"{\"a\":" * n + b"{}" + b"}" * n: "nested too deep",
               b"[" * 5 * n + b"]" * 5 * n: "nested too deep", b"[" * 5 * n + b"1.5" + b"]" * 5 * n: "nested too deep", "1": "bytes expected"}
    got = {k: told(k) for k in refused}
    check("K43 the strict reader refuses each of seventeen inputs outside the encoding and says which rule it breaks; "
          "257 arrays or objects inside one another are refused though the innermost is empty (it admitted them)",
          got == refused, {k: v for k, v in got.items() if v != refused[k]})
    admitted = [str(top).encode(), str(-top).encode(), b"[" * n + b"]" * n, b"[" * (n - 1) + b"1" + b"]" * (n - 1), full, wide, quoted, after_quote, split,
                "\"\u00e9\"".encode(), b'{"":null}',
                ('{"\U00010000":[%d,%d]}' % (top, -top)).encode()]     # a key outside the BMP: the token path's own bounds
    lost = [x[:20] for x in admitted if told(x) != json.loads(x)]
    check("K44 the strict reader admits what lies on its bounds: the two widest integers, the deepest nesting, and thousands "
          "of brackets that nest nothing (in a string, past an escaped quote or backslash, side by side)",
          not lost and [C.canon(json.loads(x)) for x in admitted] == admitted, lost)


def weak_key_cases():
    """A public key of small order signs anything: with S = 0 and R of small order a signature nobody made verifies for one
    message in at most eight. OpenSSL admits them, so the refusal is ours alone."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    p, high = (1 << 255) - 19, 1 << 255
    points = {0, 1, p - 1, p, p + 1, int.from_bytes(bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"), "little"),
              int.from_bytes(bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05"), "little")}
    small = [(y | s).to_bytes(32, "little") for y in sorted(points) for s in (0, high)]

    def forged(key):
        for m in range(64):
            for r in small:
                sig, msg = r + bytes(32), b"message %d" % m
                try:
                    Ed25519PublicKey.from_public_bytes(key).verify(sig, msg)
                    return sig.hex(), msg
                except Exception:                # noqa: BLE001  this one is no forgery: the next
                    pass
        return None
    made = {k.hex(): forged(k) for k in small}
    check("K45 no signature counts under a public key of small order, in any of its fourteen encodings: under each the library "
          "alone admits a signature nobody made", len(made) == 14 and all(made.values())
          and not any(K.verify(k, *f) for k, f in made.items()), {k: bool(f) for k, f in made.items()})
    r = R.record("entity", "alice", 5, {"x": 1}, "thing@1")
    one, other = K.Key.from_seed_hex("11" * 32), K.Key.from_seed_hex("22" * 32)
    i, raw = R.line(r, one)
    sig = json.loads(raw)["sig"]
    pub = "ab" * 32
    names = [R.named_key({"kind": k, "actor": a}) for k, a in
             (("challenge", "key:" + pub), ("challenge", "yek:" + pub), ("entity", "key:" + pub))]
    check("K46 a signature names the key that made it: under another key's id it is none; and only `key:` before a challenge's "
          "actor names a key", R.verifies(r, i, sig, one.public) and not R.verifies(r, i, dict(sig, key=other.id), one.public)
          and names == [pub, None, None], names)


def record_shape_cases():
    """Every sentence of a record's shape (docs/V3.md §2), broken one at a time on a record that is well-formed."""
    H, Q = "a" * 64, "b" * 64
    good = {"entity": R.record("entity", "alice", 5, {"x": 1}, "thing@1", lineage=H, refs=[H], guard=R.guard(1, ["r"], {}, [H]), prev=Q),
            "schema": R.record("schema", "alice", 5, {"name": "thing@1"}),
            "attest": R.record("attest", "bob", 5, {"target": H}, refs=[H]),
            "challenge": R.record("challenge", "bob", 5, {"target": H}, refs=[H])}
    guards = [dict(good["entity"]["guard"], **x) for x in (
        {"quorum": -1}, {"quorum": True}, {"quorum": "1"}, {"roles": ["b", "a"]}, {"roles": ["a", "a"]}, {"roles": [7]}, {"roles": "a"},
        {"match": []}, {"match": None}, {"requires": [Q, H]}, {"requires": ["x"]}, {"requires": None}, {"more": 1})] + [
        {k: v for k, v in good["entity"]["guard"].items() if k != "match"}, [], "g", 0]
    bad = [("entity", {"guard": g}) for g in guards]
    bad += [("entity", x) for x in ({"warrant": 3}, {"kind": "note"}, {"actor": ""}, {"at": -1}, {"at": True}, {"at": 1.0}, {"prev": "x"},
                                    {"lineage": 7}, {"refs": [Q, H]}, {"refs": [H, H]}, {"refs": {}}, {"body": []}, {"more": 1},
                                    {"body": {"x": "y" * R.BODY_MAX}}, {"schema": None}, {"schema": ""}, {"schema": "s" * 101}, {"schema": 7})]
    bad += [("schema", {"schema": "thing@1"}), ("schema", {"schema": ""})]
    for kind in ("attest", "challenge"):
        bad += [(kind, x) for x in ({"body": {}}, {"body": {"target": None}}, {"body": {"target": "x"}, "refs": []}, {"refs": []},
                                    {"body": {"target": Q}}, {"lineage": H}, {"guard": R.guard()})]

    def refused(r):
        try:
            R.check(r)
        except R.Invalid:
            return True
        except Exception:                                # an error that is not the shape's own is no refusal
            return False
        return False
    admitted = [(kind, x) for kind, x in bad if not refused({**good[kind], **x})]
    check("RS1 a record is refused for each sentence of its shape alone: a guard's quorum, roles, match and requires; a schema "
          "record that names a schema, an entity that names none; an attest or challenge whose target is no id or not in "
          "refs, or that has a lineage or a guard", not any(refused(r) for r in good.values()) and not admitted, admitted)
    k = K.Key.from_seed_hex("07" * 32)
    sig = k.sign(b"m")
    odd = [(None, sig), (7, sig), ("x" * 64, sig), (k.public[:-2], sig), (k.public.upper(), sig), (k.public, None), (k.public, 7),
           (k.public, "x" * 128), (k.public, sig[:-2]), (k.public, sig + "00"), (k.public + "\n", sig)]

    def verdict(p, s):
        try:
            return K.verify(p, s, b"m")
        except Exception as e:
            return repr(e)
    said = [verdict(*x) for x in odd]
    check("RS2 a key or a signature of another shape verifies nothing, and is no error: hex of another length or case, another "
          "kind of value, a newline after it", K.verify(k.public, sig, b"m") is True and said == [False] * len(odd), said)


def graph_cases():
    """What a report's readers say of an actor and of a version (warrant.graph), each rule with the neighbour it excludes."""
    from warrant import graph as G
    w = World()
    met, waits = w.claim(), w.claim(text="y")
    w.attest("bob", met)
    front = lambda actor: G.frontier(w.report(), {"roles": w.roles}, actor)
    check("GR1 an actor's `pending` are its own versions that still wait: one whose guard is met, or another's, is not there",
          front("alice")["pending"] == [waits] and front("carol")["pending"] == []
          and [x["version"] for x in front("bob")["attest"]] == [waits], (front("alice"), front("bob")))

    def asks(whom, text, actor="alice", lineage=None):
        """An entity version of `actor`'s that asks `whom` for something."""
        return w.put(actor, "entity", {"state": "open", "statement": text, "serves": [], "opened": {"for": whom}}, "obligation@1", lineage)
    hers, theirs, own, forked = asks("bob", "p"), asks("carol", "q"), asks("bob", "r", "bob"), asks("bob", "s")
    sides = [asks("bob", x, lineage=forked) for x in ("s1", "s2")]
    said = {i: w.attest("bob", i, verdict="decline", reason="no key") for i in (hers, theirs, waits, own, forked, *sides)}
    w.put("bob", "entity", {"state": "open", "statement": "what rests on it", "serves": []}, "obligation@1", refs=[hers])      # citing it after is no answer to it
    recs = {R.rid(json.loads(x)["record"]): json.loads(x)["record"] for x in w.lines}
    rep = dict(w.report(), _recs=recs)
    try:
        declined = G.frontier(rep, {"roles": w.roles}, "bob")["declined"]
    except KeyError as e:
        declined = [{"version": repr(e), "decline": None, "reason": None}]
    check("GR2 `declined` lists what was asked of the actor and it answered with a decline; a decline of what was asked of "
          "another, of nobody or of itself, or in a lineage with two latest versions, answers no ask", [(x["version"], x["decline"], x["reason"]) for x in declined] == [(hers, said[hers], "no key")],
          declined)
    named = {"target": met, "verdict": "accept", "seen": {"root": "r", "challenges": []}}
    bare = G.with_seen(rep, {"target": met, "verdict": "accept"})
    check("GR3 an acceptance that names what it saw keeps its own word; one that does not gets the report's",
          G.with_seen(rep, named) == named and bare["seen"] == G.seen_of(rep, met) != named["seen"], bare)
    ops = {"warrant": "operators/1", "actors": {"alice": {"operator": "o1"}, "bob": {"operator": "o2"}}}
    nobody, known = G.behind_text(G.behind(rep, hers, ops)), G.behind_text(G.behind(rep, met, ops))
    check("GR4 a version nobody accepted is said to be accepted by nobody", nobody == ([], ["accepted by nobody"])
          and known[0] == ["accepted by 1 actor(s) of 1 operator(s) (o2)"], (nobody, known))
    net = {"a": "bc", "b": "d", "c": "d", "d": "ae", "e": "", "f": "a"}

    def walk(roots, limit):
        left = iter(range(50))                           # a walk that goes round a cycle ends as a failure, not never
        try:
            return G.bounded_depth(roots, lambda x: net[x] if next(left, None) is not None else net[None], limit)
        except KeyError:
            return {}, None
    check("GR5 a bounded walk gives each node its shortest distance, once, over diamonds and cycles, and says when the limit "
          "left a node out, a root too", walk("a", 9) == ({"a": 0, "b": 1, "c": 1, "d": 2, "e": 3}, True)
          and walk("a", 3) == ({"a": 0, "b": 1, "c": 1}, False) and walk("e", 1) == ({"e": 0}, True)
          and walk("fe", 1) == ({"e": 0}, False) and walk("ef", 2)[1] is False, [walk("a", 9), walk("a", 3), walk("fe", 1), walk("ef", 2)])

    # a store's name: the rules genesis, signed by a key its own body binds to its author
    rules = {"name": G.RULES, "fields": {"warrant": "str", "repository": "str", "trust": "obj", "profile": "obj", "state": "str"},
             "states": {"in force": None}, "closed": [], "successors": {"in force": ["pr/acceptor"]}}     # its own: core_test rests on no gate (CF6)

    def named_by(keys, sig=True):
        """The identity of a store whose one rules@1 genesis binds `keys`; `sig` False: held with no signature."""
        x = World()
        x.put("alice", "schema", rules)
        body = {"warrant": "repository/3", "repository": "r", "trust": {"warrant": "trust/3", "keys": keys},
                "profile": {"warrant": "profile/3", "roles": x.roles}, "state": "in force"}
        i = x.put("bob", "entity", body, G.RULES)
        rep = x.report()
        lines = x.lines if sig else [*x.lines[:-1], R.line(json.loads(x.lines[-1])["record"])[1]]
        try:
            return G.identity(rep, Snapshot(lines, {}))["identity"] == i
        except Exception as e:
            return repr(e)
    bob = w.trust["keys"]["bob"]
    odd = [named_by(k) for k in ({}, {"bob": None}, {"bob": bob[0]}, {"bob": []}, {"bob": [7]}, {"bob": w.trust["keys"]["eve"]}, [], None)]
    check("GR6 a store is named by its rules genesis only where a key its own body binds to its author signed it: bound to "
          "nobody, to another's key, to what is no list of keys, or unsigned, it names none, and none of these is an error",
          named_by({"bob": bob}) is True and odd == [False] * 8 and named_by({"bob": bob}, sig=False) is False, odd)

    def tried(fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except Exception as e:
            return repr(e)
    saw = [{"root": "r", "challenges": []}, {"root": 7, "challenges": []}, {"challenges": []}, {"root": "r", "challenges": [7]},
           {"root": "r", "challenges": "c"}, ["root", "challenges"], None]
    seen = [tried(G.horizon, rep, "a", {"a": {"body": {"target": met, "seen": x}}}) for x in saw]
    against = w.put("eve", "challenge", {"target": met, "statement": "no"}, refs=[met])
    later = w.report()
    shown = [G.around(later, i)["node"].get("challenge") for i in (against, met)]
    check("GR7 an acceptance whose `seen` has another shape names no horizon, nor does one this report does not hold; a report "
          "read without its records names no author who stood; a record "
          "shown by itself says what became of it as a challenge", seen == [{"root": "r", "unseen": []}] + [None] * 6
          and tried(G.horizon, rep, "f" * 64) is None and tried(G.stood, later, met) == {} and shown == [later["challenges"].get(against, 0), None], (seen, shown))
    key = w.trust["keys"]["bob"]
    shapes = [["warrant", "actors"], {"warrant": "operators/1", "actors": ["bob"]}, {"warrant": "operators/1", "actors": None}, None, 7]
    problems = [tried(G.operators_problem, x) for x in shapes]
    kept = {"warrant": "operators/1", "actors": {"bob": {"operator": "o2", "keys": key}}}
    unheld, held = (tried(G.behind, rep, met, kept, k) for k in (None, {"bob": key}))
    alone = tried(G.behind_text, G.behind(rep, met, {"warrant": "operators/1", "actors": {}}))
    check("GR8 an operators file of another shape is refused by the word for it, and one that names nobody leaves an "
          "acceptance unnamed: neither is an error, nor is a reader who holds no keys", G.operators_problem(ops) is None
          and all(isinstance(x, str) and x.startswith("operators is {") for x in problems)
          and [x["accepted"]["unnamed"] if isinstance(x, dict) else x for x in (unheld, held)] == [["bob"], []]
          and alone[0] == [] and len(alone[1]) == 1 and "names no operator for it" in alone[1][0], (problems, unheld, held, alone))

    stand = {"kind": "attest", "actor": "alice", "body": {"target": "v", "verdict": "stand", "answers": "c", "reason": "w"}}
    of = lambda **kw: dict(stand, body=dict(stand["body"], **kw))                                             # noqa: E731
    others = [dict(stand, kind="challenge"), dict(stand, actor="bob"), of(target="u"), of(verdict="accept"), of(answers=["c"]),
              of(answers=None), of(reason=["w"]), of(reason=None), of(reason=" ")]
    stood = [tried(G.stood, rep, "v", {"v": {"kind": "entity", "actor": "alice", "body": {}}, "a": x}) for x in (stand, *others)]
    room = R.BODY_MAX - len(C.canon(dict(bare, note="")))
    full, over = (G.with_seen(rep, {"target": met, "verdict": "accept", "note": "n" * n}) for n in (room, room + 1))
    check("GR10 an author stands by an attest of its own on that version, that names the challenge and gives a reason: anything "
          "less answers none; an acceptance names what it saw up to the last byte a body may have, and not past it",
          stood == [{"c": ("a", "w")}] + [{}] * 9 and full.get("seen") == bare["seen"] and "seen" not in over, stood)

    x = World()
    body = {"warrant": "repository/3", "repository": "r", "trust": {"warrant": "trust/3", "keys": {"bob": bob}},
            "profile": {"warrant": "profile/3", "roles": x.roles}, "state": "in force"}
    first = x.put("bob", "entity", body, G.RULES)
    served = {k: v for k, v in body.items() if k != "state"}
    beside = [("entity", dict(body, state="proposed"), G.RULES), ("entity", body, "notes@1"), ("attest", dict(body, target=first), G.RULES),
              ("entity", [body], G.RULES)]

    def led(extra=()):
        """What the store's rules lead to with one more record of bob's beside the genesis."""
        snap = Snapshot(x.lines, {})
        for kind, b, schema in extra:
            i, line = R.line(dict(json.loads(x.lines[-1])["record"], kind=kind, body=b, schema=schema), x.keys["bob"])
            snap.lines[i] = [json.loads(line)]
        got = tried(G.rules, snap, served)
        return (got["state"], got["identity"] == first) if isinstance(got, dict) else got
    twin = led([("entity", dict(body, repository="s"), G.RULES)])
    said = [led([b]) for b in beside]
    check("GR9 the publisher's rules are its rules@1 entities in force: a draft of them, a record of another schema or kind, and "
          "one whose body is no object stand beside them and change nothing, where a second genesis does",
          led() == ("CURRENT", True) and twin == ("TWO", False) and said == [("CURRENT", True)] * 4, (led(), twin, said))


def hand_made_report_cases():
    """The readers of warrant.graph over a report written by hand: each row differs from one that is listed in one thing."""
    from warrant import graph as G

    def tried(fn, *args):
        try:
            return fn(*args)
        except Exception as e:                                                                    # noqa: BLE001
            return f"{type(e).__name__}: {e}"

    def report(kinds, edges, **more):
        """`kinds`: {id: (kind, actor)}; each entity is the one version of a lineage of its own."""
        rows = {i: (k, who) for i, (k, who) in kinds.items()}
        return dict({"graph": {"nodes": [[i, k, "t@1", who, 1, None] for i, (k, who) in rows.items()], "edges": edges},
                     "lineages": {i: {"leaf": i, "schema": "t@1", "actor": who, "reliance": "PENDING", "versions": [i]}
                                  for i, (k, who) in rows.items() if k == "entity"},
                     "versions": {}, "challenges": {}}, **more)

    waits = {"guard": "PENDING", "short": True, "open": [], "roles": ["r"], "waiting": "r"}
    rep = report({i: ("entity", "you") for i in ("due", "seen", "cited", "open", "full", "theirs", "acted", "held", "backed", "s", "sb", "sa")}
                 | {"mine": ("entity", "me"), "so": ("entity", "me"), "a1": ("attest", "you"), "a2": ("attest", "me"), "a3": ("challenge", "me")},
                 [["a1", "attest", "seen"], ["mine", "ref", "cited"], ["a2", "attest", "acted"], ["a3", "challenge", "sa"]])
    rep["versions"] = {i: waits for i in ("due", "seen", "cited", "acted")} | {
        "open": dict(waits, open=["x"]), "full": dict(waits, short=False), "theirs": dict(waits, roles=["other"])}
    rep["lineages"]["held"].update(reliance="CHALLENGED")
    rep["schemas_pending"] = {i: {"name": i, "backed_by": ["me"] if i == "sb" else []} for i in ("s", "sb", "sa", "so")}
    roles = {"r": ["me"], "other": ["you"], "schema/author": ["me"]}
    front = G.frontier(rep, {"roles": roles}, "me", {})
    lost = dict(rep, lineages=dict(rep["lineages"], mine=dict(rep["lineages"]["mine"], reliance="CHALLENGED")))
    got = [[x["version"] for x in front["attest"]], front["challenged"], G.frontier(lost, {"roles": roles}, "me", {})["challenged"],
           [x["version"] for x in front["schemas"]]]
    check("GR11 what waits for an actor: versions short of an attest by a role it holds and of nothing else, which another's word or its "
          "own mere citation does not answer; its own challenged lineages and no other's; the schemas it neither filed, backed nor answered",
          got == [["cited", "due", "seen"], [], ["mine"], ["s"]], got)

    asks = lambda whom: {"body": {"opened": {"for": whom}}}                                                   # noqa: E731
    declines = lambda who, **kw: {"body": dict({"verdict": "decline", "reason": "no"}, **kw)}                 # noqa: E731
    rep = report({i: ("entity", "you") for i in ("q", "r", "s", "t")} | {"d": ("attest", "me"), "e": ("attest", "she"), "f": ("challenge", "me"),
                                                                        "g": ("attest", "me")},
                 [["d", "attest", "q"], ["e", "attest", "r"], ["f", "challenge", "s"], ["g", "attest", "t"]])
    recs = {i: asks("me") for i in "qrst"} | {i: declines("me") for i in "def"} | {"g": {"body": None}}
    nodes, _, into = G.index(rep)
    rows = lambda *a: [x["version"] for x in got] if isinstance(got := tried(G.declined_by, rep, nodes, into, "me", *a), list) else got  # noqa: E731
    got = [rows(recs), rows({k: v for k, v in recs.items() if k != "g"}), rows(), [G.opened_for({"opened": {"for": f}}) for f in ("me", "", 1, ["me"])]]
    check("GR12 a decline is the actor's own attest: another's, or its challenge that says the same word, declines nothing; a record that is "
          "not held or has no body answers as none does, and an ask names an actor by a string that is not empty",
          got == [["q"], ["q"], [], ["me", None, None, None]], got)

    counted = {"c": {"target": "v", "counted": True}, "o": {"target": "w", "counted": True}, "u": {"target": "v", "counted": False}}
    near = lambda listed: tried(G.horizon, {"challenges": counted}, "a", {"a": {"body": {"target": "v", "seen": {"root": "r", "challenges": listed}}}})  # noqa: E731
    got = [G.counted_against({"challenges": counted}, "v"), near([]), near(["c"]), near([1]), near(["c", None])]
    check("GR13 a horizon leaves out the counted challenges against its own target alone, and a list that holds anything but ids is no horizon",
          got == [["c"], {"root": "r", "unseen": ["c"]}, {"root": "r", "unseen": []}, None, None], got)

    # a planted flaw: commitment `k`, the version `v` after it, the reveal `c`; `z` is what `v` cites besides
    body, salt = {"text": "v"}, "ab" * 32
    good = json.loads(G.opening(body, "flaw", salt))

    def planted(doc=good, target="v"):
        recs = {"k": {"refs": ["blob"], "actor": "p"}, "z": {"refs": ["y"], "actor": "p"}, "y": {"refs": [], "actor": "p"},
                "v": {"body": body, "actor": "me", "refs": ["z", "k"]}, "c": {"body": {"statement": "flaw"}, "actor": "p", "refs": ["blob"]}}
        rep = {"challenges": {"c": {"target": target, "replays": [(target, "reproduces", "x")]}}}
        return tried(G.canaries, rep, recs, {"blob": C.canon(doc)})
    got = [planted(), planted(dict(good, canary="canary/2")), planted(dict(good, salt="short")), planted(dict(good, salt=None)), planted([good]), planted(target="gone")]
    check("GR14 a plant is read by its own opening: one of another format, with a salt that is none, or of a version this reader does not hold plants "
          "nothing; what the version cites beside the commitment hides nothing", got == [[("v", "c")]] + [[]] * 5, got)
    two = {f"blob{n}": C.canon(json.loads(G.opening(body, "flaw", n * 64))) for n in "ab"}
    recs = {"k": {"refs": [*two], "actor": "p"}, "v": {"body": body, "actor": "me", "refs": ["k"]},
            "c": {"body": {"statement": "flaw"}, "actor": "p", "refs": [*two]}}
    got = tried(G.canaries, {"challenges": {"c": {"target": "v", "replays": [("v", "reproduces", "x")]}}}, recs, two)
    one = tried(G.canaries, {"challenges": {"c": {"target": "v", "replays": [("v", "reproduces", "x")]}}}, recs, {"bloba": two["bloba"]})
    check("DL6 one reveal is one plant, however many openings of it the planter committed to: who accepted the version missed one", got == one == [("v", "c")], (got, one))

    def charged(at):
        """Whether an acceptance dated `at` of a version refuted at 5 is charged, where neither cites the other."""
        rep = report({"v": ("entity", "you"), "m": ("attest", "me"), "c": ("challenge", "she"), "r": ("attest", "x")},
                     [["m", "attest", "v"], ["c", "challenge", "v"], ["r", "attest", "c"]],
                     versions={"v": {"accepted_by": ["me"]}}, challenges={"c": {"target": "v", "replays": [("v", "reproduces", "x")]}})
        rec = lambda kind, who, t, **b: {"kind": kind, "actor": who, "at": t, "refs": [], "body": b}         # noqa: E731
        recs = {"v": dict(rec("entity", "you", 0), guard={"match": {"verdict": "accept"}}), "m": rec("attest", "me", at, verdict="accept"),
                "c": rec("challenge", "she", 1, statement="s"), "r": rec("attest", "x", 5, verdict="reproduces", on="v")}
        got = tried(G.ledger, rep, recs, {})
        return got["me"]["refuted"] if isinstance(got, dict) else got
    got = [charged(4), charged(5), charged(6)]
    check("GR15 where neither cites the other, an acceptance dated no later than the replay is charged, one of the same moment too",
          got == [[["v", "c"]], [["v", "c"]], []], got)

    w = World()
    w.claim()
    env = json.loads(w.lines[-1])
    first = R.rid(env["record"])
    key = next(iter(w.trust["keys"][env["record"]["actor"]]))
    bound = lambda keys: dict(env, record=dict(env["record"], body={"trust": {"keys": {env["record"]["actor"]: keys}}}))  # noqa: E731
    got = [tried(G._self_signed, first, e) for e in (bound([key]), bound([1, key]), bound([None]), {"sig": env["sig"]},
                                                     dict(env, record=dict(env["record"], body=None)))]
    check("GR16 a record signs itself by a key its own body binds to its actor: beside a key that is no string the next one counts, and an "
          "envelope with no record, or a record with no body, is signed by none", got == [True, True, False, False, False], got)


def refused_input_cases():
    """What the engine and the store refuse before they read or write anything."""
    w = World()
    prof = {"warrant": "profile/3", "roles": w.roles}
    snap = Snapshot(w.lines, {})

    def why(fn):
        try:
            fn()
            return None
        except ValueError as e:
            return type(e).__name__
        except Exception as e:
            return repr(e)
    asked = [why(lambda: E.View(snap, t, p)) for t, p in (
        ({}, prof), (dict(w.trust, warrant="trust/2"), prof), (w.trust, {}), (w.trust, dict(prof, warrant="profile/2")), (None, prof), (w.trust, None))]
    check("ST1 a trust or a profile of another shape is refused before any record is read under it",
          why(lambda: E.View(snap, w.trust, prof)) is None and asked == ["Invalid"] * 6, asked)
    with tempfile.TemporaryDirectory() as d:
        st = Store(d).init()
        rec = lambda actor, at, n: R.record("entity", actor, at, {"x": n}, "thing@1")
        st.extend([rec("alice", 10, 0)], w.keys["alice"], w.trust)
        before = st.lines()
        got = [why(lambda: st.extend(rs, w.keys["alice"], w.trust)) for rs in (
            [rec("alice", 9, 1)], [rec("alice", 11, 1), rec("alice", 10, 2)], [rec("alice", 11, 1), rec("bob", 12, 2)])]
        kept = st.lines() == before
        ids = []
        took = why(lambda: ids.extend(st.extend([rec("alice", 10, 1), rec("alice", 11, 2)], w.keys["alice"], w.trust)))
        check("ST2 records are filed as one actor's chain, each no earlier than the last: an earlier date, or another's record "
              "among them, refuses them all and writes none", got == ["Refused"] * 3 and kept and took is None
              and len(ids) == 2 and len(st.lines()) == 3, (got, kept, took))


def main():
    lineage_cases()
    ended_cases()
    ended_writer_cases()
    graph_cases()
    hand_made_report_cases()
    refused_input_cases()
    record_shape_cases()
    schema_cases()
    pin_cases()
    guard_cases()
    release_cases()
    challenge_cases()
    misread_cases()
    unseen_cases()
    store_cases()
    chain_cases()
    migration_cases()
    canon_cases()
    engine_clause_cases()
    store_clause_cases()
    pin_clause_cases()
    strict_reader_cases()
    weak_key_cases()
    write_cases()
    print(f"{'FAILED ' + str(len(FAILS)) if FAILS else 'all passed'}")
    return 1 if FAILS else 0


def write_cases():
    """2026-12-23: a store read while two processes put blobs in it was refused, or named a file already gone, in 73 of 1479
    readings, and a writer killed half way left it refused for good: the unfinished blob lay among the blobs."""
    import os
    with tempfile.TemporaryDirectory() as d:
        st = Store(d).init()
        st.put_blob(b"first")
        real, seen = os.replace, []

        def cut(src, dst):                      # the moment a killed writer stops at, and any reader may come at
            try:
                seen.append(sorted(st.snapshot().blobs) == [hashlib.sha256(b"first").hexdigest()] and st.lines() == [])
            except Exception as e:
                seen.append(str(e))
            raise OSError("stopped")
        os.replace = cut
        try:
            for write in (lambda: st.put_blob(b"second"), lambda: st.add_lines([b"{}\n"])):
                try:
                    write()
                    seen.append("written")
                except OSError:
                    pass
        finally:
            os.replace = real
        left = sorted(p.name for p in Path(d).iterdir())
        check("K41 a store reads as before while a blob or a line is being written, and a write that fails leaves nothing",
              seen == [True, True] and left == ["blobs", "records.jsonl"], (seen, left))
        h = st.put_blob(b"second")
        check("K42 a blob put is read back, and one held is not written again",
              st.snapshot().blobs.get(h) == b"second" and st.put_blob(b"second") == h)


def signature_form_cases():
    """The two forms of a signature (docs/V3.md section 2): over the record's id, or over the record as an in-toto statement in a DSSE envelope."""
    key, other = K.Key.from_seed_hex("11" * 32), K.Key.from_seed_hex("22" * 32)
    r = R.record("entity", "alice", 5, {"commit": "c" * 40, "tree": "d" * 40, "é": "\u2028"}, "thing@1")
    i, raw = R.line(r, key, "dsse")
    # written out by hand: what docs/INTOTO.md says a DSSE tool rebuilds
    text = ('{"_type":"https://in-toto.io/Statement/v1","predicate":' + C.canon(r).decode() + ',"predicateType":"https://github.com/s0fractal/warrant/blob/master/docs/INTOTO.md#record-v1",'
            '"subject":[{"digest":{"gitCommit":"' + "c" * 40 + '","gitTree":"' + "d" * 40 + '"},"name":"git:' + "c" * 40 + '"},{"digest":{"sha256":"' + i + '"},"name":"warrant:' + i + '"}]}').encode()
    sig = json.loads(raw)["sig"]
    check("SF1 a line signed in the form `dsse` holds the actor's DSSE signature of the record as an in-toto statement, whose bytes are the record's own between fixed ones",
          set(sig) == {"key", "dsse"} and R.statement(r, i) == text == C.canon(json.loads(text))
          and K.verify(key.public, sig["dsse"], b"DSSEv1 28 application/vnd.in-toto+json %d " % len(text) + text), text)
    old = json.loads(R.line(r, key)[1])["sig"]
    swapped = [{"key": key.id, "dsse": old["ed25519"]}, {"key": key.id, "ed25519": sig["dsse"]}, dict(sig, key=other.id)]
    later = dict(r, at=6)
    check("SF2 a signature counts in its own form alone, for its own record and under its own key's name",
          R.verifies(r, i, sig, key.public) and R.verifies(r, i, old, key.public) and not any(R.verifies(r, i, s, key.public) for s in swapped)
          and not R.verifies(later, R.rid(later), sig, key.public) and not R.verifies(r, i, sig, other.public))
    snap = Snapshot([raw], {})
    first = [snap.reading.verifies(r, i, s, key.public) for s in (sig, swapped[1], old, swapped[0])]
    check("SF3 what one call has checked is remembered by the form too: the same digits under the other name are asked anew", first == [True, False, True, False], first)
    shapes = [dict(sig, ed25519=old["ed25519"]), {"dsse": sig["dsse"]}, dict(sig, dsse=sig["dsse"].upper()), dict(sig, dsse=sig["dsse"][:-1]), dict(sig, dsse=7), dict(sig, key="x"), dict(sig, more=1)]
    bad = Snapshot([C.canon({"record": r, "sig": s}) + b"\n" for s in shapes], {})
    check("SF4 both forms at once, or one not of its shape, are no signature a line may hold", len(bad.rejected) == len(shapes) and not bad.lines, bad.rejected)

    dot = Path(__file__).resolve().parents[1] / ".warrant"
    doc = json.loads((dot / "v3.json").read_text())
    here = Store(dot).snapshot()
    keys = {a: K.Key.from_seed_hex(C.digest(a.encode())) for a in doc["trust"]["keys"]}
    trust = dict(doc["trust"], keys={a: [keys[a].public] if ks else [] for a, ks in doc["trust"]["keys"].items()})
    was = E.assess(here, doc["trust"], doc["profile"])
    signed = [(i, e) for i, envs in here.lines.items() for e in envs if e["sig"] and any(R.verifies(e["record"], i, e["sig"], k) for k in doc["trust"]["keys"].get(e["record"]["actor"], []))]
    keep = [C.canon(e) + b"\n" for envs in here.lines.values() for e in envs if e["sig"] is None]

    def told(form):
        """This store with every signature made again by keys of this test, in the form `form(n)` names: what its assessment says."""
        lines = [R.line(e["record"], keys[e["record"]["actor"]], form(n))[1] for n, (_, e) in enumerate(signed)]
        rep = E.assess(Snapshot(lines + keep, here.blobs, sort=True), trust, doc["profile"])
        return {k: v for k, v in rep.items() if k not in ("snapshot", "trust", "assessment")}
    bare = {k: v for k, v in was.items() if k not in ("snapshot", "trust", "assessment")}
    check("SF5 this repository's whole store gets the same assessment whichever form signed it: every line in the present one, every line as DSSE, or one in two",
          len(signed) > 2000 and all(told(f) == bare for f in (lambda n: "ed25519", lambda n: "dsse", lambda n: R.SIG_FORMS[n % 2])), len(signed))


def deleted_line_cases():
    """What a report says that nobody read until each line of the kernel was deleted in turn and no case failed."""
    from warrant import graph as G
    w = World()
    guard = {"quorum": 1, "roles": ["claim/verifier"], "match": {"verdict": "reproduces"}, "requires": []}
    w.put("alice", "schema", {"name": "prediction@9", "fields": {"state": "str", "closes_by": "obj?"}, "states": {"open": None, "decided": guard},
                              "closed": ["decided"], "successors": {}, "pinned": "closes_by"})
    root = w.put("alice", "entity", {"state": "open", "closes_by": {"code": "D"}}, "prediction@9")
    before = w.report()
    bare = w.put("alice", "entity", {"state": "decided"}, "prediction@9", root, guard=guard)
    rep = w.report()
    check("DL1 a record dropped as INVALID is no longer counted by its basis", bare in rep["rejected"] and rep["basis"] == before["basis"]
          and sum(rep["basis"].values()) == len(w.lines) - 1, rep["basis"])
    check("DL2 a version refused for its root's pin is among the problems, with its reason",
          [p for p in rep["problems"] if p[1] == bare] == [["INVALID", bare, rep["rejected"].get(bare, "").partition(": ")[2]]], rep["problems"])
    goal = w.put("alice", "entity", {"state": "open", "key": "G1", "text": "g"}, "goal@1")
    strange = w.claim(lineage=goal)
    after = [strange]
    for text in ("y", "z"):
        after.append(w.claim(lineage=after[-1], text=text))
    try:
        rep = w.report()
        broken = [p[1] for p in rep["problems"] if p[0] == "LINEAGE_BROKEN"]
    except KeyError as e:
        broken = f"crash: {e!r}"
    check("DL3 what succeeds a broken version is broken too, each said once", broken == sorted(after), broken)
    prev = {i: r["prev"] for i, r in ((R.rid(r), r) for r in (json.loads(x)["record"] for x in w.lines)) if r["prev"] and i not in rep["rejected"]}
    check("DL4 the graph has an edge from each counted record to the one its writer signed before it",
          {a: b for a, rel, b in rep["graph"]["edges"] if rel == "prev"} == prev and len(prev) > 5, len(prev))
    w = World()
    ask = w.put("alice", "entity", {"state": "open", "statement": "s", "serves": [], "opened": {"for": "bob"}}, "obligation@1")
    twice = [w.attest("bob", ask, verdict="decline", reason=x) for x in ("no key", "still none")]
    rep = dict(w.report(), _recs={R.rid(r): r for r in (json.loads(x)["record"] for x in w.lines)})
    nodes, _, into = G.index(rep)
    got = G.declined_by(rep, nodes, into, "bob")
    check("DL5 an ask declined twice is listed once, with the reason given last", [(x["version"], x["decline"], x["reason"]) for x in got] == [(ask, twice[1], "still none")], got)
    w = World()
    asked = [w.put("alice", "entity", {"state": "open", "statement": f"ask {n}", "serves": [], "opened": {"for": "bob"}}, "obligation@1") for n in range(16)]
    said, then = [], w.t + 1
    for n, ask in enumerate(asked):                  # two words in one second, whose ids say no order: every other ask is declined last
        said.append([w.put("bob", "attest", {"verdict": x, "target": ask}, refs=[ask], at=then) for x in (("decline", "accept") if n % 2 else ("accept", "decline"))])
    rep = dict(w.report(), _recs={R.rid(r): r for r in (json.loads(x)["record"] for x in w.lines)})
    nodes, _, into = G.index(rep)
    got = {x["version"]: x["decline"] for x in G.declined_by(rep, nodes, into, "bob")}
    check("DL7 of an actor's two answers in one second the later on its own chain is the last, whatever their ids (docs/V3.md §7)",
          got == {asked[n]: said[n][1] for n in range(0, 16, 2)} and {a < b for a, b in said} == {True, False}, got)
    got = []
    for then in ("accept", "answered", "challenge", "bob accepts"):
        w = World()
        ask = w.put("alice", "entity", {"state": "open", "statement": "s", "serves": [], "opened": {"for": "carol"}}, "obligation@1")
        w.attest("carol", ask, verdict="decline", reason="no key")
        if then == "challenge":
            w.put("carol", "challenge", {"target": ask, "statement": "not so"}, refs=[ask])
        else:
            w.attest("bob" if then == "bob accepts" else "carol", ask, verdict="accept" if then == "bob accepts" else then)
        for again in (False, True):
            if again:
                w.attest("carol", ask, verdict="decline", reason="after all")
            rep = dict(w.report(), _recs={R.rid(r): r for r in (json.loads(x)["record"] for x in w.lines)})
            nodes, _, into = G.index(rep)
            got.append((then, [x["reason"] for x in G.declined_by(rep, nodes, into, "carol")]))
    check("DL6 who declined and then answered declines no longer, whatever the answer; one who declines again does, and another's word answers for nobody",
          got == [(t, x) for t in ("accept", "answered", "challenge", "bob accepts") for x in (["no key"] if t == "bob accepts" else [], ["after all"])], got)

    def on_cycles(edges):
        """The nodes that reach themselves, one at a time: slow and plain."""
        out = set()
        for v in edges:
            seen, todo = set(), list(edges[v])
            while todo:
                x = todo.pop()
                if x not in seen:
                    seen.add(x)
                    todo += edges[x]
            if v in seen:
                out.add(v)
        return out
    rng, off, told = random.Random(8), [], [0, 0]
    for _ in range(3000):
        size = rng.randint(1, 6)
        edges = {v: [w for w in range(size) if rng.random() < .3] for v in range(size)}
        want = on_cycles(edges)
        told[bool(want)] += 1
        if len(off) < 3 and G._cyclic_nodes(edges) != want:
            off.append((edges, want))
    check("DL7 the versions on a cycle are those that reach themselves, over 3000 graphs made at random", not off and min(told) > 300, (off, told))
    key = K.Key.from_seed_hex("08" * 32)
    rules = {"warrant": "repository/3", "repository": "o/r", "trust": {"warrant": "trust/3", "keys": {"alice": [key.public]}},
             "profile": {"warrant": "profile/3", "roles": {"pr/acceptor": ["alice"]}}}
    held = Snapshot([R.line(R.record("entity", "alice", 1, dict(rules, state="in force"), "rules@1"), key)[1]], {})
    got = []
    for doc in (rules, dict(rules, x=1.5), dict(rules, x=2 ** 60)):
        try:
            got.append(G.rules(held, doc)["state"])
        except Exception as e:               # a crash is no answer
            got.append(repr(e))
    check("DL8 rules served with a number that has no canonical form are other rules, said so and not a crash", got == ["CURRENT", "OTHER", "OTHER"], got)
    from unittest import mock
    from warrant import store as ST
    from warrant.store import Inadmissible
    with tempfile.TemporaryDirectory() as d:
        dot, done = Path(d), []
        fsync, replace = ST.os.fsync, ST.os.replace
        with mock.patch.object(ST.os, "fsync", lambda fd: (done.append(("synced", ST.os.fstat(fd).st_size)), fsync(fd))), \
                mock.patch.object(ST.os, "replace", lambda a, b: (done.append(("named", ST.os.path.getsize(a))), replace(a, b))):
            ST.replace_file(dot / "x", b"seven b", dot, ".t.")
        store = Store(dot / "s").init()
        two = [R.record("schema", "alice", n, dict(B.SCHEMAS[0], name=f"x{n}@1")) for n in (1, 2)]
        try:
            store.extend(two, key, rules["trust"], admit=lambda snap, recs: ["the first reason", "the second"])
            said = None
        except Inadmissible as e:
            said = str(e), e.why, store.lines()
            store.extend(two, key, rules["trust"])
        lines = store.lines()
    try:
        R.record("entity", "alice", -1, {}, "x@1")
        made = "made"
    except R.Invalid as e:
        made = str(e)
    check("DL12 a record is made well formed or not at all", made == "at is a non-negative integer", made)
    check("DL9 a file is on the disk whole before it has its name", done == [("synced", 7), ("named", 7)], done)
    check("DL10 a refused append says every reason, in its text too", said == ("the first reason; the second", ["the first reason", "the second"], []), said)
    a, b = Snapshot(iter(lines), {}), Snapshot(lines, {})
    check("DL11 lines are read the same from an iterator as from a list", len(lines) == 2 and b.canonical and (a.canonical, a.digest, a.raw) == (b.canonical, b.digest, b.raw),
          (a.canonical, b.canonical))


def unicode_cases():
    """minds #94 (2026-11-13): whether an actor id is in NFC, and of an allowed category, follows the interpreter's
    Unicode tables ("\U00016D67\U00016D67" is an actor under Unicode 14 and 15, not under 16 and 17), so a verdict could
    differ between two receivers whose engine code was the same digest."""
    import unicodedata
    keep, kept = unicodedata.unidata_version, list(E._CODE)
    try:
        E._CODE.clear()
        here = E.code_identity()
        unicodedata.unidata_version = "0.0.0"
        E._CODE.clear()
        other = E.code_identity()
    finally:
        unicodedata.unidata_version = keep
        E._CODE[:] = kept
    check("UC1 the engine's `code` names the version of the Unicode tables that decide an actor id: another version, "
          "another code", here != other, (here, other))

if __name__ == "__main__":
    signature_form_cases()
    deleted_line_cases()
    unicode_cases()
    sys.exit(main())
