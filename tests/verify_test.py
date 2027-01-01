#!/usr/bin/env python3
"""`warrant verify PACKAGE` (warrant/verify.py, docs/VERIFY.md): a receiver with no store asks whether it may rely on
what it was handed. Each case builds a package with the package's own writer (the agent's `handoff export`), runs the
command in this process and reads its exit status and its answer. Every run is kept, and at the end the one-file
verifier (warrant_verify.py) repeats each of them twice, with the `cryptography` library and without it, and must
give the same bytes and the same exit status.

    python3 tests/verify_test.py
"""
import base64
import contextlib
import functools
import hashlib
import http.client
import io
import itertools
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from collections import namedtuple
from pathlib import Path
from unittest import mock

from world import KEYS, LOG, LOG_KEY, ROLES, ROOT, Repo, b64, check, entry_of, git, logged, note, run_sections

from warrant import anchor as AN
from warrant import engine as E
from warrant import graph as G
from warrant import jcs as C
from warrant import store as ST
from warrant import keys as K
from warrant import merkle as M
from warrant import pins as P
from warrant import repo as RP
from warrant import records as R
from warrant import shapes as S
from warrant import snapshot as SN
from warrant import tlog as TL
from warrant import verify as V
from warrant_agent import api
from warrant_agent.config import Config

sys.path.insert(0, str(ROOT / "tools"))
import build_verify as BUILD            # noqa: E402
import verify_single as SINGLE_SOURCE   # noqa: E402

SINGLE = ROOT / "warrant_verify.py"
TMP = Path(tempfile.mkdtemp(prefix="warrant-verify-"))
RUNS = []           # [argv, exit status, standard output, environment] of every run the one-file verifier repeats
KEPT = {}           # {section: what it returned}, of the sections whose runs a later one reads
Receiver = namedtuple("Receiver", "trust profile")
ACCEPT = {"verdict": "accept"}
COMPLETENESS = ("completeness: the package holds what its sender chose to include: a challenge or a later version it "
                "left out cannot be seen here")
SENDERS_ROOTS = "reliance: the roots answered are the ones the package names; --require names the ones you ask about"
TOP = {"warrant", "rely", "refused", "package", "receiver", "asked", "checkout", "integrity", "authenticity",
       "completeness", "execution", "roots", "established", "not_established"}
ROOT_MEMBERS = {"kind", "schema", "actor", "at", "basis", "rejected", "lineage", "guard", "accepted", "challenges",
                "pins", "unavailable", "why_not", "rely"}


def kept(section):
    """A section whose runs (RUNS) or answer a later section reads: what it returned is remembered (had)."""
    @functools.wraps(section)
    def once():
        KEPT[section.__name__] = section()
    return once


def had(section):
    """What `section` returned. Where it has not run (a mutant runs one section alone), it runs now with its checks
    unsaid: they are that section's own, and tests/mutants.py finds a case by the section that prints it."""
    if section.__name__ not in KEPT:
        with mock.patch.dict(globals(), check=lambda *a, **k: None):
            section()
    return KEPT[section.__name__]


def export(repo, *targets):
    cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(repo.root)}}})
    return api.call(cfg, "handoff", {"workspace": "w", "op": "export", "targets": list(targets)}).get("ok", {})


def put(name, data):
    """A file of this run, by name, in a directory of its own."""
    d = Path(tempfile.mkdtemp(dir=TMP))
    (d / name).write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
    return str(d / name)


def run(argv, env=None, keep=True, patch=None):
    """(exit status, answer) of `warrant verify ARGV` in this process. `patch`: (object, name, value) set for the run."""
    out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    old = getattr(patch[0], patch[1]) if patch else None
    if patch:
        setattr(patch[0], patch[1], patch[2])
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            try:
                code = V.main(list(argv))
            except SystemExit as e:
                code = e.code
    finally:
        if patch:
            setattr(patch[0], patch[1], old)
    out.flush()
    text = out.buffer.getvalue()
    if keep:
        RUNS.append([list(argv), code, text, env or {}])
    try:
        return code, json.loads(text) if text else {}
    except ValueError:
        return code, {}


def ask(pkg, receiver, *more, **how):
    return run([put("package.json", pkg), "--trust", put("trust.json", receiver.trust), "--profile",
                put("profile.json", receiver.profile), *more], **how)


def root(ans, i):
    return ans.get("roots", {}).get(i, {})


def base(roles=None):
    """A store with one obligation closed and accepted, resting on one evidence blob."""
    src = Repo(roles=roles)
    h = src.blob(b"evidence bytes")
    o = src.entity("alice", "obligation@1", {"state": "open", "statement": "task", "serves": []})
    d = src.entity("alice", "obligation@1", {"state": "done", "statement": "task", "serves": [], "evidence": [h]}, lineage=o)
    a = src.attest("bob", d)
    return src, h, o, d, a


def ended_cases():
    """`warrant verify` under a trust that ended a key (docs/V3.md §10): the end is the receiver's, so no package can leave it out."""
    r, _, _, d, a = base()
    pkg, bob = export(r, d)["package"], KEYS["bob"].public
    code = lambda ended: ask(pkg, Receiver(dict(r.trust, ended=ended), r.profile))                 # noqa: E731
    (c1, one), (c2, two) = code({bob: [a]}), code({bob: []})
    check("EV1 an acceptance under an ended key is relied on when the receiver's trust names it, and is KEY_ENDED when it does not",
          (c1, c2) == (0, 1) and one["authenticity"]["rejected"] == {} and two["authenticity"]["rejected"] == {a: "KEY_ENDED"}, (c1, c2, two.get("authenticity")))


def with_line(pkg, rid, change):
    """The package with the line of record `rid` changed by `change(envelope)`."""
    lines = []
    for x in pkg["lines"]:
        env = json.loads(x)
        if R.rid(env["record"]) == rid:
            change(env)
            x = C.canon(env).decode()
        lines.append(x)
    return dict(pkg, lines=lines)


def flip(env):
    sig = env["sig"]["ed25519"]
    env["sig"]["ed25519"] = ("1" if sig[0] == "0" else "0") + sig[1:]


def waits(n=1):
    return f"{n} attest(s) by roadmap/acceptor matching {{\"verdict\":\"accept\"}}"


# ---------------------------------------------------------------- the right to rely

@kept
def reliance_cases():
    src, h, o, d, a = base()
    exp = export(src, d)
    pkg = exp.get("package", {})
    code, ans = ask(pkg, src)
    r = root(ans, d)
    size = sum(len(x) + 1 for x in pkg["lines"]) + len(b"evidence bytes")
    check("U01", code == 0 and ans.get("rely") is True and ans.get("refused") is None and r.get("rely") is True
          and r.get("why_not") == [] and ans.get("asked") == {"by": "package", "roots": [d]} and ans.get("package") == exp.get("digest")
          and r.get("lineage") == {"root": o, "state": "done", "reliance": "ELIGIBLE", "verdict": "OK", "leaf": d, "effective": d, "forks": []}
          and r.get("guard", {}).get("guard") == "MET" and r.get("accepted") == [{"attest": a, "actor": "bob", "roles": ["roadmap/acceptor"]}]
          and ans.get("integrity") == {"records": 8, "blobs": 1, "bytes": size} and ans.get("checkout") is None
          and ans.get("established") == [
              f"integrity: 8 records and 1 blob, each named by the hash of its bytes, checked here; together they are package {exp.get('digest')}",
              "authenticity: 8 records signed with a key your trust binds to the record's actor; each signature verified here",
              "execution: 5 schemas counted at your quorum of 1 schema/author: claim@1, finding@1, goal@1, obligation@1, pr-head@1",
              f"reliance: {d[:12]} (obligation@1, state done) is the effective version of its lineage; its guard is met by bob (roadmap/acceptor)",
              f"reliance: no challenge in the package stands against {d[:12]}"]
          and ans.get("not_established") == [COMPLETENESS, SENDERS_ROOTS],
          "a good package: exit 0, the root is the effective version of its lineage, its guard met by an actor holding a role "
          "of the receiver's profile; the answer says what was checked here and what no package can show", (code, ans))

    code, ans = ask(with_line(pkg, a, flip), src)
    r = root(ans, d)
    check("U02", code == 1 and ans.get("rely") is False and r.get("why_not") == ["NOT_EFFECTIVE"] and r.get("guard", {}).get("guard") == "PENDING"
          and ans.get("authenticity", {}).get("rejected") == {a: "BAD_SIGNATURE"} and ans.get("authenticity", {}).get("signed") == 7
          and "authenticity: 1 record with no signature that verifies under your trust and no migration you accept: left out, "
              "counted for nothing" in ans.get("not_established", [])
          and f"reliance: {d[:12]} is not relied on: its guard waits for {waits()}; {o[:12]} is the effective version of its lineage"
          in ans.get("not_established", []),
          "one byte of the acceptance's signature flipped: exit 1, the acceptance counts for nothing and the root's guard waits", (code, ans))
    code, ans = ask(with_line(pkg, d, flip), src)
    r = root(ans, d)
    check("U03", code == 1 and r.get("why_not") == ["UNAVAILABLE"] and r.get("kind") == "unavailable" and r.get("rejected") == "BAD_SIGNATURE"
          and f"reliance: {d[:12]} is not relied on: the package holds no admitted record of that id (its line is BAD_SIGNATURE)"
          in ans.get("not_established", []),
          "one byte of the root's own signature flipped: exit 1, the root is no admitted record", (code, ans))

    other = Receiver(src.trust, {"warrant": "profile/3", "roles": dict(src.profile["roles"], **{"roadmap/acceptor": ["carol"]})})
    code, ans = ask(pkg, other)
    r = root(ans, d)
    check("U04", code == 1 and r.get("rely") is False and r.get("why_not") == ["NOT_EFFECTIVE"] and r.get("accepted") == []
          and r.get("guard", {}).get("waiting") == [waits()] and r.get("lineage", {}).get("state") == "open"
          and r.get("lineage", {}).get("reliance") == "ELIGIBLE" and r.get("lineage", {}).get("effective") == o,
          "a guard met under the sender's profile and not under the receiver's: exit 1, though the lineage's earlier version "
          "still reads ELIGIBLE", (code, ans))

    c = src.put("bob", "challenge", {"target": d, "statement": "it fails on Tuesdays"}, refs=[d])
    challenged = export(src, d).get("package", {})
    code, ans = ask(challenged, src)
    r = root(ans, d)
    check("U05", code == 1 and r.get("why_not") == ["CHALLENGED"] and r.get("lineage", {}).get("reliance") == "CHALLENGED"
          and r.get("guard", {}).get("guard") == "MET" and r.get("challenges", {}).get(c, {}).get("stands") is True
          and r.get("challenges", {}).get(c, {}).get("actor") == "bob"
          and f"reliance: {d[:12]} is not relied on: a counted challenge stands against it: {c[:12]}" in ans.get("not_established", []),
          "a counted challenge standing against the root: exit 1, the guard's verdict unchanged", (code, ans))
    left_out = dict(challenged, lines=[x for x in challenged["lines"] if R.rid(json.loads(x)["record"]) != c])
    code, ans = ask(left_out, src)
    check("U06", code == 0 and root(ans, d).get("rely") is True and root(ans, d).get("challenges") == {}
          and COMPLETENESS in ans.get("not_established", []) and ans.get("completeness", {}).get("attested") == "UNATTESTED",
          "the same package with the challenge left out by its sender: exit 0, and the answer says a package cannot show "
          "what its sender left out", (code, ans))

    f = Repo()
    fo = f.entity("alice", "obligation@1", {"state": "open", "statement": "task", "serves": []})
    d1 = f.entity("alice", "obligation@1", {"state": "done", "statement": "task", "serves": []}, lineage=fo)
    d2 = f.entity("alice", "obligation@1", {"state": "done", "statement": "task, again", "serves": []}, lineage=fo)
    f.attest("bob", d1)
    code, ans = ask(export(f, d1).get("package", {}), f)
    r = root(ans, d1)
    check("U07", code == 1 and r.get("why_not") == ["NOT_EFFECTIVE"] and r.get("lineage", {}).get("verdict") == "FORK"
          and r.get("lineage", {}).get("forks") == [[fo, sorted([d1, d2])]] and r.get("guard", {}).get("guard") == "MET"
          and f"reliance: {d1[:12]} is not relied on: its lineage forks and has no effective version" in ans.get("not_established", []),
          "a forked lineage: exit 1 for a branch whose own guard is met", (code, ans))

    code, ans = ask(dict(pkg, blobs={}), src)
    r = root(ans, d)
    whole = root(ask(pkg, src)[1], d)
    check("U08", code == 0 and r.get("rely") is True and r.get("unavailable") == [h] and ans.get("completeness", {}).get("unavailable") == [h]
          and f"completeness: 1 record or blob that the roots rest on, named and not in the package: {h[:12]}" in ans.get("not_established", [])
          and whole.get("unavailable") == [] and ans.get("integrity", {}).get("blobs") == 0,
          "an evidence blob the root names and the package does not hold: listed as not established, by its hash; the "
          "version's acceptance covers its id, not the blob's presence", (code, ans))

    code, ans = ask(dict(pkg, roots=sorted([d, "ab" * 32])), src)
    check("U09", code == 1 and ans.get("rely") is False and root(ans, d).get("rely") is True
          and root(ans, "ab" * 32).get("why_not") == ["UNAVAILABLE"] and root(ans, "ab" * 32).get("rejected") is None
          and f"reliance: {'ab' * 6} is not relied on: the package holds no admitted record of that id" in ans.get("not_established", []),
          "a package naming a root it does not carry: exit 1, though its other root is relied on", (code, ans))

    code, ans = ask(pkg, src, "--require", o)
    r = root(ans, o)
    again, mine = ask(pkg, src, "--require", d)
    check("U10", code == 1 and ans.get("asked") == {"by": "receiver", "roots": [o]} and list(ans.get("roots", {})) == [o]
          and r.get("why_not") == ["NOT_EFFECTIVE"] and r.get("guard", {}).get("guard") == "NONE"
          and f"reliance: {o[:12]} is not relied on: {d[:12]} is the effective version of its lineage" in ans.get("not_established", [])
          and SENDERS_ROOTS not in ans.get("not_established", []) and again == 0 and mine.get("not_established") == [COMPLETENESS],
          "--require: the receiver's roots are answered, not the package's; an earlier version of a lineage is not the one "
          "to rely on once a later one is effective", (code, ans, again, mine))

    code, ans = ask(dict(pkg, roots=[]), src)
    check("U11", code == 1 and ans.get("rely") is False and ans.get("roots") == {} and ans.get("refused") is None
          and "reliance: no root is named, by --require or by the package: nothing was asked, nothing is relied on" in ans.get("not_established", []),
          "a package that names no root, and no --require: exit 1, never a yes to nothing", (code, ans))

    code, ans = ask(pkg, src, "--require", a)
    check("U12", code == 1 and root(ans, a).get("why_not") == ["NOT_A_VERSION"] and root(ans, a).get("kind") == "attest"
          and f"reliance: {a[:12]} is not relied on: it is a record of kind attest in no lineage" in ans.get("not_established", []),
          "a root that is an attest, not a version of a lineage: exit 1", (code, ans))

    at = json.loads(next(x for x in pkg["lines"] if R.rid(json.loads(x)["record"]) == d))["record"]["at"]
    code, ans = ask(pkg, src, "--as-of", str(at))
    check("U13", code == 1 and root(ans, d).get("why_not") == ["NOT_EFFECTIVE"] and ans.get("completeness", {}).get("later") == 1
          and ans.get("receiver", {}).get("as_of") == at
          and f"completeness: 1 record dated after {at}, left out of this view" in ans.get("not_established", []),
          "--as-of before the acceptance: it is left out, counted, and the root's guard waits", (code, ans))

    v3 = put("v3.json", {"warrant": "repository/3", "repository": "s0fractal/warrant", "trust": src.trust, "profile": src.profile})
    p = put("package.json", pkg)
    code, ans = run([p, "--config", v3])
    check("U14", code == 0 and ans == ask(pkg, src)[1], "--config: a file holding the trust and the profile gives the answer the two files give", (code, ans))

    same = []
    for recv in (src, other):
        ins = api.call(Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"store": str(Repo().dot), "trust": put("t.json", recv.trust),
                                                                                    "profile": put("p.json", recv.profile)}}}),
                       "handoff", {"workspace": "w", "op": "inspect", "package": dict(challenged, roots=sorted([d, "ab" * 32])), "alone": True}).get("ok", {})
        ans = ask(challenged, recv)[1]
        cap, r = ins.get("roots", {}).get(d, {}), root(ans, d)
        same.append(bool(cap) and ins.get("roots", {}).get("ab" * 32) == {"id": "ab" * 32, "kind": "unavailable"} and cap.get("guard") == r.get("guard") and cap.get("lineage") == {k: (r.get("lineage") or {}).get(k) for k in cap.get("lineage", {})}
                    and all(cap.get(k) == r.get(k) for k in ("kind", "schema", "actor", "at", "basis")) and ins.get("package") == ans.get("package"))
    check("U15", same == [True, True], "the agent's `handoff inspect` of a package alone and `warrant verify` read it through one reader: "
          "the same digest, node, guard and lineage, under the sender's profile and under another; a root the package does not "
          "carry reads unavailable there too", same)
    return src, pkg, d


@kept
def more_reliance_cases():
    w = Repo(roles=dict(ROLES, migrator=["carol"]))
    r = R.record("entity", "bob", w.t, {"state": "open", "statement": "carried over", "serves": []}, "obligation@1")
    mid, line = R.line(r, None)
    w.store.add_lines([line])
    hm = w.blob(C.canon({"map": [[mid, ["11" * 32], []]]}))
    m = w.put("carol", "attest", {"target": hm, "verdict": "migrated"}, R.MIGRATION, refs=[hm])
    pkg = export(w, mid).get("package", {})
    code, ans = ask(pkg, w)
    plain = Receiver(w.trust, {"warrant": "profile/3", "roles": {k: v for k, v in w.profile["roles"].items() if k != "migrator"}})
    code2, ans2 = ask(pkg, plain)
    check("U16", code == 0 and root(ans, mid).get("basis") == "MIGRATED" and ans.get("authenticity", {}).get("migrated") == 1
          and ans.get("authenticity", {}).get("migrations") == [{"attest": m, "actor": "carol", "records": 1}]
          and f"authenticity: 1 record unsigned, vouched for by migration {m[:12]} of carol, a migrator in your profile: that "
              "actor's word, not the writers' signatures" in ans.get("not_established", [])
          and f"reliance: {mid[:12]} (obligation@1, state open) is the effective version of its lineage; it carries no guard and stands "
              "as filed by bob, unsigned, on a migration's word" in ans.get("established", [])
          and code2 == 1 and root(ans2, mid).get("why_not") == ["UNAVAILABLE"] and root(ans2, mid).get("rejected") == "UNSIGNED"
          and ans2.get("authenticity", {}).get("rejected") == {mid: "UNSIGNED"},
          "a record a migration vouches for: relied on by a receiver whose profile has that migrator, and said to be the "
          "migrator's word, not a signature; for another receiver it is no admitted record", (code, ans, code2, ans2))

    done = w.entity("alice", "obligation@1", {"state": "open", "statement": "signed work beside it", "serves": []})
    exp = export(w, done)
    light = exp.get("package", {})
    heavy = dict(light, lines=sorted(light["lines"] + [x for x in pkg["lines"] if R.rid(json.loads(x)["record"]) == m]), blobs=pkg["blobs"])
    (c1, a1), (c2, a2) = ask(light, w), ask(heavy, w)
    kinds = {json.loads(x)["record"]["schema"] for x in light["lines"]}
    check("U46", R.MIGRATION not in kinds and light["blobs"] == {} and len(heavy["lines"]) == len(light["lines"]) + 1 and hm in heavy["blobs"]
          and c1 == c2 == 0 and a1.get("roots") == a2.get("roots") and bool(a1.get("roots")) and a1.get("execution") == a2.get("execution")
          and a2.get("integrity", {}).get("bytes", 0) - a1.get("integrity", {}).get("bytes", 0) > len(C.canon({"map": [[mid, ["11" * 32], []]]})),
          "a migration travels with the records it vouches for: a package of signed records alone carries neither its attest nor "
          "its map, and reads the same, root for root, as the package with both put back", (kinds, c1, c2, a1.get("roots") == a2.get("roots")))

    q = Repo()
    first = q.entity("alice", "obligation@1", {"state": "open", "statement": "first", "serves": []})
    q.attest("bob", q.entity("alice", "obligation@1", {"state": "done", "statement": "first", "serves": []}, lineage=first))
    second = q.entity("alice", "obligation@1", {"state": "open", "statement": "second", "serves": []})
    q.attest("bob", q.entity("alice", "obligation@1", {"state": "done", "statement": "second", "serves": []}, lineage=second, requires=[first]))
    third = q.entity("alice", "obligation@1", {"state": "open", "statement": "third", "serves": []})
    d3 = q.entity("alice", "obligation@1", {"state": "done", "statement": "third", "serves": []}, lineage=third, requires=[second])
    q.attest("bob", d3)
    home = q.report()
    code, ans = ask(export(q, d3).get("package", {}), q)
    check("U47", home["lineages"][third]["state"] == "done" and home["versions"][d3]["guard"] == "MET"
          and code == 0 and root(ans, d3).get("guard", {}).get("guard") == "MET" and root(ans, d3).get("guard", {}).get("waiting") == []
          and root(ans, d3).get("lineage", {}).get("state") == "done" and ans.get("integrity", {}).get("records") == 5 + 9,
          "a closure that requires other lineages closed travels with their closing versions and the acceptances of those, "
          "through every lineage they require in turn: handed over alone it reads as at home (observed on 9509b865: 8 of this "
          "repository's 35 accepted obligations read PENDING from their own package, the requirement's root carried and its "
          "closure left behind)", (code, root(ans, d3).get("guard"), ans.get("integrity")))

    u = Repo()
    u.entity("alice", "obligation@1", {"state": "open", "statement": "another matter", "serves": []})
    o = u.entity("alice", "obligation@1", {"state": "open", "statement": "task", "serves": []})
    code, ans = ask(export(u, o).get("package", {}), u)
    check("U17", code == 0 and ans.get("completeness", {}).get("unanchored") == 1 and root(ans, o).get("guard", {}).get("guard") == "NONE"
          and "completeness: 1 signed record naming an earlier record of its writer that the package does not hold: the writers' "
              "own order is not witnessed here" in ans.get("not_established", []),
          "a record whose writer's previous record the package does not hold: the writers' own order is not established", (code, ans))

    src, h, o, d, a = base()
    pkg = export(src, d).get("package", {})
    two = Receiver(src.trust, {"warrant": "profile/3", "roles": dict(src.profile["roles"], **{"schema/author": ["alice", "carol"]}),
                               "quorum": {"schema/author": 2}})
    code, ans = ask(pkg, two)
    ex = ans.get("execution", {})
    check("U18", code == 1 and root(ans, d).get("why_not") == ["UNAVAILABLE"] and root(ans, d).get("rejected") == "INVALID"
          and ex.get("schemas") == {} and ex.get("quorum") == 2 and sorted(ex.get("schemas_pending", {}).values()) ==
          ["claim@1", "finding@1", "goal@1", "obligation@1", "pr-head@1"] and sorted(ex.get("invalid", [])) == sorted([o, d])
          and ans.get("authenticity", {}).get("rejected") == {}
          and "execution: 5 schemas short of your quorum of 2 schema/author, counted for nothing: claim@1, finding@1, goal@1, "
              "obligation@1, pr-head@1" in ans.get("not_established", [])
          and "execution: 2 records that fit no schema you count: left out" in ans.get("not_established", []),
          "a receiver whose quorum of schema authors the package's schemas do not reach: they count for nothing, and so does "
          "the root; a record that fits no counted schema is not listed as a bad signature", (code, ans))

    stranger = K.Key.from_seed_hex("a7" * 32)
    cr = R.record("challenge", f"key:{stranger.public}", src.t + 1, {"target": d, "statement": "a stranger's thesis"}, refs=[d])
    cid, line = R.line(cr, stranger)
    src.store.add_lines([line])
    code, ans = ask(export(src, d).get("package", {}), src)
    ch = root(ans, d).get("challenges", {}).get(cid, {})
    check("U19", code == 0 and ans.get("authenticity", {}).get("named_keys") == 1 and ans.get("authenticity", {}).get("signed") == 9
          and ch.get("counted") is False and ch.get("stands") is False and ch.get("actor") == f"key:{stranger.public}"
          and "authenticity: 8 records signed with a key your trust binds to the record's actor; each signature verified here" in ans.get("established", [])
          and "authenticity: 1 challenge signed with the key its actor names itself by; the signature verified here, and no "
              "trust says whose key it is" in ans.get("established", []),
          "a stranger's challenge under its own key: authentic as that key's and counted apart from the records your trust "
          "binds; a thesis, it does not stand", (code, ans))


# ---------------------------------------------------------------- pins

def pinned(roles=None, quorum=1):
    """A checkout with lib/code.py committed, and an obligation closed by a version waiting for `quorum` acceptors."""
    r = Repo(roles=roles, git_init=True)
    (r.root / "lib").mkdir()
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    x = r.commit("code")
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "task", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "task", "serves": []}, lineage=o,
                 guard={"quorum": quorum, "roles": ["roadmap/acceptor"], "match": ACCEPT, "requires": []})
    return r, x, git(r.root, "rev-parse", f"{x}:lib/code.py"), d


def at(r):
    """A copy of the checkout as it is now: what a kept run is repeated on."""
    d = Path(tempfile.mkdtemp(dir=TMP)) / "checkout"
    shutil.copytree(r.root, d, symlinks=True)
    return str(d)


def pins_of(ans, d):
    return root(ans, d).get("pins", {})


@kept
def pin_cases():
    r, x, blob, d = pinned()
    a = r.attest("bob", d, commit=x, files={"lib/code.py": blob})
    pkg = export(r, d).get("package", {})
    fresh = at(r)
    tree = git(r.root, "rev-parse", f"{x}^{{tree}}")
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    y = r.commit("the file changes")
    stale = at(r)
    tree_y = git(r.root, "rev-parse", f"{y}^{{tree}}")
    code0, ans0 = ask(pkg, r, "--checkout", fresh)
    code1, ans1 = ask(pkg, r, "--checkout", stale)
    row = {"attest": a, "actor": "bob", "commit": x}
    check("U20", code0 == 0 and ans0.get("checkout") == {"tree": tree} and pins_of(ans0, d) == {"verdict": "FRESH", "acceptances": [
              dict(row, verdict="UNCHANGED", files=[{"path": "lib/code.py", "blob": blob, "verdict": "UNCHANGED", "detail": ""}])]}
          and f"pins: {d[:12]}: the acceptance {a[:12]} by bob names 1 file, the same bytes in your tree {tree[:12]}" in ans0.get("established", [])
          and code1 == 1 and root(ans1, d).get("why_not") == ["STALE"] and root(ans1, d).get("lineage", {}).get("reliance") == "STALE"
          and root(ans1, d).get("guard", {}).get("guard") == "MET" and ans1.get("checkout") == {"tree": tree_y}
          and pins_of(ans1, d) == {"verdict": "STALE", "acceptances": [
              dict(row, verdict="CHANGED", files=[{"path": "lib/code.py", "blob": blob, "verdict": "CHANGED", "detail": f"since {y[:12]}"}])]}
          and f"pins: {d[:12]}: the acceptance {a[:12]} by bob names 1 file; 1 file of them are other bytes in your tree {tree_y[:12]}"
          in ans1.get("not_established", [])
          and f"reliance: {d[:12]} is not relied on: the files its acceptances name are no longer those bytes in your tree" in ans1.get("not_established", []),
          "a pin compared with the receiver's checkout: the same bytes, exit 0; other bytes at the path, the root reads STALE "
          "and exit 1, with the first commit that changed the file", (code0, ans0, code1, ans1))

    code, ans = ask(pkg, r)
    check("U21", code == 1 and ans.get("checkout") is None and root(ans, d).get("why_not") == ["PINS_NOT_CHECKED"]
          and root(ans, d).get("lineage", {}).get("reliance") == "PINS_NOT_CHECKED" and pins_of(ans, d) == {"verdict": "NOT_CHECKED", "acceptances": [
              dict(row, verdict="NOT_CHECKED", files=[{"path": "lib/code.py", "blob": blob, "verdict": "NOT_CHECKED", "detail": ""}])]}
          and f"pins: {d[:12]}: the acceptance {a[:12]} by bob names 1 file; no checkout was given, so whether they are still "
              "those bytes is not checked" in ans.get("not_established", []),
          "a pin and no checkout: listed with its path and blob as not checked, and said so; the lineage reads PINS_NOT_CHECKED, "
          "never ELIGIBLE on pins nobody compared, and exit 1 (docs/V3.md §10; Codex bf09dd84)", (code, ans))

    def no_git(*_a, **_k):
        raise FileNotFoundError("git")
    empty = tempfile.mkdtemp(dir=TMP)
    code, ans = ask(pkg, r, "--checkout", stale, env={"PATH": empty}, patch=(P, "git", no_git))
    check("U22", code == 1 and root(ans, d).get("why_not") == ["PINS_NOT_CHECKED"] and ans.get("checkout") == {"tree": None}
          and pins_of(ans, d).get("verdict") == "NOT_CHECKED" and root(ans, d).get("lineage", {}).get("reliance") == "PINS_NOT_CHECKED"
          and f"pins: {d[:12]}: the acceptance {a[:12]} by bob names 1 file; git is not available here, so whether they are still "
              "those bytes is not checked" in ans.get("not_established", []),
          "a checkout asked for and no git to read it: the pins read not checked, never fresh, and exit 1", (code, ans))

    a2 = r.attest("bob", d, commit=y, files={"lib/code.py": git(r.root, "rev-parse", f"{y}:lib/code.py")})
    code, ans = ask(export(r, d).get("package", {}), r, "--checkout", stale)
    words = {x["attest"]: x["verdict"] for x in pins_of(ans, d).get("acceptances", [])}
    check("U23", code == 0 and pins_of(ans, d).get("verdict") == "FRESH" and words == {a: "CHANGED", a2: "UNCHANGED"},
          "accepted again at the new bytes: the earlier acceptance stays stale in the package and the root is fresh", (code, ans))

    m, mx, mblob, md = pinned()
    ma = m.attest("bob", md, commit=mx, files={"lib/code.py": mblob})
    git(m.root, "mv", "lib/code.py", "lib/перенесено.py")
    m.commit("the file moves, its bytes unchanged")
    code, ans = ask(export(m, md).get("package", {}), m, "--checkout", at(m))
    files = (pins_of(ans, md).get("acceptances") or [{}])[0].get("files")
    check("U24", code == 0 and pins_of(ans, md).get("verdict") == "FRESH"
          and files == [{"path": "lib/code.py", "blob": mblob, "verdict": "MOVED", "detail": "now at lib/перенесено.py"}]
          and any(s.startswith(f"pins: {md[:12]}: the acceptance {ma[:12]} by bob names 1 file, the same bytes in your tree ")
                  and s.endswith(", 1 at another path") for s in ans.get("established", [])),
          "a file moved with its bytes unchanged: fresh, at its new path, exit 0", (code, ans))

    both = dict(ROLES, **{"roadmap/acceptor": ["bob", "carol"]})
    got = {}
    for quorum in (1, 2):
        q, qx, qblob, qd = pinned(roles=both, quorum=quorum)
        q.attest("bob", qd, commit=qx, files={"lib/code.py": qblob})
        q.attest("carol", qd)
        (q.root / "lib" / "code.py").write_text("X = 3\n")
        q.commit("the file changes")
        code, ans = ask(export(q, qd).get("package", {}), q, "--checkout", at(q))
        got[quorum] = (code, pins_of(ans, qd).get("verdict"), root(ans, qd).get("why_not"), root(ans, qd).get("guard", {}).get("accepted_by"),
                       len(pins_of(ans, qd).get("acceptances", [])))
    check("U25", got[1] == (0, "FRESH", [], ["bob", "carol"], 1),
          "a stale pin beside an acceptance that names no files, quorum 1: the guard is still met by the one who named none, exit 0", got[1])
    check("U26", got[2] == (1, "STALE", ["STALE"], ["bob", "carol"], 1),
          "a stale pin beside an acceptance that names no files, quorum 2: the guard is no longer met by two, exit 1", got[2])

    q, qx, qblob, qd = pinned(roles=both, quorum=2)
    (q.root / "lib" / "other.py").write_text("Y = 1\n")
    qy = q.commit("another file")
    other = git(q.root, "rev-parse", f"{qy}:lib/other.py")
    q.attest("bob", qd, commit=qx, files={"lib/code.py": qblob})
    q.attest("carol", qd, commit=qy, files={"lib/other.py": other})
    from warrant import claims as CL
    import tools_test as TT
    q.trust["keys"][CL.CHECKER] = [TT.CHECKER_KEY.public]
    q.write_config()
    TT.put_as(q, CL.CHECKER, {"target": qd, "verdict": "accept", "commit": qy, "closure": CL.ALONE,
                              "files": {"lib/other.py": other}}, [qd])
    (q.root / "lib" / "code.py").write_text("X = 4\n")
    q.commit("bob's file changes")
    whole = {"warrant": V.PACKAGE, "roots": [qd], "blobs": {}, "lines": [b.decode().strip() for b in q.store.snapshot().raw]}
    code, ans = ask(whole, q, "--checkout", at(q))       # every line: an export leaves the checker's word out
    check("U48", code == 1 and pins_of(ans, qd).get("verdict") == "STALE" and root(ans, qd).get("why_not") == ["STALE"]
          and {x["actor"]: x["verdict"] for x in pins_of(ans, qd).get("acceptances", [])}
          == {"bob": "CHANGED", "carol": "UNCHANGED", CL.CHECKER: "UNCHANGED"},
          "a guard of two, one of its acceptances stale, beside a fresh one by the claims checker, which holds none of its "
          "roles: the checker's word (named by a declared runner's rule, `alone/1`) is listed and fills no place in the quorum, exit 1", (code, ans))

    e, ex, _, ed = pinned()
    ea = e.attest("bob", ed, commit=ex, files={})
    epkg = export(e, ed).get("package", {})
    code, ans = ask(epkg, e, "--checkout", at(e))
    code2, ans2 = ask(epkg, e)
    check("U27", code == 1 and root(ans, ed).get("why_not") == ["STALE"]
          and pins_of(ans, ed) == {"verdict": "STALE", "acceptances": [{"attest": ea, "actor": "bob", "commit": ex, "verdict": "UNKNOWN", "files": []}]}
          and f"pins: {ed[:12]}: the acceptance {ea[:12]} by bob names its files in no form that can be compared" in ans.get("not_established", [])
          and code2 == 1 and pins_of(ans2, ed).get("verdict") == "NOT_CHECKED",
          "an acceptance whose `files` names nothing that can be compared: with a checkout it is not fresh, exit 1; without one "
          "its pins are not checked, exit 1 too", (code, ans, code2))

    s, sx, _, sd = pinned()
    sa = s.attest("bob", sd)
    s.attest("bob", sd, verdict="seen", commit=sx, files={"lib/code.py": "0" * 40})
    code, ans = ask(export(s, sd).get("package", {}), s, "--checkout", at(s))
    check("U43", code == 0 and root(ans, sd).get("accepted") == [{"attest": sa, "actor": "bob", "roles": ["roadmap/acceptor"]}]
          and pins_of(ans, sd) == {"verdict": "NONE", "acceptances": []},
          "an attest by the acceptor that does not match the guard is not behind the root: not listed as an acceptance, and the "
          "files it names are no pin", (code, ans))

    n = Repo(git_init=True)
    no = n.entity("alice", "obligation@1", {"state": "open", "statement": "task", "serves": []})
    code, ans = ask(export(n, no).get("package", {}), n, "--checkout", at(n))
    check("U28", code == 0 and pins_of(ans, no) == {"verdict": "NONE", "acceptances": []}
          and f"pins: {no[:12]}: no acceptance behind it names files: nothing ties it to your tree" in ans.get("not_established", []),
          "a checkout given and no acceptance that names files: nothing was compared, and the answer says so", (code, ans))


# ---------------------------------------------------------------- refusals, and the command line

@kept
def refusal_cases():
    src, pkg, d = had(reliance_cases)

    def refused(data, *more):
        code, ans = ask(data, src, *more)
        return code, (ans.get("refused") or {}).get("code"), ans

    def text(**members):
        return json.dumps(dict(pkg, **members)).encode()
    hb = next(iter(pkg["blobs"]))
    got = {"not JSON": refused(b"{not json"), "not UTF-8": refused(b"\xff\xfe{}"), "an array": refused(b"[]"), "empty": refused(b""),
           "another version": refused(text(warrant="package/2")), "a member more": refused(text(note="x")),
           "a member less": refused(json.dumps({k: v for k, v in pkg.items() if k != "blobs"}).encode()),
           "a root that is no id": refused(text(roots=["zz"])), "a root with a newline": refused(text(roots=[d + "\n"])),
           "lines not a list": refused(text(lines="x")), "a line not a string": refused(text(lines=[1])),
           "a float": refused(text(roots=[1.5])), "NaN": refused(json.dumps(pkg).encode().replace(b'"roots": [', b'"roots": [NaN, ', 1)),
           "not base64": refused(text(blobs={hb: "@@@"})), "a blob that is no string": refused(text(blobs={hb: 5})),
           "a blob with a newline after it": refused(text(blobs={hb: pkg["blobs"][hb] + "\n"})),
           "a blob with text after it": refused(text(blobs={hb: pkg["blobs"][hb] + "!"})),
           "a blob padded once more": refused(text(blobs={hb: pkg["blobs"][hb] + "="})),
           "a blob under another name": refused(text(blobs={"00" * 32: pkg["blobs"][hb]})),
           "a blob under no hash": refused(text(blobs={"x": base64.b64encode(b"x").decode()})),
           "a line that is no record": refused(text(lines=pkg["lines"] + ["{}"])),
           "two lines that are no records": refused(text(lines=pkg["lines"] + ["{}", "x"]))}
    want = {"not JSON": "NOT_JSON", "not UTF-8": "NOT_JSON", "an array": "NOT_A_PACKAGE", "empty": "NOT_JSON",
            "another version": "NOT_A_PACKAGE", "a member more": "NOT_A_PACKAGE", "a member less": "NOT_A_PACKAGE",
            "a root that is no id": "NOT_A_PACKAGE", "a root with a newline": "NOT_A_PACKAGE", "lines not a list": "NOT_A_PACKAGE",
            "a line not a string": "NOT_A_PACKAGE", "a float": "NOT_A_PACKAGE", "NaN": "NOT_A_PACKAGE", "not base64": "BAD_BASE64",
            "a blob that is no string": "BAD_BASE64", "a blob with a newline after it": "BAD_BASE64", "a blob with text after it": "BAD_BASE64",
            "a blob padded once more": "BAD_BASE64", "a blob under another name": "BAD_BLOB", "a blob under no hash": "BAD_BLOB",
            "a line that is no record": "BAD_LINE", "two lines that are no records": "BAD_LINE"}
    shaped = all(c == 1 and a.get("rely") is False and a.get("roots") == {} and a.get("package") is None and a.get("established") == []
                 and a.get("not_established") == [f"integrity: the package was refused and nothing in it was assessed: {a['refused']['why']}"]
                 for c, _, a in got.values() if a.get("refused"))
    check("U29", {k: v[1] for k, v in got.items()} == want and shaped
          and got["two lines that are no records"][2]["refused"]["why"] == "2 line(s) of the package are not records"
          and got["a member more"][2]["refused"]["why"] == "a package is {warrant: package/3, roots, lines, blobs}",
          "a malformed package is refused whole, exit 1, with the code of what is wrong and nothing assessed",
          {k: v[:2] for k, v in got.items() if v[1] != want[k]} or got)

    twice = json.dumps(pkg).encode().replace(b'"roots": [', b'"roots": [], "roots": [', 1)
    first = json.dumps(pkg).encode().replace(b'"roots": [', b'"roots": ["' + ("cd" * 32).encode() + b'"], "roots": [', 1)
    env = json.loads(pkg["lines"][0])
    inner = C.canon(env).decode().replace('"at":', '"at":0,"at":', 1)
    floated = C.canon(env).decode().replace(f'"at":{env["record"]["at"]}', f'"at":{env["record"]["at"]}.0', 1)
    got = {"a member twice": refused(twice), "a member twice, the first another": refused(first),
           "a record's member twice": refused(text(lines=pkg["lines"] + [inner])),
           "a float in a record": refused(text(lines=pkg["lines"] + [floated])),
           "a lone surrogate in a line": refused(json.dumps(pkg).encode().replace(b'"lines": [', b'"lines": ["\\ud800", ', 1))}
    check("U30", {k: v[:2] for k, v in got.items()} == {"a member twice": (1, "NOT_JSON"), "a member twice, the first another": (1, "NOT_JSON"),
                                                         "a record's member twice": (1, "BAD_LINE"), "a float in a record": (1, "BAD_LINE"),
                                                         "a lone surrogate in a line": (1, "BAD_LINE")}
          and inner != C.canon(env).decode() and floated != C.canon(env).decode(),
          "a package reads one way or not at all: a member named twice (in the package or in a record), a float in a record "
          "and a line that is not UTF-8 are refused, never read by one reader's convention", {k: v[:2] for k, v in got.items()})

    code, why, ans = refused(text(lines=[pkg["lines"][0] + "\n"] + pkg["lines"][1:]))
    check("U31", (code, why) == (1, "BAD_LINE") and ans["refused"]["why"] == "1 line(s) of the package are not records",
          "a line with a second newline is refused: it would be the same record under another package digest", (code, why))

    raw = json.dumps(pkg).encode()
    fits, _, a_fits = refused(raw, "--max-bytes", str(len(raw)))
    over, why, a_over = refused(raw, "--max-bytes", str(len(raw) - 1))
    inner = V.verify(raw, src.trust, src.profile, limit=len(raw) - 1)
    check("U32", fits == 0 and a_fits.get("refused") is None and (over, why) == (1, "TOO_LARGE")
          and a_over["refused"]["why"] == f"the package is larger than {len(raw) - 1} bytes"
          and (inner.get("refused") or {}).get("code") == "TOO_LARGE" and inner.get("rely") is False,
          "a package larger than --max-bytes is refused, exit 1; one of exactly that size is read", (fits, over, why, inner.get("refused")))

    t, p, k = put("trust.json", src.trust), put("profile.json", src.profile), put("package.json", pkg)
    bare = tempfile.mkdtemp(dir=TMP)
    git(bare, "init", "-q")
    lines = {"no receiver": [k], "a trust and no profile": [k, "--trust", t], "a configuration and a trust": [k, "--config", t, "--trust", t, "--profile", p],
             "a configuration and a profile": [k, "--config", put("v3.json", {"trust": src.trust, "profile": src.profile}), "--profile", p],
             "no package": ["--trust", t, "--profile", p], "a package that is not there": [k + ".none", "--trust", t, "--profile", p],
             "a trust that is not there": [k, "--trust", t + ".none", "--profile", p], "a trust that is no trust": [k, "--trust", p, "--profile", p],
             "a profile that is no JSON": [k, "--trust", t, "--profile", put("p.json", b"{")],
             "a trust naming a member twice": [k, "--trust", put("t.json", json.dumps(src.trust).encode().replace(b'"keys": {', b'"keys": {}, "keys": {', 1)), "--profile", p],
             "a configuration with no profile": [k, "--config", t], "a root that is no id": [k, "--trust", t, "--profile", p, "--require", "abc"],
             "a root in capitals": [k, "--trust", t, "--profile", p, "--require", d.upper()],
             "a checkout with no commit": [k, "--trust", t, "--profile", p, "--checkout", bare],
             "a checkout that is not there": [k, "--trust", t, "--profile", p, "--checkout", bare + ".none"],
             "an option it does not have": [k, "--trust", t, "--profile", p, "--store", "x"],
             "a limit of nothing": [k, "--trust", t, "--profile", p, "--max-bytes", "0"],
             "a time before time": [k, "--trust", t, "--profile", p, "--as-of", "-1"]}
    got = {n: (run(argv)[0], RUNS[-1][2]) for n, argv in lines.items()}
    check("U33", all(v == (2, b"") for v in got.values()),
          "a command line or a file of the receiver's own that cannot be read: exit 2 and no answer, never the code of a verdict",
          {n: v for n, v in got.items() if v != (2, b"")})

    def agent(package, **limits):
        cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": dict({"repo": str(src.root)}, **({"limits": limits} if limits else {}))}})
        out = api.call(cfg, "handoff", {"workspace": "w", "op": "inspect", "package": package, "alone": True})
        return out.get("error"), out.get("message")
    got = {"shape": agent(dict(pkg, note="x")), "base64": agent(dict(pkg, blobs={hb: "@@@"})), "name": agent(dict(pkg, blobs={"00" * 32: pkg["blobs"][hb]})),
           "line": agent(dict(pkg, lines=pkg["lines"] + ["{}"])), "size": agent(pkg, store_bytes=100)}
    check("U44", got["shape"] == ("BAD_REQUEST", "a package is {warrant: package/3, roots, lines, blobs}")
          and got["base64"][0] == "BAD_REQUEST" and got["base64"][1] == "a blob is not base64"
          and got["name"] == ("BAD_REQUEST", "a blob is not named by its hash") and got["line"] == ("BAD_REQUEST", "1 line(s) of the package are not records")
          and got["size"] == ("RESOURCE_LIMIT", "the package exceeds the workspace's store_bytes"),
          "the agent's handoff refuses a malformed package with the codes and words it had before the core read packages", got)

    deep = Repo()
    lines, prev, before = deep.store.lines(), E.head(deep.store.snapshot(), deep.trust, "alice")["id"], None
    for n in range(130):                   # signed lines made here, chained by hand: 260 appends would each rewrite the store
        r = R.record("entity", "alice", deep.t + n, {"state": "open", "statement": f"link {n}", "serves": []}, "obligation@1", None, (), None, prev)
        lo, line = R.line(r, KEYS["alice"])
        lines.append(line)
        g = R.guard(1, ["roadmap/acceptor"], ACCEPT, [before] if before else [])
        r = R.record("entity", "alice", deep.t + n, {"state": "done", "statement": f"link {n}", "serves": []}, "obligation@1", lo, (), g, lo)
        last, line = R.line(r, KEYS["alice"])
        lines.append(line)
        prev, before = last, lo
    chain = {"warrant": "package/3", "roots": [last], "lines": [x.decode().rstrip("\n") for x in lines], "blobs": {}}
    shallow = dict(chain, lines=chain["lines"][:5 + 2 * 128], roots=[R.rid(json.loads(chain["lines"][5 + 2 * 128 - 1])["record"])])
    fits = refused(shallow)
    code, why, ans = refused(chain)
    check("U45", (code, why) == (1, "LIMITS") and ans["refused"]["why"] == "the package is beyond the engine's limits"
          and fits[1] is None and fits[2].get("integrity", {}).get("records") == 5 + 2 * 128,
          "a package beyond the engine's limits (requirements nested 130 deep) is refused, exit 1: a refusal, not an error; "
          "one nested 128 deep is read", (code, why, fits[:2]))

    def broken(*_a, **_k):
        raise RuntimeError("the verifier's own defect")
    code, ans = run([k, "--trust", t, "--profile", p], keep=False, patch=(V, "verify", broken))
    check("U34", code == 3 and ans == {}, "an error of the verifier itself: exit 3 and no answer, never the 1 of a refusal", (code, ans))


# ---------------------------------------------------------------- one answer, by three doors

def shape_cases():
    for section in (reliance_cases, more_reliance_cases, pin_cases, refusal_cases):
        had(section)
    bad = []
    for argv, code, text, _ in RUNS:
        if not text:
            if code not in (2,):
                bad.append((argv, "no answer and exit", code))
            continue
        ans = json.loads(text)
        ok = (text == C.canon(ans) + b"\n" and set(ans) == TOP and ans["warrant"] == "verify/3" and ans["rely"] is (code == 0) and code in (0, 1)
              and all(set(r) == ROOT_MEMBERS and r["rely"] is (not r["why_not"]) for r in ans["roots"].values())
              and ans["rely"] is (bool(ans["roots"]) and all(r["rely"] for r in ans["roots"].values()))
              and (ans["refused"] is None) is (ans["package"] is not None) and sorted(ans["roots"]) == ans["asked"]["roots"] or ans["refused"]
              and ans["rely"] is False and code == 1)
        if not ok:
            bad.append((argv, code))
    n = sum(1 for r in RUNS if r[2])
    check("U35", not bad and n >= 40, f"each of {n} answers is one canonical line with the same members, `rely` is the exit status, and a "
          "root is relied on exactly when nothing says why not", bad[:3])


@kept
def operator_cases():
    """Operators and model families behind a version, by the receiver's own operators/1 (roadmap WAR-2, 62d7d9a01909): the
    runs are repeated by warrant_verify.py (U37, U38), so both report the same counts."""
    from warrant import graph as G
    src = Repo(roles=dict(ROLES, **{"roadmap/acceptor": ["bob", "carol", "dave"], "replayer": ["carol", "dave"]}))
    o = src.entity("alice", "obligation@1", {"state": "open", "statement": "task", "serves": []})
    d = src.entity("alice", "obligation@1", {"state": "done", "statement": "task", "serves": []}, lineage=o)
    src.attest("bob", d)
    src.attest("carol", d)
    pkg = export(src, d).get("package")

    def behind(actors):
        doc = {"warrant": G.OPERATORS, "actors": actors}
        code, ans = ask(pkg, src, "--operators", put("operators.json", doc))
        said = [x for k in ("established", "not_established") for x in ans.get(k, []) if x.startswith("behind: ")]
        return code, root(ans, d).get("behind"), said, ans
    who = {"alice": {"operator": "ann"}, "bob": {"operator": "ben", "family": "qwen"}, "carol": {"operator": "ben", "family": "qwen"}}
    code, b, said, ans = behind(who)
    check("OP1", code == 0 and b and b["accepted"] == {"actors": ["bob", "carol"], "operators": ["ben"], "families": ["qwen"], "unnamed": []}
          and b["author"]["operators"] == ["ann"] and said == [f"behind: {d[:12]}: accepted by 2 actor(s) of 1 operator(s) (ben) and 1 model family(ies) (qwen)"],
          "two keys of one operator behind one acceptance each are one operator and one family", (code, b, said))
    plain_code, plain = ask(pkg, src)
    for k in ("established", "not_established"):
        ans[k] = [x for x in ans.get(k, []) if not x.startswith("behind: ")]
    digest = ans["receiver"].pop("operators", None)
    root(ans, d).pop("behind", None)
    check("OP2", plain_code == code and plain == ans and isinstance(digest, str),
          "--operators adds the digest of the file, each root's `behind` and its sentences, and changes nothing else of the answer", (plain, ans))
    _, b, said, _ = behind({"bob": who["bob"]})
    check("OP3", b and b["accepted"]["operators"] == ["ben"] and b["accepted"]["unnamed"] == ["carol"]
          and any("carol accepted it" in x and "not counted" in x for x in said),
          "an actor the file does not name is named as such and adds no operator: nothing says it is apart from the others", (b, said))
    _, b, said, _ = behind(dict(who, alice={"operator": "ben"}))
    check("OP4", any("its author's own (ben)" in x for x in said), "acceptances by its author's own operator alone are named so", (b, said))
    c = src.put("eve", "challenge", {"target": d, "statement": "wrong"}, refs=[d])
    src.put("carol", "attest", {"target": c, "verdict": "reproduces", "on": d}, refs=[c, d])
    src.put("dave", "attest", {"target": c, "verdict": "does_not_reproduce", "on": d}, refs=[c, d])
    code, ans = ask(export(src, d).get("package"), src, "--operators", put("operators.json", {"warrant": G.OPERATORS, "actors": dict(who, dave={"operator": "dan"})}))
    b = root(ans, d).get("behind") or {}
    check("OP5", code == 1 and {i: t["operators"] for i, t in b.get("reproduced", {}).items()} == {c: ["ben"]},
          "the operators behind each reproduced challenge are counted the same way", (code, b))
    b_key, c_key = ([k.public] for k in (KEYS["bob"], KEYS["carol"]))
    _, b, _, _ = behind({"bob": {"operator": "ben", "keys": b_key}, "carol": {"operator": "cy", "keys": b_key}})
    _, b2, _, _ = behind({"bob": {"operator": "ben", "keys": b_key}, "carol": {"operator": "cy", "keys": b_key + c_key}})
    check("OP11", b and b["accepted"]["operators"] == ["ben"] and b["accepted"]["unnamed"] == ["carol"] and b2["accepted"]["operators"] == ["ben", "cy"],
          "an entry that states keys names its actor only when the trust binds the name to those keys", (b, b2))
    bad = [{"warrant": G.OPERATORS, "actors": {"bob": {"operator": "ben", "keys": []}}}, {"warrant": G.OPERATORS, "actors": {"bob": {"operator": "ben", "keys": "ab" * 32}}},
           {"warrant": G.OPERATORS, "actors": {"bob": {"operator": "ben", "keys": ["AB" * 32]}}},
           {"warrant": G.OPERATORS, "actors": {"bob": {"family": "qwen"}}}, {"warrant": G.OPERATORS, "actors": {"bob": {"operator": 1}}},
           {"warrant": G.OPERATORS, "actors": {"bob": {"operator": "ben", "model": "x"}}}, {"warrant": "operators/2", "actors": {}}, [], {"actors": {}},
           {"warrant": G.OPERATORS, "actors": {"bob": {"operator": "\ud800"}}}, {"warrant": G.OPERATORS, "actors": {"": {"operator": "b"}}}]
    codes = [ask(pkg, src, "--operators", put("operators.json", x))[0] for x in bad]
    check("OP6", codes == [2] * len(bad), "an operators file of another shape is the receiver's own mistake: exit 2, never an answer", codes)
    keys, acts = dict(src.trust["keys"], **{"\ud800": src.trust["keys"]["bob"]}), dict(src.profile["roles"], replayer=["\ud800"])
    codes = [run([put("p.json", pkg), "--trust", put("t.json", t), "--profile", put("f.json", f)])[0]
             for t, f in ((dict(src.trust, keys=keys), src.profile), (src.trust, dict(src.profile, roles=acts)))]
    check("OP8", codes == [2, 2], "a lone surrogate in a name of the trust or the profile is the receiver's file too: exit 2, not 3", codes)


def single_cases():
    for section in (reliance_cases, more_reliance_cases, pin_cases, refusal_cases, operator_cases):
        had(section)
    built = BUILD.build()
    src, order = BUILD.closure()
    digest = {n: hashlib.sha256((ROOT / "warrant" / (n + ".py")).read_bytes()).hexdigest() for n in order}
    missing = [n for n in order if "SOURCES[\"" + n + "\"] = r'''" + src[n] + "'''" not in built
               or "\"warrant/" + n + ".py\": \"" + digest[n] + "\"" not in built]
    check("U36", SINGLE.read_text(encoding="utf-8") == built and {"engine", "jcs", "keys", "records", "store", "shapes", "verify"} <= set(order)
          and not missing,
          "warrant_verify.py is what tools/build_verify.py builds: every module `warrant verify` imports, byte for byte, with its digest", missing)

    def repeat(flags):
        out = []
        for argv, code, text, env in RUNS:
            p = subprocess.run([sys.executable, *flags, str(SINGLE), *argv], capture_output=True, check=False, env=dict(os.environ, **env))
            if (p.returncode, p.stdout) != (code, text):
                out.append((argv[-3:], code, p.returncode, p.stderr.decode()[-200:], p.stdout[:200]))
        return out
    probe = "import cryptography, sys; sys.stdout.write(cryptography.__name__)"
    has = {flags: subprocess.run([sys.executable, *flags.split(), "-c", probe], capture_output=True, check=False).stdout == b"cryptography"
           for flags in ("-I", "-I -S")}
    with_lib = repeat(["-I"])
    check("U37", has["-I"] and not with_lib and len(RUNS) >= 60,
          f"the one file, with the cryptography library: the same bytes and exit status as `warrant verify` on each of {len(RUNS)} runs", with_lib[:3])
    without = repeat(["-I", "-S"])
    check("U38", not has["-I -S"] and not without,
          f"the one file with the standard library alone (python3 -I -S: no cryptography to import): the same bytes and exit "
          f"status on each of {len(RUNS)} runs", without[:3])

    argv, code, text, env = RUNS[0]
    p = subprocess.run([sys.executable, "-m", "warrant", "verify", *argv], capture_output=True, check=False, cwd=ROOT)
    check("U39", (p.returncode, p.stdout) == (code, text) and code == 0, "`warrant verify` is the same command by the package's own door", p.stderr[-300:])

    work = Path(tempfile.mkdtemp(dir=TMP))
    held = Path(argv[0]).parent
    before = sorted(x.name for x in held.iterdir())
    for cmd in ([sys.executable, "-I", "-S", str(SINGLE)], [sys.executable, "-m", "warrant", "verify"]):
        subprocess.run([*cmd, *argv], capture_output=True, check=False, cwd=work, env=dict(os.environ, PYTHONPATH=str(ROOT)))
    check("U40", list(work.iterdir()) == [] and sorted(x.name for x in held.iterdir()) == before,
          "a run writes nothing: not where it runs, not beside the package", (list(work.iterdir()), before))


# ---------------------------------------------------------------- Ed25519 with the standard library alone

DRIVER = """
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("warrant_verify_file", sys.argv[1])
one = importlib.util.module_from_spec(spec)
spec.loader.exec_module(one)
one._signatures()
one._load()
import cryptography
keys = sys.modules["warrant.keys"]
rows = json.load(sys.stdin)
json.dump({"library": cryptography.__version__,
           "valid": [keys.verify(k, s, bytes.fromhex(m)) for k, s, m in rows]}, sys.stdout)
"""


def pure(public_hex, sig_hex, message):
    """warrant/keys.py's verify, over the one file's Ed25519 instead of the library's."""
    if not (S.hex64(public_hex) and S.hex128(sig_hex)):
        return False
    raw = bytes.fromhex(public_hex)
    return not K.weak_public_key(raw) and SINGLE_SOURCE.ed25519_verify(raw, bytes.fromhex(sig_hex), message)


def signature_cases():
    pack = json.loads((ROOT / "third_party" / "primitives" / "vectors" / "verify-sig.json").read_text())["vectors"]
    vectors = [(v["id"], v["input"]["key"], v["input"]["sig"], v["input"]["warrant_id"], v["expect"]["valid"])
               for v in pack if v["input"].get("alg", "ed25519") == "ed25519"]
    edge = json.loads((ROOT / "tests" / "vectors" / "ed25519-edge.json").read_text())["vectors"]
    vectors += [(v["why"][:40], v["key"], v["sig"], v["warrant_id"], v["valid"]) for v in edge]
    rows = [(k, s, K.sig_message(i).hex()) for _, k, s, i, _ in vectors]
    p = subprocess.run([sys.executable, "-I", "-S", "-c", DRIVER, str(SINGLE)], input=json.dumps(rows).encode(), capture_output=True, check=False)
    got = json.loads(p.stdout) if p.returncode == 0 else {}
    wrong = [v[0] for v, valid in zip(vectors, got.get("valid", [])) if valid != v[4]]
    here = [v[0] for v in vectors if pure(v[1], v[2], K.sig_message(v[3])) != v[4]]
    check("U41", got.get("library") == "none: the standard library" and len(got.get("valid", [])) == len(vectors) and len(edge) == 5
          and len(vectors) >= 30 and not wrong and not here and sum(v[4] for v in vectors) == 6,
          f"the one file's Ed25519, with no cryptography library: the {len(vectors) - 5} Ed25519 vectors of the primitives pack (the "
          "small-order and non-canonical keys among them) and the five cofactorless edge signatures", (wrong, here, p.stderr[-300:]))

    rng = random.Random(20261110)
    order = 2**252 + 27742317777372353535851937790883648493
    cases = []
    for n in range(48):
        seed = rng.randbytes(32)
        key = K.Key.from_seed_hex(seed.hex())
        msg = rng.randbytes(rng.randrange(0, 96))
        sig = bytes.fromhex(key.sign(msg))
        pub = bytes.fromhex(key.public)
        cases.append(("valid", pub, sig, msg))
        for part, data in (("sig", sig), ("key", pub), ("msg", msg or b"\0")):
            i = rng.randrange(len(data) * 8)
            bent = bytes(b ^ (1 << (i % 8)) if j == i // 8 else b for j, b in enumerate(data))
            cases.append((f"one bit of the {part}", bent if part == "key" else pub, bent if part == "sig" else sig,
                          bent if part == "msg" else msg))
        s = int.from_bytes(sig[32:], "little")
        if s + order < 2**256:
            cases.append(("S + L", pub, sig[:32] + (s + order).to_bytes(32, "little"), msg))
        cases.append(("a random signature", pub, rng.randbytes(64), msg))
        cases.append(("a random key", rng.randbytes(32), sig, msg))
        h = hashlib.sha512(seed).digest()
        a = (int.from_bytes(h[:32], "little") & ((1 << 254) - 8)) | (1 << 254)
        for name, r_bytes in (("R the identity, S = h*a", (1).to_bytes(32, "little")),
                              ("R the identity written as y = p + 1", (2**255 - 18).to_bytes(32, "little")),
                              ("R of order two, S = h*a", (2**255 - 20).to_bytes(32, "little"))):
            k = int.from_bytes(hashlib.sha512(r_bytes + pub + msg).digest(), "little") % order
            cases.append((name, pub, r_bytes + (k * a % order).to_bytes(32, "little"), msg))
    differ, yes = [], {}
    for name, pub, sig, msg in cases:
        lib, mine = K.verify(pub.hex(), sig.hex(), msg), pure(pub.hex(), sig.hex(), msg)
        yes[name] = yes.get(name, 0) + lib
        if lib != mine:
            differ.append((name, pub.hex(), sig.hex(), msg.hex(), lib, mine))
    check("U42", not differ and yes.get("valid") == 48 and yes.get("R the identity, S = h*a") == 48 and yes.get("S + L") == 0
          and yes.get("R the identity written as y = p + 1") == 0 and yes.get("one bit of the sig") == 0 and len(cases) >= 450,
          f"the one file's Ed25519 and the cryptography library agree on {len(cases)} signatures made here: valid ones, one bit "
          "changed in the signature, key or message, S + L, a small-order R that the cofactorless equation accepts and its "
          "non-canonical spelling that it refuses", (differ[:2], yes))


def merkle_cases():
    """warrant.merkle: the roots of a store and the proofs a reader checks against a root alone (stage 3)."""
    rnd = random.Random(7)
    ok = True
    for n in list(range(0, 18)) + [33, 64, 100]:
        leaves = [bytes(rnd.getrandbits(8) for _ in range(32)) for _ in range(n)]
        r = M.root(leaves)
        for i in range(n):
            ok &= M.included(r, n, i, leaves[i], M.path(leaves, i))
            ok &= not M.included(r, n, i, leaves[i][::-1], M.path(leaves, i)) or leaves[i] == leaves[i][::-1]
            ok &= n < 2 or not M.included(r, n, (i + 1) % n, leaves[i], M.path(leaves, i))
    for n in range(1, 10):                               # at no other index at all, below the tree or past it, nor by part of its path
        leaves = [bytes([j]) * 32 for j in range(n)]
        r = M.root(leaves)
        for j in range(n):
            way = M.path(leaves, j)
            ok &= [i for i in range(-3 * n, 4 * n) if M.included(r, n, i, leaves[j], way)] == [j]
            ok &= not any(M.included(r, n, j, leaves[j], x) for x in (way[:-1], way[1:], [*way, r]) if x != way)
    one = [b"x" * 32]
    ok &= M.included(M.root(one), 1, 0, one[0], []) and not M.included(M.root(one), True, 0, one[0], [])   # a size is an int, not a bool
    check("WT1 every leaf of a tree of 0 to 100 leaves is proved at its index by its audit path, and the same path "
          "proves no other bytes and no other index (RFC 9162 hashing; the empty tree's root is SHA-256 of nothing)",
          ok and M.root([]) == hashlib.sha256(b"").hexdigest() and M.root([b""]) == hashlib.sha256(b"\x00").hexdigest())
    r = Repo()
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
    a = r.attest("bob", d)
    c = r.put("bob", "challenge", {"target": d, "statement": "no"}, refs=[d])
    for k in range(6):                                   # more targets, so d's leaf has neighbours on both sides
        x = r.entity("alice", "obligation@1", {"state": "open", "statement": f"t{k}", "serves": []})
        r.attest("bob", x)
    snap = r.store.snapshot()
    roots = M.roots(snap)
    said = M.check(M.prove_said(snap, d), roots["index"])
    keys = [t for t, _ in M.index_entries(snap)]
    p = keys.index(d)
    near = lambda j: M.prove_said(snap, keys[j])["in"]
    skip = dict(M.prove_said(snap, d), **{"in": None, "before": near(p - 1) if p > 0 else None,
                                          "after": near(p + 1) if p + 1 < len(keys) else None})
    above = dict(M.prove_said(snap, d), **{"in": None, "before": near(p + 1), "after": near(p + 2)}) if p + 2 < len(keys) \
        else dict(M.prove_said(snap, d), **{"in": None, "before": near(p - 2), "after": near(p - 1)})
    none = M.check(M.prove_said(snap, a), roots["index"])
    after = M.check(M.prove_said(snap, o), roots["index"])
    rec_in, rec_out = M.check(M.prove_record(snap, d), roots["records"]), M.check(M.prove_record(snap, "f" * 64), roots["records"])
    forged = dict(M.prove_said(snap, d), **{"in": None, "before": None, "after": M.prove_said(snap, d)["in"]})
    other = M.check(M.prove_said(snap, d), "0" * 64)
    low, high = M.prove_said(snap, "0" * 64), M.prove_said(snap, "f" * 64)
    ends = (M.check(low, roots["index"]) == (True, []) and low["before"] is None and low["after"]["i"] == 0
            and M.check(high, roots["index"]) == (True, []) and high["after"] is None and high["before"]["i"] == len(keys) - 1)
    not_first = dict(low, after=near(1))                 # "below the first leaf", shown with the second one
    not_last = dict(high, before=near(len(keys) - 2))    # "above the last leaf", shown with the one before it
    lied = M.prove_said(snap, d)
    lied["in"]["said"] = [x for x in lied["in"]["said"] if x[1] != c]   # the leaf's bytes kept, its list edited
    check("WT2 the reverse index's leaf for a version says every attest and challenge against it, and that of a version that has a "
          "later one names it; a record nothing targets is proved absent by its neighbours; a record is proved in or out of the records tree; a leaf passed "
          "off as a neighbour of itself, neighbours that skip its leaf (not adjacent), two on the same side of it, a list that is not the "
          "one the leaf's digest names, a key below the first leaf or above the last shown by a leaf that is not the "
          "first or the last, or a proof against another root, proves nothing; at the ends the one neighbour does",
          said == (True, sorted([["attest", a], ["challenge", c]])) and none == (True, []) and after == (True, [["version", d]]) and rec_in == (True, True)
          and rec_out == (True, False) and M.check(forged, roots["index"])[0] is False and other[0] is False
          and 0 < p < len(keys) - 1 and M.check(skip, roots["index"])[0] is False and M.check(above, roots["index"])[0] is False
          and M.check(lied, roots["index"])[0] is False and M.check(M.prove_said(snap, d), roots["index"], len(keys) + 1)[0] is False
          and ends and M.check(not_first, roots["index"])[0] is False and M.check(not_last, roots["index"])[0] is False,
          (said, none, rec_in, rec_out, other, p, len(keys)))


def witness_repo():
    """A repository whose profile names carol `witness`: the snapshot@1 schema, a closed obligation accepted by bob and
    challenged by him, carol's first snapshot. (repo, d, challenge, snapshot, trust, profile)."""
    r = Repo(roles=dict(ROLES, witness=["carol"]), base=TMP, git_init=True)
    r.put("alice", "schema", SN.SCHEMA)
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
    r.attest("bob", d)
    c = r.put("bob", "challenge", {"target": d, "statement": "no"}, refs=[d])
    for k in range(5):                                   # other targets: the index has leaves on both sides of d's
        x = r.entity("alice", "obligation@1", {"state": "open", "statement": f"t{k}", "serves": []})
        r.attest("bob", x)
    r.commit("the store")
    s1 = SN.witness(RP.Repo(r.root), "carol", KEYS["carol"])
    r.commit("carol witnesses it")
    cfg = json.loads((r.dot / "v3.json").read_text())
    return r, d, c, s1, cfg["trust"], cfg["profile"]


def anchored_store(name, carol=True):
    """A repository with a self-signed rules@1 genesis (an identity), in Git; without carol's key in its trust when
    `carol` is False."""
    from warrant import gate as GT
    r = Repo(base=TMP, git_init=True, name=name)
    if not carol:
        r.trust = dict(r.trust, keys={a: k for a, k in r.trust["keys"].items() if a != "carol"})
        r.write_config(name)
    r.put("alice", "schema", GT.RULES_SCHEMA)
    r.put("bob", "entity", dict(json.loads((r.dot / "v3.json").read_text()), state="in force"), GT.RULES)
    r.commit("genesis")
    return r


def anchor_cases():
    a, b = anchored_store("s0fractal/a", carol=False), anchored_store("s0fractal/b")
    b.put("alice", "schema", AN.SCHEMA)
    rb = RP.Repo(b.root)
    x = a.entity("alice", "obligation@1", {"state": "open", "statement": "x", "serves": []})
    a.commit("x")
    k1 = AN.witness(rb, a.root, "carol", KEYS["carol"])
    y = a.entity("alice", "obligation@1", {"state": "open", "statement": "y", "serves": []})
    a.commit("y")
    k2 = AN.witness(rb, a.root, "carol", KEYS["carol"])
    rep = rb.report()
    b1, b2 = rep["_recs"][k1]["body"], rep["_recs"][k2]["body"]
    first = AN.ids_of(rb.store.snapshot().blob(b1["added"]))
    second = AN.ids_of(rb.store.snapshot().blob(b2["added"]))
    held = AN.check(rb, a.root)
    lines = (a.dot / "records.jsonl").read_bytes().splitlines(True)
    (a.dot / "records.jsonl").write_bytes(b"".join(l for l in lines if R.rid(json.loads(l)["record"]) != x))
    a.commit("history rewritten: x dropped")
    gone = AN.check(rb, a.root)
    refused = refused_code(lambda: AN.witness(rb, a.root, "carol", KEYS["carol"]))
    check("AN1 an anchor lies in another store: each version names the witnessed store's identity, commit and records "
          "root, and its `added` blob holds only the ids gained since the version before, so the lineage's blobs make "
          "that root; a later store that lacks an anchored record is NOT HELD with the id named, and the witness refuses "
          "to sign it (ANCHOR_REWRITTEN)",
          rep["_recs"][k2]["lineage"] == k1 and b1["store"] == b2["store"] and x in first and y in second
          and y not in first and not set(first) & set(second) and b2["size"] == len(first) + len(second)
          and held["holds"] and held["anchors"][0]["held"] == b2["size"] and not gone["holds"]
          and gone["anchors"][0]["missing"] == [x] and refused == "ANCHOR_REWRITTEN" and held["one_account"] == [],
          (held, gone, refused))
    (a.dot / "records.jsonl").write_bytes(b"".join(lines))
    a.commit("restored")
    forged = b.put("carol", "entity", dict(b2, added=b.blob(b"\x00" * 32), commit=git(a.root, "rev-parse", "HEAD")),
                   AN.NAME, lineage=k2)
    broken = AN.check(rb, a.root)
    self_ = refused_code(lambda: AN.witness(rb, b.root, "carol", KEYS["carol"]))
    c = anchored_store("s0fractal/c")
    rc = RP.Repo(c.root)
    c.put("alice", "schema", AN.SCHEMA)
    AN.witness(rc, b.root, "carol", KEYS["carol"])
    own = AN.check(rc, b.root)
    none = AN.check(rc, a.root)
    check("AN2 an anchor whose blobs do not make the records root it signed is caught by `check`, not counted as held; "
          "a store does not anchor itself (ANCHOR_SELF); a witness whose key the witnessed store's own trust binds is "
          "named (`one_account`: its anchor is that account's word); a store this one does not anchor is not held",
          not broken["holds"] and "do not make" in (broken["anchors"][0]["problem"] or "") and forged
          and self_ == "ANCHOR_SELF" and own["holds"] and own["one_account"] == ["carol"]
          and not none["holds"] and none["anchors"] == [], (broken, self_, own, none))


def anchor_in_source_cases():
    """An anchor a source of the store holds has its blob there: it is read from there, whoever checks it or goes on from it."""
    from warrant import gate as GT
    from warrant import public_anchor as PA
    from world import moved_to_source
    a = anchored_store("s0fractal/sa", carol=False)
    b = Repo(name="s0fractal/sb", git_init=True)
    b.put("alice", "schema", GT.RULES_SCHEMA)
    b.put("bob", "entity", dict(json.loads((b.dot / "v3.json").read_text()), state="in force"), GT.RULES)
    b.put("alice", "schema", AN.SCHEMA)
    b.attest("bob", b.put("alice", "schema", PA.SCHEMA))
    b.commit("rules")
    base, rb = b.store.lines(), RP.Repo(b.root)
    AN.witness(rb, a.root, "carol", KEYS["carol"])
    pending = bytes([PA.OP_ATTEST]) + PA.TAG_PENDING + PA.encode_varbytes(PA.encode_varbytes(b"https://calendar.example"))
    ots = PA.build_ots_file(M.roots(SN.at_commit(b.root, git(b.root, "rev-parse", "HEAD")))["records"], pending)
    PA.record_anchor(rb, "carol", KEYS["carol"], ots)
    moved_to_source(b, base, "carol")
    held, stamps = AN.check(rb, a.root), PA.check(rb)
    a.entity("alice", "obligation@1", {"state": "open", "statement": "later", "serves": []})
    a.commit("later")
    try:
        on = AN.witness(rb, a.root, "carol", KEYS["carol"])
    except RP.Failed as e:
        on = e.code
    asked = []
    from warrant_agent import public_anchor as UP
    with mock.patch.object(UP, "upgrade_proof", lambda records, blob, *_: asked.append(blob)):
        UP.upgrade_store(rb, "carol", KEYS["carol"])
    check("AN10 an anchor and a stamp that a source holds are checked, gone on from and upgraded with the blobs of that source",
          held["holds"] and stamps["holds"] and S.hex64(on) and AN.check(rb, a.root)["holds"] and asked == [ots],
          (held, [x["problem"] for x in stamps["anchors"]], on, asked))


def seen_and_gone_cases():
    """What became of a record that somebody saw, asked of each who may have seen it: an anchor in another store, a stamp, the checkout's
    history, a witness's snapshot. They gave different answers until 2026-12-31 (experiments/one-rule/seen.py)."""
    from warrant import public_anchor as PA
    from warrant import removed as RV
    from warrant import sources as SRC
    from warrant_agent import rely as RL
    from world import moved_to_source
    b = anchored_store("s0fractal/seen-b")
    b.put("alice", "schema", AN.SCHEMA)
    rb = RP.Repo(b.root)

    def spoiled(sig):
        return dict(sig, ed25519=("0" if sig["ed25519"][0] != "0" else "1") + sig["ed25519"][1:])

    def world(what):
        a = anchored_store("s0fractal/seen-" + what.replace(" ", "-"), carol=False)
        a.put("alice", "schema", SN.SCHEMA)
        base = a.store.lines()
        x = a.entity("bob", "obligation@1", {"state": "open", "statement": "x", "serves": []})
        file, lines = a.dot / "records.jsonl", a.store.lines()
        mine = [ln for ln in lines if R.rid(json.loads(ln)["record"]) == x]
        rest = [ln for ln in lines if ln not in mine]
        env = json.loads(mine[0])
        bare = b"".join(C.canon(dict(env, sig=None)) + b"\n" if ln in mine else ln for ln in lines)
        if what == "signed later, taken off":       # the same ids, first without the signature, then with it (Codex 5f5d19bc)
            file.write_bytes(bare)
            a.commit("x before it was signed")
            file.write_bytes(b"".join(lines))
        a.commit("x is seen")
        seen = git(a.root, "rev-parse", "HEAD")
        AN.witness(rb, a.root, "carol", KEYS["carol"])
        if what == "taken off as another left":     # the ids seen come back after others were there, and x without its signature
            a.entity("bob", "obligation@1", {"state": "open", "statement": "y", "serves": []})
            a.commit("another came")
        if what in ("signed later, taken off", "taken off as another left"):
            file.write_bytes(bare)
        elif what in ("spoiled", "taken off"):
            env["sig"] = spoiled(env["sig"]) if what == "spoiled" else None
            file.write_bytes(b"".join(C.canon(env) + b"\n" if ln in mine else ln for ln in lines))
        elif what in ("source", "source, unsigned here"):
            moved_to_source(a, base, "bob")
            if what != "source":
                a.store.write_lines([*a.store.lines(), C.canon(dict(env, sig=None)) + b"\n"])
        elif what != "nothing":
            file.write_bytes(b"".join(rest))
        if what == "archive":
            (a.dot / "archive" / "2026-12").mkdir(parents=True)
            (a.dot / "archive" / "2026-12" / "records.jsonl").write_bytes(mine[0])
        a.commit("what became of x")
        return a, x, seen

    def answers(a, x, seen):
        repo, now = RP.Repo(a.root), git(a.root, "rev-parse", "HEAD")
        doc, own, root = json.loads((a.dot / "v3.json").read_text()), repo.store.snapshot(), M.roots(SN.at_commit(a.root, seen))
        named = SRC.config_doc(a.root)
        whole, rows = SRC.with_sources(a.root, own, named, trust=doc["trust"], profile=doc["profile"])
        history = RV.removed(a.root, RV.losses(a.root), whole, own.raw, doc["trust"], SRC.places(own, named, rows, doc["trust"], doc["profile"]))
        there = RV.at(a.root, now, SN.at_commit(a.root, now), doc)
        return [x in AN.check(rb, a.root)["anchors"][0]["missing"], x in PA.against_history(repo, {root["records"]: None})[root["records"]]["missing"],
                x in [g["id"] for g in history["records"]], x in there.told([x], lambda: SN.at_commit(a.root, seen))["missing"]], there.where([x])[x]
    worlds = {w: world(w) for w in ("nothing", "deleted", "spoiled", "taken off", "archive", "source", "source, unsigned here",
                                    "signed later, taken off", "taken off as another left")}
    got = {w: answers(*of) for w, of in worlds.items()}
    check("AN11 an anchor, a stamp, the checkout's history and a witness's snapshot say the same of a record they saw: lost when it was deleted, or its "
          "signature spoiled or taken off since; held when it lies in the store's own archive or moved to a source, also when a copy without its signature stayed",
          got == {"nothing": ([False] * 4, RV.HELD), "deleted": ([True] * 4, RV.GONE), "spoiled": ([True] * 4, RV.UNSIGNED),
                  "taken off": ([True] * 4, RV.UNSIGNED), "archive": ([False] * 4, RV.ARCHIVED), "source": ([False] * 4, RV.MOVED), "source, unsigned here": ([False] * 4, RV.MOVED),
                  "signed later, taken off": ([True] * 4, RV.UNSIGNED), "taken off as another left": ([True] * 4, RV.UNSIGNED)}, got)

    rep, blob, trust = rb.report(), rb.read().blob, rb.config()[0]
    told = {}
    for w in ("taken off", "source"):
        a, x, _ = worlds[w]
        doc = json.loads((a.dot / "v3.json").read_text())
        whole = SRC.with_sources(a.root, a.store.snapshot(), SRC.config_doc(a.root))[0]
        out = AN.against(rep, blob, trust, AN.identity_of(a.store.snapshot(), doc)[0], RV.Now(whole, doc["trust"]))
        row = out["anchors"][0]
        told[w] = (out["holds"], row["missing"], row["moved"], row["unsigned"], AN._state(row), RL._anchor_lines([dict(out, address="b", by="receiver")])[0])
    check("AN12 a store read by its address, where no older commit is asked: a record that stands without its signature is counted so, and is "
          "not called gone, since an id names no signature; one a source serves is held, and the line says where",
          told["taken off"][:4] == (True, [], 0, 1) and "1 here with no signature that counts" in told["taken off"][4] and "1 here with no" in told["taken off"][5]
          and told["source"][:4] == (True, [], 1, 0) and "1 moved to a source" in told["source"][4] and "1 moved to a source" in told["source"][5], told)

    signs = {w: "".join(d for _, d in SN.holds(SN.at_commit(a.root, seen), RV.at(a.root, git(a.root, "rev-parse", "HEAD"), SN.at_commit(
        a.root, git(a.root, "rev-parse", "HEAD")), json.loads((a.dot / "v3.json").read_text())))) for w, (a, _x, seen) in worlds.items()}
    check("AN14 a witness of snapshots signs only a store that still holds, signed among its own, all it held before: a challenge laid in the "
          "archive or moved to a source would leave its index unsaid; the refusal says where the record went",
          signs["nothing"] == "" and all(signs[w] for w in signs if w != "nothing") and "in the store's own archive" in signs["archive"]
          and all("moved to a source" in signs[w] for w in signs if w.startswith("source")), signs)
    codes = {}
    for w, (a, _x, _seen) in worlds.items():
        try:
            AN.witness(rb, a.root, "carol", KEYS["carol"])
            codes[w] = "filed"
        except RP.Failed as e:
            codes[w] = e.code + (" moved" if "moved to a source" in str(e) else "")
    check("AN13 a witness signs no store that lacks what its anchors hold, a signature spoiled or taken off among it; one whose record "
          "moved is refused too, for its lineage makes the root of the store's own records, and is told where the record went; a copy left here keeps that root whole",
          codes == {"nothing": "filed", "archive": "ANCHOR_REWRITTEN", "source": "ANCHOR_REWRITTEN moved", "source, unsigned here": "filed",
                    **dict.fromkeys(("deleted", "spoiled", "taken off", "signed later, taken off", "taken off as another left"), "ANCHOR_REWRITTEN")}, codes)


def anchor_rely_cases():
    """`warrant-agent rely` reads anchors: the store asked about is checked in each store anchoring it, named by the
    receiver (--anchor) or by the publisher (v3.json `anchors`), each read over HTTP(S) under its own rules."""
    import functools
    import http.server
    from warrant_agent import rely as RL
    a, b = anchored_store("s0fractal/ra", carol=False), anchored_store("s0fractal/rb")
    c = anchored_store("s0fractal/rc")
    b.put("alice", "schema", AN.SCHEMA)
    x = a.entity("alice", "obligation@1", {"state": "open", "statement": "the anchored duty", "serves": []})
    y = a.entity("alice", "obligation@1", {"state": "open", "statement": "a later duty", "serves": []})
    a.commit("x, y")
    AN.witness(RP.Repo(b.root), a.root, "carol", KEYS["carol"])

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass
    srvs, urls = [], {}
    for k, r in (("a", a), ("b", b), ("c", c)):
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(r.root)))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        srvs.append(s)
        urls[k] = f"http://127.0.0.1:{s.server_address[1]}/"
    from warrant_agent.errors import AgentError

    def ask(*anchors):
        try:
            return RL.answer(urls["a"], x[:12], anchors=list(anchors), allow={"127.0.0.1"})
        except AgentError as e:                    # an anchor that cannot be read must not stop the answer
            return {"answered": [{"verdict": f"refused {e.code}", "why": ""}], "anchored": [{}, {}]}
    try:
        held = ask(urls["b"])
        elsewhere = ask(urls["c"], "http://127.0.0.1:1/")
        lines = (a.dot / "records.jsonl").read_bytes().splitlines(True)
        (a.dot / "records.jsonl").write_bytes(b"".join(ln for ln in lines if R.rid(json.loads(ln)["record"]) != y))
        rewritten = ask(urls["b"])
        unasked = ask()
        doc = json.loads((a.dot / "v3.json").read_text())
        (a.dot / "v3.json").write_text(json.dumps(dict(doc, anchors=[urls["b"]])))
        declared = ask()
        text = RL.text(rewritten)
    finally:
        for s in srvs:
            s.shutdown()
    hv, rv = held["answered"][0], rewritten["answered"][0]
    check("AN3 `warrant-agent rely --anchor B` checks the store asked about in B: every record B's anchor names still "
          "served, the verdict stands and the anchor is named held; a record gone from it (history rewritten) turns every "
          "answered lineage DO NOT RELY with the missing id named; the publisher's v3.json `anchors` are read the same "
          "way (by: publisher); without an anchor the rewritten store answers as if nothing happened",
          hv["verdict"] != "DO NOT RELY" and held["anchored"][0]["holds"] and held["anchored"][0]["by"] == "receiver"
          and held["anchored"][0]["anchors"][0]["held"] == held["anchored"][0]["anchors"][0]["held"] > 0
          and rv["verdict"] == "DO NOT RELY" and "rewritten" in rv["why"] and y[:12] in rv["why"]
          and rewritten["anchored"][0]["anchors"][0]["missing"] == [y]
          and unasked["answered"][0]["verdict"] == hv["verdict"] and unasked["anchored"] == []
          and (declared["anchored"] or [{}])[0].get("by") == "publisher" and declared["answered"][0]["verdict"] == "DO NOT RELY"
          and "1 record(s) gone" in text, (held, rewritten, unasked, declared))
    c_row, gone = elsewhere["anchored"]
    check("AN4 a store that anchors nothing of the one asked about is named (no anchors), one that cannot be read is "
          "named NOT READ, and neither changes the verdict: absence of an anchor is not evidence of a rewrite",
          c_row.get("anchors") == [] and not c_row.get("holds") and "not_read" in gone
          and elsewhere["answered"][0]["verdict"] == hv["verdict"], elsewhere)


def anchor_address_cases():
    """`warrant anchor witness|check --of ADDRESS`: a witness anchors a store it reads over HTTP(S), with no clone."""
    import functools
    import http.server
    a, b = anchored_store("s0fractal/ha", carol=False), anchored_store("s0fractal/hb")
    b.put("alice", "schema", AN.SCHEMA)
    rb = RP.Repo(b.root)
    x = a.entity("alice", "obligation@1", {"state": "open", "statement": "served", "serves": []})
    a.commit("x")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(a.root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    from warrant_agent import anchor as AA
    url, ok = f"http://127.0.0.1:{srv.server_address[1]}/", AA.reader({"127.0.0.1"})
    try:
        k = AN.witness(rb, url, "carol", KEYS["carol"], read=ok)
        by_clone = AN.read(a.root)
        held = AN.check(rb, url, read=ok)
        lines = (a.dot / "records.jsonl").read_bytes().splitlines(True)
        (a.dot / "records.jsonl").write_bytes(b"".join(ln for ln in lines if R.rid(json.loads(ln)["record"]) != x))
        gone = AN.check(rb, url, read=ok)
        closed = refused_code(lambda: AN.check(rb, url, read=AA.reader()))
        pinned = refused_code(lambda: AN.check(rb, url, commit="0" * 40, read=ok))
    finally:
        srv.shutdown()
    body = rb.report()["_recs"][k]["body"]
    r = M.roots(by_clone[1])
    check("AN5 `--of ADDRESS`: a witness anchors a store it reads over HTTP(S), no clone: the anchor names the same "
          "identity, records root, size and digest as one read from a clone of it (a root that serves no commits names "
          "none), `check` by address finds it held, and NOT HELD with the id named once a record is gone; a host of the "
          "witness's own network is refused unless allowed, and --commit is refused where no commits are served",
          body["store"] == by_clone[2] and body["records"] == r["records"] and body["size"] == r["size"]["records"]
          and body["digest"] == by_clone[1].digest and body["commit"] == "" and held["holds"]
          and not gone["holds"] and (gone["anchors"] or [{}])[0].get("missing") == [x]
          and closed == "ANCHOR_READ" and pinned == "BAD_REQUEST", (body, held, gone, closed, pinned))


def anchor_init_cases():
    """`warrant anchor init`: a witness's store of its own, which counts anchor@1 under rules only the witness holds."""
    from warrant import graph as G
    a = anchored_store("s0fractal/ia", carol=False)
    a.entity("alice", "obligation@1", {"state": "open", "statement": "i", "serves": []})
    a.commit("i")
    w = Path(tempfile.mkdtemp(dir=TMP)) / "witness"
    try:
        ids = AN.init(w, "carol", KEYS["carol"], "s0fractal/witness")
    except ST.Refused as e:                       # a store that could not take its own rules
        return check("AN7 `warrant anchor init` makes a witness's store of its own", False, str(e))
    rw = RP.Repo(w)
    rep = rw.report()
    ident = G.identity(rep, rw.store.snapshot())["identity"]
    k = AN.witness(rw, a.root, "carol", KEYS["carol"])
    held = AN.check(rw, a.root)
    again = refused_code(lambda: AN.init(w, "carol", KEYS["carol"], "s0fractal/witness"))
    with contextlib.redirect_stdout(io.StringIO()) as out:
        try:
            cli = AN.run(["--root", str(w), "check", "--of", str(a.root)])
        except Exception as e:                     # the command must run, not only its functions (#603 shipped a KeyError)
            cli = repr(e)
    cli_text = out.getvalue()
    check("AN7 `warrant anchor init` makes a witness's store of its own: its rules@1 genesis is its identity (self-signed, "
          "not the witnessed store's), it counts anchor@1 with the witness its one schema author, an anchor filed there "
          "is held, and a second init over it is refused (ANCHOR_INIT)",
          len(ids) == 3 and ident == ids[2] and ident != AN.read(a.root)[2] and "anchor@1" in rep["schemas"]
          and not rep["rejected"] and k in rw.report()["_recs"] and held["holds"] and again == "ANCHOR_INIT",
          (ids, ident, rep["schemas"], rep["rejected"], held, again))
    check("AN8 the command `warrant anchor check --of CLONE` answers what check() does: HELD, exit 0, each anchor named",
          cli == 0 and ": HELD" in cli_text and "anchored records held" in cli_text, (cli, cli_text))


def witness_walk_cases():
    """A package its maker cut, over stores no one chose: with the witness, relied on only where the whole store is."""
    goal = lambda k, st: {"state": st, "key": k, "text": "q", "established": ["e"]}
    guard = lambda *needs: {"roles": ["roadmap/acceptor"], "quorum": 1, "match": {"verdict": "accept"}, "requires": sorted(needs)}
    wrong, seen = [], {"both": 0, "refused": 0, "own version hidden": 0, "required version hidden": 0, "said hidden": 0}
    for seed in range(4):
        rnd = random.Random(seed)
        r, _, _, _, T, Pf = witness_repo()
        made = []
        for i in range(9):
            needs = [rnd.choice(made)] if made and rnd.random() < .6 else []
            v = L = r.entity("alice", "goal@1", goal(f"W{i}", "met"), guard=guard(*needs), refs=needs)
            made.append(L)
            for _ in range(3):
                act = rnd.random()
                if act < .5:
                    r.attest("bob", v)
                elif act < .7:
                    v = r.entity("alice", "goal@1", goal(f"W{i}", rnd.choice(["met", "open", "withdrawn"])), lineage=v,
                                 guard=rnd.choice([None, guard(*needs)]))
                elif act < .8:
                    r.put("eve", "challenge", {"target": v, "statement": "no"}, refs=[v])
        r.commit("a history")
        rp = RP.Repo(r.root)
        s = SN.witness(rp, "carol", KEYS["carol"])
        rep = rp.report()
        of = {v: L for L, x in rep["lineages"].items() for v in x["versions"]}
        for v in [v for v in of if of[v] in made]:
            w = SN.prove(rp, s, [v])
            whole = V.verify(package_of(r, [v]), T, Pf, witness=w)["rely"]
            mine = [i for i in G.frame(rep, [of[v]]) if i != v]
            rest = [i for i in of if i not in mine and of[i] in made and i != v]          # what the root does not rest on
            for k in range(5):
                of_these = rest if k == 0 else mine
                drop = set(rnd.sample(of_these, min(len(of_these), rnd.choice([1, 1, 2]))))
                got = V.verify(package_of(r, [v], drop), T, Pf, witness=w)
                if got["rely"] and not whole:
                    wrong.append((seed, v[:12], sorted(x[:12] for x in drop)))
                seen["both" if got["rely"] else "refused"] += 1
                hidden = [x for x in drop if x in got["absence"]["missing"]]
                seen["said hidden"] += any(x not in of for x in hidden)
                seen["own version hidden"] += any(of.get(x) == of[v] for x in hidden)
                seen["required version hidden"] += any(x in of and of[x] != of[v] for x in hidden)
    check("WT13 over random stores, a package its maker took records out of is relied on with the witness only where the whole "
          "store's is, whatever was taken out: a challenge, an acceptance, a later version of the root or of what it requires",
          not wrong and min(seen.values()) > 2, (wrong[:3], seen))


def witness_later_cases():
    """A later version left out of the package (found by a random walk, 2026-12-23: the index held attests and challenges only)."""
    r, _, _, _, T, Pf = witness_repo()
    met = {"state": "met", "key": "Q", "text": "q", "established": ["e"]}
    guard = lambda *needs: {"roles": ["roadmap/acceptor"], "quorum": 1, "match": {"verdict": "accept"}, "requires": sorted(needs)}
    need, named = (r.entity("alice", "goal@1", dict(met, key=k), guard=guard()) for k in ("N", "M"))
    root = r.entity("alice", "goal@1", met, guard=guard(need), refs=[named, need])
    for v in (need, named, root):
        r.attest("bob", v)
    r.commit("a goal that requires one and names another")
    rp = RP.Repo(r.root)
    ask = lambda s, drop=(), w=None: V.verify(package_of(r, [root], drop), T, Pf, witness=w or SN.prove(rp, s, [root]))
    before = ask(SN.witness(rp, "carol", KEYS["carol"]))
    out = {}
    for k, v in (("named", named), ("need", need), ("root", root)):
        later = r.entity("alice", "goal@1", dict(met, state="withdrawn", key=k), lineage=v, guard=None)
        r.commit(f"{k} withdrawn")
        s = SN.witness(rp, "carol", KEYS["carol"])
        r.commit("seen")
        out[k] = (later, ask(s, {out[x][0] for x in out} | {later}))
    old = json.loads(json.dumps(SN.prove(rp, s, [root])))
    env = next(x for x in old["lines"] if R.rid(x["record"]) == old["use"])
    env["record"]["body"]["format"] = "merkle/1"
    old["use"] = R.rid(env["record"])
    env["sig"]["ed25519"] = KEYS["carol"].sign(R.SIG_DOMAIN + bytes.fromhex(old["use"]))
    old = ask(None, w=old)
    n, q, z = (out[k][1]["absence"] for k in ("named", "need", "root"))
    check("WT12 a later version left out of the package is missing when it is of the root's lineage or of one the root "
          "requires, and the package is not relied on; one of a lineage the frame only names is said (`later`) and changes "
          "nothing; a snapshot of the older index, which held no later versions, shows no absence",
          before["rely"] and out["named"][1]["rely"] and n["later"] == [out["named"][0]] and not n["missing"]
          and any("later version" in x and x.startswith("absence:") for x in out["named"][1]["not_established"])
          and not out["need"][1]["rely"] and q["missing"] == [out["need"][0]]
          and not out["root"][1]["rely"] and z["missing"] == sorted([out["need"][0], out["root"][0]])
          and not old["absence"]["holds"] and "merkle/1" in old["absence"]["why"], (before["rely"], n, q, z, old["absence"]))


THING_GUARD = {"roles": ["roadmap/acceptor"], "quorum": 1, "match": {"verdict": "accept"}, "requires": []}
THING = {"name": "thing@1", "fields": {"state": "str", "text": "str"}, "states": {"done": THING_GUARD}, "closed": ["done"], "successors": {}}


def witness_schema_cases():
    """What decides without lying in the frame (antigravity against the release of 3.0.0a15, 2026-12-24): the schemas its
    records are read under, and the migration that vouches for a record nobody signed."""
    def store():
        r = Repo(roles=dict(ROLES, witness=["carol"], migrator=["carol"], challenger=[*ROLES.get("challenger", []), "zed"]), base=TMP, git_init=True)
        r.put("alice", "schema", SN.SCHEMA)
        first = r.put("alice", "schema", THING)
        d = r.put("alice", "entity", {"state": "done", "text": "x"}, "thing@1", guard=THING_GUARD)
        r.attest("bob", d)
        r.commit("a thing, accepted")
        return r, first, d, None

    def asked(r, d, drop=(), trust=None, profile=None, blobs=()):
        cfg = json.loads((r.dot / "v3.json").read_text())
        rp = RP.Repo(r.root)
        s = SN.witness(rp, "carol", KEYS["carol"])
        w = SN.prove(rp, s, [d])
        r.commit("seen")
        held = r.store.snapshot().blobs
        out = []
        for x in (set(), set(drop)):
            pkg = json.loads(package_of(r, [d], x))
            pkg["blobs"] = {h: base64.b64encode(held[h]).decode() for h in blobs}
            out.append(V.verify(json.dumps(pkg).encode(), trust or cfg["trust"], profile or cfg["profile"], witness=w))
        return out

    def rival(r, body, lineage=None):
        """A second schema of a name: no writer files it beside the first, a merge brings it."""
        r.t += 1
        i, line = R.line(R.record("schema", "alice", r.t, body, lineage=lineage), KEYS["alice"])
        r.store.add_lines([line])
        r.known = None
        return i

    stricter = dict(THING, fields=dict(THING["fields"], reason="str"))
    seen = {}
    for how in ("later version", "renamed", "rival", "acceptance", "renamed, its acceptance"):
        r, first, d, _ = store()
        if "acceptance" in how:                      # the later version is there, and what backs it is not
            cfg = json.loads((r.dot / "v3.json").read_text())
            cfg["profile"]["quorum"] = {"schema/author": 2}
            cfg["profile"]["roles"]["schema/author"] = ["alice", "bob"]
            (r.dot / "v3.json").write_text(json.dumps(cfg))
            for i in [i for i, e in r.store.snapshot().lines.items() if e[0]["record"]["kind"] == "schema"]:
                r.attest("bob", i)
        body = dict(stricter, name="other@1") if "renamed" in how else stricter
        if how == "rival":
            hid = rival(r, body)
        else:
            hid = r.put("alice", "schema", body, lineage=first)
        if "acceptance" in how:
            hid = r.attest("bob", hid)
        r.commit(how)
        seen[how] = (hid, *asked(r, d, {hid}))
    check("WT14 a schema record left out of the package is missing, by name, when a record of the frame is read under its name: "
          "a later version (that renames it too), a rival of the same name, or the acceptance that makes such a version count; "
          "the whole package reads as the store does",
          all(not whole["rely"] and hid not in whole["absence"]["missing"] and not cut["rely"] and hid in cut["absence"]["missing"]
              for hid, whole, cut in seen.values()),
          {k: (h[:12], a["rely"], a["absence"], b["rely"], b["absence"]) for k, (h, a, b) in seen.items()})

    r, first, d, _ = store()
    old, line = R.line(R.record("challenge", "zed", r.t, {"target": d, "statement": "carried over"}, refs=[d]), None)
    r.store.add_lines([line])
    hm = r.blob(C.canon({"map": [[old, ["11" * 32], []]]}))
    vouch = r.put("carol", "attest", {"target": hm, "verdict": "migrated"}, R.MIGRATION, refs=[hm])
    r.commit("a challenge a migration carried")
    whole, cut = asked(r, d, {vouch}, blobs=[hm])
    cfg = json.loads((r.dot / "v3.json").read_text())
    alone = dict(cfg["profile"], roles={k: v for k, v in cfg["profile"]["roles"].items() if k != "migrator"})
    nobody, _ = asked(r, d, profile=alone, blobs=[hm])
    check("WT15 an unsigned record in the package whose migration was left out is missing, not `uncounted`: nobody's key could "
          "vouch for it; for a receiver whose profile lets nobody migrate it counts nowhere, and is uncounted",
          not whole["rely"] and whole["absence"]["holds"] and not cut["rely"] and cut["absence"]["missing"] == [old]
          and nobody["rely"] and nobody["absence"]["uncounted"] == [old],
          (whole["rely"], whole["absence"], cut["rely"], cut["absence"], nobody["rely"], nobody["absence"]))

    ended_key = K.Key.from_seed_hex("5a" * 32)
    pkg = json.dumps({"warrant": "package/3", "roots": [d], "blobs": {}, "lines": [x if R.rid(json.loads(x)["record"]) != old else R.line(json.loads(x)["record"], ended_key)[1].decode().rstrip("\n")
                                                                                 for x in (r.dot / "records.jsonl").read_text().splitlines() if R.rid(json.loads(x)["record"]) != vouch]}).encode()
    theirs = dict(cfg["trust"], keys=dict(cfg["trust"]["keys"], zed=[ended_key.public]), ended={ended_key.public: []})
    snap_id = next(R.rid(e[0]["record"]) for e in reversed(list(r.store.snapshot().lines.values())) if e[0]["record"]["schema"] == "snapshot@1")
    moved = V.verify(pkg, theirs, cfg["profile"], witness=SN.prove(RP.Repo(r.root), snap_id, [d]))
    check("EV5 nor does a migrated, unsigned challenge become `uncounted` by a signature under a key this receiver ended, its migration left out: it is missing",
          moved["absence"]["missing"] == [old] and moved["absence"]["uncounted"] == [] and not moved["rely"], moved["absence"])

    # every line and blob of such stores taken out, alone and by twos: no list of what may be hidden, only the oracle
    made = [store() for _ in range(6)]
    for k, (r, first, d, _) in enumerate(made):
        if k == 0:
            r.put("alice", "schema", stricter, lineage=first)
        if k == 1:
            rival(r, stricter)
        if k == 2:                                  # backed by two, the later version by both, its backing challenged
            cfg = json.loads((r.dot / "v3.json").read_text())
            cfg["profile"]["quorum"], cfg["profile"]["roles"]["schema/author"] = {"schema/author": 2}, ["alice", "bob"]
            (r.dot / "v3.json").write_text(json.dumps(cfg))
            for i in [i for i, e in r.store.snapshot().lines.items() if e[0]["record"]["kind"] == "schema"]:
                r.attest("bob", i)
            r.attest("bob", r.put("alice", "schema", stricter, lineage=first))
        if k == 3:
            r.store.add_lines([line := R.line(R.record("challenge", "zed", r.t, {"target": d, "statement": "carried"}, refs=[d]), None)[1]])
            row = R.rid(json.loads(line)["record"])
            m = r.blob(C.canon({"map": [[row, ["11" * 32], []]]}))
            r.put("carol", "attest", {"target": m, "verdict": "migrated"}, R.MIGRATION, refs=[m])
        if k == 4:                                  # nothing against it: the whole is relied on, so the walk is no refusal of all
            r.put("bob", "attest", {"target": first, "verdict": "read"}, refs=[first])
        if k == 5:                                  # a rival that took the name later: its first version decides that it counts
            other = r.put("alice", "schema", dict(THING, name="other@1"))
            rival(r, stricter, lineage=other)
        r.commit("made")
    wrong, relied, tried = [], [], 0
    for k, (r, first, d, _) in enumerate(made):
        cfg = json.loads((r.dot / "v3.json").read_text())
        rp = RP.Repo(r.root)
        # proved over every record, not the frame alone: a cut refused only for want of a proof would show nothing
        w = SN.prove(rp, SN.witness(rp, "carol", KEYS["carol"]), [d, *r.store.snapshot().lines])
        r.commit("seen")
        lines, held = (r.dot / "records.jsonl").read_text().splitlines(), r.store.snapshot().blobs
        parts = [("line", x) for x in lines] + [("blob", h) for h in held]
        # a line may also stay with another signature, or none: the witness signed record ids, not lines
        forged = {"key": "00" * 32, "ed25519": "00" * 64}
        parts += [(how, x) for x in lines for how in ("unsigned", "forged")]

        def rely(out):
            left = []
            for x in lines:
                if ("line", x) not in out:
                    e = json.loads(x)
                    e["sig"] = None if ("unsigned", x) in out else forged if ("forged", x) in out else e["sig"]
                    left.append(C.canon(e).decode())
            return V.verify(json.dumps({"warrant": "package/3", "roots": [d], "lines": left,
                                        "blobs": {h: base64.b64encode(b).decode() for h, b in held.items() if ("blob", h) not in out}}).encode(),
                            cfg["trust"], cfg["profile"], witness=w)["rely"]
        whole = rely(())
        relied.append(whole)
        for out in [(a,) for a in parts] + list(itertools.combinations(parts, 2)):
            if len(out) == 2 and out[0][1] == out[1][1]:
                continue
            tried += 1
            if rely(out) and not whole:
                wrong.append((k, [(p, x[:90]) for p, x in out]))
    check("WT16 with every line and blob of six stores taken out, and every line's signature taken off or replaced, alone and "
          "by twos, no package is relied on where the whole store is not",
          not wrong and relied == [False] * 4 + [True, False] and tried > 1000, (len(wrong), wrong[:3], relied, tried))


def witness_requires_cases():
    """What a version of the root's lineage requires closed decides whether it takes the root's place (antigravity on
    #867, 2026-12-24): left out, the root it replaced reads as standing. Every set of the store's lines is taken out."""
    wrong, relied, tried = [], [], 0
    for how in ("closes unguarded", "closes later, accepted", "stays open"):
        r, _, _, _, T, Pf = witness_repo()
        lines = lambda: (r.dot / "records.jsonl").read_text().splitlines()
        met = {"state": "met", "key": "Q", "text": "q", "established": ["e"]}
        guard = lambda *needs: {"roles": ["roadmap/acceptor"], "quorum": 1, "match": {"verdict": "accept"}, "requires": sorted(needs)}
        before = set(lines())
        root = r.entity("alice", "goal@1", met, guard=guard())
        r.attest("bob", root)
        if how == "closes unguarded":
            r.put("alice", "schema", dict(THING, states={"done": None}))
            need = r.put("alice", "entity", {"state": "done", "text": "x"}, "thing@1")
        else:
            need = r.entity("alice", "goal@1", dict(met, key="N", state="open", established=[]))
            if how != "stays open":
                r.attest("bob", r.entity("alice", "goal@1", dict(met, key="N"), lineage=need, guard=guard()))
        later = r.entity("alice", "goal@1", dict(met, text="q, again"), lineage=root, guard=guard(need), refs=[need])
        r.attest("bob", later)
        r.commit(how)
        rp = RP.Repo(r.root)
        w = SN.prove(rp, SN.witness(rp, "carol", KEYS["carol"]), [root])
        mine, rest = [x for x in lines() if x not in before and '"snapshot@1"' not in x], [x for x in lines() if x in before]
        ids = {x: R.rid(json.loads(x)["record"]) for x in mine}

        def rely(out, unsaid):
            said = dict(w["said"], proofs={k: v for k, v in w["said"]["proofs"].items() if k not in unsaid})
            pkg = {"warrant": "package/3", "roots": [root], "lines": rest + [x for x in mine if x not in out], "blobs": {}}
            return V.verify(json.dumps(pkg).encode(), T, Pf, witness=dict(w, said=said))["rely"]
        relied.append(rely((), ()))
        for n in range(1, len(mine) + 1):
            for out in itertools.combinations(mine, n):
                for unsaid in ((), {ids[x] for x in out}):          # and the witness/1 without its proofs of what is gone
                    tried += 1
                    if not relied[-1] and rely(out, unsaid):
                        wrong.append((how, [x[:120] for x in out], bool(unsaid)))
    check("WT17 a lineage that a later version of the root requires closed, left out of the package, is missing, also when the "
          "witness/1 no longer speaks of it: over every set of lines of a store, the replaced root is relied on only where "
          "the whole store relies on it", not wrong and relied == [False, False, True] and tried > 300, (len(wrong), wrong[:3], relied, tried))
    p = M.prove_said(r.store.snapshot(), root)
    def checked(proof):
        try:
            return M.check(proof)
        except Exception as e:
            return type(e).__name__
    odd = [checked(dict(p, **{"in": dict(p["in"], said=s, data=M.index_leaf(root, s).hex())})) for s in ([[]], [["attest"]], [["attest", root, "signed"]])]
    one = [M.root([M.index_leaf(root, s)]) for s in ([[]], [["attest"]])]
    read = [checked({"tree": "index", "root": h, "size": 1, "key": root, "before": None, "after": None,
                     "in": {"i": 0, "data": M.index_leaf(root, s).hex(), "path": [], "said": s}}) for h, s in zip(one, ([[]], [["attest"]]))]
    whole = json.loads(json.dumps(w))
    here = lambda x, at=(): [at, *(y for k, v in (x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ())
                                   for y in here(v, (*at, k)))]
    package, broke = package_of(r, [root]), []
    for at in here(whole)[1:]:
        for v in (None, True, -1, 2 ** 70, 1.5, "x", [], [[]], {}, "\ud800"):
            doc = json.loads(json.dumps(whole))
            spot = doc
            for k in at[:-1]:
                spot = spot[k]
            spot[at[-1]] = v
            try:
                V.verify(package, T, Pf, witness=doc)
            except Exception as e:
                broke.append((at, v, type(e).__name__))
    check("WT19 a witness/1 with any one value in it replaced by another kind of value is an answer, never an error of the "
          "verifier", not broke, (len(broke), broke[:4]))
    unsized = []
    for size in (1, True, "x", [1], [], None, {}, {"index": "1"}, {"index": [1]}):    # signed by the witness itself
        doc = json.loads(json.dumps(w))
        line = next(x for x in doc["lines"] if R.rid(x["record"]) == doc["use"])
        line["record"]["body"]["size"] = size
        doc["use"] = R.rid(line["record"])
        line["sig"]["ed25519"] = KEYS["carol"].sign(R.SIG_DOMAIN + bytes.fromhex(doc["use"]))
        try:
            unsized.append(V.verify(package, T, Pf, witness=doc)["rely"])
        except Exception as e:
            unsized.append(type(e).__name__)
    check("WT20 a snapshot its own witness signed with a size that is no {index: number} proves nothing, and is no error of "
          "the verifier", unsized == [False] * 9 and V.verify(package, T, Pf, witness=w)["rely"], unsized)
    check("WT18 an index leaf whose entry is no [kind, id] is no proof, and no error of the verifier, also under a root that "
          "holds it", all(x == (False, None) for x in odd + read), (odd, read))


def package_of(r, roots, drop=()):
    lines = [x for x in (r.dot / "records.jsonl").read_text().splitlines() if R.rid(json.loads(x)["record"]) not in drop]
    return json.dumps({"warrant": "package/3", "roots": roots, "lines": lines, "blobs": {}}).encode()


def witness_cases():
    r, d, c, s1, T, Pf = witness_repo()
    rp = RP.Repo(r.root)
    rep = rp.report()
    o2 = r.entity("alice", "obligation@1", {"state": "open", "statement": "t", "serves": []})
    r.commit("one more record")
    s2 = SN.witness(rp, "carol", KEYS["carol"])
    r.commit("carol again")
    rep = rp.report()
    lines = (r.dot / "records.jsonl").read_bytes().splitlines(True)
    (r.dot / "records.jsonl").write_bytes(b"".join(x for x in lines if R.rid(json.loads(x)["record"]) != o2))
    r.commit("a record dropped")
    shrank = refused_code(lambda: SN.witness(rp, "carol", KEYS["carol"]))
    spoil = lambda x: (lambda env: json.dumps(dict(env, sig=dict(env["sig"], ed25519=("0" if env["sig"]["ed25519"][0] != "0" else "1")
                                                               + env["sig"]["ed25519"][1:])), separators=(",", ":")).encode() + b"\n")(json.loads(x))
    (r.dot / "records.jsonl").write_bytes(b"".join(spoil(x) if R.rid(json.loads(x)["record"]) == o2 else x for x in lines))
    r.commit("a record's signature spoiled")
    spoiled = refused_code(lambda: SN.witness(rp, "carol", KEYS["carol"]))
    (r.dot / "records.jsonl").write_bytes(b"".join(lines))
    r.commit("restored")
    check("WT3 a witness files its snapshots as one lineage (each names the one before), and refuses to sign a store "
          "that lacks a line of the store it witnessed last, or holds it with its signature spoiled (SNAPSHOT_SHRANK, read "
          "at that snapshot's commit, compared as lines, not ids)",
          rep["_recs"][s2]["lineage"] == s1 and rep["lineages"][s1]["leaf"] == s2 and shrank == "SNAPSHOT_SHRANK"
          and spoiled == "SNAPSHOT_SHRANK", (shrank, spoiled))
    w = SN.prove(rp, s2, [d])
    full = V.verify(package_of(r, [d]), T, Pf, witness=w)
    omit = V.verify(package_of(r, [d], drop={c}), T, Pf, witness=w)
    nobody = V.verify(package_of(r, [d]), T, dict(Pf, roles={k: v for k, v in Pf["roles"].items() if k != "witness"}), witness=w)
    check("WT4 with a witness, the answer's `absence` holds when the package has every attest and challenge the "
          "witnessed store holds against the roots' frame, and names what it leaves out otherwise (that package is not "
          "relied on); a witness the receiver's profile does not name counts for nothing; completeness stays UNATTESTED",
          full["absence"]["holds"] and full["absence"]["in"] == rep["_recs"][s2]["body"]["index"]
          and omit["absence"]["missing"] == [c] and not omit["rely"] and not nobody["absence"]["holds"]
          and full["completeness"]["attested"] == "UNATTESTED", (full["absence"], omit["absence"], nobody["absence"]))
    pkg_lines = lambda edit: json.dumps({"warrant": "package/3", "roots": [d], "lines": [
        edit(x) for x in (r.dot / "records.jsonl").read_text().splitlines()], "blobs": {}}).encode()
    def spoil_sig(x):
        env = json.loads(x)
        if R.rid(env["record"]) != c:
            return x
        e = env["sig"]["ed25519"]
        return json.dumps(dict(env, sig=dict(env["sig"], ed25519=("0" if e[0] != "0" else "1") + e[1:])), separators=(",", ":"))
    def resign(x):
        env = json.loads(x)
        if R.rid(env["record"]) != c:
            return x
        k = K.Key.from_seed_hex("ab" * 32)
        return C.canon({"record": env["record"], "sig": {"key": K.key_id(k.public), "ed25519": k.sign(R.SIG_DOMAIN + bytes.fromhex(c))}}).decode()
    spoiled = V.verify(pkg_lines(spoil_sig), T, Pf, witness=w)
    resigned = V.verify(pkg_lines(resign), T, Pf, witness=w)
    narrow = dict(T, keys={k: v for k, v in T["keys"].items() if k != "bob"})
    unbound = V.verify(package_of(r, [d]), narrow, Pf, witness=w)
    check("WT7 in the package means admitted by its assessment: the challenge kept with its signature spoiled, or signed "
          "again under another key while this receiver binds its actor, is missing, and the package is not relied on; one "
          "of an actor this receiver binds no key to is `uncounted` (its signature cannot be checked here), said apart, never silent "
          "(the analysis session on #393: a spoiled signature read as present, and the package was relied on)",
          spoiled["absence"]["missing"] == [c] and not spoiled["rely"] and resigned["absence"]["missing"] == [c]
          and not resigned["rely"] and c in unbound["absence"]["uncounted"] and c not in unbound["absence"]["missing"]
          and any(x.startswith("absence:") and "binds no key" in x for x in unbound["not_established"]),
          (spoiled["absence"], resigned["absence"], unbound["absence"]))
    author = rep["_recs"][c]["actor"]
    over = dict(T, ended={KEYS[author].public: sorted(i for i, x in rep["_recs"].items() if x["actor"] == author and i != c)})
    here, gone = (V.verify(package_of(r, [d], drop=x), over, Pf, witness=w) for x in (set(), {c}))
    check("EV2 against a witness, a record in the package signed by a key this receiver ended is `uncounted`, not missing; left out of the package it is missing",
          here["absence"]["uncounted"] == [c] and here["absence"]["missing"] == [] and here["absence"]["holds"]
          and gone["absence"]["missing"] == [c] and not gone["rely"], (here["absence"], gone["absence"]))
    stolen = K.Key.from_seed_hex("5a" * 32)
    next_key = dict(T, keys=dict(T["keys"], **{author: sorted([KEYS[author].public, stolen.public])}), ended={stolen.public: []})
    def under_stolen(x):
        env = json.loads(x)
        return x if R.rid(env["record"]) != c else R.line(env["record"], stolen)[1].decode().rstrip("\n")
    hidden, open_ = (V.verify(pkg_lines(f), next_key, Pf, witness=w) for f in (under_stolen, lambda x: x))
    check("EV4 a challenge its actor signed with the key that counts, brought under a key of that actor this receiver ended, is missing and the package is not relied on: "
          "the witness's index does not say whose key signed what, so the line may stand in for the one left out",
          hidden["authenticity"]["rejected"] == {c: "KEY_ENDED"} and hidden["absence"]["missing"] == [c] and hidden["absence"]["uncounted"] == [] and not hidden["rely"]
          and open_["absence"]["holds"], (hidden["authenticity"]["rejected"], hidden["absence"], open_["absence"]))
    said_by = rep["_recs"][s2]["actor"]
    theirs = sorted(i for i, x in rep["_recs"].items() if x["actor"] == said_by)
    still, not_it = (V.verify(package_of(r, [d]), dict(T, ended={KEYS[said_by].public: ids}), Pf, witness=w)["absence"] for ids in (theirs, [i for i in theirs if i != s2]))
    check("EV3 a witness's snapshot signed by a key this receiver ended counts when the end names it, and shows nothing when it does not",
          still["holds"] and not not_it["holds"] and "is no snapshot@1 signed" in not_it["why"], (still, not_it))
    acc = next(i for i, x in rep["_recs"].items() if x["kind"] == "attest" and x["body"].get("target") == d and x["actor"] == "bob")
    on_acc = r.put("eve", "challenge", {"target": acc, "statement": "this acceptance is wrong"}, refs=[acc])
    r.commit("a challenge against the acceptance")
    s3 = SN.witness(rp, "carol", KEYS["carol"])
    r.commit("carol witnesses it")
    w3 = SN.prove(rp, s3, [d])
    left = V.verify(package_of(r, [d], drop={on_acc}), T, Pf, witness=w3)
    whole = V.verify(package_of(r, [d]), T, Pf, witness=w3)
    check("WT8 a challenge against an acceptance of the root (the frame's second step) left out of the package is missing "
          "too, and the package with it holds", left["absence"]["missing"] == [on_acc] and not left["absence"]["holds"]
          and whole["absence"]["holds"], (left["absence"], whole["absence"]))
    good = SN.check_snapshot(rp, s3)
    forged = r.put("carol", "entity", dict(rep["_recs"][s1]["body"], index="0" * 64, commit=git(r.root, "rev-parse", "HEAD")),
                   SN.NAME, lineage=s3)
    r.commit("a snapshot whose index root is not the store's")
    bad = SN.check_snapshot(rp, forged)
    check("WT9 `snapshot check` makes a snapshot's roots again from the store at its commit: a true one holds, one naming "
          "another index root does not (how a tree built out of order is caught: by anyone with the clone)",
          good == [] and any(k == "index" for k, _ in bad), (good, bad))
    hidden = json.loads(json.dumps(w))
    leaf = hidden["said"]["proofs"][d]["in"]
    leaf["said"] = [x for x in leaf["said"] if x[1] != c]                # the challenge taken out of d's leaf
    edited = V.verify(package_of(r, [d], drop={c}), T, Pf, witness=hidden)
    check("WT6 the proofs are read at the root and size the witness signed: a leaf edited to drop a challenge (so that "
          "a package leaving it out would pass) proves nothing, and the package is not relied on",
          d in edited["absence"]["unproved"] and not edited["absence"]["holds"] and not edited["rely"], edited["absence"])
    back = V.verify(package_of(r, [d]), T, Pf, witness=SN.prove(rp, s1, [d]), extends=s3)
    ahead = V.verify(package_of(r, [d]), T, Pf, witness=SN.prove(rp, s3, [d]), extends=s1)
    b = rep["_recs"][s2]["body"]
    r.put("carol", "entity", dict(b, commit=git(r.root, "rev-parse", "HEAD")), SN.NAME, lineage=s1)
    r.commit("a second snapshot after s1: two histories")
    w2 = SN.prove(rp, s2, [d])
    pkg = Path(TMP) / "wt.pkg.json"
    pkg.write_bytes(package_of(r, [d]))
    (Path(TMP) / "wt.witness.json").write_text(json.dumps(w2))
    (Path(TMP) / "wt.v3.json").write_text(json.dumps({"trust": T, "profile": Pf}))
    with contextlib.redirect_stdout(io.StringIO()):
        code = V.main([str(pkg), "--config", str(Path(TMP) / "wt.v3.json"), "--witness", str(Path(TMP) / "wt.witness.json")])
    check("WT5 --extends refuses a snapshot that does not descend from the one held (a rollback) and takes one that "
          "does; two snapshots of one witness after the same one are equivocation, exit 4",
          not back["absence"]["holds"] and "ROLLBACK" in back["absence"]["why"] and ahead["absence"]["holds"] and code == 4,
          (back["absence"]["why"], ahead["absence"]["why"], code))


def witness_frame_cases():
    """The frame a witness proves over is the one a reader walks, and a gap in it is said (found by a witness signing
    four repositories' real histories day by day, 2026-12-22)."""
    r, _, _, _, T, Pf = witness_repo()
    cfg = json.loads((r.dot / "v3.json").read_text())
    cfg["profile"]["roles"]["migrator"] = ["carol"]
    (r.dot / "v3.json").write_text(json.dumps(cfg))
    Pf = cfg["profile"]
    rp = RP.Repo(r.root)
    a = r.entity("alice", "obligation@1", {"state": "open", "statement": "h", "serves": []})
    b = r.entity("alice", "obligation@1", {"state": "open", "statement": "h2", "serves": []}, lineage=a)
    z = r.entity("alice", "obligation@1", {"state": "done", "statement": "h2", "serves": []}, lineage=b)
    r.attest("bob", z)
    on = {x: r.put("eve", "challenge", {"target": x, "statement": "no"}, refs=[x]) for x in (a, b)}
    old, line = R.line(R.record("entity", "bob", r.t, {"state": "open", "statement": "carried over", "serves": []}, "obligation@1"), None)
    r.store.add_lines([line])
    said = r.put("eve", "challenge", {"target": old, "statement": "no"}, refs=[old])
    hm = r.blob(C.canon({"map": [[old, ["11" * 32], []]]}))
    r.put("carol", "attest", {"target": hm, "verdict": "migrated"}, R.MIGRATION, refs=[hm])
    r.commit("versions, each challenged; a record a migration carried")
    s = SN.witness(rp, "carol", KEYS["carol"])
    late = r.attest("eve", z)
    r.commit("an attest the witness did not see")
    def ask(root, drop=()):
        pkg = json.loads(package_of(r, [root], drop=drop))
        pkg["blobs"] = {hm: base64.b64encode(r.store.snapshot().blobs[hm]).decode()}
        return V.verify(json.dumps(pkg).encode(), T, Pf, witness=SN.prove(rp, s, [root]))["absence"]
    whole = ask(z)
    gone = {"b": ask(z, {b, on[b]}), "a": ask(z, {a, on[a]}), "z": ask(z, {z})}
    check("WT10 an earlier version left out of the package together with the challenge against it, one version back or "
          "two, and a root left out, are missing by name: `absence` does not hold over a gap in the frame",
          whole["holds"] and not any(x["holds"] for x in gone.values()) and gone["b"]["missing"] == sorted([b, on[b]])
          and gone["a"]["missing"] == sorted([a, on[a]]) and gone["z"]["missing"] == [z], (whole, gone))
    carried, cut = ask(old), ask(old, {said})
    check("WT11 a record a migration carried is proved over with its map, so a whole package of it holds and one without "
          "the challenge against it does not; a record the witness did not see is proved to have nothing against it "
          "there, so a package that brings it holds",
          carried["holds"] and carried["frame"] >= 2 and cut["missing"] == [said] and not cut["holds"]
          and whole["holds"] and late in SN.prove(rp, s, [z])["said"]["proofs"], (carried, cut, whole))


def pins_reader_cases():
    """Every reader of a store with no checkout beside it holds to tests/vectors/pins-not-checked.json (docs/V3.md §10):
    `warrant assess --store`, `warrant status --store`, the agent's handoff inspect and `warrant verify` read the pinned
    lineages PINS_NOT_CHECKED, never ELIGIBLE, and verify does not answer rely (Codex bf09dd84's reproducer)."""
    from warrant_agent import api
    from warrant_agent.config import Config
    v = json.loads((ROOT / "tests" / "vectors" / "pins-not-checked.json").read_text())
    pinned = sorted(L for L, x in v["expect"].items() if x == "PINS_NOT_CHECKED")
    want = {L: "PINS_NOT_CHECKED" for L in pinned}
    p = Path(TMP) / "pins-vector"
    s = p / "store"
    s.mkdir(parents=True)
    (s / "records.jsonl").write_text("\n".join(v["lines"]) + "\n")
    (s / "v3.json").write_text(json.dumps(v["v3"]))
    for k in ("trust", "profile"):
        (p / f"{k}.json").write_text(json.dumps(v["v3"][k]))
    got = {}
    for cmd in ("assess", "status"):
        out = subprocess.run([sys.executable, "-m", "warrant", cmd, "--store", str(s), *(["--json"] if cmd == "status" else [])],
                             cwd=p, env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True)
        got[cmd] = json.loads(out.stdout) if out.returncode == 0 else out.stderr[-300:]
    cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {
        "store": str(s), "trust": str(p / "trust.json"), "profile": str(p / "profile.json"), "operations": ["handoff"]}}})
    pkg = {"warrant": V.PACKAGE, "lines": v["lines"], "blobs": {}, "roots": pinned}
    inspect = api.call(cfg, "handoff", {"workspace": "w", "op": "inspect", "alone": True, "package": pkg}).get("ok", {})
    ans = V.verify(json.dumps(pkg).encode(), v["v3"]["trust"], v["v3"]["profile"])
    counts = {}
    for x in v["expect"].values():
        counts[x] = counts.get(x, 0) + 1
    check("VP1 with no checkout beside the store, assess --store, status --store, handoff inspect and verify read every "
          "pinned lineage of the shared vector PINS_NOT_CHECKED, as the agent's context does; verify answers no rely",
          isinstance(got["assess"], dict) and {L: got["assess"]["lineages"][L]["reliance"] for L in pinned} == want
          and isinstance(got["status"], dict) and got["status"]["reliance"] == counts
          and {L: inspect.get("roots", {}).get(L, {}).get("lineage", {}).get("reliance") for L in pinned} == want
          and {L: ans["roots"][L]["lineage"]["reliance"] for L in pinned} == want and ans["rely"] is False
          and all("PINS_NOT_CHECKED" in ans["roots"][L]["why_not"] for L in pinned), (got, inspect, ans.get("rely")))


def pins_show_cases():
    """Codex 3a57ee31: every reader of a store alone holds to the shared vector, `warrant show` (JSON and text) and a
    Home reading with no checkout (warrant.across.Reading) too: a pinned lineage PINS_NOT_CHECKED, never ELIGIBLE."""
    from warrant import across as A
    from warrant.store import Store
    v = json.loads((ROOT / "tests" / "vectors" / "pins-not-checked.json").read_text())
    p = Path(TMP) / "pins-show"
    s = p / "store"
    s.mkdir(parents=True)
    (s / "records.jsonl").write_text("\n".join(v["lines"]) + "\n")
    (s / "v3.json").write_text(json.dumps(v["v3"]))
    run = lambda *x: subprocess.run([sys.executable, "-m", "warrant", "show", *x, "--store", str(s)], cwd=p,
                                    env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True)
    shown, texts = {}, {}
    for L in v["expect"]:
        j = run(L, "--json")
        shown[L] = (json.loads(j.stdout).get("lineage") or {}).get("reliance") if j.returncode == 0 else j.stderr[-200:]
        texts[L] = run(L).stdout
    rd = A.Reading("vector", lambda: (Store(s).snapshot(), v["v3"]["trust"], v["v3"]["profile"], None))
    home = {L: rd.rep["lineages"][L]["reliance"] for L in v["expect"]} if rd.rep else rd.why
    check("VP4 `warrant show --store` (JSON and text) and a Home reading with no checkout read every lineage of the shared "
          "vector as it expects: each pinned one PINS_NOT_CHECKED, never ELIGIBLE (Codex 3a57ee31)",
          shown == v["expect"] and home == v["expect"]
          and all(f"{v['expect'][L]} (" in texts[L] for L in v["expect"]), (shown, home, {L[:12]: texts[L][:300] for L in texts}))


def pins_serve_cases():
    """Codex e91f50f1: `warrant serve` (its Space's report) and the agent's whatif over a store alone hold to the shared
    vector too: a pinned lineage PINS_NOT_CHECKED, never ELIGIBLE (warrant.drift.reading)."""
    from warrant_agent import serve as SV
    v = json.loads((ROOT / "tests" / "vectors" / "pins-not-checked.json").read_text())
    d = Path(TMP) / "pins-serve"
    s = d / ".warrant"
    s.mkdir(parents=True)
    (s / "records.jsonl").write_text("\n".join(v["lines"]) + "\n")
    (s / "v3.json").write_text(json.dumps(v["v3"]))
    for k in ("trust", "profile"):
        (d / f"{k}.json").write_text(json.dumps(v["v3"][k]))
    rep = SV.Space({"v": str(d)}).report("v")
    served = {L: rep["lineages"][L]["reliance"] for L in v["expect"]} if "_error" not in rep else rep
    cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {
        "store": str(s), "trust": str(d / "trust.json"), "profile": str(d / "profile.json"), "operations": ["context"]}}})
    pinned = sorted(L for L, x in v["expect"].items() if x == "PINS_NOT_CHECKED")
    recs = [json.loads(x)["record"] for x in v["lines"]]
    shown = {}
    for r in recs:
        if r["kind"] == "attest" and r["body"].get("target") in pinned:
            rows = (api.call(cfg, "whatif", {"workspace": "w", "without": [R.rid(r)]}).get("ok") or {}).get("changes", [])
            shown.update({x["lineage"]: x["from"][1] for x in rows if x["lineage"] in pinned})
    check("VP5 `warrant serve`'s report of a store alone reads every row of the shared vector as it expects, and the "
          "agent's whatif over it shows each pinned lineage now PINS_NOT_CHECKED, never ELIGIBLE (Codex e91f50f1)",
          served == v["expect"] and shown == {L: "PINS_NOT_CHECKED" for L in pinned}, (served, shown))
    outer = Path(TMP) / "outer-repo"
    inner = outer / "sub"
    (inner / ".warrant").mkdir(parents=True)
    (inner / ".warrant" / "records.jsonl").write_text("\n".join(v["lines"]) + "\n")
    (inner / ".warrant" / "v3.json").write_text(json.dumps(v["v3"]))
    git(outer, "init", "-q")
    git(outer, "add", ".")
    git(outer, "-c", "commit.gpgsign=false", "commit", "-qm", "a repository holding a store folder")
    rep2 = SV.Space({"v": str(inner)}).report("v")
    inside = {L: rep2["lineages"][L]["reliance"] for L in v["expect"]} if "_error" not in rep2 else rep2
    check("VP6 a store folder an enclosing repository holds has no checkout of its own beside it: its pinned lineages read "
          "PINS_NOT_CHECKED, not the gate against that other repository's HEAD (drift.reading: the folder must be its "
          "checkout's top)", inside == v["expect"], inside)


def pins_overlay_history_cases():
    """Codex 2c59d04e (its reproducer, ported): `warrant serve`'s overlay and an exact historical lineage page over two
    non-Git copies of the shared vector compare no checkout, so a pinned lineage shows PINS_NOT_CHECKED in both, never a
    PINS_NOT_CHECKED -> ELIGIBLE promotion or an ELIGIBLE past (warrant_agent.overlay.assess, changes.report_of)."""
    import re
    from warrant_agent import changes as CH
    from warrant_agent import serve as SV
    v = json.loads((ROOT / "tests" / "vectors" / "pins-not-checked.json").read_text())
    pinned = sorted(L for L, w in v["expect"].items() if w == "PINS_NOT_CHECKED")
    base = Path(TMP) / "pins-overlay"
    roots = {}
    for name in ("publisher", "reader"):
        dot = base / name / ".warrant"
        dot.mkdir(parents=True)
        (dot / "v3.json").write_text(json.dumps(v["v3"]))
        (dot / "records.jsonl").write_text("\n".join(v["lines"]) + "\n")
        roots[name] = str(base / name)
    space = SV.Space(roots)
    app = SV.App(space, mine="reader", reader="reader", marks=CH.Marks(base / "marks.json"))
    code, page = app.page_overlay({"store": "publisher"})
    promoted = re.sub("<[^>]+>", "", page).count("PINS_NOT_CHECKED → ELIGIBLE")
    snap = RP.Repo(roots["publisher"]).store.snapshot()
    viewed = RP.Repo(roots["reader"]).store.append(
        R.record("attest", "bob", 1800000100, {"target": pinned[0], "verdict": "seen", "lens": "builtin", "root": snap.digest},
                 refs=[pinned[0]]), KEYS["bob"], v["v3"]["trust"])
    then = app.seen_then("publisher", viewed)
    shown = []
    for L in pinned:
        c, pg = app.page_lineage("publisher", L, {"asof": viewed})
        m = re.search(r'data-floor="reliance"><span class="tag ([A-Z_]+)"', pg)
        shown.append(m.group(1) if c == 200 and m else c)
    check("VP7 `warrant serve`'s overlay and an exact historical lineage page compare no checkout over a store alone: no "
          "PINS_NOT_CHECKED -> ELIGIBLE promotion, and the past page shows each pinned lineage PINS_NOT_CHECKED (Codex 2c59d04e)",
          code == 200 and promoted == 0 and then is not None and then[0]["snapshot"] == snap.digest
          and shown == ["PINS_NOT_CHECKED"] * len(pinned), (code, promoted, shown))


def pins_checker_outside_guard_cases():
    """Codex a41c55aa: the claims checker's signed acceptance pins its claim whether or not the version's guard counts
    the checker (warrant.drift.pinned), so verify with no checkout reads such a claim PINS_NOT_CHECKED, never ELIGIBLE,
    through the API and the standalone verifier: with files named, and a legacy one naming a commit alone."""
    import tools_test as TT
    from warrant import claims as CL
    got = {}
    for name, extra in (("files", {"files": {"x.py": "cd" * 20}, "closure": CL.CLOSURE}), ("legacy", {})):
        with contextlib.redirect_stdout(io.StringIO()):
            r = TT.checker_repo()
        r.profile["roles"]["claim/verifier"] = ["carol"]        # the checker trusted, outside the claim's guard
        r.write_config()
        c = TT.claim(r)
        r.attest("carol", c)
        TT.put_as(r, CL.CHECKER, dict({"target": c, "verdict": "accept", "commit": "ab" * 20}, **extra), [c])
        path = Path(TMP) / f"pins-outside-{name}.json"
        path.write_text(json.dumps({"warrant": V.PACKAGE, "roots": [c], "blobs": {},
                                    "lines": [b.decode().strip() for b in r.store.snapshot().raw]}))
        api_ans = V.verify(path.read_bytes(), r.trust, r.profile)
        out = subprocess.run([sys.executable, "-I", "-S", str(ROOT / "warrant_verify.py"), str(path), "--config", str(r.dot / "v3.json")],
                             capture_output=True, text=True)
        alone = json.loads(out.stdout) if out.stdout.strip().startswith("{") else {}
        rel = lambda a: ((a.get("roots") or {}).get(c) or {}).get("lineage", {}).get("reliance")
        got[name] = (rel(api_ans), rel(alone), api_ans.get("rely"), alone.get("rely"))
        r.commit("a checkout beside it")
        beside = V.verify(path.read_bytes(), r.trust, r.profile, checkout=V.read_checkout(r.root))
        got[name + " beside"] = rel(beside)
    check("VP8 a claims checker acceptance outside the claim's guard still pins it: verify with no checkout reads the "
          "claim PINS_NOT_CHECKED and answers no rely, through the API and the standalone verifier, for a file pin and "
          "a legacy commit pin; beside a checkout whose tree lacks those bytes, STALE, as drift.gate reads it (Codex a41c55aa)",
          got["files"] == got["legacy"] == ("PINS_NOT_CHECKED", "PINS_NOT_CHECKED", False, False)
          and got["files beside"] == got["legacy beside"] == "STALE", got)


def pins_beside_the_quorum_cases():
    """A pin beside a guard met without it (Codex 3e1efe67), with a tree, with none given, and with one asked for and not read."""
    r = Repo(roles=dict(ROLES, **{"roadmap/acceptor": ["bob", "carol"]}), git_init=True)
    (r.root / "a.txt").write_text("old\n")
    x = r.commit("a file")
    d = r.entity("alice", "goal@1", {"state": "met", "key": "G1", "text": "q", "established": ["held"]},
                 guard={"roles": ["roadmap/acceptor"], "quorum": 1, "match": {"verdict": "accept"}, "requires": []})
    r.attest("bob", d, commit=x, files={"a.txt": git(r.root, "rev-parse", f"{x}:a.txt")})
    one = package_of(r, [d])
    r.attest("carol", d)
    both = package_of(r, [d])
    (r.root / "a.txt").write_text("new\n")
    r.commit("the file changes")

    def said(raw, checkout):
        a = V.verify(raw, r.trust, r.profile, checkout=checkout)["roots"][d]
        return a["rely"], a["lineage"]["reliance"], a["pins"]["verdict"], len(a["pins"]["acceptances"])
    tree, unread = V.read_checkout(r.root), dict(V.read_checkout(r.root), tree=None)
    got = [said(raw, c) for raw in (one, both) for c in (tree, None, unread)]
    no = (False, "PINS_NOT_CHECKED", "NOT_CHECKED", 1)
    check("VP9 a stale pin beside an acceptance that names no files and meets the guard alone: relied on beside the changed tree and with "
          "no checkout given, the pin listed all the same; a comparison asked for and not made is not relied on (docs/V3.md §13); "
          "the pin alone is STALE, or not checked", got == [(False, "STALE", "STALE", 1), no, no, (True, "ELIGIBLE", "FRESH", 1),
                                                            (True, "ELIGIBLE", "NONE", 1), no], got)


def pins_earlier_version_cases():
    """Codex eb81cfd8: an obligation's open root and its done successor, accepted with a file pin, both asked with no
    checkout: the lineage reads PINS_NOT_CHECKED in either answer, through the API and the standalone verifier."""
    r = Repo(base=TMP, git_init=True)
    old = r.entity("alice", "obligation@1", {"state": "open", "statement": "pinned lineage", "serves": []})
    cur = r.entity("alice", "obligation@1", {"state": "done", "statement": "pinned lineage", "serves": []}, lineage=old)
    (r.root / "x.py").write_text("x = 1\n")
    commit = r.commit("pin fixture")
    r.attest("bob", cur, commit=commit, files={"x.py": git(r.root, "rev-parse", f"{commit}:x.py")})
    pkg = {"warrant": V.PACKAGE, "roots": [old, cur], "lines": [b.decode().strip() for b in r.store.snapshot().raw], "blobs": {}}
    path = Path(TMP) / "pins-earlier.json"
    path.write_text(json.dumps(pkg))
    api_ans = V.verify(json.dumps(pkg).encode(), r.trust, r.profile)
    out = subprocess.run([sys.executable, "-I", "-S", str(ROOT / "warrant_verify.py"), str(path), "--config", str(r.dot / "v3.json")],
                         capture_output=True, text=True)
    alone = json.loads(out.stdout) if out.stdout.strip().startswith("{") else {}
    lin = lambda a, i: ((a.get("roots") or {}).get(i) or {}).get("lineage", {}).get("reliance")
    check("VP2 a lineage whose effective version has a pinned acceptance reads PINS_NOT_CHECKED with no checkout whichever "
          "of its versions is asked (the open root too), through the API and the standalone verifier; the root stays "
          "NOT_EFFECTIVE and nothing is relied on (Codex eb81cfd8)",
          [lin(api_ans, old), lin(api_ans, cur), lin(alone, old), lin(alone, cur)] == ["PINS_NOT_CHECKED"] * 4
          and "NOT_EFFECTIVE" in api_ans["roots"][old]["why_not"] and api_ans["rely"] is False and out.returncode == 1,
          (lin(api_ans, old), lin(alone, old), out.returncode, out.stderr[-300:]))


def pins_predicate_cases():
    """Codex a9aa65e7: verify's pin predicate is warrant.drift's. A claims checker's acceptance naming a commit and no
    files (signed before files were named) pins its claim, so with no checkout it reads PINS_NOT_CHECKED, never ELIGIBLE;
    a retired claim is not the gate's, so the shared vector's retired row reads the engine's ELIGIBLE. Both through the
    API and the standalone verifier, every row of the vector asked."""
    import tools_test as TT
    from warrant import claims as CL
    v = json.loads((ROOT / "tests" / "vectors" / "pins-not-checked.json").read_text())
    vpath = Path(TMP) / "pins-vector-all.json"
    vpath.write_text(json.dumps({"warrant": V.PACKAGE, "lines": v["lines"], "blobs": {}, "roots": sorted(v["expect"])}))
    cfg = Path(TMP) / "pins-vector-v3.json"
    cfg.write_text(json.dumps(v["v3"]))
    with contextlib.redirect_stdout(io.StringIO()):
        r = TT.checker_repo()
        c = TT.claim(r)
        TT.put_as(r, CL.CHECKER, {"target": c, "verdict": "accept", "commit": "ab" * 20}, [c])
    lpath = Path(TMP) / "pins-legacy.json"
    lpath.write_text(json.dumps({"warrant": V.PACKAGE, "roots": [c], "blobs": {},
                                 "lines": [b.decode().strip() for b in r.store.snapshot().raw]}))
    rel = lambda a, i: ((a.get("roots") or {}).get(i) or {}).get("lineage", {}).get("reliance")

    def both(path, conf, trust, profile):
        api_ans = V.verify(path.read_bytes(), trust, profile)
        out = subprocess.run([sys.executable, "-I", "-S", str(ROOT / "warrant_verify.py"), str(path), "--config", str(conf)],
                             capture_output=True, text=True)
        return api_ans, (json.loads(out.stdout) if out.stdout.strip().startswith("{") else {"err": out.stderr[-300:]})
    va, vs = both(vpath, cfg, v["v3"]["trust"], v["v3"]["profile"])
    la, ls = both(lpath, r.dot / "v3.json", r.trust, r.profile)
    r.commit("a checkout beside the legacy acceptance")
    lc = V.verify(lpath.read_bytes(), r.trust, r.profile, checkout=V.read_checkout(r.root))
    want = {L: v["expect"][L] for L in v["expect"]}
    check("VP3 verify's pin predicate is drift's: every row of the shared vector (the retired claim ELIGIBLE) and a claims "
          "checker's acceptance with a commit and no files (PINS_NOT_CHECKED with no checkout; beside one UNKNOWN, so STALE, as drift reads it), through the API and the "
          "standalone verifier; verify's words for the checker, the claim schema and the closure are warrant.claims' (Codex a9aa65e7)",
          {L: rel(va, L) for L in want} == want and {L: rel(vs, L) for L in want} == want
          and [rel(la, c), rel(ls, c)] == ["PINS_NOT_CHECKED"] * 2 and la["rely"] is False and ls.get("rely") is False
          and "PINS_NOT_CHECKED" in la["roots"][c]["why_not"]
          and rel(lc, c) == "STALE" and lc["roots"][c]["pins"]["acceptances"][0]["verdict"] == "UNKNOWN"
          and (V.CHECKER, V.CLAIM, V.P.RULES) == (CL.CHECKER, CL.CLAIM, (CL.CLOSURE, CL.ALONE)),
          ({L[:12]: (rel(va, L), rel(vs, L), want[L]) for L in want}, rel(la, c), rel(ls, c), rel(lc, c), ls.get("err")))


def public_anchor_cases():
    """External public-log anchoring (`public-anchor@1`, obligation 044f79ca item 4): offline OpenTimestamps v1
    verification, proof blob integrity checks, and calendar stamping."""
    import hashlib
    import http.server
    import threading
    from warrant import gate as GT
    from warrant import merkle as M
    from warrant import public_anchor as PA
    from warrant_agent import public_anchor as APA

    digest = hashlib.sha256(b"warrant-records-root-sample").hexdigest()
    salt = b"\x01\x02\x03\x04"
    cal_uri = b"https://a.pool.opentimestamps.org"
    pending_att = PA.TAG_PENDING + PA.encode_varbytes(PA.encode_varbytes(cal_uri))
    btc_att = PA.TAG_BITCOIN + PA.encode_varbytes(PA.encode_varint(880_001))
    # Fork: branch 1 appends salt, hashes SHA-256, pending attestation; branch 2 prepends salt, bitcoin attestation.
    fork_ops = (
        bytes([PA.OP_FORK, PA.OP_APPEND]) + PA.encode_varbytes(salt) + bytes([PA.OP_SHA256, PA.OP_ATTEST]) + pending_att
        + bytes([PA.OP_PREPEND]) + PA.encode_varbytes(salt) + bytes([PA.OP_ATTEST]) + btc_att
    )
    ots = PA.build_ots_file(digest, fork_ops)
    ver = PA.verify_ots_proof(digest, ots)
    want_pending_commit = hashlib.sha256(bytes.fromhex(digest) + salt).hexdigest()
    want_btc_commit = (salt + bytes.fromhex(digest)).hex()
    check("PA1 verify_ots_proof evaluates forked append/prepend/sha256 Merkle paths offline and extracts pending & bitcoin attestations",
          ver["ok"] is True and ver["digest"] == digest
          and ver["pending"] == [{"calendar": "https://a.pool.opentimestamps.org", "commitment": want_pending_commit}]
          and ver["bitcoin"] == [{"height": 880_001, "merkle_root": want_btc_commit}],
          ver)

    bad_cases = [
        ("wrong magic", b"NOT_OTS" + ots[7:]),
        ("wrong version", PA.OTS_MAGIC + b"\x02" + ots[len(PA.OTS_MAGIC) + 1:]),
        ("wrong initial digest", PA.OTS_MAGIC + b"\x01\x08" + b"\x00" * 32 + fork_ops),
        ("trailing bytes", ots + b"\x00"),
        ("truncated", ots[:-4]),
        ("unsupported op", PA.OTS_MAGIC + b"\x01\x08" + bytes.fromhex(digest) + b"\x99"),
        ("excessive size", b"\x00" * (PA.MAX_PROOF_BYTES + 1)),
    ]
    rejected = []
    for label, blob in bad_cases:
        try:
            PA.verify_ots_proof(digest, blob)
            rejected.append((label, False))
        except PA.ProofError:
            rejected.append((label, True))
    check("PA2 verify_ots_proof refuses bad magic, wrong version/digest, trailing or truncated bytes, unknown ops, and oversize proofs",
          all(ok for _, ok in rejected), rejected)

    # PA3: record_anchor + check() inside a repository store with rules@1 + public-anchor@1 schemas
    r = Repo(git_init=True)
    r.attest("bob", r.put("alice", "schema", GT.RULES_SCHEMA))
    r.attest("bob", r.put("alice", "schema", PA.SCHEMA))
    r.put("alice", "entity", {**json.loads((r.dot / "v3.json").read_text()), "state": "in force"}, GT.RULES)
    r.commit("rules")
    root_now = M.roots(r.store.snapshot())["records"]
    simple_ops = bytes([PA.OP_ATTEST]) + PA.TAG_PENDING + PA.encode_varbytes(PA.encode_varbytes(cal_uri))
    good_ots = PA.build_ots_file(root_now, simple_ops)
    try:
        PA.record_anchor(RP.Repo(r.root), "alice", KEYS["alice"], ots)
        wrong_root_refused = False
    except RP.Failed as e:
        wrong_root_refused = e.code == "PUBLIC_ANCHOR_INVALID"
    rec_id = PA.record_anchor(RP.Repo(r.root), "alice", KEYS["alice"], good_ots)
    chk_ok = PA.check(RP.Repo(r.root))
    # Delete proof blob on disk -> check detects missing/unverifiable proof offline
    proof_hash = RP.Repo(r.root).report()["_recs"][rec_id]["body"]["proof"]
    (r.dot / "blobs" / proof_hash).unlink()
    chk_bad = PA.check(RP.Repo(r.root))
    check("PA3 record_anchor verifies proof against current records root before filing, stores blob, and check detects missing proofs",
          wrong_root_refused and chk_ok["holds"] is True
          and chk_ok["anchors"][0]["records"] == root_now
          and chk_ok["anchors"][0]["matches_current"] is False
          and chk_bad["holds"] is False and bool(chk_bad["anchors"][0]["problem"]),
          (wrong_root_refused, chk_ok, chk_bad))

    # PA4: warrant_agent.public_anchor.stamp_digest against local mock calendar server
    class _CalHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            ln = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(ln)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(bytes([PA.OP_ATTEST]) + PA.TAG_PENDING + PA.encode_varbytes(PA.encode_varbytes(cal_uri)) if len(body) == 32 else b"bad")

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _CalHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        res = APA.stamp_digest(root_now, calendars=[f"http://127.0.0.1:{srv.server_address[1]}"])
    finally:
        srv.shutdown()
        srv.server_close()
    check("PA4 warrant_agent.public_anchor submits 32-byte root, wraps response into verified v1 .ots, and reports bytes & latency",
          res["verified"]["ok"] and len(res["ots_bytes"]) > len(PA.OTS_MAGIC) and res["elapsed_ms"] >= 0,
          res)


def no_http_cases():
    """What this package asks over the network answers in no HTTP, or its address only looks like this machine's (ACC-3, of #680)."""
    from warrant import public_anchor as PA
    from warrant_agent import errors as ER
    from warrant_agent import public_anchor as APA
    from warrant_agent import remote as RMT
    from warrant_agent import tlog as SHOW
    digest, asked = "ab" * 32, []
    good = bytes([PA.OP_ATTEST]) + PA.TAG_PENDING + PA.encode_varbytes(PA.encode_varbytes(b"https://cal.example"))

    def opener(req, timeout=None):
        asked.append(req.full_url)
        if "garbage" in req.full_url:
            raise http.client.BadStatusLine("SSH-2.0")
        return io.BytesIO(good)

    def told(ask, *kinds):
        """Whether `ask` fails as its caller expects it to, naming what came."""
        try:
            return ask()
        except Exception as e:                   # NOSONAR
            return "BadStatusLine" in str(e) if isinstance(e, kinds) else repr(e)
    kept = told(lambda: APA.stamp_digest(digest, calendars=["https://garbage.example", "https://cal.example"], opener=opener)["calendar"])
    proof = PA.build_ots_file(digest, good)
    said = [told(lambda: APA.upgrade_proof(digest, proof, {"https://cal.example"}, opener=lambda *a, **k: opener(mock.Mock(full_url="garbage"))), OSError),
            told(lambda: APA.fetch_header(1, ("https://garbage.example",), opener=opener), RuntimeError)]
    srv = socket.create_server(("127.0.0.1", 0))

    def garble():
        for _ in range(2):
            with srv.accept()[0] as c:
                c.recv(65536)
                c.sendall(b"SSH-2.0-nothing\r\n\r\n")
    threading.Thread(target=garble, daemon=True).start()
    here = f"http://127.0.0.1:{srv.getsockname()[1]}/"
    said += [told(lambda: RMT._get(here, 100, allow={"127.0.0.1"}), ER.AgentError),
             told(lambda: SHOW.show(R.record("attest", "bob", 1, {"target": digest, "verdict": "accept"}, refs=[digest]), here, {}, 5), RP.Failed)]
    srv.close()
    check("NH1 an answer that is no HTTP is a failure that is named, of a calendar, an explorer, a store and a log, and the next calendar is asked",
          kept == "https://cal.example" and said == [True] * 4, (kept, said))
    asked.clear()
    far = ["http://127.0.0.1.evil.example", "http://127.0.0.1@evil.example", "https://127.0.0.1@evil.example", "http://cal.example", "ftp://127.0.0.1", "https://"]
    try:
        APA.stamp_digest(digest, calendars=far, opener=opener)
    except RuntimeError:
        pass
    APA.stamp_digest(digest, calendars=["http://127.0.0.1:1"], opener=opener)
    check("NH2 a calendar elsewhere is asked over https alone, also where its name begins as this machine's address", asked == ["http://127.0.0.1:1/digest"], asked)


def public_anchor_history_cases():
    """A stamp against the history (obligation 044f79ca, the public log): which commit's records it is of, whether the
    store still holds them, and the calendar's block once there is one."""
    import urllib.error
    from warrant import public_anchor as PA
    from warrant_agent import public_anchor as APA

    cal = "https://alice.btc.calendar.opentimestamps.org"
    pending = lambda uri: bytes([PA.OP_ATTEST]) + PA.TAG_PENDING + PA.encode_varbytes(PA.encode_varbytes(uri.encode()))
    block = bytes([PA.OP_ATTEST]) + PA.TAG_BITCOIN + PA.encode_varbytes(PA.encode_varint(880_001))
    duty = lambda n: {"state": "open", "statement": f"duty {n}", "serves": []}

    def world(name):
        r = anchored_store(name)
        r.attest("bob", r.put("alice", "schema", PA.SCHEMA))
        first = r.entity("alice", "obligation@1", duty(1))
        return r, first, r.commit("a duty")

    def stamp(r, uri=cal):
        return PA.record_anchor(RP.Repo(r.root), "alice", KEYS["alice"],
                                PA.build_ots_file(M.roots(SN.at_commit(r.root, PA.head_commit(r.root)))["records"], pending(uri)))

    def drop(r, *ids):
        """The store without `ids`, as whoever rewrites it by hand would leave it."""
        f = r.dot / "records.jsonl"
        gone = [ln for ln in f.read_bytes().splitlines(True) if R.rid(json.loads(ln)["record"]) in ids]
        f.write_bytes(b"".join(ln for ln in f.read_bytes().splitlines(True) if ln not in gone))
        return gone

    r, first, at = world("s0fractal/pa5")
    with open(r.dot / "records.jsonl", "ab") as f:          # a line no snapshot reads: no leaf of any root
        f.write(b'{"record":{"actor":"alice"},"sig":null}\n')
    at = r.commit("a line that is no record")
    r.entity("alice", "obligation@1", duty("not committed"))
    try:
        filed = stamp(r)
    except RP.Failed as e:
        filed = e.code
    check("PA10 a stamp of the records HEAD holds is filed over a store that has gained others since", S.hex64(filed), filed)
    if not S.hex64(filed):
        return
    r.commit("the stamp")
    later = r.entity("alice", "obligation@1", duty(2))
    r.commit("another duty")
    grown = PA.check(RP.Repo(r.root))
    drop(r, later)                                       # added after the stamp: no word of the stamp's
    after = PA.check(RP.Repo(r.root))
    drop(r, first)
    lost = PA.check(RP.Repo(r.root))
    row = lost["anchors"][0]
    check("PA5 check names the commit whose records it is of "
          "while the store grows, and a stamped record gone from the store fails it by id, one added later does not",
          grown["holds"] is True and [(x["commit"], x["missing"], x["matches_current"]) for x in grown["anchors"]] == [(at, [], False)]
          and after["holds"] is True and lost["holds"] is False and row["commit"] == at and row["missing"] == [first]
          and first[:12] in row["problem"], (at, grown, after, lost))

    proof = row["verified"] and RP.Repo(r.root).store.snapshot().blob(RP.Repo(r.root).report()["_recs"][row["lineage"]]["body"]["proof"])
    git(r.root, "checkout", "-q", "--orphan", "rewritten")
    r.commit("the same store, with another past")
    orphan = PA.check(RP.Repo(r.root))
    loose = PA.check_proof(RP.Repo(r.root), proof)
    check("PA6 a history rewritten from its start holds no commit with the stamped records: check fails and says so, for a "
          "stamp in a record and for one held as a file",
          orphan["holds"] is False and orphan["anchors"][0]["commit"] is None and orphan["anchors"][0]["problem"] == PA.NO_COMMIT
          and loose["holds"] is False and loose["problem"] == PA.NO_COMMIT and loose["records"] == row["records"], (orphan, loose))

    r, first, at = world("s0fractal/pa7")
    stamp(r)
    r.commit("the stamp")
    gone = drop(r, first)
    moved = {}
    other = [ln for ln in r.store.lines() if R.rid(json.loads(ln)["record"]) != first][:1]
    for where, held in (("archive/2026-12/records.jsonl", gone), ("records.jsonl", gone), ("archive/2026-11/records.jsonl", other)):
        blob = subprocess.run(["git", "-C", str(r.root), "hash-object", "-w", "--stdin"], input=b"".join(held),
                              capture_output=True, check=True).stdout.decode().strip()
        env = dict(os.environ, GIT_INDEX_FILE=str(TMP / f"pa7-{len(moved)}.index"))
        subprocess.run(["git", "-C", str(r.root), "update-index", "--add", "--cacheinfo", f"100644,{blob},.warrant/{where}"], env=env, check=True)
        tree = subprocess.run(["git", "-C", str(r.root), "write-tree"], env=env, capture_output=True, check=True).stdout.decode().strip()
        git(r.root, "update-ref", "refs/heads/stores/alice", git(r.root, "commit-tree", tree, "-m", "moved").strip())
        undeclared = PA.check(RP.Repo(r.root))["holds"]
        (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
            {"name": "alice", "ref": "refs/heads/stores/alice", "actors": ["alice"]}]}))
        got = PA.check(RP.Repo(r.root))
        moved[where] = (undeclared, got["holds"], got["anchors"][0]["moved"], got["anchors"][0]["missing"])
        (r.dot / "sources.json").unlink()
    check("PA7 a stamped record moved to a store this one declares as a source, or to a shelf of it, is moved and not lost; a "
          "branch no declaration names keeps nothing, and a declared one that lacks the record does not stand for it",
          moved == {"archive/2026-12/records.jsonl": (False, True, {"alice": 1}, []), "records.jsonl": (False, True, {"alice": 1}, []),
                    "archive/2026-11/records.jsonl": (False, False, {}, [first])}, moved)
    from warrant import subscriptions as SUB
    blob = subprocess.run(["git", "-C", str(r.root), "hash-object", "-w", "--stdin"], input=b"".join(gone), capture_output=True, check=True).stdout.decode().strip()
    env = dict(os.environ, GIT_INDEX_FILE=str(TMP / "pa7-signed.index"))
    subprocess.run(["git", "-C", str(r.root), "update-index", "--add", "--cacheinfo", f"100644,{blob},.warrant/records.jsonl"], env=env, check=True)
    tree = subprocess.run(["git", "-C", str(r.root), "write-tree"], env=env, capture_output=True, check=True).stdout.decode().strip()
    git(r.root, "update-ref", "refs/heads/stores/alice", git(r.root, "commit-tree", tree, "-m", "moved").strip())
    r.attest("alice", r.put("bob", "schema", SUB.STORE_SCHEMA))
    sub = r.put("alice", "entity", {"state": "read", "where": ["refs/heads/stores/alice"], "name": "alice", "actors": ["alice"],
                                    "identity": "ab" * 32}, SUB.SCHEMA)
    wrong = PA.check(RP.Repo(r.root))["anchors"][0]
    r.put("alice", "entity", {"state": "read", "where": ["refs/heads/stores/alice"], "name": "alice", "actors": ["alice"]}, SUB.SCHEMA, lineage=sub)
    right = PA.check(RP.Repo(r.root))["anchors"][0]
    check("PA7b so is one moved to a store that only a signed store@1 names; under another store's identity that branch stands for nothing",
          (wrong["moved"], wrong["missing"], right["moved"], right["missing"]) == ({}, [first], {"alice": 1}, []), (wrong, right))
    subprocess.run(["git", "-C", str(r.root), "update-index", "--add", "--cacheinfo", f"120000,{blob},.warrant/archive/current"], env=env, check=True)
    tree = subprocess.run(["git", "-C", str(r.root), "write-tree"], env=env, capture_output=True, check=True).stdout.decode().strip()
    git(r.root, "update-ref", "refs/heads/stores/alice", git(r.root, "commit-tree", tree, "-m", "a link beside them").strip())
    linked = PA.check(RP.Repo(r.root))["anchors"][0]
    check("LNK4 a store with a link in it, which no reader joins, stands for none of the records moved there",
          (linked["moved"], linked["missing"]) == ({}, [first]), linked)

    r, first, at = world("s0fractal/pa8")
    leaf = stamp(r)
    asked = []

    def answers(body):
        def opener(req, timeout):
            asked.append(req.full_url)
            if body is None:
                raise urllib.error.HTTPError(req.full_url, 404, "Pending confirmation in Bitcoin blockchain", {}, None)
            return contextlib.closing(io.BytesIO(body))
        return opener
    up = lambda body: APA.upgrade_store(RP.Repo(r.root), "alice", KEYS["alice"], opener=answers(body))
    waits, empty = up(None), up(pending(cal))
    n = len(RP.Repo(r.root).store.lines())
    filed = up(bytes([PA.OP_SHA256]) + block)
    again = up(bytes([PA.OP_SHA256]) + block)
    rep = RP.Repo(r.root).report()
    lin = next(x for x in rep["lineages"].values() if x["schema"] == PA.NAME)
    body, was = rep["_recs"][lin["leaf"]]["body"], rep["_recs"][leaf]["body"]
    got = PA.check(RP.Repo(r.root))
    seen = got["anchors"][0]
    want = hashlib.sha256(bytes.fromhex(was["records"])).digest()
    check("PA8 upgrade asks the proof's own calendar for its commitment: a 404 and an answer with no block file nothing; a block "
          "files the next version of the same stamp, the pending attestation kept, its Merkle root shown as explorers show it",
          [x["filed"] for x in waits + empty] == [None, None] and "no block" in waits[0]["why"] and n == len(RP.Repo(r.root).store.lines()) - 1
          and asked[0] == f"{cal}/timestamp/{was['records']}" and len(filed) == 1 and filed[0]["filed"] == lin["leaf"] and again == []
          and body["bitcoin_height"] == 880_001 and {k: body[k] for k in ("records", "size", "digest", "store")} == {k: was[k] for k in ("records", "size", "digest", "store")}
          and got["holds"] is True and seen["commit"] == at and len(seen["verified"]["pending"]) == 1
          and seen["look_up"] == [{"height": 880_001, "merkle_root": want[::-1].hex()}], (waits, empty, filed, again, seen))

    # PA13 (Codex on #761, 2026-12-17): the daily run reads the exit code alone, and an outage read as "no block yet" ended it green
    r, first, at = world("s0fractal/pa13")
    stamp(r, "https://calendar.invalid")
    stamp(r)
    codes, real = {}, APA.upgrade_proof
    for name, kind in (("waits", None), ("down", OSError("the calendar is down")), ("again", None)):
        def ask(digest, ots, calendars=APA.CALENDARS, timeout=15, opener=None, kind=kind):
            if kind and b"calendar.invalid" in ots:
                raise kind
            return None
        APA.upgrade_proof = ask
        try:
            with contextlib.redirect_stdout(io.StringIO()) as told:
                codes[name] = APA.main(["--root", str(r.root), "upgrade", "--actor", "alice", "--key", str(r.seed("alice"))])
        finally:
            APA.upgrade_proof = real
        codes[name] = codes[name], sorted((x.get("failed"), x["why"]) for x in json.loads(told.getvalue())["stamps"])
    none_yet = (False, "its calendar has no block for it yet")
    check("PA13 `upgrade` exits 0 while the calendars have no block yet and 1 when one could not be read; the other stamps are still asked "
          "about and every row says which it was", codes == {"waits": (0, [none_yet] * 2), "again": (0, [none_yet] * 2),
                                                             "down": (1, [none_yet, (True, "the calendar is down")])}, codes)

    asked.clear()
    r, first, at = world("s0fractal/pa9")
    stamp(r, "https://calendar.invalid")
    refused = up(bytes([PA.OP_SHA256]) + block)
    f = Path(tempfile.mkdtemp(dir=TMP)).resolve() / "pa9.ots"
    f.write_bytes(b"an older stamp")
    old_cwd, out = os.getcwd(), io.StringIO()
    stamping, APA.stamp_digest = APA.stamp_digest, lambda digest, **_: {
        "ots_bytes": PA.build_ots_file(digest, pending(cal)), "calendar": cal, "elapsed_ms": 1, "verified": {}}
    try:
        with contextlib.redirect_stdout(out):
            outside = APA.main(["--root", str(r.root), "stamp", "--ots", str(f.parent / "elsewhere.ots")]), (f.parent / "elsewhere.ots").exists()
            os.chdir(f.parent)
            code = APA.main(["--root", str(r.root), "stamp", "--ots", str(f)])
            kept = f.read_bytes()
            f.unlink()
            fresh = APA.main(["--root", str(r.root), "stamp", "--ots", str(f)])
    finally:
        APA.stamp_digest = stamping
        os.chdir(old_cwd)
    told = PA.check_proof(RP.Repo(r.root), f.read_bytes())
    check("PA9 a calendar a proof names that this reader does not know is never asked; a stamp kept as a file is never written over "
          "an older one nor outside the current directory, and is checked with no record of it",
          asked == [] and refused[0]["filed"] is None and "does not ask" in refused[0]["why"]
          and outside == (1, False) and code == 1 and kept == b"an older stamp" and fresh == 0 and told["holds"] is True and told["commit"] == at
          and told["missing"] == [], (asked, refused, code, kept, fresh, told))


def public_anchor_block_cases():
    """Whether the block a proof names is Bitcoin's: this repository's own stamp of 2026-12-15 and the header of block 980319."""
    from warrant import public_anchor as PA
    from warrant_agent import public_anchor as APA

    here = ROOT / "experiments" / "public-anchor"
    ots, header = (here / "646320fa.ots").read_bytes(), (here / "646320fa.header").read_text()
    r = anchored_store("s0fractal/pa11")
    r.commit("a store")
    repo = RP.Repo(r.root)
    bad = bytearray(ots)
    bad[len(bad) // 2] ^= 1

    def why(text):
        try:
            return PA.block_header(text)["hash"]
        except PA.ProofError as e:
            return str(e)

    easy = bytearray(bytes.fromhex(header))
    easy[72:76] = bytes.fromhex("ffff7f20")                     # a regression-test target: any laptop meets it
    while int.from_bytes(hashlib.sha256(hashlib.sha256(easy).digest()).digest(), "little") >= 0x7fffff << 232:
        easy[76] += 1
    ok = PA.block_header(header)
    rows = [PA.check_proof(repo, bytes(b), h) for b, h in ((ots, ()), (ots, [ok]), (bad, ()), (bad, [ok]), (ots, [dict(ok, merkle_root="0" * 64)]))]
    states = [x["block"]["state"] for x in rows]
    check("PA11 a proof's block is NOT_COMPARED until a header is given, CONFIRMED with its hash and time by the header that holds "
          "the proof's root, MISMATCH and a problem for a damaged proof or another block; a header whose hash misses its "
          "target, or that claims less work than a block takes, is refused",
          states == ["NOT_COMPARED", "CONFIRMED", "NOT_COMPARED", "MISMATCH", "MISMATCH"]
          and rows[1]["block"] == {"state": "CONFIRMED", "height": 980_319, "time": 1_797_364_993, "hash": ok["hash"]} and ok["hash"].startswith("0" * 19)
          and "no header given" in rows[3]["problem"] and rows[3]["holds"] is False and "no header given" not in (rows[1]["problem"] or "")
          and "does not meet" in why(header.strip()[:-2] + "00") and "less work" in why(easy.hex()) and "160" in why("00"), (states, rows[1], why(easy.hex())))

    asked, forged = [], easy.hex()

    def explorer(answers):
        def opener(req, timeout=None):
            asked.append(req.full_url)
            got = next((v for k, v in answers.items() if req.full_url.startswith(k)), None)
            if got is None:
                raise OSError("no answer")
            return contextlib.closing(io.BytesIO((got if "/header" in req.full_url else ok["hash"]).encode()))
        return opener

    first, second = APA.EXPLORERS
    f = Path(tempfile.mkdtemp(dir=TMP)).resolve() / "pa12.ots"
    args = namedtuple("A", "ots timeout")(str(f), 1)
    said = []
    with contextlib.chdir(f.parent):
        for proof, answers in ((ots, {first: forged, second: header}), (bytes(bad), {first: forged, second: header}), (ots, {first: forged})):
            f.write_bytes(proof)
            try:
                said.append(APA.confirm(repo, args, explorer(answers)))
            except (RuntimeError, ValueError) as e:
                said.append({"block": {"state": str(e)}})
    none = said.pop()["block"]["state"]
    check("PA12 confirm asks an explorer for the header of the block the proof names, by its height alone; a header without a "
          "block's work is passed over for the next explorer's, and with none left nothing is said of the proof",
          [x["block"]["state"] for x in said] == ["CONFIRMED", "MISMATCH"] and said[0].get("headers") == [header.strip()]
          and asked[0] == f"{first}/block-height/980319" and any(u.startswith(second) for u in asked)
          and "less work" in none and "no answer" in none, (said, none, asked))


def verify_anchor_cases():
    """Obligation 044f79ca item 1: `warrant verify` checks in-package `public-anchor@1` OTS proofs and external
    `--anchor` cross-store bundles under receiver trust, offline and identically in `warrant_verify.py`."""
    from warrant import public_anchor as PA

    # VA1: in-package public-anchor@1 with valid .ots passes; tampered .ots fails rely
    r = anchored_store("s0fractal/va1")
    r.attest("bob", r.put("alice", "schema", PA.SCHEMA))
    duty = r.entity("alice", "obligation@1", {"state": "open", "statement": "anchored duty", "serves": []})
    done = r.entity("alice", "obligation@1", {"state": "done", "statement": "anchored duty", "serves": []}, lineage=duty)
    r.attest("bob", done)
    r.commit("duty done")
    cal_uri = b"https://a.pool.opentimestamps.org"
    ops = bytes([PA.OP_ATTEST]) + PA.TAG_PENDING + PA.encode_varbytes(PA.encode_varbytes(cal_uri))
    good_ots = PA.build_ots_file(M.roots(r.store.snapshot())["records"], ops)
    PA.record_anchor(RP.Repo(r.root), "alice", KEYS["alice"], good_ots)
    pkg_ok = {
        "warrant": V.PACKAGE,
        "roots": [done],
        "lines": [b.decode().strip() for b in r.store.snapshot().raw],
        "blobs": {h: base64.b64encode(b).decode("ascii") for h, b in r.store.snapshot().blobs.items()},
    }
    p_ok = put("va1-ok.json", pkg_ok)
    c_ok, ans_ok = run([p_ok, "--config", str(r.dot / "v3.json")], keep=False)

    # Tampered proof blob (different valid-hash blob whose .ots initial digest mismatches records root)
    bad_ots = PA.OTS_MAGIC + b"\x01\x08" + (b"\x11" * 32) + ops
    bad_hash = hashlib.sha256(bad_ots).hexdigest()
    pkg_bad = json.loads(json.dumps(pkg_ok))
    pkg_bad["blobs"][bad_hash] = base64.b64encode(bad_ots).decode("ascii")
    pa_recs = [ln for ln in pkg_bad["lines"] if json.loads(ln)["record"].get("schema") == PA.NAME]
    pa_id = R.rid(json.loads(pa_recs[0])["record"])
    pkg_bad["lines"] = [
        R.line(R.record("entity", "alice", json.loads(ln)["record"]["at"],
                        {**json.loads(ln)["record"]["body"], "proof": bad_hash},
                        PA.NAME, prev=json.loads(ln)["record"]["prev"],
                        refs=sorted([json.loads(ln)["record"]["body"]["store"], bad_hash])),
               KEYS["alice"])[1].decode().strip()
        if R.rid(json.loads(ln)["record"]) == pa_id else ln
        for ln in pkg_bad["lines"]
    ]
    c_bad, ans_bad = run([put("va1-bad.json", pkg_bad), "--config", str(r.dot / "v3.json")], keep=False)
    check("VA1 warrant verify checks in-package public-anchor@1 OTS proofs offline: valid proof holds, mismatched proof fails rely",
          c_ok == 0 and ans_ok["rely"] is True and ans_ok["public_anchors"]["holds"] is True
          and c_bad == 1 and ans_bad["rely"] is False and ans_bad["public_anchors"]["holds"] is False,
          (c_ok, ans_ok.get("public_anchors"), c_bad, ans_bad.get("public_anchors")))

    # VA9: a public-anchor lineage of two histories, each version's proof good on its own
    pa_env = next(json.loads(x) for x in pkg_ok["lines"] if json.loads(x)["record"].get("schema") == PA.NAME)["record"]
    pa_first = R.rid(pa_env)
    later = [R.line(R.record("entity", "alice", pa_env["at"], dict(pa_env["body"], digest=n * 64), PA.NAME,
                             lineage=pa_first, prev=pa_first, refs=pa_env["refs"]), KEYS["alice"])[1].decode().strip() for n in "ab"]
    grew = answered(json.dumps(dict(pkg_ok, lines=[*pkg_ok["lines"], later[0]])).encode(), r.trust, r.profile)
    split = answered(json.dumps(dict(pkg_ok, lines=[*pkg_ok["lines"], *later])).encode(), r.trust, r.profile)
    check("VA9 a public anchor whose lineage forked is no anchor, though each version's proof verifies alone: the problem is "
          "named, the package is not relied on, and the sentences say verified only where it holds",
          grew["public_anchors"]["holds"] and any(x.startswith("public-anchor: 1 ") for x in grew["established"])
          and not split["public_anchors"]["holds"] and not split["rely"]
          and "forked" in (split["public_anchors"]["anchors"][0]["problem"] or "")
          and any(x.startswith("public-anchor: verification failed") for x in split["not_established"])
          and not any(x.startswith("public-anchor:") for x in split["established"]), (grew["public_anchors"], split["public_anchors"]))

    # VA18 (a blind reading of #680, ACC-3): a good proof, and a record that says more of it than it holds
    got = []
    for said in ({"bitcoin_height": 900_000}, {"calendar": "https://b.example"}, {"calendar": None}):
        env, raw = R.line(R.record("entity", "alice", pa_env["at"], dict(pa_env["body"], **said), PA.NAME,
                                   lineage=pa_first, prev=pa_first, refs=pa_env["refs"]), KEYS["alice"])
        there = answered(json.dumps(dict(pkg_ok, lines=[*pkg_ok["lines"], raw.decode().strip()])).encode(), r.trust, r.profile)["public_anchors"]
        was = r.store.lines()
        r.store.add_lines([raw])
        here = PA.check(RP.Repo(r.root))
        r.store.write_lines(was)
        got.append([(x["holds"], x["anchors"][0]["problem"]) for x in (there, here)])
    beyond = "the record names a {} its proof does not hold"
    check("VA18 a block or a calendar that an anchor's record names and its proof does not hold is a problem, in a package and in the store; a record that names none is not",
          got == [[(False, beyond.format("bitcoin_height"))] * 2, [(False, beyond.format("calendar"))] * 2, [(True, None)] * 2], got)

    # VA17: the same proof of the same root, said to be of another store
    other = dict(pkg_ok, lines=[
        R.line(dict(pa_env, body=dict(pa_env["body"], store="ab" * 32), refs=sorted(["ab" * 32, pa_env["body"]["proof"]])), KEYS["alice"])[1].decode().strip()
        if json.loads(ln)["record"] == pa_env else ln for ln in pkg_ok["lines"]])
    elsewhere = answered(json.dumps(other).encode(), r.trust, r.profile)
    row = elsewhere["public_anchors"]["anchors"][0]
    check("VA17 a public anchor of another store is no anchor of this one, though its proof is good and of these very records",
          not elsewhere["public_anchors"]["holds"] and not elsewhere["rely"] and "abababababab does not match" in (row["problem"] or ""), row)

    # VA18: a root that is no version, two steps from the bytes the package lacks
    src, h, o, d, a = base()
    c = src.put("eve", "challenge", {"target": a, "statement": "not read"}, refs=[a])
    pkg, whole = json.loads(package_of(src, [a])), {h: base64.b64encode(b"evidence bytes").decode()}
    held, bare = (answered(json.dumps(dict(pkg, blobs=x)).encode(), src.trust, src.profile) for x in (whole, {}))
    said = [(x["roots"][a]["why_not"], list(x["roots"][a]["challenges"]), x["roots"][a]["unavailable"], x["completeness"]["unavailable"]) for x in (held, bare)]
    check("VA18 a root that is an acceptance is no version, and is told all the same: the challenge against it, and the evidence that is "
          "missing behind the version it accepts", said == [(["NOT_A_VERSION"], [c], [], []), (["NOT_A_VERSION"], [c], [h], [h])], said)

    # VA2: cross-store anchor/1 export + verify --anchor detects HELD vs NOT_HELD after history rewrite
    a, b = anchored_store("s0fractal/va2-a", carol=False), anchored_store("s0fractal/va2-b")
    b.put("alice", "schema", AN.SCHEMA)
    duty_a = a.entity("alice", "obligation@1", {"state": "open", "statement": "cross anchored", "serves": []})
    done_a = a.entity("alice", "obligation@1", {"state": "done", "statement": "cross anchored", "serves": []}, lineage=duty_a)
    a.attest("bob", done_a)
    a.commit("done_a")
    AN.witness(RP.Repo(b.root), a.root, "carol", KEYS["carol"])
    anc_bundle = AN.export_bundle(RP.Repo(b.root), of_identity=AN.identity_of(a.store.snapshot(), json.loads((a.dot / "v3.json").read_text()))[0])
    anc_path = put("va2-anchor.json", anc_bundle)
    # Receiver trusts both a's keys and carol's witness key, and accepts anchor@1 from b's schema/author
    recv_trust = {"warrant": "trust/3", "keys": {**a.trust["keys"], "carol": b.trust["keys"]["carol"]}}
    recv_profile = a.profile
    pkg_a = {
        "warrant": V.PACKAGE,
        "roots": [done_a],
        "lines": [b_.decode().strip() for b_ in a.store.snapshot().raw],
        "blobs": {},
    }
    cfg_va2 = put("va2-recv.json", {"trust": recv_trust, "profile": recv_profile})
    c_held, ans_held = run([put("va2-pkg-held.json", pkg_a), "--config", cfg_va2, "--anchor", anc_path], keep=False)
    # Rewrite: drop `duty_a` line from package while asking about `done_a` (or another record)
    other_duty = a.entity("alice", "obligation@1", {"state": "open", "statement": "extra", "serves": []})
    pkg_dropped = {
        "warrant": V.PACKAGE,
        "roots": [other_duty],
        "lines": [b_.decode().strip() for b_ in a.store.snapshot().raw
                  if R.rid(json.loads(b_)["record"]) != done_a],
        "blobs": {},
    }
    p_drop = put("va2-pkg-drop.json", pkg_dropped)
    c_drop, ans_drop = run([p_drop, "--config", cfg_va2, "--anchor", anc_path], keep=False)
    src, _, _, d, _ = base()
    odd = src.put("alice", "entity", {"state": 7}, "obligation@1")
    pkg = json.loads(package_of(src, [d]))
    ans, plain = answered(json.dumps(pkg).encode(), src.trust, src.profile), io.StringIO()
    with contextlib.redirect_stdout(plain):              # an output that takes text alone
        code = V.main([put("va19.json", pkg), "--config", put("va19-recv.json", {"trust": src.trust, "profile": src.profile})])
    check("VA19 the sentences say how many anchors held, and which problems the engine listed; an output of text alone is given the same answer",
          any(x.startswith("anchors: all anchored records held across 1 anchor lineage ") for x in ans_held["established"])
          and any("the engine lists 1 problem: INVALID 1" in x for x in ans["not_established"]) and odd in ans["execution"]["invalid"]
          and code in (0, 1) and plain.getvalue().encode() == C.canon(ans) + b"\n", (ans_held["established"], ans["not_established"], code, plain.getvalue()[:200]))
    check("VA2 warrant anchor export produces anchor/1 and warrant verify --anchor enforces held vs NOT_HELD on dropped records",
          anc_bundle["warrant"] == "anchor/1" and c_held == 0 and ans_held["rely"] is True
          and ans_held["anchors"]["holds"] is True and ans_held["anchors"]["bundles"][0]["one_account"] == []
          and c_drop == 1 and ans_drop["rely"] is False and ans_drop["anchors"]["holds"] is False
          and done_a in ans_drop["anchors"]["bundles"][0]["anchors"][0]["missing"],
          (c_held, ans_held.get("anchors"), c_drop, ans_drop.get("anchors")))

    bare = [json.dumps(dict(json.loads(x), sig=None), separators=(",", ":")) if R.rid(json.loads(x)["record"]) == duty_a else x for x in pkg_a["lines"]]
    _, ans_bare = run([put("va21-pkg.json", dict(pkg_a, lines=bare)), "--config", cfg_va2, "--anchor", anc_path], keep=False)
    counted = [x["anchors"]["bundles"][0]["anchors"][0].get("unsigned") for x in (ans_held, ans_bare)]
    check("VA21 an anchor names ids and no signatures: of the anchored records a package holds, the answer counts those that stand without one that counts",
          counted == [0, 1], counted)

    # VA3: untrusted anchor signer (not in receiver's trust) cannot vouch via embedded bundle trust
    anc_embedded = put("va3-embedded.json", {**anc_bundle, "trust": b.trust, "profile": b.profile})
    untrusted_cfg = put("va3-untrusted.json", {"trust": a.trust, "profile": a.profile})
    c_untrust, ans_untrust = run([put("va2-pkg-held2.json", pkg_a), "--config", untrusted_cfg, "--anchor", anc_embedded], keep=False)
    check("VA3 verify --anchor refuses an anchor bundle signed by a key outside the receiver's trust",
          c_untrust == 1 and ans_untrust["rely"] is False and ans_untrust["anchors"]["holds"] is False
          and "no trusted anchor@1 lineage" in (ans_untrust["anchors"]["bundles"][0]["problem"] or ""),
          (c_untrust, ans_untrust.get("anchors")))

    # VA4: standalone warrant_verify.py matches warrant.verify bytes & exit code with --anchor and public-anchor@1
    p_held = put("va4-pkg-held.json", pkg_a)
    out_ok = subprocess.run([sys.executable, "-I", "-S", str(SINGLE), p_ok, "--config", str(r.dot / "v3.json")],
                            capture_output=True, text=True)
    out_anc = subprocess.run([sys.executable, "-I", "-S", str(SINGLE), p_held, "--config", cfg_va2, "--anchor", anc_path],
                             capture_output=True, text=True)
    check("VA4 standalone warrant_verify.py matches warrant.verify output and exit codes on public-anchor@1 and --anchor",
          out_ok.returncode == c_ok and out_ok.stdout == C.canon(ans_ok).decode() + "\n"
          and out_anc.returncode == c_held and out_anc.stdout == C.canon(ans_held).decode() + "\n",
          (out_ok.returncode, out_anc.returncode, out_ok.stderr[-200:], out_anc.stderr[-200:]))

    # VA5: handoff export + warrant verify resolves blob-referenced acceptance files
    rb, xb, blob_b, db = pinned()
    files_blob_id = rb.store.put_blob(C.canon({"lib/code.py": blob_b}))
    ab = rb.attest("bob", db, commit=xb, files=files_blob_id)
    rb.commit("blob-referenced pin")
    pkg_blob = export(rb, db).get("package", {})
    fresh_b = at(rb)
    code_b0, ans_b0 = ask(pkg_blob, rb, "--checkout", fresh_b)
    (rb.root / "lib" / "code.py").write_text("X = 9\n")
    yb = rb.commit("change pinned file")
    code_b1, ans_b1 = ask(pkg_blob, rb, "--checkout", at(rb))
    pkg_drop_blob = {**pkg_blob, "blobs": {h: v for h, v in pkg_blob["blobs"].items() if h != files_blob_id}}
    code_drop, ans_drop_b = ask(pkg_drop_blob, rb, "--checkout", fresh_b)
    check("VA5 handoff export packages files blobs and warrant verify resolves them identically (FRESH/STALE/UNKNOWN)",
          files_blob_id in pkg_blob["blobs"]
          and code_b0 == 0 and pins_of(ans_b0, db).get("verdict") == "FRESH"
          and pins_of(ans_b0, db)["acceptances"][0]["attest"] == ab
          and pins_of(ans_b0, db)["acceptances"][0]["files"] == [{"path": "lib/code.py", "blob": blob_b, "verdict": "UNCHANGED", "detail": ""}]
          and code_b1 == 1 and root(ans_b1, db).get("lineage", {}).get("reliance") == "STALE"
          and pins_of(ans_b1, db)["acceptances"][0]["files"][0]["detail"] == f"since {yb[:12]}"
          and code_drop == 1 and pins_of(ans_drop_b, db).get("verdict") == "STALE"
          and pins_of(ans_drop_b, db)["acceptances"][0]["verdict"] == "UNKNOWN",
          (files_blob_id in pkg_blob["blobs"], code_b0, ans_b0.get("established"), code_b1, code_drop, pins_of(ans_drop_b, db)))


def answered(raw, trust, profile, **how):
    """The verifier's answer; where it fails instead, one that satisfies no case (a crash is never an answer)."""
    try:
        return V.verify(raw, trust, profile, **how)
    except Exception as e:                       # any error of the verifier's own is what the cases below look for
        row = {"holds": None, "problem": f"crashed: {e!r}", "anchors": [], "one_account": []}
        return {"rely": None, "absence": {"holds": None, "why": row["problem"], "equivocation": []},
                "anchors": {"holds": None, "bundles": [row]}, "public_anchors": {"holds": None, "anchors": [row]},
                "established": [], "not_established": []}


def forged_witness_cases():
    """What a sender can make up instead of a witness's word: each forgery is one step from a witness/1 that holds."""
    r, d, c, s1, T, Pf = witness_repo()
    rp = RP.Repo(r.root)
    w = SN.prove(rp, s1, [d])
    without = SN.prove(rp, s1, [d])
    # the store as the sender would have it: no challenge c in it, its trees made from what is left
    lines = [x for x in (r.dot / "records.jsonl").read_text().splitlines() if R.rid(json.loads(x)["record"]) != c]
    less = V.snapshot([x.encode() + b"\n" for x in lines], {})
    real = rp.report()["_recs"][s1]
    eve = K.Key.from_seed_hex("ab" * 32)

    def made(key=None, schema=SN.NAME, kind="entity", spoil=False, **body):
        rec = R.record(kind, "carol", real["at"], {**real["body"], **M.roots(less), **body}, schema, prev=real["prev"],
                       refs=[body["target"]] if "target" in body else ())
        i, line = R.line(rec, key or KEYS["carol"])
        env = json.loads(line)
        if spoil:
            flip(env)
        entries = M.index_entries(less)
        frame = [*w["said"]["proofs"], *(t for t, _ in entries)]
        said = M.pack({k: M.prove_said(less, k) for k in set(frame)})
        return dict(without, lines=[env], use=i, said=said)
    ask = lambda doc: answered(package_of(r, [d], drop={c}), T, Pf, witness=doc)
    signed = ask(made())
    forged = {"another key": ask(made(key=eve)), "a spoiled signature": ask(made(spoil=True)),
              "another schema": ask(made(schema="draft@1")),
              **{k: ask(made(kind=k, target=d)) for k in ("attest", "challenge")}}
    check("WT21 a snapshot naming the witness but signed with a key the receiver does not bind to it, with its signature "
          "spoiled, of another schema, or that is an attest or a challenge is no word of the witness: over a store the sender emptied of a challenge it "
          "proves nothing and the package is not relied on, where the witness's own snapshot of that store would hold",
          signed["absence"]["holds"] and signed["rely"]
          and all(not x["absence"]["holds"] and not x["rely"] and "is no snapshot@1 signed" in x["absence"]["why"]
                  for x in forged.values()), (signed["absence"], {k: x["absence"] for k, x in forged.items()}))
    bodies = [{"index": None}, {"index": "0" * 63}, {"records": 7}, {"records": ["0" * 64]}]
    unnamed = [ask(made(**b)) for b in bodies]
    check("WT22 a snapshot its witness signed with no index or records root is an answer that proves nothing and says so",
          all(not x["absence"]["holds"] and not x["rely"] and x["absence"]["why"] == "the snapshot names no records and index roots"
              for x in unnamed), [x["absence"]["why"] for x in unnamed])
    first, second = made(), made(commit="0" * 40)
    one, two = ask(first), ask(dict(first, lines=[*first["lines"], *second["lines"]]))
    check("WT23 a witness that signed two snapshots after the same one is not believed on either: both are named, "
          "`absence` does not hold and the package is not relied on",
          one["absence"]["holds"] and one["rely"]
          and two["absence"]["equivocation"] == [sorted([first["use"], second["use"]])]
          and not two["absence"]["holds"] and not two["rely"], (one["absence"], two["absence"]))
    says = lambda ans, part, start: any(x.startswith(start) for x in ans[part])
    after = [R.line(R.record("entity", "carol", real["at"], dict(real["body"], commit=n * 40), SN.NAME, prev=s1),
                    KEYS["carol"])[1].decode().strip() for n in "12"]
    own = next(x for x in (r.dot / "records.jsonl").read_text().splitlines() if R.rid(json.loads(x)["record"]) == s1)
    order = lambda xs: answered(json.dumps({"warrant": "package/3", "roots": [s1], "lines": [own, *xs], "blobs": {}}).encode(), T, Pf)
    line_, split = order(after[:1]), order(after)
    check("WT26 the answer's sentences say it too: absence is established only where it holds, not shown (with why) where it "
          "does not, and unmentioned where no witness was given; a writer whose order forks in the package is named",
          says(one, "established", "absence: every") and not says(one, "not_established", "absence: not shown")
          and says(two, "not_established", "absence: not shown: carol showed two histories") and not says(two, "established", "absence:")
          and not says(split, "established", "absence:") and not says(split, "not_established", "absence:")
          and says(split, "not_established", "completeness: 1 writer with two records naming the same earlier one")
          and not any("naming the same earlier one" in x for x in line_["not_established"]),
          (one["established"][-1:], two["not_established"], split["not_established"], line_["not_established"]))
    snap = r.store.snapshot()
    keys, top = [t for t, _ in M.index_entries(snap)], M.roots(snap)["index"]
    leaf = lambda j: M.prove_said(snap, keys[j])["in"]
    mid = len(keys) // 2
    beside = lambda b, a: M.check(dict(M.prove_said(snap, keys[mid]), **{"in": None, "before": b, "after": a}), top)
    claim = lambda b, a: beside(leaf(b), leaf(a))
    # in the key's own place, a leaf that is not there: its neighbour's
    lie = lambda j: dict(leaf(mid), data=leaf(j)["data"])
    denied = [claim(mid - 1, mid), claim(mid, mid + 1), beside(leaf(mid - 1), lie(mid + 1)), beside(lie(mid - 1), leaf(mid + 1))]
    empty = V.snapshot([], {})
    check("WT24 two neighbours on the same side of a key, below it or above it, do not prove it absent, nor does the key's own "
          "leaf as a neighbour, nor a leaf the tree does not hold in its place; in the empty tree every key is",
          denied == [(False, None)] * 4 and
          mid >= 2 and mid + 2 < len(keys) and claim(mid - 2, mid - 1) == (False, None) and claim(mid + 1, mid + 2) == (False, None)
          and M.check(M.prove_said(empty, d)) == (True, []) and M.check(M.prove_record(empty, d)) == (True, False),
          (mid, len(keys), claim(mid - 2, mid - 1), claim(mid + 1, mid + 2), denied))
    of, other = M.prove_said(snap, d), next(k for k in keys if k != d)
    top_records, rec_other = M.roots(snap)["records"], M.prove_record(snap, next(i for i in sorted(snap.lines) if i != d))
    swapped = [M.check(dict(of, **{"in": M.prove_said(snap, other)["in"]}), top),
               M.check(dict(M.prove_record(snap, d), **{"in": rec_other["in"]}), top_records)]
    nothing = [M.check({"tree": tree, "key": d, "size": 0, "root": root, "in": None, "before": None, "after": None}, root)
               for tree, root in (("index", top), ("records", top_records))]
    check("WT30 a proof speaks of its own key and tree alone: another key's leaf in the key's place shows nothing, and a tree "
          "said to be empty is only the empty tree's root",
          M.check(of, top)[0] and swapped == [(False, None)] * 2 and all(not x[0] for x in nothing), (swapped, nothing))
    plain = R.record("entity", "alice", 1, {"target": d, "name": "obligation@1"}, "obligation@1")
    more = V.snapshot([ln for ln in snap.raw] + [R.line(plain, KEYS["alice"])[1]], {})
    check("WT31 the reverse index lists by kind, not by a member's name: an entity whose body has a `target` or a `name` is no "
          "answer to that record and no version of that schema",
          len(more.lines) == len(snap.lines) + 1 and M.index_entries(more) == M.index_entries(snap),
          len(more.lines) - len(snap.lines))
    usage = [run([put("p.json", package_of(r, [d])), "--config", str(r.dot / "v3.json"), *more], keep=False)
             for more in (["--extends", s1], ["--extends", s1[:12], "--witness", put("w.json", w)])]
    held = run([put("p.json", package_of(r, [d])), "--config", str(r.dot / "v3.json"), "--extends", s1, "--witness",
                put("w.json", w)], keep=False)
    check("WT25 --extends without --witness, or with part of an id, is a usage error: it is never taken and left unread",
          held[0] in (0, 1) and held[1]["absence"]["holds"] and all(code == 2 and ans == {} for code, ans in usage),
          (held[0], usage))


def verify_clauses_cases():
    """Clauses of the verifier no case above asked for, each found by breaking it (warrant#878's method)."""
    from warrant import public_anchor as PA
    r, d, c, s1, T, Pf = witness_repo()
    w = SN.prove(RP.Repo(r.root), s1, [d])
    whole, less = (answered(package_of(r, [d], drop=x), T, Pf, witness=w) for x in ((), {c}))
    bare = answered(package_of(r, [d]), T, Pf, witness=dict(w, said={}))
    whys = [str(x["absence"]["why"]) for x in (whole, less, bare)]
    told = lambda x, *words: any(all(k in line for k in words) for line in x["not_established"])  # noqa: E731
    check("WT36 an absence not shown says why: how many records are missing, or how many ids have no proof; one that is shown "
          "says neither, nor names later versions or uncounted records where there are none",
          whole["absence"]["holds"] and whys[0] == "None" and whys[1].startswith("1 record(s) of the frame")
          and "have no proof against" in whys[2] and not told(whole, "0 later") and not told(whole, "0 record")
          and told(less, "absence: not shown: 1 record(s)"), whys)
    shapes = [["warrant", "lines", "use", "said"], dict(w, more=1), dict(w, warrant="witness/2"), {k: w[k] for k in ("warrant", "lines", "use")}]
    odd = [answered(package_of(r, [d]), T, Pf, witness=x) for x in shapes]
    check("WT37 a witness/1 is an object of its four members under its own name: anything else proves nothing and says so",
          all(x["absence"]["holds"] is False and str(x["absence"]["why"]).startswith("WITNESS_SHAPE") and x["rely"] is False
              for x in odd), [x["absence"] for x in odd])

    stranger = K.Key.from_seed_hex("cd" * 32)
    said_by = R.record("challenge", "key:" + stranger.public, 1800000500, {"target": d, "statement": "a stranger's no"}, None, refs=[d])
    q, line = R.line(said_by, stranger)
    with (r.dot / "records.jsonl").open("ab") as f:
        f.write(line)
    r.commit("a stranger objects")
    s2 = SN.witness(RP.Repo(r.root), "carol", KEYS["carol"])
    r.commit("carol witnesses it")
    env = json.loads(line)
    flip(env)
    pkg = json.loads(package_of(r, [d]))
    spoiled = dict(pkg, lines=[json.dumps(env, separators=(",", ":")) if R.rid(json.loads(x)["record"]) == q else x for x in pkg["lines"]])
    w2 = SN.prove(RP.Repo(r.root), s2, [d])
    heard, unheard = (answered(json.dumps(x).encode(), T, Pf, witness=w2)["absence"] for x in (pkg, spoiled))
    check("WT38 a challenge under a key its actor names itself by carries what is needed to check it: with its signature spoiled it "
          "is missing, never `uncounted` as a line this receiver has no key for",
          heard["holds"] is True and unheard["holds"] is False and unheard["missing"] == [q] and unheard["uncounted"] == [], (heard, unheard))
    body = C.canon(next(x for x in map(lambda x: json.loads(x)["record"], pkg["lines"]) if R.rid(x) == d))
    twice = answered(json.dumps(dict(pkg, blobs={d: base64.b64encode(body).decode()})).encode(), T, Pf)["roots"][d]
    check("U61 a record whose own bytes the package also carries as a blob is still that record", twice["kind"] == "entity", twice)

    broken = [dict(pkg, blobs=[]), dict(pkg, blobs="x"), dict(pkg, roots={}), dict(pkg, roots=""), dict(pkg, roots=None)]
    codes = [str(answered(json.dumps(x).encode(), T, Pf).get("refused")) for x in broken]
    check("U60 a package's blobs are an object and its roots a list: an empty string or object in their place is no package",
          all("NOT_A_PACKAGE" in x for x in codes), codes)

    t, f, both = put("t.json", T), put("p.json", Pf), put("both.json", {"trust": T, "profile": Pf})
    path = put("a.json", pkg)
    asked = [["--profile", f], ["--trust", t], [], ["--config", both, "--trust", t], ["--config", both, "--profile", f]]
    got = [run([path, *x], keep=False)[0] for x in (*asked, ["--config", both], ["--trust", t, "--profile", f])]
    check("U62 a receiver is named whole and once: a trust or a profile alone, neither, or one beside --config is a wrong command line, exit 2",
          got[:5] == [2] * 5 and not {2, 3} & set(got[5:]), got)

    # a public anchor, and an anchor of another store, beside a root that is not to be relied on
    a, b = anchored_store("s0fractal/vc-a", carol=False), anchored_store("s0fractal/vc-b")
    a.attest("bob", a.put("alice", "schema", PA.SCHEMA))
    b.put("alice", "schema", AN.SCHEMA)
    duty = a.entity("alice", "obligation@1", {"state": "open", "statement": "waits", "serves": []})
    done = a.entity("alice", "obligation@1", {"state": "done", "statement": "waits", "serves": []}, lineage=duty)
    a.commit("nobody accepted it")
    ops = bytes([PA.OP_ATTEST]) + PA.TAG_PENDING + PA.encode_varbytes(PA.encode_varbytes(b"https://a.pool.opentimestamps.org"))
    PA.record_anchor(RP.Repo(a.root), "alice", KEYS["alice"], PA.build_ots_file(M.roots(a.store.snapshot())["records"], ops))
    a.commit("stamped")
    AN.witness(RP.Repo(b.root), a.root, "carol", KEYS["carol"])
    other = anchored_store("s0fractal/vc-c", carol=False)
    other.entity("alice", "obligation@1", {"state": "open", "statement": "elsewhere", "serves": []})
    other.commit("another store")
    AN.witness(RP.Repo(b.root), other.root, "carol", KEYS["carol"])
    bundle = AN.export_bundle(RP.Repo(b.root))
    whole = b.store.file.read_bytes()
    spoiled = {}
    for junk in (b"no json\n", b'{"not": "a record"}\n', b"[]\n", b'{"record": 7, "sig": null}\n'):
        b.store.file.write_bytes(whole + junk)
        try:
            spoiled[junk] = AN.export_bundle(RP.Repo(b.root)) == bundle
        except Exception as e:
            spoiled[junk] = repr(e)
    b.store.file.write_bytes(whole)
    check("VA20 a line of the store that is no record is left out of the export, as every reader leaves it, and stops nothing",
          set(spoiled.values()) == {True}, spoiled)
    trust = {"warrant": "trust/3", "keys": {**a.trust["keys"], "carol": b.trust["keys"]["carol"]}}
    snap = a.store.snapshot()
    raw = lambda roots=(done,), blobs=True, drop="": json.dumps({  # noqa: E731
        "warrant": V.PACKAGE, "roots": list(roots), "blobs": {h: base64.b64encode(x).decode() for h, x in snap.blobs.items()} if blobs else {},
        "lines": [x.decode().strip() for x in snap.raw if json.loads(x)["record"]["schema"] != drop]}).encode()
    waits = answered(raw(), trust, a.profile, anchors=[bundle])
    check("VA10 a public anchor and another store's anchor that hold make nothing relied on that waits for its acceptance",
          waits["public_anchors"]["holds"] is True and waits["anchors"]["holds"] is True and waits["rely"] is False,
          (waits["rely"], waits["public_anchors"], waits["anchors"]))
    rows = waits["anchors"]["bundles"][0]["anchors"]
    check("VA11 of a witness that anchors several stores only the anchor of this one is read: another store's records are not "
          "missing here", len(rows) == 1 and rows[0]["missing"] == [] and rows[0]["held"] > 0, rows)
    b.attest("bob", b.put("alice", "schema", PA.SCHEMA))
    stamp = next(x for x in (json.loads(x)["record"] for x in raw_lines(snap)) if x["schema"] == PA.NAME)
    named = b.put("carol", "entity", stamp["body"], PA.NAME, refs=stamp["refs"])
    b.commit("a stamp that names this store, among carol's anchors")
    mixed = AN.export_bundle(RP.Repo(b.root))
    mixed = dict(mixed, lines=raw_lines(b.store.snapshot()))
    beside = answered(raw(), trust, a.profile, anchors=[mixed])["anchors"]
    check("VA14 a record of another schema that names this store is no anchor of it, whoever signed it",
          named in b.report()["versions"] and beside["holds"] is True and len(beside["bundles"][0]["anchors"]) == 1, beside)
    view = V.E.View(snap, trust, a.profile)
    named = json.loads(next(x for x in raw_lines(snap) if json.loads(x)["record"]["schema"] == PA.NAME))["record"]["body"]["records"]
    stamped = [V._public_anchors(snap, view, view.report(), x) for x in ({"records": named}, {"records": "0" * 64}, None)]
    check("VA15 a public anchor is compared with the records root the witness signed, where a witness spoke, and with none otherwise",
          [x["anchors"][0]["matches_witness"] for x in stamped] == [True, False, None], stamped)
    gone = answered(raw(blobs=False), trust, a.profile)["public_anchors"]
    nameless = answered(raw(drop="rules@1"), trust, a.profile)["public_anchors"]
    check("VA12 a public anchor whose proof the package lacks says so and does not hold; in a package with no rules@1 identity the "
          "proof is still checked against the root it names",
          gone["holds"] is False and gone["anchors"][0]["problem"] == "proof blob missing"
          and nameless["anchors"][0]["problem"] is None and bool(nameless["anchors"][0]["verified"]), (gone, nameless))
    size = sum(len(x.encode()) + 1 for x in bundle["lines"]) + sum(len(base64.b64decode(x)) for x in bundle["blobs"].values())

    def unpacked(limit):
        try:
            return bool(V.unpack(as_pkg(bundle), limit=limit))
        except V.Refusal as e:
            return e.code
    fits, over = unpacked(size), unpacked(size - 1)
    check("VA13 an anchor bundle of exactly as many bytes as the receiver reads is read; one more is TOO_LARGE",
          fits is True and over == "TOO_LARGE", (fits, over))


def beside_the_witness_cases():
    """What lies beside a witness's snapshot in its document, and beside the roots in the package, decides nothing."""
    r, d, c, s1, T, Pf = witness_repo()
    pkg = json.loads(package_of(r, [d]))
    w = SN.prove(RP.Repo(r.root), s1, [d])
    real = next(x["record"] for x in w["lines"] if R.rid(x["record"]) == s1)
    eve = K.Key.from_seed_hex("ab" * 32)
    line = lambda key, *a, **k: json.loads(R.line(R.record(*a, **k), key)[1])  # noqa: E731
    more = {"another witness": line(KEYS["bob"], "entity", "bob", real["at"], real["body"], SN.NAME, refs=real["refs"]),
            "its other record": line(KEYS["carol"], "entity", "carol", real["at"], {"state": "open", "statement": "x", "serves": []}, "obligation@1"),
            "its attest": line(KEYS["carol"], "attest", "carol", real["at"], {"target": s1, "verdict": "accept"}, SN.NAME, refs=[s1]),
            "one in its name": line(eve, "entity", "carol", real["at"] + 1, real["body"], SN.NAME, refs=real["refs"])}
    ask = lambda doc, p=pkg: answered(json.dumps(p).encode(), T, Pf, witness=doc)["absence"]  # noqa: E731
    got = {k: ask(dict(w, lines=[*w["lines"], x])) for k, x in more.items()}
    check("WT39 a witness shows two histories by two snapshots of its own, signed: another actor's snapshot, its record of another "
          "schema, its attest or one signed by a key that is not its own, in the same document, shows none",
          all(x["holds"] is True and x["equivocation"] == [] for x in got.values()), got)
    env = w["lines"][0]
    bent = [dict(env, more=1), dict(env, sig=dict(env["sig"], key="x")), dict(env, sig=dict(env["sig"], ed25519="x")),
            dict(env, sig=dict(env["sig"], ed25519=7))]
    got = [ask(dict(w, lines=[*w["lines"], x])) for x in bent]
    check("WT40 a line of a witness/1 is a record and a signature written as such, and nothing more",
          all(x["holds"] is False and str(x["why"]).startswith("WITNESS_SHAPE") for x in got), got)
    use = next(x for x in w["lines"] if R.rid(x["record"]) == w["use"])
    again = lambda key: ask(dict(w, lines=[x for x in w["lines"] if x is not use] + [json.loads(R.line(use["record"], key, "dsse")[1])]))  # noqa: E731
    check("WTD1 a witness's snapshot signed as a DSSE envelope is as good as one signed over its id, and by another's key as bad",
          again(KEYS["carol"])["holds"] is True and again(eve)["holds"] is False, (again(KEYS["carol"]), again(eve)))
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "apart", "serves": []})
    later = r.entity("alice", "obligation@1", {"state": "open", "statement": "apart, reworded", "serves": []}, lineage=o)
    apart = ask(w, json.loads(package_of(r, [d], drop={o})))
    check("WT41 a record of the package outside the roots' frame, whose earlier version the package lacks, leaves nothing of the "
          "frame missing", later and apart["holds"] is True and apart["missing"] == [], apart)
    # carol's `d` rests on a record of another store: no witness of this one speaks of it
    far = r.entity("alice", "obligation@1", {"state": "open", "statement": "leans on another store", "serves": []}, refs=["e" * 64])
    r.commit("a reference out of the store")
    s2 = SN.witness(RP.Repo(r.root), "carol", KEYS["carol"])
    r.commit("carol witnesses it")
    w2 = SN.prove(RP.Repo(r.root), s2, [far])
    away = ask(w2, json.loads(package_of(r, [far])))
    odd = [ask(dict(w2, said=dict(w2["said"], proofs=x)), json.loads(package_of(r, [far]))) for x in (7, None)]
    check("WT42 a record of another store that a root names is no gap of the witnessed one: only what a proof speaks of is asked; "
          "proofs in another shape prove nothing, and are no error of the verifier",
          away["holds"] is True and away["unproved"] == [] and all(x["holds"] is False for x in odd), (away, odd))
    no_bob = dict(T, keys={a: k for a, k in T["keys"].items() if a != "bob"})
    moves = dict(Pf, roles=dict(Pf["roles"], migrator=["alice"]))
    apart = V.verify(package_of(r, [d]), no_bob, moves, witness=w)["absence"]
    check("WT43 for a receiver who lets somebody migrate, a signed line of an actor it binds no key to is `uncounted` as for any other",
          c in apart["uncounted"] and c not in apart["missing"], apart)
    bad = [put("cfg.json", x) for x in ([], ["trust", "profile"], {"trust": T}, {"profile": Pf})]
    codes = [run([put("a.json", pkg), "--config", x], keep=False)[0] for x in bad]
    times = [run([put("a.json", pkg), "--config", put("both.json", {"trust": T, "profile": Pf}), "--as-of", n], keep=False)[0] for n in ("0", "-1")]
    check("U65 a --config that is no object holding both trust and profile is a wrong command line, and so is a negative --as-of; 0 is a time",
          codes == [2] * 4 and times == [1, 2], (codes, times))
    check("U66 what the roots rest on and the package lacks is counted in words that agree with the number",
          [V._n(n, "record or blob", "records or blobs") for n in (1, 2)] == ["1 record or blob", "2 records or blobs"]
          and V._n(2, "line") == "2 lines", None)
    torn = answered(json.dumps(dict(pkg, lines=[*pkg["lines"], "not a\nrecord"])).encode(), T, Pf)
    check("U63 a line that is no record is counted once, though it holds a second newline too",
          "1 line(s) of the package are not records" in json.dumps(torn), torn.get("refused"))
    both = put("both.json", {"trust": T, "profile": Pf})
    codes = [run([put("a.json", pkg), "--config", both, "--max-bytes", n], keep=False) for n in ("0", "1")]
    check("U64 --max-bytes 1 is a bound like another: the package is larger than that and refused, where 0 is a wrong command line",
          [x[0] for x in codes] == [2, 1] and "larger than 1 bytes" in json.dumps(codes[1][1]), codes)


def more_pins_cases():
    """How an acceptance's named files are read, clause by clause, with no tree beside the package and with one."""
    import tools_test as TT
    from warrant import bootstrap as BS
    from warrant import claims as CL
    with contextlib.redirect_stdout(io.StringIO()):
        r = TT.checker_repo()
    (r.root / "pinned.txt").write_text("as checked\n")
    x = r.commit("the bytes checked")
    blob = git(r.root, "rev-parse", f"{x}:pinned.txt")
    bodies = {"whole": {"closure": CL.CLOSURE, "files": {"pinned.txt": blob}}, "no files": {"closure": CL.CLOSURE},
              "no closure": {"files": {"pinned.txt": blob}}}
    got = {}
    for k, more in bodies.items():
        c = TT.claim(r, id="V3-3-" + str(len(got) + 1))
        TT.put_as(r, CL.CHECKER, dict({"target": c, "verdict": "accept", "commit": "ab" * 32}, **more), [c])
        try:
            got[k] = V.verify(package_of(r, [c]), r.trust, r.profile)["roots"][c]["pins"]
        except Exception as e:                       # noqa: BLE001  a crash is no answer: the case fails by it
            got[k] = {"verdict": repr(e), "acceptances": [{"commit": None, "files": None}]}
    rows = {k: x["acceptances"] for k, x in got.items()}
    check("VP13 the checker's acceptance is listed once where the guard counts it too, with its commit (64 digits also); one that names no "
          "files or no rule its files were closed under has none to compare, and pins its claim all the same",
          all(x["verdict"] == "NOT_CHECKED" and [a.get("verdict") for a in x["acceptances"]] == ["NOT_CHECKED"] for x in got.values())
          and all(x[0]["commit"] == "ab" * 32 for x in rows.values())
          and [len(rows[k][0]["files"]) for k in bodies] == [1, 0, 0], got)
    r = Repo(roles=dict(ROLES, **{"roadmap/acceptor": ["bob"]}), git_init=True)
    (r.root / "a.txt").write_text("old\n")
    x = r.commit("a file")
    goal = next(s for s in BS.SCHEMAS if s["name"] == "goal@1")
    r.attest("bob", r.put("alice", "schema", dict(goal, name="plan@1", states=dict(goal["states"], retired=None))))
    guard = {"roles": ["roadmap/acceptor"], "quorum": 1, "match": ACCEPT, "requires": []}
    pin = {"commit": x, "files": {"a.txt": git(r.root, "rev-parse", f"{x}:a.txt")}}
    old = r.put("alice", "entity", {"state": "retired", "key": "G1", "text": "q"}, "plan@1", guard=guard)
    r.attest("bob", old, **pin)
    met = r.entity("alice", "goal@1", {"state": "met", "key": "G2", "text": "q", "established": ["held"]}, guard=guard)
    r.attest("bob", met, **pin)
    r.put("bob", "challenge", {"target": met, "statement": "no"}, refs=[met])
    (r.root / "a.txt").write_text("new\n")
    r.commit("the file changes")
    ans = V.verify(package_of(r, [old, met]), r.trust, r.profile, checkout=V.read_checkout(r.root))["roots"]
    check("VP14 only a claim leaves the freshness gate by being retired: another schema's `retired` keeps its pins",
          ans[old]["pins"]["verdict"] == "STALE", ans[old])
    check("VP15 a challenged version whose files changed too stays CHALLENGED, with STALE said beside it",
          ans[met]["lineage"]["reliance"] == "CHALLENGED" and ans[met]["why_not"] == ["CHALLENGED", "STALE"], ans[met])


def raw_lines(snap):
    return [x.decode().strip() for x in snap.raw]


def as_pkg(bundle):
    return {"warrant": V.PACKAGE, "roots": [], "lines": bundle["lines"], "blobs": bundle["blobs"]}


def pins_read_cases():
    """What pins a version, and a checker's pin outside the guard whose bytes are the tree's."""
    import tools_test as TT
    from warrant import claims as CL
    r = Repo(roles=dict(ROLES, **{"roadmap/acceptor": ["bob"]}), git_init=True)
    (r.root / "a.txt").write_text("old\n")
    x = r.commit("a file")
    d = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "q"},
                 guard={"roles": ["roadmap/acceptor"], "quorum": 1, "match": {"verdict": "reviewed"}, "requires": []})
    r.put("bob", "attest", {"target": d, "verdict": "reviewed", "commit": x, "files": {"a.txt": "0" * 40}}, refs=[d])
    a = V.verify(package_of(r, [d]), r.trust, r.profile)["roots"][d]
    check("VP10 a word the guard counts under another verdict than `accept` names no files to compare: it fills its place and pins nothing",
          a["rely"] and a["pins"] == {"verdict": "NONE", "acceptances": []}, a)
    with contextlib.redirect_stdout(io.StringIO()):
        r = TT.checker_repo()
    r.profile["roles"]["claim/verifier"] = ["carol"]
    r.write_config()
    c = TT.claim(r)
    r.attest("carol", c)
    (r.root / "pinned.txt").write_text("as checked\n")
    x = r.commit("the bytes checked")
    TT.put_as(r, CL.CHECKER, {"target": c, "verdict": "accept", "commit": x, "closure": CL.CLOSURE,
                              "files": {"pinned.txt": git(r.root, "rev-parse", f"{x}:pinned.txt")}}, [c])
    raw = package_of(r, [c])
    fresh = V.verify(raw, r.trust, r.profile, checkout=V.read_checkout(r.root))["roots"][c]
    check("VP11 a checker's pin outside the guard whose files are the tree's own bytes makes nothing stale",
          fresh["pins"]["verdict"] == "FRESH" and fresh["lineage"]["reliance"] == "ELIGIBLE", fresh)
    att = next(R.rid(json.loads(x)["record"]) for x in json.loads(raw)["lines"] if json.loads(x)["record"]["kind"] == "attest")
    said = V.verify(package_of(r, [att]), r.trust, r.profile, checkout=V.read_checkout(r.root))
    check("VP12 a root that is no version has no acceptance to look for: nothing is said of files behind it",
          not any("nothing ties it to your tree" in t for t in said["not_established"]), said["not_established"])


def two_witnesses_cases():
    """Two witnesses of one store, each by its own lineage: what one says is never taken for the other's."""
    r, d, _, s1, _, _ = witness_repo()
    rp = RP.Repo(r.root)
    seen = git(r.root, "rev-parse", "HEAD")
    told = "WT35 an actor's snapshots are the leaves of its own snapshot@1 lineages, and an actor who witnessed nothing has none"
    try:
        s2 = SN.witness(rp, "bob", KEYS["bob"])
    except ValueError as e:                     # bob's first taken for the next of carol's
        return check(told, False, str(e))
    r.put("carol", "attest", {"verdict": "accept", "target": s2}, SN.NAME, refs=[s2])      # carol's, under that name, no snapshot
    r.entity("carol", "obligation@1", {"state": "open", "statement": "carol's own", "serves": []})
    r.commit("bob witnesses it too")
    rep = rp.report()
    own = {a: SN.leaves(rep, a) for a in ("carol", "bob", "alice")}
    check(told, own == {"carol": [s1], "bob": [s2], "alice": []}, own)
    frame = [R.rid(x["record"]) for x in SN.prove(rp, s1, [d])["lines"]]
    s3 = SN.witness(rp, "carol", KEYS["carol"], seen)
    s4 = SN.witness(rp, "bob", KEYS["bob"])
    recs = rp.report()["_recs"]
    at = [(recs[i]["lineage"], recs[i]["body"]["commit"]) for i in (s3, s4)]
    check("WT32 each witness goes on from its own snapshot, at the commit it is given or else HEAD; what is proved under one "
          "witness's snapshot brings that witness's snapshots alone, not another's nor a record of its own that is none",
          frame == [s1] and at == [(s1, seen), (s2, git(r.root, "rev-parse", "HEAD"))] and seen != at[1][1], (frame, at))

    def shown(*more):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = SN.run(["--root", str(r.root), "show", *more])
        return status, out.getvalue()
    (one, text), (two, told) = shown(), shown("--json")
    try:
        doc = json.loads(told)
    except ValueError:
        doc = {}
    check("WT33 `warrant snapshot show` names the store's roots and each witness's lineage and no other record's, for a reader in "
          "lines, with --json in JSON", (one, two) == (0, 0) and set(doc.get("witnesses", {})) == {s1, s2}
          and doc["witnesses"][s1]["leaf"] == s3 and doc["roots"] == SN.roots_now(rp)
          and [x.split()[0] for x in text.splitlines()] == ["roots", "witness", "witness"], (text, told[:200]))
    key = put("alice.seed", KEYS["alice"].seed_hex().encode())
    fresh = Repo(base=TMP, git_init=True)
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            SN.run(["--root", str(fresh.root), "schema", "--actor", "alice", "--key", key])
        filed = json.loads(out.getvalue())
    except Exception as e:                       # noqa: BLE001  a crash files no schema: the case fails by it
        filed = {"crash": repr(e)}
    check("WT34 `warrant snapshot schema` files the schema a witness's snapshots are read under", list(filed) == ["schema"]
          and fresh.report()["schemas"].get(SN.NAME) == filed["schema"], filed)


def witness_refuses_cases():
    """What a witness's own tool refuses to sign, prove or check: a store that is not the one a snapshot names."""
    r, d, _, s1, _, _ = witness_repo()
    rp = RP.Repo(r.root)
    b = rp.report()["_recs"][s1]["body"]
    head = git(r.root, "rev-parse", "HEAD")
    # `git show --output=PLACE:.warrant/records.jsonl` writes that path when its folder is there: so it is.
    place = Path(tempfile.mkdtemp(dir=TMP)) / "written"
    trace = Path(f"{place}:{SN.RECORDS}")
    trace.parent.mkdir(parents=True)

    def code(fn):
        try:
            fn()
            return None
        except RP.Failed as e:
            return e.code
        except Exception as e:                       # an error that is no refusal of the tool's
            return repr(e)
    snap_of = lambda **x: r.put("carol", "entity", dict(b, **x), SN.NAME, lineage=s1)
    asked = {}
    r2_lines = (r.dot / "records.jsonl").read_bytes()
    for name, change in (("a word for a commit", {"commit": "HEAD"}), ("an option for a commit", {"commit": f"--output={place}"}),
                         ("part of a commit", {"commit": head[:12]}), ("a commit with a newline", {"commit": head + "\n"})):
        i = snap_of(**change)
        asks = AssertionError("Git was asked")
        with mock.patch.object(SN, "git", side_effect=asks), mock.patch.object(SN, "linked", side_effect=asks):
            asked[name] = [code(lambda: SN.at_commit(r.root, change["commit"]))]
        asked[name] += [code(lambda: SN.check_snapshot(rp, i)), code(lambda: SN.prove(rp, i, [d])),
                        code(lambda: SN.witness(rp, "carol", KEYS["carol"]))]
        (r.dot / "records.jsonl").write_bytes(r2_lines)
    check("WT27 the commit a snapshot names reaches Git only as a full commit id: a branch's name, an option, part of an id "
          "or an id with a newline is refused (SNAPSHOT_COMMIT) by check, prove and the next witness, and nothing is written",
          all(x == ["SNAPSHOT_COMMIT"] * 4 for x in asked.values()) and not trace.exists(), asked)
    i = snap_of(index="0" * 64)
    lied = [code(lambda: SN.prove(rp, i, [d])), code(lambda: SN.witness(rp, "carol", KEYS["carol"]))]
    (r.dot / "records.jsonl").write_bytes(r2_lines)
    i = snap_of(records="0" * 64)
    lied.append(code(lambda: SN.witness(rp, "carol", KEYS["carol"])))
    (r.dot / "records.jsonl").write_bytes(r2_lines)
    snap_of(heads={})
    snap_of(heads={"x": s1})
    split = code(lambda: SN.witness(rp, "carol", KEYS["carol"]))
    (r.dot / "records.jsonl").write_bytes(r2_lines)
    unknown = [code(lambda: fn(i)) for i in (d, "f" * 64) for fn in (lambda i: SN.prove(rp, i, [d]), lambda i: SN.check_snapshot(rp, i))]
    check("WT28 a witness files nothing after a snapshot of its own whose roots are not its commit's store's, nor after two "
          "histories; prove refuses such a snapshot too; an id that is no snapshot@1 here is named so, not read as one",
          lied == ["SNAPSHOT_ROOTS"] * 3 and split == "SNAPSHOT_FORKED" and unknown == ["SNAPSHOT_UNKNOWN"] * 4
          and code(lambda: SN.prove(rp, s1, [d])) is None, (lied, split, unknown))
    key = put("carol.seed", b"")
    said = [code(lambda: SN.run(["--root", str(r.root), *x])) for x in (
        ["witness", "--actor", "carol", "--key", key, "--commit", "HEAD"], ["check", s1[:12]], ["prove", "--use", s1[:12], "--roots", d],
        ["prove", "--use", s1, "--roots", d, d[:12]])]
    seed = put("carol.seed", KEYS["carol"].seed_hex().encode())
    with contextlib.redirect_stdout(io.StringIO()):
        took = [code(lambda: SN.run(["--root", str(r.root), "witness", "--actor", "carol", "--key", seed, *x])) for x in (["--commit", head], [])]
    check("WT29 the command takes full ids alone: part of a commit's or a record's id is BAD_REQUEST before anything is read; "
          "a full commit id is taken, and with none named it reads HEAD",
          said == ["BAD_REQUEST"] * 4 and took == [None] * 2, (said, took))


def forged_anchor_cases():
    """An anchor bundle is read by the receiver alone: what a sender can put into one, each a step from one that holds."""
    a, b = anchored_store("s0fractal/fa-a", carol=False), anchored_store("s0fractal/fa-b")
    b.put("alice", "schema", AN.SCHEMA)
    duty = a.entity("alice", "obligation@1", {"state": "open", "statement": "anchored", "serves": []})
    done = a.entity("alice", "obligation@1", {"state": "done", "statement": "anchored", "serves": []}, lineage=duty)
    a.attest("bob", done)
    a.commit("done")
    AN.witness(RP.Repo(b.root), a.root, "carol", KEYS["carol"])
    good = AN.export_bundle(RP.Repo(b.root))
    trust = {"warrant": "trust/3", "keys": {**a.trust["keys"], "carol": b.trust["keys"]["carol"]}}
    package = json.dumps({"warrant": V.PACKAGE, "roots": [done], "blobs": {},
                          "lines": [x.decode().strip() for x in a.store.snapshot().raw]}).encode()
    env = next(json.loads(x) for x in good["lines"] if json.loads(x)["record"]["schema"] == AN.NAME)
    first, rec = R.rid(env["record"]), env["record"]
    ids = V._ids_of_anchor_blob(base64.b64decode(good["blobs"][rec["body"]["added"]]))
    rest = [x for x in good["lines"] if R.rid(json.loads(x)["record"]) != first]

    def bundle(*versions, keep=True):
        """The good bundle with further versions of carol's anchor: [(ids its blob holds, body changes, after the first)]."""
        lines, blobs, prev = list(good["lines"]) if keep else list(rest), dict(good["blobs"]), first if keep else None
        for n, (raw, change, lineage) in enumerate(versions):
            h = hashlib.sha256(raw).hexdigest()
            blobs[h] = base64.b64encode(raw).decode()
            body = dict(rec["body"], added=h, **change)
            i, line = R.line(R.record("entity", "carol", rec["at"], body, AN.NAME, lineage=lineage, prev=prev,
                                      refs=sorted({*rec["refs"], h} - {rec["body"]["added"]})), KEYS["carol"])
            lines.append(line.decode().strip())
            prev = i
        return dict(good, lines=lines, blobs=blobs)
    raw = lambda xs: b"".join(bytes.fromhex(x) for x in xs)
    ask = lambda doc, t=trust, p=package: answered(p, t, a.profile, anchors=[doc])
    whole = ask(good)
    more = "f" * 64
    grown = {"records": M.root([bytes.fromhex(x) for x in sorted([*ids, more])]), "size": len(ids) + 1}
    bad = {"holds two histories": (bundle((raw([more]), grown, first), (raw([]), {}, first)), "FORKED"),
           "a blob cut short": (bundle((raw([more])[:-1], grown, first)), "no blob of sorted ids"),
           "a blob left out": (dict(good, blobs={}), "no blob of sorted ids"),
           "a blob out of order": (bundle((raw(sorted(ids, reverse=True)), {}, None), keep=False), "no blob of sorted ids"),
           "an id twice over": (bundle((raw(sorted([ids[0], more])), grown, first)), "an earlier version had"),
           "a root its ids do not make": (bundle((raw([more]), {"size": len(ids) + 1}, first)), "do not make the records root"),
           "a size its ids do not make": (bundle((raw([more]), {"records": grown["records"]}, first)), "do not make the records root")}
    got = {k: (ask(doc), why) for k, (doc, why) in bad.items()}
    check("VA6 an anchor lineage whose witness showed two histories, or whose blobs are missing, cut, out of order, repeat an id or do "
          "not make the root and size it signed, holds nothing: the problem is named and the package is not relied on, "
          "though every line of the bundle is signed by the witness",
          whole["rely"] and whole["anchors"]["holds"]
          and all(not x["rely"] and not x["anchors"]["holds"]
                  and any(why in (row["problem"] or "") for row in x["anchors"]["bundles"][0]["anchors"]) for x, why in got.values()),
          (whole["anchors"], {k: x["anchors"]["bundles"] for k, (x, _) in got.items()}))
    lacks = json.dumps(dict(json.loads(package), lines=[x for x in json.loads(package)["lines"] if R.rid(json.loads(x)["record"]) != duty])).encode()
    said = {k: [x for x in a["not_established"] if x.startswith("anchors: NOT HELD")] for k, a in (
        ("lacks", ask(good, p=lacks)), ("problem", got["holds two histories"][0]))}
    check("VA16 an anchor that does not hold is named in a sentence with its actor and how many records it misses, also where its "
          "problem is another", [len(x) for x in said.values()] == [1, 1] and f"carol {first[:12]} missing 1" in said["lacks"][0]
          and f"carol {first[:12]} missing 0" in said["problem"][0], said)
    as_package = {"warrant": V.PACKAGE, "roots": [], "lines": good["lines"], "blobs": good["blobs"]}
    shapes = [[], "x", 7, None, dict(good, warrant="anchor/2"), dict(good, warrant=None), {}, dict(good, lines=None)]
    refused = [ask(x) for x in shapes]
    check("VA7 an anchor bundle is an anchor/1, or a package/3 holding the same lines; anything else is an invalid bundle, "
          "said, never an error of the verifier and never relied on",
          ask(as_package)["anchors"]["holds"] and all(not x["rely"] and not x["anchors"]["holds"]
              and (x["anchors"]["bundles"][0]["problem"] or "").startswith("invalid anchor bundle") for x in refused),
          [x["anchors"]["bundles"] for x in refused])
    # carol writes in the anchored store too, or one key is two names' there: the anchor is that account's word
    shared = dict(trust, keys=dict(trust["keys"], bob=sorted({*trust["keys"]["bob"], *trust["keys"]["carol"]})))
    nameless = json.dumps({"warrant": V.PACKAGE, "roots": [done], "blobs": {}, "lines": [
        x.decode().strip() for x in a.store.snapshot().raw if json.loads(x)["record"]["schema"] != "rules@1"]}).encode()
    alone = ask(good, p=nameless)
    check("VA8 an anchor whose key is also a writer's of the store is named as one account; a package with no rules@1 "
          "identity cannot be told to be the anchored store, so no anchor holds for it",
          whole["anchors"]["bundles"][0]["one_account"] == []
          and ask(good, shared)["anchors"]["bundles"][0]["one_account"] == ["carol"]
          and not alone["rely"] and "no rules@1 identity" in (alone["anchors"]["bundles"][0]["problem"] or ""),
          (ask(good, shared)["anchors"]["bundles"], alone["anchors"]))


def shown_cases():
    """A log's answer about a record (warrant/tlog.py): recorded from Rekor 2, then every way one can be wrong."""
    vec = json.loads((ROOT / "tests" / "vectors" / "tlog.json").read_text())
    logs = vec["logs"]["logs"]
    raw = "".join(vec["proofs"]).encode()
    rows, public = TL.read(raw, logs), vec["public"]
    check("TL1 what Rekor 2 answered about each of the lines of record-v1.json is read as shown, each by its own index",
          len(rows) == 9 and all(g["problem"] is None and g["log"] == "rekor.test" for g in rows) and len({g["index"] for g in rows}) == 9, rows[:2])
    check("TL2 a checkpoint of the public log, cosigned by witnesses, is read under the key Sigstore's trusted root gives",
          TL._checkpoint(public["checkpoint"], public["logs"]["logs"]) == ("log2025-1.rekor.sigstore.dev", public["size"], public["root"]), None)
    recs = [R.record("attest", "bob", n, {"target": "ab" * 32, "verdict": "accept"}, refs=["ab" * 32]) for n in range(11)]
    bodies, mine = [entry_of(TL.digest(r)) for r in recs], {LOG: LOG_KEY.public}
    off = [(n, i) for n in range(1, 12) for i in range(n) if TL.check(logged(bodies[:n], i), TL.digest(recs[i]), mine)["index"] != i]
    check("TL3 each entry of a log of 1 to 11 is in the tree its checkpoint signs", off == [], off)
    want, good, other = TL.digest(recs[4]), logged(bodies, 4), K.Key.from_seed_hex("c8" * 32)

    def why(entry, digest=want, logs=mine):
        try:
            return TL.check(entry, digest, logs)["index"]
        except TL.Bad as e:
            return e.code
        except Exception as e:                           # NOSONAR: a reader that raises has refused nothing
            return type(e).__name__

    def bent(change):
        doc = json.loads(json.dumps(good))
        change(doc)
        return why(doc)
    text = good["inclusionProof"]["checkpoint"]["envelope"]
    at = lambda e: (lambda d: d["inclusionProof"]["checkpoint"].update(envelope=e))            # noqa: E731
    hashes = good["inclusionProof"]["hashes"]
    path = lambda hs: (lambda d: d["inclusionProof"].update(hashes=hs))                         # noqa: E731
    spare = lambda t: t[:-2] + chr(ord(t[-2]) + 1) + "="        # noqa: E731  the same bytes, a bit past them set
    body = lambda x: (lambda d: d.update(canonicalizedBody=b64(x)))                             # noqa: E731
    check("TL4 a changed proof is refused: another index, a path with a hash changed, short of one or with one more, a size or a root the log did not sign, "
          "an entry that is not in the tree",
          [bent(lambda d, i=i: d.update(logIndex=i)) for i in ("3", "5", "11", "04", "-4", 4, True)] == ["INCLUSION"] * 7
          and [bent(path(h)) for h in ([hashes[1], hashes[0], *hashes[2:]], hashes[:-1], hashes + hashes[:1], [spare(hashes[0]), *hashes[1:]], "x")]
          == ["INCLUSION"] * 5 and [bent(at(text.replace("\n11\n", "\n12\n"))), bent(at(text.replace(text.split("\n")[2], b64(b"r" * 32))))] == ["CHECKPOINT"] * 2
          and why(dict(good, canonicalizedBody=b64(entry_of(want, extra=1)))) == "INCLUSION" and why(good) == 4, None)
    check("TL5 a proof of another entry is refused: of another record, though it holds, and with that entry's index and path put to this one's body",
          why(logged(bodies, 5)) == "DIGEST" and why(dict(logged(bodies, 5), canonicalizedBody=good["canonicalizedBody"])) == "INCLUSION", None)
    forged = logged(bodies, 4, key=other)
    hint = base64.b64decode(text.split(" ")[-1])[:4]
    dressed = forged["inclusionProof"]["checkpoint"]["envelope"]
    dressed = dressed.replace(dressed.split(" ")[-1], b64(hint + base64.b64decode(dressed.split(" ")[-1])[4:]) + "\n")
    check("TL6 a checkpoint under another log's key is refused: a log the receiver does not name, one of its name with another key, one that names the key it did not sign with",
          [why(forged), why(good, logs={}), why(good, logs={"log.other": LOG_KEY.public}), why(logged(bodies, 4, name="log.other"))] == ["LOG"] * 4
          and why(dict(good, inclusionProof=dict(good["inclusionProof"], checkpoint={"envelope": dressed}))) == "CHECKPOINT", None)
    lines = text.split("\n")
    witness = note("x\n", other, "witness.test").split("\n")[-2]
    check("TL7 a checkpoint may say more in its text, signed with it, and carry signatures of others; one that says less, or a signature line that does not read, is no checkpoint",
          why(logged(bodies, 4, more="more\n")) == 4 and bent(at(text + witness + "\n")) == 4
          and [bent(at(x)) for x in (None, "", text[:-1], "\n".join(lines[:2] + lines[3:]), text.replace("\u2014 ", "- "), text.replace("\u2014 log.test ", "\u2014 log.test  "),
                                     note(f"{LOG}\n011\n{lines[2]}\n"), note(f"{LOG}\n11\n{b64(b'short')}\n"), text + "\n", text + "\u2014 log.test\n")] == ["CHECKPOINT"] * 10, None)
    twice = entry_of(want).replace(b'"kind":', b'"kind":"dsse","kind":')
    odd = [twice, b"[]", b"x", b"\xff", b'{"kind":1,"kind":2}', b"[" * 100000, entry_of(want, kind="dsse"), entry_of(want, apiVersion="0.0.1"), entry_of(want, spec={}), entry_of(want, spec=7),
           entry_of(want).replace(b"SHA2_256", b"SHA2_512"), entry_of(want).replace(b64(want).encode(), b"!")]
    check("TL8 an entry of a kind this reader does not know is refused, whatever it is",
          [bent(body(x)) for x in odd] == ["ENTRY"] * len(odd) and [why(x) for x in (None, [], 7, {}, {"canonicalizedBody": 7}, {"canonicalizedBody": "e30"})] == ["ENTRY"] * 6, None)
    with mock.patch.object(TL.json, "loads", side_effect=RecursionError):       # whether 100000 brackets are too deep is the interpreter's to say
        try:
            deep = why(good)
        except RecursionError:
            deep = "RecursionError"
    check("TL25 so is one nested deeper than this interpreter goes", deep == "ENTRY", deep)
    odd = [bent(path(x)) for x in (7, True, {"0": hashes[0]})]
    check("DL16 a path that is no list is a proof that does not hold, never an error of the reader's", odd == ["INCLUSION"] * 3, odd)
    signed_line = json.loads(R.line(recs[4], KEYS["bob"])[1])
    lines = [{"entry": good, "line": signed_line}, {"entry": good, "line": dict(signed_line, sig=None)}, {"entry": good}, {"entry": good, "line": signed_line, "x": 1}, [], 7,
             {"entry": good, "line": {"record": 7, "sig": signed_line["sig"]}}, {"entry": good, "line": 1.5}, {"entry": 7, "line": signed_line}]
    raw = b"\n".join(json.dumps(x).encode() for x in lines) + b'\n\n{"line":7,' + json.dumps(lines[0]).encode()[1:] + b"\nnot JSON\n"
    try:
        got = TL.read(raw, mine)
    except Exception as e:                               # NOSONAR
        got = [{"problem": repr(e), "index": None, "record": None}] * 9
    check("TL9 a file of proofs is read line by line: what is no {entry, line} with a signed Warrant line says so, and the lines beside it are read",
          [(g["problem"] or "").split(":")[0] for g in got] == ["", *["LINE"] * 7, "ENTRY", "LINE", "LINE"] and got[0]["index"] == 4 and got[8]["record"] == R.rid(recs[4]),
          [g["problem"] for g in got])
    half = [json.dumps(dict(lines[0], entry=json.loads(json.dumps(good), object_hook=lambda o: dict(o, envelope="\ud800\n" + o["envelope"]) if "envelope" in o else o))),
            json.dumps(dict(lines[0], entry=dict(good, x="\ud800")))]
    try:
        cut = [g["problem"][:4] for g in TL.read("\n".join([*half, json.dumps(dict(lines[0], entry=dict(good, x="\u00e9\U0001F600")))]).encode(), mine) if g["problem"]]
    except Exception as e:                               # NOSONAR
        cut = repr(e)
    check("TL20 half of a surrogate pair, which JSON can write and no bytes hold, is a line that does not hold", cut == ["LINE"] * 2, cut)
    big = lambda size, index="4": why({"logIndex": index, "canonicalizedBody": good["canonicalizedBody"], "inclusionProof": {          # noqa: E731
        "hashes": good["inclusionProof"]["hashes"], "checkpoint": {"envelope": note(f"{LOG}\n{size}\n{b64(bytes.fromhex(M.root(bodies)))}\n")}}})
    sizes = [big(x) for x in (2 ** 53, 2 ** 53 - 1, 10 ** 18)] + [big(11, str(x)) for x in (2 ** 53, 2 ** 53 - 1)]
    check("TL21 a size or an index past what an answer can say does not read, however well it is signed", sizes == ["CHECKPOINT", "INCLUSION", "CHECKPOINT", "INCLUSION", "INCLUSION"]
          and [TL.number(str(x)) for x in (0, 2 ** 53 - 1, 2 ** 53, 10 ** 30)] == [0, 2 ** 53 - 1, None, None], sizes)
    text = json.dumps(dict(lines[0], entry=dict(good, x=1.5)))
    nums = [(g["problem"] or "")[:4] for g in TL.read("\n".join(text.replace("1.5", x) for x in ("1.5", "NaN", "Infinity", "-Infinity", "1e999", "-1e999")).encode(), mine)]
    check("TL22 a number that JSON does not have, or that no reader can hold, is a line that does not hold", nums == ["", *["LINE"] * 5], nums)
    keys = {"keys": {"bob": [KEYS["bob"].public]}}
    eve = TL.read(json.dumps({"entry": good, "line": json.loads(R.line(recs[4], KEYS["eve"])[1])}).encode(), mine)[0]
    check("TL10 anyone may show a log a record in another's name: whose key signed the line is asked apart",
          TL.signed(got[0], keys) and eve["problem"] is None and not TL.signed(eve, keys) and not TL.signed(got[1], keys), None)
    by = lambda ended, *more: {"keys": {"bob": sorted([KEYS["bob"].public, *more])}, "ended": {KEYS["bob"].public: ended}}                       # noqa: E731
    again = TL.read(json.dumps({"entry": good, "line": json.loads(R.line(recs[4], KEYS["carol"])[1])}).encode(), mine)[0]
    check("TL24 a line an ended key signed is the actor's only where the trust names its record; signed again with the next key it is",
          not TL.signed(got[0], by([])) and TL.signed(got[0], by([R.rid(recs[4])])) and not TL.signed(again, by([])) and TL.signed(again, by([], KEYS["carol"].public)), None)
    docs = [{"warrant": "logs/1", "logs": x} for x in (mine, {}, [], {"a b": LOG_KEY.public}, {"a+b": LOG_KEY.public}, {"a\n": LOG_KEY.public}, {"a\ud800": LOG_KEY.public}, {"a": "x"}, {"a": 7}, {"a": "00" * 32})] \
        + [[], {"warrant": "logs/2", "logs": {}}, {"warrant": "logs/1"}, {"warrant": "logs/1", "logs": {}, "x": 1}]
    check("TL11 a logs/1 document is {warrant, logs}, each name one a note may carry and each key a strong Ed25519 key",
          [TL.logs_problem(d) is None for d in docs] == [True, True] + [False] * 12, [TL.logs_problem(d) for d in docs])


def shown_package_cases():
    """`warrant verify --shown --logs`: a package beside a log's answers."""
    r, _, _, d, a = base()
    pkg, me = export(r, d)["package"], Receiver(r.trust, r.profile)
    env = lambda i: next(json.loads(x) for x in r.store.lines() if R.rid(json.loads(x)["record"]) == i)     # noqa: E731
    late = r.entity("alice", "obligation@1", {"state": "open", "statement": "again", "serves": []}, lineage=d)
    against, line = R.line(R.record("challenge", f"key:{KEYS['carol'].public}", r.t + 90, {"target": d, "statement": "it does not hold"}, refs=[d]), KEYS["carol"])
    r.store.add_lines([line])
    apart = r.entity("alice", "obligation@1", {"state": "open", "statement": "apart", "serves": []})
    forged = json.loads(R.line(R.record("attest", "bob", r.t + 95, {"target": d, "verdict": "decline"}, refs=[d]), KEYS["eve"])[1])
    envs = [env(i) for i in (d, a, late, against, apart)] + [forged]
    bodies = [entry_of(TL.digest(e["record"])) for e in envs]
    rows = [{"entry": logged(bodies, n), "line": e} for n, e in enumerate(envs)]
    logs = put("logs.json", {"warrant": "logs/1", "logs": {LOG: LOG_KEY.public}})

    def told(*some, more=()):
        return ask(pkg, me, "--shown", put("shown.jsonl", b"".join(json.dumps(x).encode() + b"\n" for x in some)), "--logs", logs, *more)
    plain = ask(pkg, me)
    code, ans = told(rows[0], rows[1])
    check("TL12 a package whose records a log was shown is relied on as it was, and the answer names the log and the index of each",
          plain[0] == code == 0 and ans["shown"]["holds"] and {(x["record"], x["index"], x["size"]) for x in ans["shown"]["records"]} == {(d, 0, 6), (a, 1, 6)}
          and "shown" not in plain[1] and any("shown: 2 records" in x for x in ans["established"]), ans.get("shown"))
    got = [told(x) for x in (rows[2], rows[3])]
    check("TL13 a later version, or a challenge, that a log was shown and the package leaves out is named, and the package is not relied on",
          [c for c, _ in got] == [1, 1] and [[x["record"] for x in g["shown"]["left_out"]] for _, g in got] == [[late], [against]]
          and all(any("leaves out" in x for x in g["not_established"]) for _, g in got), [g["shown"] for _, g in got])
    (c1, one), (c2, two), (_, three) = told(rows[4]), told(rows[5]), told(rows[2], more=("--as-of", str(env(d)["record"]["at"])))
    check("TL14 a record apart from the package is counted and changes nothing; one in another's name, or later than the time asked about, is not even that",
          c1 == c2 == 0 and one["shown"]["elsewhere"] == 1 and two["shown"]["elsewhere"] == 0 and two["shown"]["left_out"] == [] and three["shown"]["left_out"] == [] and three["shown"]["elsewhere"] == 0,
          (one["shown"], two["shown"], three["shown"]))
    code, ans = ask(pkg, me, "--shown", put("shown.jsonl", b"\n".join(json.dumps(x).encode() for x in (rows[0], dict(rows[1], entry=rows[0]["entry"]))).replace(b"\n", b"\n \n")), "--logs", logs)
    check("TL15 a proof that does not hold makes the answer no, and is named by its line in the file, blank ones counted", code == 1 and [(x["line"], x["problem"][:6]) for x in ans["shown"]["refused"]] == [(3, "DIGEST")]
          and any("line 3" in x for x in ans["not_established"]), ans["shown"])
    thin = dict(pkg, lines=[x for x in pkg["lines"] if R.rid(json.loads(x)["record"]) != a])
    code, ans = ask(thin, me, "--shown", put("shown.jsonl", json.dumps(rows[1]).encode()), "--logs", logs)
    check("TL16 a proof never makes an acceptance count: one the package lacks is said to be left out, and its version waits as before",
          code == 1 and ask(thin, me)[1]["roots"] == ans["roots"] and [x["record"] for x in ans["shown"]["left_out"]] == [a], ans.get("shown"))
    # antigravity on #892: a line the package brings and no reader counts was taken for one it holds
    spoilt = lambda e, sig: C.canon(dict(e, sig=sig)).decode()                                  # noqa: E731
    turned = lambda e: spoilt(e, dict(e["sig"], ed25519=("0" if e["sig"]["ed25519"][0] != "0" else "1") + e["sig"]["ed25519"][1:]))      # noqa: E731
    schemas = {json.loads(x)["record"]["body"].get("name"): x for x in pkg["lines"] if json.loads(x)["record"]["kind"] == "schema"}
    finding, line = R.line(R.record("challenge", "bob", r.t + 96, {"target": d, "statement": "s", "severity": "P1"}, "finding@1", refs=[d]), KEYS["bob"])
    ways = {"no signature": (rows[2], spoilt(envs[2], None)), "a changed signature": (rows[2], turned(envs[2])), "a challenge with a changed signature": (rows[3], turned(envs[3])),
            "a challenge under a schema the package lacks": ({"entry": logged([entry_of(TL.digest(json.loads(line)["record"]))], 0), "line": json.loads(line)}, line.decode().strip())}
    got = {}
    for name, (x, brought) in ways.items():
        lines = sorted([*pkg["lines"], brought], key=lambda t: R.rid(json.loads(t)["record"]))
        lines = lines if "schema" not in name else [t for t in lines if t != schemas.get("finding@1")]
        c, g = ask(dict(pkg, lines=lines), me, "--shown", put("shown.jsonl", json.dumps(x).encode()), "--logs", logs)
        blind = ask(dict(pkg, lines=lines), me)[0]
        got[name] = blind, c, [y["record"] for y in g.get("shown", {}).get("left_out", [])] == [R.rid(x["line"]["record"])], any("brought, and not admitted" in y for y in g.get("not_established", []))
    check("TL18 a record a log was shown, which the package brings with its signature taken off or changed, or without its schema, so that it weighs nothing, is named like "
          "one left out", set(got.values()) == {(0, 1, True, True)}, got)
    after = R.line(R.record("entity", "alice", r.t + 97, {"state": "open", "statement": "a third", "serves": []}, "obligation@1", late, guard=envs[2]["record"]["guard"]), KEYS["alice"])
    on = R.line(R.record("attest", "bob", r.t + 98, {"target": after[0], "verdict": "accept"}, refs=[after[0]]), KEYS["bob"])
    far = [json.loads(x[1]) for x in (after, on)]
    proofs = [{"entry": logged([entry_of(TL.digest(e["record"])) for e in far], n), "line": e} for n, e in enumerate(far)]
    alone = told(proofs[1])[1]["shown"]
    both = told(*proofs)[1]["shown"]
    lines = sorted([*pkg["lines"], spoilt(envs[2], None)], key=lambda t: R.rid(json.loads(t)["record"]))
    c, g = ask(dict(pkg, lines=lines), me, "--shown", put("shown.jsonl", b"\n".join(json.dumps(x).encode() for x in proofs)), "--logs", logs)
    check("TL19 what speaks of the package by way of a version that is not admitted is followed as far as the proofs and the lines at hand go; where a link is in neither it is counted apart",
          alone["elsewhere"] == 1 and both["elsewhere"] == 2 and not both["left_out"] and c == 1 and {x["record"] for x in g["shown"]["left_out"]} == {after[0], on[0]}, (alone, both, g["shown"]))
    # antigravity on #892: a stranger's challenge names its own key, which no trust lists, and a verdict on it was not followed past it
    own, line = R.line(R.record("challenge", f"key:{KEYS['carol'].public}", r.t + 99, {"target": d, "statement": "s", "severity": "P1"}, "finding@1", refs=[d]), KEYS["carol"])
    again = R.line(R.record("attest", "bob", r.t + 100, {"target": own, "verdict": "reproduces"}, refs=[own]), KEYS["bob"])
    proof, stranger = {"entry": logged([entry_of(TL.digest(json.loads(again[1])["record"]))], 0), "line": json.loads(again[1])}, json.loads(line)
    got = {}
    for name, brought in {"no schema": line.decode().strip(), "no signature": spoilt(stranger, None), "a changed signature": turned(stranger)}.items():
        lines = sorted([*(t for t in pkg["lines"] if t != schemas.get("finding@1") or name != "no schema"), brought], key=lambda t: R.rid(json.loads(t)["record"]))
        c, g = ask(dict(pkg, lines=lines), me, "--shown", put("shown.jsonl", json.dumps(proof).encode()), "--logs", logs)
        got[name] = c, [x["record"] for x in g["shown"]["left_out"]]
    check("TL23 so is a verdict on a challenge that names its own key, when the package brings that challenge in a form that weighs nothing", set(map(str, got.values())) == {str((1, [again[0]]))}, got)
    file = put("shown.jsonl", b"")
    bad = [["--shown", file], ["--logs", logs], ["--shown", file, "--logs", file], ["--shown", "nowhere", "--logs", logs], ["--shown", file, "--logs", put("l.json", {"warrant": "logs/1"})]]
    check("TL17 the proofs and the logs go together, and a file that cannot be read is a wrong command line", [ask(pkg, me, *x)[0] for x in bad] == [2] * 5, None)


def refused_code(fn):
    try:
        fn()
        return None
    except RP.Failed as e:
        return e.code
    except ST.Refused as e:                        # the store's own last word: an answer too, not a crash of the case
        return f"REFUSED {e}"


def main():
    try:
        return run_sections([
            reliance_cases,
            ended_cases,
            more_reliance_cases,
            pin_cases,
            refusal_cases,
            shape_cases,
            operator_cases,
            single_cases,
            signature_cases,
            merkle_cases,
            witness_cases,
            witness_frame_cases,
            witness_later_cases,
            witness_schema_cases,
            witness_requires_cases,
            witness_walk_cases,
            anchor_cases,
            anchor_in_source_cases,
            seen_and_gone_cases,
            public_anchor_cases,
            no_http_cases,
            public_anchor_history_cases,
            public_anchor_block_cases,
            verify_anchor_cases,
            forged_witness_cases,
            two_witnesses_cases,
            verify_clauses_cases,
            pins_read_cases,
            beside_the_witness_cases,
            more_pins_cases,
            witness_refuses_cases,
            forged_anchor_cases,
            anchor_rely_cases,
            anchor_address_cases,
            anchor_init_cases,
            pins_reader_cases,
            pins_show_cases,
            pins_serve_cases,
            pins_overlay_history_cases,
            pins_checker_outside_guard_cases,
            pins_beside_the_quorum_cases,
            pins_earlier_version_cases,
            pins_predicate_cases,
            shown_cases,
            shown_package_cases,
        ])
    finally:
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
