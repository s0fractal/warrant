#!/usr/bin/env python3
"""The review loop's commands on fixture repositories: claims (warrant/claims.py), the review loop's commands and
replay checker (warrant/review.py), the roadmap (warrant/roadmap.py) and what a checker's attest names (warrant/repo.py).

    python3 tests/tools_test.py
"""
import argparse
import ast
import base64
import contextlib
import hashlib
import http.server
import io
import itertools
import json
import os
import random
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

from world import KEYS, LOG, LOG_KEY, ROLES, ROOT, Repo, check, entry_of, git, logged, moved_to_source, run_sections

from warrant import across as A
from warrant import chains as CH
from warrant import claims as CL
from warrant import cli as CLI
from warrant import differential as DF
from warrant import drift as D
from warrant import impact as IMP
from warrant import engine as E
from warrant import gate as GT
from warrant import jcs as JCS
from warrant import plain as PL
from warrant import home as H
from warrant import keys as K
from warrant import pins as P
from warrant import records as R
from warrant import repo as RP
from warrant import review as RV
from warrant import roadmap as RM
from warrant import shapes as SHP
from warrant import tlog as TL
from warrant.store import Args, Refused, Snapshot, Store

SPEC = "## 3. Lineage\n\nA record whose `lineage` is L **succeeds** L.\n\nFORK is a core verdict.\n"
TEST = '''def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)


check("Q1 a case", True)
check("Q2 another", True)
'''
# The fixture's harness: Z1 is killed, Z2 survives.
HARNESS = '''import json, sys
M = {"Z1": ["warrant/engine.py", "tests/q_test.py", ["Q1"]], "Z2": ["warrant/engine.py", "tests/q_test.py", ["Q2"]]}
if "--matrix" not in sys.argv:
    print(json.dumps(M))
else:
    ids = sys.argv[1:sys.argv.index("--matrix")]
    rows = [{"id": i, "outcome": "KILLED" if i == "Z1" else "SURVIVED"} for i in ids]
    open(sys.argv[sys.argv.index("--matrix") + 1], "w").write(json.dumps({"rows": rows}))
'''
CHECKER_KEY = KEYS["dave"]               # the fixture's key bound to the claims checker and the replayer
SOURCE, RETIRED = "docs/V3.md", "SPEC.md"
CLAIMS = {"warrant": "claims/1", "source": SOURCE, "retired": [RETIRED], "witnesses": ["tests/*_test.py"],
          "mutants": "tests/mutants.py"}


def claims_config(r):
    (r.root / ".warrant" / "claims.json").write_text(json.dumps(CLAIMS))


def claims_repo():
    r = Repo()
    (r.root / "docs").mkdir()
    (r.root / "docs" / "V3.md").write_text(SPEC)
    (r.root / "tests").mkdir()
    (r.root / "tests" / "q_test.py").write_text(TEST)
    (r.root / "tests" / "mutants.py").write_text(HARNESS)
    claims_config(r)
    return r


def claim(r, actor="alice", **kw):
    body = dict({"state": "backed", "id": "V3-3-1", "source": SOURCE, "section": "3",
                 "text": "A record whose `lineage` is L **succeeds** L.", "witnesses": ["q_test:Q1"], "mutants": ["Z1"]}, **kw)
    return r.put(actor, "entity", body, "claim@1", guard=CL.schema_guard(RP.Repo(r.root).report(), body["state"]))


def checker_repo():
    """A committed claims repository whose `.warrant/v3.json` binds a key to the claims checker, a claim/verifier."""
    r = claims_repo()
    (r.root / ".gitignore").write_text("/build/\n")
    (r.root / "mutated.py").write_text("X = 0\n")
    (r.root / "tests" / "mutants.py").write_text(HARNESS.replace("warrant/engine.py", "mutated.py"))
    r.trust["keys"][CL.CHECKER] = [CHECKER_KEY.public]
    r.profile["roles"]["claim/verifier"] = sorted(["carol", CL.CHECKER])
    r.write_config()
    git(r.root, "init", "-q", "-b", "master")
    return r


def put_as(r, actor, body, refs):
    """An attest by `actor` signed with CHECKER_KEY (the fixture's KEYS name people only)."""
    r.t += 1
    return r.append(R.record("attest", actor, r.t, body, refs=refs), CHECKER_KEY)


def refused_code(fn, *a):
    try:
        fn(*a)
        return None
    except RP.Failed as e:
        return f"{e.code} {e}"


def codes(r):
    return sorted({c for c, _ in CL.check(RP.Repo(r.root))[1]})


def claims_cases():
    r = claims_repo()
    claim(r)
    check("C01 a claim quoting the spec, witnessed by a printed case and a mutant on it: no problem", codes(r) == [], codes(r))
    r = claims_repo()
    claim(r, text="A sentence the spec does not hold.")
    check("C02 a live claim whose sentence is not in the spec is refused", codes(r) == ["CLAIM_TEXT_MISSING"], codes(r))
    r = claims_repo()
    claim(r, witnesses=["q_test:Q9"], mutants=[])
    check("C03 a witness no test prints is refused", "WITNESS_MISSING" in codes(r), codes(r))
    r = claims_repo()
    claim(r, mutants=["Z1", "Z9"])
    check("C04 a mutant not in the harness is refused", codes(r) == ["UNKNOWN_MUTANT"], codes(r))
    r = claims_repo()
    v2 = claim(r, source=RETIRED, id="SPEC-1-1")
    before = codes(r)
    seed = r.seed("alice")
    CL.retire_v2(RP.Repo(r.root), "alice", RP.load_key(str(seed), r.root))
    rep = RP.Repo(r.root).report()
    check("C05 a live Warrant 2 claim is refused until retired; retired, it stays in the store as history",
          before == ["V2_CLAIM_LIVE"] and codes(r) == [] and rep["lineages"][v2]["state"] == "retired"
          and len(rep["lineages"][v2]["versions"]) == 2, (before, codes(r)))
    r = claims_repo()                                                    # and with the guard the schema asks of a retired one
    kept = next(x["body"] for x in RP.Repo(r.root).report()["_recs"].values() if x["kind"] == "schema" and x["body"]["name"] == "claim@1")
    r.put("alice", "schema", dict(kept, states=dict(kept["states"], retired=R.guard())), lineage=r.schemas["claim@1"])
    v2 = claim(r, source=RETIRED, id="SPEC-1-1")
    try:
        CL.retire_v2(RP.Repo(r.root), "alice", RP.load_key(str(r.seed("alice")), r.root))
    except (RP.Failed, Refused) as e:
        before = str(e)
    check("C05b its retirement files the guard the schema asks of that state", RP.Repo(r.root).report()["lineages"][v2]["state"] == "retired", before)
    r = claims_repo()                                                    # and by whom the schema names for that state, whoever opened it
    r.put("alice", "schema", dict(kept, successors={"retired": ["roadmap/owner"]}), lineage=r.schemas["claim@1"])
    r.profile["roles"]["roadmap/owner"] = ["bob"]
    r.write_config()
    v2 = claim(r, source=RETIRED, id="SPEC-1-1")
    filed = []
    for who in ("alice", "bob"):
        try:
            filed.append(len(CL.retire_v2(RP.Repo(r.root), who, RP.load_key(str(r.seed(who)), r.root))))
        except (RP.Failed, Refused) as e:
            filed.append(str(e))
    check("C05c where the schema names a role for `retired`, its holder retires another's claim and the opener without it files nothing",
          filed == [0, 1] and RP.Repo(r.root).report()["lineages"][v2]["state"] == "retired", filed)
    observed = []
    for accepted in (True, False):
        r = claims_repo()
        repo = RP.Repo(r.root)
        r.put("alice", "schema", dict(kept, states=dict(kept["states"], retired=kept["states"]["backed"])), lineage=r.schemas["claim@1"])
        v2 = claim(r, source=RETIRED, id="SPEC-1-1")
        if accepted:
            r.attest("carol", v2)
        before = codes(r)
        [pending] = CL.retire_v2(repo, "alice", KEYS["alice"])
        rep = repo.report()
        during = codes(r)
        again = CL.retire_v2(repo, "alice", KEYS["alice"])
        r.attest("carol", pending)
        observed.append((before, during, again, codes(r), CL.live(rep).get(v2) == rep["_recs"][v2]["body"]))
    check("C05d a pending retirement keeps the prior claim under check, with no second retirement (#906)",
          observed == [(["V2_CLAIM_LIVE"], ["V2_CLAIM_LIVE"], [], [], True)] * 2, observed)
    r = claims_repo()
    claim(r, mutants=["Z2"])
    check("C06 a mutant whose cases are not among the claim's witnesses is refused", codes(r) == ["MUTANT_OFF_CLAIM"], codes(r))
    r = claims_repo()
    claim(r, mutants=[])
    check("C07 a backed claim with no mutant is unburned", codes(r) == ["UNBURNED"], codes(r))
    r = claims_repo()
    claim(r)
    r.profile["roles"]["schema/author"] = ["alice", "bob"]
    r.profile["quorum"] = {"schema/author": 2}
    for i in r.schemas.values():
        r.attest("bob", i)
    r.write_config()
    r.put("alice", "schema", {"name": "note@1", "fields": {"text": "str"}, "states": None, "closed": [], "successors": {}})
    check("C10 a schema awaiting its second author is a proposal the claims check does not refuse", codes(r) == [], codes(r))
    r = checker_repo()           # a claim that waits: a checker that does not refuse first goes on to run its witnesses
    claim(r)
    r.commit("a claim waiting for the checker")
    ran = []
    real, CL.run_checks = CL.run_checks, lambda *a: ran.append(a) or real(*a)
    try:
        why = refused_code(CL.replay, RP.Repo(r.root), KEYS["eve"])
    finally:
        CL.run_checks = real
    check("C08 the claims checker signs only with a key the trust binds to its own identity, refused before it runs "
          "anything", why is not None and why.startswith("SIGNER the seed's key") and ran == [], (why, len(ran)))
    r = checker_repo()
    (r.root / RP.NAME).mkdir()                     # the tree carries a package source, so its code is read from Git
    (r.root / RP.NAME / "__init__.py").write_text("x = 1\n")
    x = r.commit("a committed tree")
    sub = r.root / "docs"                          # a directory inside the checkout, as the mutant harness's copy under build/
    check("C20 the code a checker's result is checked against is the commit's whole tree, also from a directory inside "
          "the checkout", RP.code_tree(sub, x) == RP.code_tree(r.root, x) != ""
          and RP.checker_code(x, sub) == RP.checker_code(x, r.root), (RP.code_tree(sub, x)[:200],))
    r = claims_repo()
    doc = [{"id": "V3-3-1", "section": "3", "text": "A record whose `lineage` is L **succeeds** L.", "witnesses": ["q_test:Q1"],
            "mutants": ["Z1"]}]
    k = RP.load_key(str(r.seed("alice")), r.root)
    first = CL.file_claims(RP.Repo(r.root), "alice", k, doc)
    again = CL.file_claims(RP.Repo(r.root), "alice", k, doc)
    doc[0]["text"] = "FORK is a core verdict."
    third = CL.file_claims(RP.Repo(r.root), "alice", k, doc)
    rep = RP.Repo(r.root).report()
    check("C09 filing claims is idempotent; a changed sentence is a new version of the same lineage",
          len(first) == 1 and again == [] and len(third) == 1 and len(rep["lineages"][first[0]]["versions"]) == 2)
    config_cases()
    checker_cases()


def config_cases():
    r = claims_repo()
    claim(r)
    (r.root / ".warrant" / "claims.json").write_text(json.dumps(dict(CLAIMS, source="/etc/hosts")))
    why = refused_code(CL.check, RP.Repo(r.root))
    (r.root / ".warrant" / "claims.json").write_text(json.dumps(dict(CLAIMS, witnesses=[])))
    shape = refused_code(CL.check, RP.Repo(r.root))
    (r.root / ".warrant" / "claims.json").unlink()
    gone = refused_code(CL.check, RP.Repo(r.root))
    check("C16 the claims check refuses a repository whose .warrant/claims.json is absent, not a claims/1 document or names a "
          "path outside it", all(x is not None and x.startswith("CONFIG") for x in (why, shape, gone)), (why, shape, gone))
    check("C16b an absent .warrant/claims.json explains that claims/1 is optional and points to warrant status",
          gone is not None and gone.startswith("CONFIG") and "optional" in gone and "warrant status" in gone, gone)
    r = Repo()
    (r.root / "spec").mkdir()
    (r.root / "spec" / "S.md").write_text(SPEC)
    (r.root / "checks").mkdir()
    (r.root / "checks" / "q_test.py").write_text(TEST)
    (r.root / "checks" / "harness.py").write_text(HARNESS.replace("tests/q_test.py", "checks/q_test.py"))
    (r.root / ".warrant" / "claims.json").write_text(json.dumps(dict(CLAIMS, source="spec/S.md", witnesses=["checks/*_test.py"],
                                                                    mutants="checks/harness.py")))
    claim(r, source="spec/S.md", witnesses=["checks/q_test:Q1"])
    here = codes(r)
    claim(r, source=SOURCE, id="V3-3-2")
    there = codes(r)
    check("C17 the specification, the witness files and the mutant harness are the ones the repository's claims.json names",
          here == [] and there == ["CLAIM_SOURCE"], (here, there))
    escapes = {}
    for which in ("source", "mutants", "witnesses"):       # Codex finding 583d6f508840 on #226 (a2f6fab9)
        r = claims_repo()
        claim(r)
        target = {"source": r.root / SOURCE, "mutants": r.root / "tests" / "mutants.py", "witnesses": r.root / "tests" / "q_test.py"}[which]
        outside = r.home / target.name
        target.rename(outside)
        target.symlink_to(outside)
        marker = r.home / "ran"
        with outside.open("a") as f:
            f.write(f"\nopen({str(marker)!r}, 'w').write('x')\n" if which != "source" else "")
        escapes[which] = (refused_code(CL.check, RP.Repo(r.root)) or "")[:6], marker.exists()
    check("C18 a claim's specification, witness file or mutant harness that is a link leading outside the repository is refused "
          "(CONFIG) before it is read or run", all(v == ("CONFIG", False) for v in escapes.values()), escapes)
    r = claims_repo()                                      # a repository whose claims live in two documents
    (r.root / "docs" / "RESUME.md").write_text("## 1. Resume\n\nA resumed run reaches the straight run's result.\n")
    two = dict(CLAIMS, source=[SOURCE, "docs/RESUME.md"])
    (r.root / ".warrant" / "claims.json").write_text(json.dumps(two))
    claim(r)
    claim(r, id="R-1-1", source="docs/RESUME.md", section="1", text="A resumed run reaches the straight run's result.")
    both = codes(r)
    wrong = claims_repo()
    (wrong.root / "docs" / "RESUME.md").write_text("## 1. Resume\n")
    (wrong.root / ".warrant" / "claims.json").write_text(json.dumps(two))
    claim(wrong, id="R-1-2", source="docs/RESUME.md", section="1")    # the first source's sentence, under the second
    claim(wrong, id="R-1-3", source="docs/OTHER.md")
    refused = sorted(codes(wrong))
    shapes = {}
    (wrong.root / RETIRED).write_text(SPEC)                # present, so only the configuration can refuse it
    for name, src in (("empty", []), ("twice", [SOURCE, SOURCE]), ("retired", [SOURCE, RETIRED])):
        (wrong.root / ".warrant" / "claims.json").write_text(json.dumps(dict(CLAIMS, source=src)))
        shapes[name] = (refused_code(CL.check, RP.Repo(wrong.root)) or "")[:6]
    git(r.root, "init", "-q", "-b", "master")
    git(r.root, "add", "-A")
    git(r.root, "commit", "-q", "-m", "two sources")
    text = CL.view(RP.Repo(r.root).report(), r.root)
    seed = r.seed("alice")
    try:
        CL.file_claims(RP.Repo(r.root), "alice", RP.load_key(str(seed), r.root),
                       [{"id": "R-9", "section": "1", "text": "x", "witnesses": [], "mutants": [], "source": "docs/OTHER.md"}])
        filed_elsewhere = "filed"
    except CL.Failed as e:
        filed_elsewhere = e.code
    check("C21 claims.json may name several sources: each claim's sentence is checked in its own source, a claim of a source "
          "not named is refused, a list empty, repeated or naming a retired source is no configuration, the view lists every "
          "source's claims, and a claim is filed only under a named source",
          both == [] and refused == ["CLAIM_SOURCE", "CLAIM_TEXT_MISSING"]
          and shapes == {"empty": "CONFIG", "twice": "CONFIG", "retired": "CONFIG"}
          and "docs/RESUME.md §1" in text and f"{SOURCE} §3" in text and filed_elsewhere == "CLAIM_SOURCE",
          (both, refused, shapes, filed_elsewhere))
    covered = {}                                           # Codex finding 5c401f4c on sigma-glyph#78
    for name, extra, filed in (
            ("claimed", "", ["A record whose `lineage` is L **succeeds** L."]),
            ("bare MUST", "Every record MUST name its schema.\n", ["A record whose `lineage` is L **succeeds** L."]),
            ("inside a claim", "Every record MUST name its schema.\n",
             ["A record whose `lineage` is L **succeeds** L.", "Every record MUST name its schema."]),
            ("informative", "Key words MUST and SHALL are as in RFC 2119.\n",
             ["A record whose `lineage` is L **succeeds** L.", "Key words MUST and SHALL are as in RFC 2119."]),
            ("heading, word, other case", "## 4. MUST PASS\n\nMUSTARD and must are no keywords.\n",
             ["A record whose `lineage` is L **succeeds** L."]),
            ("SHALL listed", "A reader SHALL NOT guess.\n", ["A record whose `lineage` is L **succeeds** L."]),
            ("the next sentence", "A record whose `lineage` is L **succeeds** L.\n\nA record MUST be signed.\n",
             ["A record whose `lineage` is L **succeeds** L."]),
            ("every occurrence", "A record MUST be signed.\n\nA record MUST be signed.\n",
             ["A record whose `lineage` is L **succeeds** L.", "A record MUST be signed."]),
            ("a claim ending inside it", "A reader MUST guess.\n",                # Codex finding on #259
             ["A record whose `lineage` is L **succeeds** L.", "A reader MU"]),
            ("MUST of MUST NOT", "A reader SHALL NOT guess.\n",
             ["A record whose `lineage` is L **succeeds** L.", "A reader SHALL"]),
            ("wrapped", "A reader SHALL\n  NOT guess.\n",                          # Codex finding cceaee70 on #259
             ["A record whose `lineage` is L **succeeds** L.", "A reader SHALL"]),
            ("wrapped, claimed", "A reader SHALL\n  NOT guess.\n",
             ["A record whose `lineage` is L **succeeds** L.", "A reader SHALL\n  NOT guess."])):
        r = claims_repo()
        (r.root / SOURCE).write_text(SPEC + extra)
        (r.root / ".warrant" / "claims.json").write_text(json.dumps(dict(CLAIMS, coverage=["MUST", "SHALL", "SHALL NOT"])))
        for i, text in enumerate(filed):
            claim(r, id=f"V3-3-{i + 1}", text=text,
                  **({"state": "informative", "witnesses": [], "mutants": [], "reason": "names the keywords"}
                     if name == "informative" and i else {}))
        got = CL.check(RP.Repo(r.root))[1]
        covered[name] = [d.split(" in «")[0] for c, d in got if c == "UNCLAIMED_KEYWORD"] or sorted({c for c, _ in got})
    r = claims_repo()
    claim(r)
    (r.root / SOURCE).write_text(SPEC + "Every record MUST name its schema.\n")
    off = codes(r)                                         # no "coverage": the configuration did not ask
    bad = {}
    for name, cover in (("empty", []), ("lower", ["must"]), ("twice", ["MUST", "MUST"]), ("trailing newline", ["MUST\n"])):
        (r.root / ".warrant" / "claims.json").write_text(json.dumps(dict(CLAIMS, coverage=cover)))
        bad[name] = (refused_code(CL.check, RP.Repo(r.root)) or "")[:6]
    check("C22 with `coverage`, every listed keyword outside a heading lies in some live claim's sentence (any state, an "
          "informative one included), whole: one that does not, or that a claim covers only in part, is UNCLAIMED_KEYWORD "
          "with its line, the words of a keyword across a line break or spaces included; a heading, a longer word or "
          "lower case is no keyword; without `coverage` nothing is asked; a coverage list empty, lower-case, repeated or "
          "with a trailing newline is no configuration",
          covered == {"claimed": [], "bare MUST": [f"{SOURCE}:6: MUST"], "inside a claim": [], "informative": [],
                      "heading, word, other case": [], "SHALL listed": [f"{SOURCE}:6: SHALL NOT"],
                      "the next sentence": [f"{SOURCE}:8: MUST"], "every occurrence": [],
                      "a claim ending inside it": [f"{SOURCE}:6: MUST"], "MUST of MUST NOT": [f"{SOURCE}:6: SHALL NOT"],
                      "wrapped": [f"{SOURCE}:6: SHALL NOT"], "wrapped, claimed": []}
          and off == [] and bad == {k: "CONFIG" for k in bad},
          (covered, off, bad))
    r = claims_repo()
    git(r.root, "init", "-q", "-b", "master")
    rel = Path(os.path.relpath(r.root))
    got = CL.run_checks(RP.Repo(rel).root, ["q_test:Q1"], ["Z1"])
    check("C19 a relative --root is the repository it names: its witnesses run and its mutants are counted (Codex finding "
          "89aaf813e35e on #226)", "Q1" in got[0].get("q_test", set()) and got[1].get("Z1", {}).get("outcome") == "KILLED", got)


def checker_cases():
    r = checker_repo()
    rp = RP.Repo(r.root)
    L = claim(r)
    base = r.commit("a claim")
    first = CL.replay(rp, CHECKER_KEY)
    x1 = r.commit("its acceptance")
    rep = rp.report()
    a = rep["_recs"][first[0]]["body"] if first else {}
    again = CL.replay(rp, CHECKER_KEY)
    check("C11 the claims checker's acceptance names the commit, its tree, the checker's code there and its environment",
          len(first) == 1 and rep["versions"][L]["guard"] == "MET" and a["commit"] == base
          and a["tree"] == git(r.root, "rev-parse", f"{base}^{{tree}}") and a.get("code") == RP.checker_code(base, r.root)
          and set(a.get("env", {})) == {"python", "cryptography"} and again == [], (first, a, again))
    q = checker_repo()
    kept = next(x["body"] for x in RP.Repo(q.root).report()["_recs"].values() if x["kind"] == "schema" and x["body"]["name"] == "claim@1")
    q.put("alice", "schema", dict(kept, states=dict(kept["states"], retired=kept["states"]["backed"])), lineage=q.schemas["claim@1"])
    stands = claim(q)
    rq = RP.Repo(q.root)
    body = rq.report()["_recs"][stands]["body"]
    q.commit("a backed leaf")
    CL.replay(rq, CHECKER_KEY)
    q.commit("accepted while it was a leaf")
    retirement = q.put("alice", "entity", dict(body, state="retired", reason="x"), CL.CLAIM, lineage=stands, guard=kept["states"]["backed"])
    with (q.root / "tests" / "q_test.py").open("a") as f:
        f.write("\n# the old evidence is stale\n")
    top = q.commit("pending retirement and a changed witness")
    seen = rq.report()
    more = CL.replay(rq, CHECKER_KEY)
    check("C11b pending retirement keeps the previous acceptance visible but the checker cannot refresh a non-leaf (V3 §14)",
          seen["versions"][retirement]["guard"] == "PENDING" and seen["lineages"][stands]["effective"] == stands
          and more == [] and "backed, leaf retired PENDING, checked at" in CL.view(seen, q.root), more)
    put_as(q, CL.CHECKER, {"target": stands, "verdict": "accept", "commit": top, "tree": git(q.root, "rev-parse", f"{top}^{{tree}}"),
                           **RP.identity(q.root), "witnesses": body["witnesses"], "mutants": body["mutants"]}, [stands])
    q.commit("an acceptance naming the effective predecessor at a commit where it was no longer the leaf")
    why = refused_code(CL.verify, rq, top)
    check("C11c CI refuses a new checker acceptance of the effective predecessor during pending retirement (V3-14-25)",
          why and "CLAIM_PREFLIGHT" in why, why)
    ok = CL.verify(rp, base)
    held = []
    once = CL.verify(rp, base, frozenset(), held)
    skipped = CL.verify(rp, base, frozenset(held))
    outside = refused_code(CL.run, ["--root", str(r.root), "verify", "--base", base, "--done", str(r.home / "done-ids")])
    check("C20 an acceptance a run of the same branch re-executed and found holding is not run again (its result at its "
          "commit cannot change), and a run names what held, so a pull request whose base moved re-executes only what is new "
          "(#364: 136 acceptances, 40 minutes each time); the file it keeps is one of the checkout, as every path a tool "
          "writes", once == 1 and held == first and skipped == 0 and (outside or "").startswith("PATH"), (once, held, skipped, outside))
    ids_file = r.root / "build" / "claims-done" / "ids"
    ids_file.parent.mkdir(parents=True, exist_ok=True)
    code = RP.identity(r.root)["code"]
    def verify_with(text):
        ids_file.write_text(text)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            CL.run(["--root", str(r.root), "verify", "--base", base, "--done", str(ids_file)])
        return buf.getvalue()
    same, other = verify_with(f"{first[0]} {code}\n"), verify_with(f"{first[0]} {'0' * 64}\n")
    ids_file.write_text(f"{first[0]} {code}\n")
    git(r.root, "add", "-f", "build/claims-done/ids")
    tracked = refused_code(CL.run, ["--root", str(r.root), "verify", "--base", base, "--done", str(ids_file)])
    git(r.root, "rm", "-q", "--cached", "build/claims-done/ids")
    q = checker_repo()                                       # a repository holding the package and its shim, as CI's checkout
    claim(q)
    shutil.copytree(ROOT / "warrant", q.root / "warrant", ignore=shutil.ignore_patterns("__pycache__"))
    (q.root / "tools").mkdir()
    shutil.copy(ROOT / "tools" / "claims.py", q.root / "tools" / "claims.py")
    qx = q.commit("the package and its shim")
    shim = subprocess.run([sys.executable, "-B", "tools/claims.py", "verify", "--base", qx, "--done", "build/claims-done/ids"],
                          capture_output=True, text=True, cwd=q.root, env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
    check("C22 the command line CI runs (tools/claims.py verify --done, the shim) works: the code a done entry is bound "
          "to is the checker's code at the commit, not the identity of the running process (observed on #367 at 0eeb3072: "
          "REFUSED IDENTITY tools/claims.py is imported and not in the identity)",
          shim.returncode == 0 and "held before" in shim.stdout, (shim.returncode, shim.stdout[-200:], shim.stderr[-300:]))
    check("C21 a done file counts only as the runner's own: one the tree holds is refused (Codex on #367: a committed "
          "done file skipped the replay of what it named), and an entry counts only for the checker code that wrote it",
          "0 re-executed, 1 held before" in same and "1 re-executed" in other and (tracked or "").startswith("PATH"),
          (same, other, tracked))
    put_as(r, CL.CHECKER, dict(a, code="0" * 64), [L])
    r.commit("an acceptance naming other code")
    why = refused_code(CL.verify, rp, x1)
    check("C12 CI re-executes the checker's acceptances new since the base and refuses one whose code is not the checker's "
          "at its commit", ok == 1 and why is not None and "CODE_DIFFERS" in why, (ok, why))
    view = CL.view(rp.report(), r.root)
    (r.root / "tests" / "q_test.py").write_text(TEST + "# changed\n")
    r.commit("the code changes")
    stale = CL.view(rp.report(), r.root)
    third = CL.replay(rp, CHECKER_KEY)
    check("C13 an acceptance holds for its commit: the view says whether it is at this tree, and the checker accepts again "
          "at a tree none of its acceptances is at", "checked at this tree" in view and "not this tree" in stale and len(third) == 1,
          (view[-300:], stale[-300:], third))
    # the switch to its own store (stores/claims-checker), racing a last acceptance filed here: its chain forks across
    # the two stores, and its next run there takes the branch left here in (a `joined` attest), so no fork stays open
    from warrant import chains as CH
    r = checker_repo()
    rp = RP.Repo(r.root)
    L = claim(r)
    r.commit("a claim")
    own = r.root.parent / (r.root.name + "-checker-store")
    git(r.root, "worktree", "add", "-q", "--orphan", "-b", "stores/claims-checker", str(own))
    (own / ".warrant").mkdir()
    (own / ".warrant" / "records.jsonl").write_bytes(b"")
    there = rp.file(CL.CHECKER, CHECKER_KEY, [R.record("attest", CL.CHECKER, 0, {"verdict": "joined", "target": L}, refs=[L])],
                    into=str(own / ".warrant"))
    put_as(r, CL.CHECKER, {"target": L, "verdict": "accept"}, [L])            # here, from the head this store has
    r.commit("a last acceptance here")
    git(own, "add", ".warrant")
    git(own, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "its store")
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "claims-checker", "ref": "refs/heads/stores/claims-checker", "actors": [CL.CHECKER]}]}))
    r.commit("its store is a source")
    before = [f for f in CH.forks(rp.view())["open"] if f[0] == CL.CHECKER]
    CL.replay(rp, CHECKER_KEY, into=str(own / ".warrant"))
    git(own, "add", ".warrant")
    git(own, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "its next run")
    after = [f for f in CH.forks(rp.view())["open"] if f[0] == CL.CHECKER]
    check("C30 a run into its own store takes in the branch of its chain left in the repository's store: a fork open "
          "before (a last acceptance raced the switch) is joined after",
          bool(there) and len(before) == 1 and after == [], (there, before, after))
    shelf_case(r, rp, own, L)
    r = checker_repo()
    rp = RP.Repo(r.root)
    L = claim(r, witnesses=["q_test:Q1", "q_test:Q2"], mutants=["Z1", "Z2"])
    base = r.commit("a claim whose mutant survives")
    held = CL.replay(rp, CHECKER_KEY)
    put_as(r, CL.CHECKER, {"target": L, "verdict": "accept", "commit": base, "tree": git(r.root, "rev-parse", f"{base}^{{tree}}"),
                           **RP.identity(r.root), "witnesses": ["q_test:Q1", "q_test:Q2"], "mutants": ["Z1", "Z2"]}, [L])
    r.commit("a forged acceptance")
    why = refused_code(CL.verify, rp, base)
    check("C14 the checker accepts no claim whose mutant survives, and CI refuses an acceptance that does not hold again at its commit",
          held == [] and why is not None and why.startswith("CLAIM_REPLAY_DIFFERS") and "does not hold" in why, (held, why))
    # the same forged acceptance in the checker's own store (a source), not in this store: not this pull request's
    r2 = checker_repo()
    rp2 = RP.Repo(r2.root)
    L2 = claim(r2, witnesses=["q_test:Q1", "q_test:Q2"], mutants=["Z1", "Z2"])
    base2 = r2.commit("a claim whose mutant survives")
    own = r2.root.parent / (r2.root.name + "-own")
    git(r2.root, "worktree", "add", "-q", "--orphan", "-b", "stores/claims-checker", str(own))
    (own / ".warrant").mkdir()
    (own / ".warrant" / "records.jsonl").write_bytes(b"")
    rp2.file(CL.CHECKER, CHECKER_KEY, [R.record("attest", CL.CHECKER, 0, {
        "target": L2, "verdict": "accept", "commit": base2, "tree": git(r2.root, "rev-parse", f"{base2}^{{tree}}"),
        **RP.identity(r2.root), "witnesses": ["q_test:Q1", "q_test:Q2"], "mutants": ["Z1", "Z2"]}, refs=[L2])],
        into=str(own / ".warrant"))
    git(own, "add", ".warrant")
    git(own, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "its store")
    (r2.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "claims-checker", "ref": "refs/heads/stores/claims-checker", "actors": [CL.CHECKER]}]}))
    r2.commit("its store is a source")
    seen_there = any(x["actor"] == CL.CHECKER and x["kind"] == "attest" for x in rp2.report()["_recs"].values())
    why2 = refused_code(CL.verify, rp2, base2)
    check("C31 CI re-executes the checker's acceptances this pull request adds to this store, not those its own store (a "
          "source read beside it) holds: a pull request does not answer for a source's records, and re-running every one "
          "the checker filed since the base would grow with every run",
          seen_there and why2 is None, (seen_there, why2))


@contextlib.contextmanager
def hours_later(n):
    """Runs of the checker are hours apart; a record is dated by warrant.repo's clock (past world.Repo's own)."""
    real = RP.time
    RP.time = type("Clock", (), {"time": staticmethod(lambda: 1_800_100_000 + 3600 * n)})
    try:
        yield
    finally:
        RP.time = real


def shelf_case(r, rp, own, L):
    """The checker's own store serves the newest acceptances of each version; the older ones stay beside it, as signed
    (claims.shelve): what a reader fetches stops growing with every merge, and no answer of the store's changes."""
    dest = Store(own / ".warrant")

    def commit_own():
        git(own, "add", ".warrant")
        git(own, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "a run")
    every, joins = set(dest.lines()), []
    first = next(i for i, x in dest.snapshot().lines.items() if x[0]["record"]["body"].get("verdict") == "accept")
    r.put("carol", "challenge", {"target": first, "statement": "this run was not clean"}, refs=[first])     # cited here
    r.commit("a word about one acceptance")
    for k in range(5):
        (r.root / "tests" / "q_test.py").write_text(TEST + f"# run {k}\n")
        r.commit(f"the code changes, {k}")
        with contextlib.redirect_stdout(io.StringIO()), hours_later(k + 1):
            CL.replay(rp, CHECKER_KEY, into=str(own / ".warrant"))
        commit_own()
        every |= set(dest.lines())
        joins.append(sum(x[0]["record"]["body"].get("verdict") == "joined" for x in dest.snapshot().lines.values()))
    left, shelf = set(dest.lines()), set(CL.shelved(dest))
    accepts = sorted((x[0]["record"]["at"], i) for i, x in dest.snapshot().lines.items() if x[0]["record"]["body"].get("verdict") == "accept")
    check("C32 after a run the checker's store serves the newest three acceptances of a version and one that another "
          "record cites; the rest are in archive/, each line as it was signed, none lost and none in both",
          len(accepts) == 4 and first in dict((i, a) for a, i in accepts) and len(shelf) == 2 and left | shelf == every and not left & shelf,
          (len(accepts), len(shelf), len(every), len(left)))
    rep = rp.report()
    whole = E.View(Snapshot([*rp.view().snap.raw, *shelf], {}, sort=True), r.trust, r.profile)
    check("C33 the claim reads as before the shelves: accepted, its pins the newest acceptance's; a shelved successor leaves "
          "no loose tip, so the runs after the first take in nothing more, and with the shelves the chain is whole", rep["lineages"][L]["reliance"] == "ELIGIBLE"
          and {x["verdict"] for x in D.gate(rep, r.root).values()} == {"UNCHANGED"} and len(set(joins)) == 1
          and not [f for f in CH.forks(whole)["open"] if f[0] == CL.CHECKER] and not CH.loose(whole, CL.CHECKER)
          and not [i for i in whole.unanchored if whole.recs[i]["actor"] == CL.CHECKER],
          (rep["lineages"][L]["reliance"], joins, D.gate(rep, r.root), CH.forks(whole)["open"], whole.unanchored))
    with contextlib.redirect_stdout(io.StringIO()):
        again = (CL.replay(rp, CHECKER_KEY, into=str(own / ".warrant")), CL.shelve(dest, rp.view().snap))
    newest = max(a for a, _ in accepts)
    twin = Store(Path(tempfile.mkdtemp(prefix="warrant-shelf-"))).init()
    twin.extend([R.record("attest", CL.CHECKER, newest, {"verdict": "accept", "target": L, "n": n}, refs=[L]) for n in range(5)],
                CHECKER_KEY, r.trust)
    check("C35 nothing signed in the last second is shelved, however many: the chain's head stays the only tip of that second",
          CL.shelve(twin) == 0 and len(twin.lines()) == 5)
    check("C34 with nothing to accept the store is left byte for byte: no new commit every two hours",
          again == ([], 0) and set(dest.lines()) == left and git(own, "status", "--porcelain") == "", again)


def preflight_fixture(sentence_present):
    """Codex's case (finding e6bbc0409ecf on #224): a checker acceptance whose commit fails the claims check there
    (its sentence is missing at that commit, present at the head). The fixture hashes the real checker files."""
    sentence = "A record whose lineage is L succeeds L."
    r = Repo()
    r.trust["keys"][CL.CHECKER] = [CHECKER_KEY.public]
    r.profile["roles"]["claim/verifier"] = sorted(["carol", CL.CHECKER])
    r.write_config()
    (r.root / ".gitignore").write_text("/build/\n")
    (r.root / "docs").mkdir()
    (r.root / "docs" / "V3.md").write_text("## 3. Lineage\n" + (sentence if sentence_present else "An unrelated sentence.") + "\n")
    (r.root / "tests").mkdir()
    (r.root / "tests" / "q_test.py").write_text(TEST)
    (r.root / "tests" / "mutants.py").write_text(HARNESS)
    claims_config(r)
    shutil.copytree(ROOT / "warrant", r.root / "warrant", ignore=shutil.ignore_patterns("__pycache__"))
    body = {"state": "backed", "id": "V3-3-1", "source": SOURCE, "section": "3", "text": sentence,
            "witnesses": ["q_test:Q1"], "mutants": ["Z1"]}
    target = r.entity("alice", "claim@1", body)
    git(r.root, "init", "-q", "-b", "master")
    x = r.commit("the checker's input")
    rp = RP.Repo(r.root)
    before = [c for c, _ in CL.check(rp)[1]]
    put_as(r, CL.CHECKER, {"target": target, "verdict": "accept", "commit": x, "tree": git(r.root, "rev-parse", f"{x}^{{tree}}"),
                           **RP.identity(r.root), "witnesses": body["witnesses"], "mutants": body["mutants"]}, [target])
    (r.root / "docs" / "V3.md").write_text("## 3. Lineage\n" + sentence + "\n")
    r.commit("the acceptance, and the sentence present at the head")
    return before, refused_code(CL.verify, rp, x), [c for c, _ in CL.check(rp)[1]]


def preflight_cases():
    good = preflight_fixture(True)
    bad = preflight_fixture(False)
    check("C15 CI refuses a checker acceptance whose commit fails the claims check there, though the head passes it",
          good == ([], None, []) and bad[0] == ["CLAIM_TEXT_MISSING"] and bad[2] == [] and bad[1] is not None
          and "CLAIM_PREFLIGHT" in bad[1], (good, bad))


def drift_repo():
    """A checker repository whose harness mutates lib/code.py; the claim is accepted by the claims checker at the head."""
    r = checker_repo()
    (r.root / "lib").mkdir()
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    (r.root / "tests" / "mutants.py").write_text(HARNESS.replace("warrant/engine.py", "lib/code.py"))
    L = claim(r)
    r.commit("a claim")
    CL.replay(RP.Repo(r.root), CHECKER_KEY)
    r.commit("its acceptance")
    return r, L


def ungrounded_cases():
    """WAR-20: ELIGIBLE is said of a lineage alone, and `warrant status` says which of them rest on what is not (the owner's brief of 2026-12-27)."""
    from warrant import graph as G
    r = Repo(git_init=True)
    (r.root / "code.py").write_text("X = 1\n")

    def stated(text, refs=()):
        return r.put("alice", "entity", {"state": "backed", "id": f"X-{len(text)}-{sum(map(ord, text))}", "source": SOURCE, "section": "3", "text": text, "witnesses": ["q_test:Q1"],
                                         "mutants": ["Z1"]}, "claim@1", refs=list(refs), guard=R.guard(1, ["claim/verifier"], {"verdict": "accept"}))
    lower = stated("the code does X")
    x = r.commit("a claim")
    r.attest("carol", lower, commit=x, files={"code.py": git(r.root, "rev-parse", f"{x}:code.py")})
    middle = stated("so Y holds", refs=[lower])
    r.attest("carol", middle)
    upper = stated("so Z holds", refs=[middle])
    r.attest("carol", upper)
    apart = stated("W holds")
    r.attest("carol", apart)
    r.commit("three on one ground, one apart")

    def said():
        st = json.loads(cli(r.root, "status", "--json")[1])
        text = cli(r.root, "status")[1]
        rep = RP.Repo(r.root).report()
        D.reading(rep, r.root)
        alone = {v for v in (lower, middle, upper, apart) if rep["lineages"][v]["reliance"] == "ELIGIBLE" and not G.grounded(rep, v)["grounded"]}
        return st["reliance"], [(u["version"], u["on"], u["why"]) for u in st["ungrounded"]], alone, text
    fresh = said()
    (r.root / "code.py").write_text("X = 2\n")
    r.commit("the code changed")
    stale = said()
    check("UG1 what is ELIGIBLE and rests, at any remove, on a claim whose file changed is named by status with that claim, as `grounded` reads each alone; "
          "its reliance stays ELIGIBLE, and what rests on nothing is not named",
          fresh[:3] == ({"ELIGIBLE": 4}, [], set()) and "every ELIGIBLE one" in fresh[3]
          and stale[0] == {"ELIGIBLE": 3, "STALE": 1} and sorted(stale[1]) == sorted((v, lower, "RELIANCE STALE") for v in (middle, upper)) and stale[2] == {middle, upper}
          and "1 of 3 ELIGIBLE" in stale[3] and all(f"{v[:12]}  claim@1  on {lower[:12]}: RELIANCE STALE" in stale[3] for v in (middle, upper)), (fresh, stale))
    for n in range(4):
        r.attest("carol", stated(f"and {n}", refs=[lower]))
    r.commit("four more on it")
    many = said()
    check("UG2 the text names the first five and says how many are left; the JSON names all", "and 1 more" in many[3] and len(many[1]) == 6 == len(many[2]) + 4, many[1:])


def out_of_reach_cases():
    """WAR-23: `status` names the states no lineage can move into under the rules the store is read by (manifesto, FLOW.md §5)."""
    from warrant import cli as CLI
    r = Repo(git_init=True)
    accept, acts = {"verdict": "accept"}, ("alice", "bob", "carol")
    states = {"plain": None, "one": R.guard(1, ["x"], accept), "two": R.guard(2, ["x", "y"], accept), "held": None, "both": R.guard(1, ["x"], accept)}
    r.put("alice", "schema", {"name": "way@1", "fields": {"state": "str"}, "states": states, "closed": [], "successors": {"held": ["y"], "both": ["y"]}})
    r.put("alice", "schema", {"name": "spare@1", "fields": {"state": "str"}, "states": {"never": states["one"]}, "closed": [], "successors": {}})
    filed = []
    for state, g in states.items():
        for a in acts:
            filed.append((state, "first", r.put(a, "entity", {"state": state}, "way@1", guard=g)))
            for b in acts:
                filed.append((state, "later", r.put(a, "entity", {"state": state}, "way@1", r.put(b, "entity", {"state": "plain"}, "way@1"), guard=g)))
    r.commit("each state, by each actor")
    waits = (lambda st: next((x for x in st["out_of_reach"] if (x["schema"], x["state"]) == ("way@1", "one")), {}))(json.loads(cli(r.root, "status", "--json")[1]))
    text = cli(r.root, "status")[1]
    check("NW1 a state whose acceptors nobody is, is named with why and with how many lineages wait there; one of a schema no lineage uses is counted, not listed",
          waits.get("waiting") == 6 and "way@1 one: it asks for 1 of x, and nobody who may sign holds that; 6 wait(s) there" in text
          and "way@1 plain" not in text and "1 more in schemas no lineage here uses" in text and "spare@1" not in text.split("no way in")[1], (waits, text))
    for _, _, v in filed:
        for a in acts:
            r.attest(a, v)
    snap, recs, wrong, seen = r.store.snapshot(), RP.Repo(r.root).report()["_recs"], [], set()
    for bits in itertools.product((0, 1), repeat=6):
        x, y = ([a for a, on in zip(acts, part) if on] for part in (bits[:3], bits[3:]))
        profile = {"warrant": "profile/3", "roles": {"schema/author": ["alice"], "x": x, "y": y}}
        rep = E.assess(snap, r.trust, profile)
        stand = {lin["effective"] for lin in rep["lineages"].values()}
        entered = {how: {s for s, h, v in filed if h == how and v in stand} for how in ("first", "later")}
        got = {o["state"]: o["begins"] for o in CLI.out_of_reach(rep, r.trust, profile, recs) if o["schema"] == "way@1"}
        want = {s: s in entered["first"] for s in states if s not in entered["later"]}
        seen |= set(want.items())
        wrong += [] if got == want else [(x, y, got, want)]
    check("NW2 over every way to give two roles to three actors, it names exactly the states no version of theirs enters though all the others accept it, "
          "and says where a new lineage may still begin: what the engine itself says of each",
          not wrong and {("one", False), ("two", False), ("held", True), ("both", True), ("both", False)} <= seen, (wrong[:3], seen))
    w, verify = Repo(git_init=True), R.guard(1, ["v"], accept)
    way = lambda name, done, enters=None: w.put("alice", "schema", {"name": name, "fields": {"state": "str"}, "states": {"open": None, "done": done}, "closed": ["done"], "successors": enters or {}})  # noqa: E731
    begun = lambda who, name: w.put(who, "entity", {"state": "open"}, name)  # noqa: E731
    way("check@1", verify)
    alices, done = begun("alice", "check@1"), begun("alice", "check@1")
    split, dead = begun("bob", "check@1"), "ab" * 32
    asks = {"ship@1": [alices], "start@1": [alices], "wait@1": [alices, split], "dead@1": [dead]}
    asks = {n: R.guard(requires=x) for n, x in asks.items()}
    for n, g in asks.items():
        way(n, g, {"done": ["f"]} if n == "start@1" else None)
    ship = begun("bob", "ship@1")
    asks["far@1"] = R.guard(requires=[ship])              # what it waits for waits itself
    way("far@1", asks["far@1"])
    asks["aimed@1"] = R.guard(1, ["v"], {"target": dead})      # antigravity on WAR-23: a guard may ask of an acceptance what none can say
    way("aimed@1", asks["aimed@1"])
    asks["past@1"] = R.guard(requires=[begun("alice", "aimed@1")])
    way("past@1", asks["past@1"])
    way("once@1", verify, {"done": []})                    # Codex on #940: nobody may file its next version, and the first, which waits, may still be accepted
    asks["then@1"] = R.guard(requires=[w.put("alice", "entity", {"state": "done"}, "once@1", guard=verify)])
    way("then@1", asks["then@1"])
    first = w.put("alice", "entity", {"state": "done"}, "check@1", guard=R.guard(1, ["v"], accept, requires=[begun("bob", "wait@1")]))
    asks["never@1"] = R.guard(requires=[first])            # one that waits, and requires what nobody can close
    way("never@1", asks["never@1"])
    filed = [("check@1", "later", w.put("alice", "entity", {"state": "done"}, "check@1", alices, guard=verify)), ("ship@1", "later", w.put("bob", "entity", {"state": "done"}, "ship@1", ship, guard=asks["ship@1"]))]
    for x in (1, 2):                                      # two next versions: nobody closes that one any more
        w.put("bob", "entity", {"state": "done"}, "check@1", split, guard=R.guard(1, ["v"], accept, requires=[done] * (x - 1)))
    for n, g in asks.items():
        for a in acts:
            filed.append((n, "first", w.put(a, "entity", {"state": "done"}, n, guard=g)))
            filed += [(n, "later", w.put(b, "entity", {"state": "done"}, n, w.put(a, "entity", {"state": "open"}, n), guard=g)) for b in acts]
    filed += [("check@1", h, w.put(a, "entity", {"state": "done"}, "check@1", begun(a, "check@1") if h == "later" else None, guard=verify)) for a in acts for h in ("first", "later")]
    unsaid, before = w.store.snapshot(), RP.Repo(w.root).report()["_recs"]
    for x in [i for i, x in before.items() if x["guard"] and x["kind"] == "entity"]:
        for a in acts:
            w.attest(a, x)
    w.commit("what waits for another")
    kept, known, wrong, seen = w.store.snapshot(), RP.Repo(w.root).report()["_recs"], [], set()
    for bits in itertools.product((0, 1), repeat=6):
        v, f = ([a for a, on in zip(acts, part) if on] for part in (bits[:3], bits[3:]))
        profile = {"warrant": "profile/3", "roles": {"schema/author": ["alice"], "v": v, "f": f}}
        rep = E.assess(kept, w.trust, profile)
        stand = {lin["effective"] for lin in rep["lineages"].values()}
        entered = {how: {s for s, h, x in filed if h == how and x in stand} for how in ("first", "later")}
        found = [o for o in CLI.out_of_reach(rep, w.trust, profile, known) if o["schema"] in {*asks, "check@1"}]
        early = {o["schema"]: o["begins"] for o in CLI.out_of_reach(E.assess(unsaid, w.trust, profile), w.trust, profile, before) if o["schema"] in {*asks, "check@1"}}
        got, want = {o["schema"]: o["begins"] for o in found}, {n: n in entered["first"] for n in {*asks, "check@1"} if n not in entered["later"]}
        seen |= set(want.items())
        wrong += [] if got == want == early else [(v, f, got, early, want)]       # `early`: asked before anyone accepted anything, it says what their acceptances then do
        wrong += [o for o in found if o["schema"] == "aimed@1" and "names the target" not in o["why"]]
        wrong += [o for o in found if o["schema"] == "dead@1" and o["why"] != f"it requires {dead[:12]} closed, which no lineage here is"]
    check("NW6 a closed state that requires a lineage nobody here can close is out of reach too, first versions as well, and so is what waits for that in turn: what the engine says over every way to give two roles to three",
          not wrong and {("ship@1", False), ("far@1", False), ("start@1", False), ("start@1", True), ("wait@1", False), ("check@1", False), ("aimed@1", False), ("past@1", False), ("then@1", False), ("never@1", False)} <= seen, (wrong[:3], seen))
    w, pins = Repo(git_init=True), {"lax": ({}, "obj?", None), "aim": ({"target": dead}, "obj?", verify), "odd": ({"verdict": "no"}, "obj?", verify),
                                    "same": (accept, "obj?", verify), "long": ({"note": "x" * (R.BODY_MAX - 80)}, "obj?", None), "fits": ({"note": "x" * (R.BODY_MAX - 88)}, "obj?", None), "more": (accept, "obj?", R.guard(0, ["f"])), "bare": (None, "obj?", None), "must": ({}, "obj", None)}
    way = lambda name, **kw: w.put("alice", "schema", {"name": name, "fields": {"state": "str"}, "states": {"open": None}, "closed": ["done"], "successors": {}, **kw})  # noqa: E731
    closers, begun = {}, []
    for n, (pin, kind, done) in pins.items():             # what a root pins, its closer's guard must ask for (antigravity on #940)
        way(f"{n}@1", fields={"state": "str", "pin": kind}, states={"open": None, "done": done}, successors={"done": ["f"]}, pinned="pin")
        roots = [w.put("alice", "entity", {"state": "open", "pin": pin}, f"{n}@1") for _ in range(4)]
        needs = R.guard(requires=roots[:1])
        way(f"after-{n}@1", states={"open": None, "done": needs})
        g = done if pin is None else R.guard(1, done["roles"] if done and done["quorum"] else ["f", "schema/author", "v"], {**(done or {"match": {}})["match"], **pin})
        closers[n] = [(a, {"state": "done", "pin": pin}, L, g) for a, L in zip(acts, roots[1:])]      # one to a lineage: three beside the one asked about, pinned as it is
    unsaid, before = w.store.snapshot(), RP.Repo(w.root).report()["_recs"]
    ends = {n: [w.put(a, "entity", b, f"{n}@1", L, guard=g) for a, b, L, g in x] for n, x in closers.items()}
    begun = [w.put(a, "entity", {"state": "done", "pin": None}, "must@1") for a in acts]       # a null pins nothing, where the schema asks for the member too (Codex on #940)
    moved = [w.put(a, "entity", {"state": "done", "pin": None}, "must@1", w.put("alice", "entity", {"state": "open", "pin": None}, "must@1")) for a in acts]
    asked = RP.Repo(w.root).report()["_recs"]
    by = {x: m if "note" in (m := ((asked.get(x) or {}).get("guard") or {}).get("match", {})) else accept for x in [*begun, *(v for x in ends.values() for v in x)]}
    for x in [*begun, *(v for x in ends.values() for v in x)]:
        for a in acts:
            try:
                w.put(a, "attest", {"target": x, **by[x]}, refs=[x])
            except R.Invalid:                             # what its guard asks no record can say
                pass
    kept, wrong, seen = w.store.snapshot(), [], set()
    for bits in itertools.product((0, 1), repeat=6):
        v, f = ([a for a, on in zip(acts, part) if on] for part in (bits[:3], bits[3:]))
        profile = {"warrant": "profile/3", "roles": {"schema/author": ["alice"], "v": v, "f": f}}
        stand = {lin["effective"] for lin in E.assess(kept, w.trust, profile)["lineages"].values()}
        shut = {n for n, x in ends.items() if stand & set(x)}
        said = {o["schema"]: o["begins"] for o in CLI.out_of_reach(E.assess(unsaid, w.trust, profile), w.trust, profile, before)}
        got = {n for n in pins if f"after-{n}@1" not in said}, said.get("must@1")
        want = shut, None if stand & set(moved) else bool(stand & set(begun))
        seen |= {(n, n in shut) for n in pins} | {want[1]}
        wrong += [] if got == want else [(v, f, got, want)]
    check("NW8 whether a lineage can be closed is asked with what its root pins: a member no acceptance can have, one the schema wants otherwise, an acceptance where the schema asks for none: what the engine says over every way to give two roles to three",
          not wrong and seen == {(n, x) for n in pins for x in (False, True)} - {("aim", True), ("odd", True), ("long", True)} | {None, True}, (wrong[:3], seen))
    w, some = Repo(git_init=True), {"s": "str", "n": "int", "b": "bool", "l": "strs", "m": "refs", "o": "obj", "x": "ref?", **{f"r{i}": "ref" for i in range(200)}}
    ref, seen = w.schemas["goal@1"], []
    for over in (0, 1):                                   # the shortest body of a state is a record's largest, or one byte more (Codex on #940)
        body = {k: {"str": "", "int": 0, "bool": True, "ref": ref, "obj": 0}.get(t, []) for k, t in some.items() if t != "ref?"}
        end = "d" * (R.BODY_MAX + over - len(JCS.canon(dict(body, state=""))))
        w.put("alice", "schema", {"name": f"big{over}@1", "fields": dict(some, state="str"), "states": {"open": None, end: None}, "closed": [end], "successors": {}})
        root = w.put("alice", "entity", dict(body, state="open"), f"big{over}@1", refs=[ref])
        w.put("alice", "schema", {"name": f"on{over}@1", "fields": {"state": "str"}, "states": {"done": R.guard(requires=[root])}, "closed": ["done"], "successors": {}})
        w.put("alice", "entity", {"state": "done"}, f"on{over}@1", guard=R.guard(requires=[root]))
        rep = RP.Repo(w.root).report()
        said = {o["schema"]: (o["begins"], o["waiting"], o["why"].split(":")[0]) for o in CLI.out_of_reach(rep, w.trust, w.profile, rep["_recs"]) if o["schema"].startswith(("big", "on"))}
        try:
            w.put("alice", "entity", dict(body, state=end), f"big{over}@1", root, refs=[ref])
            seen.append((said, w.report()["lineages"][root]["state"] == end))
        except R.Invalid:
            seen.append((said, None))
    for name, pinned in (("big2@1", {}), ("big3@1", {"pinned": "o"})):                  # a root holds an object in the member its schema pins, a byte more than the digit any other version may hold there
        end = "d" * (R.BODY_MAX - len(JCS.canon(dict(body, state=""))))
        w.put("alice", "schema", {"name": name, "fields": dict(some, state="str"), "states": {"open": None, end: None}, "closed": [end], "successors": {end: []}, **pinned})
        rep = RP.Repo(w.root).report()
        seen += [o["begins"] for o in CLI.out_of_reach(rep, w.trust, w.profile, rep["_recs"]) if o["schema"] == name]
    pair, got = {**w.profile, "roles": {k: ["alice", "bob"] for k in [*w.profile["roles"], "a role no guard can name "]}}, []       # a profile may hold such a key (antigravity on f1f661be2b16)
    lone = {"keys": {"alice": w.trust["keys"]["alice"]}}
    for less in (0, 1, 2, 3):                             # one state alone, so every lineage begins there: what is left for a root's member is a digit, a digit more, {} or null
        end = "d" * (R.BODY_MAX - less - len(JCS.canon(dict(body, state=""))))
        w.put("alice", "schema", {"name": f"one{less}@1", "fields": dict(some, state="str"), "pinned": "o", "states": {end: None}, "closed": [end], "successors": {}})
        rep = RP.Repo(w.root).report()
        got.append([[(o["begins"], o["why"][:15]) for o in CLI.out_of_reach(rep, {**w.trust, **t}, pair, rep["_recs"]) if o["schema"] == f"one{less}@1"] for t in ({}, lone)])
    check("NW10 no state is entered in a lineage no record can begin; where the shortest root is an object it pins, and one more must accept; where a null fits nothing is pinned",
          got == [[[(False, "no record can b")]] * 2, [[], [(False, "alice alone may")]], [[], [(False, "alice alone may")]], [[], []]], got)
    check("NW9 a state whose shortest body no record can hold is out of reach, and what requires it closed; one byte less is not", seen == [
        ({}, True), ({"big1@1": (False, 0, "no record can enter it"), "on1@1": (False, 1, f"it requires {root[:12]} closed, which nobody here can close")}, None), True, False], seen)
    # with {} in the pinned member a root fits in any state, with null in `o` alone, and `o` requires what nobody closes (Codex on 08993ecfc4f6)
    owes, one = R.guard(requires=["e" * 64]), R.guard(1, ["v", "f", "schema/author"])
    for case, shuts, sees in (("NW11 what the only state a root can begin in requires is owed by every later version: where a null leaves no other, the lineages it pins nothing for reach no state", ("d", "o"), {(True, True), (False, None)}),
                              ("NW13 it is owed where that first state is an open one too, which itself asks for nothing of it", ("d",), {(True, True), (False, None)}),
                              ("NW14 and a later version in an open state owes nothing: it is entered, whatever its root requires", ("o",), {(False, None)})):
        wrong, seen, w = [], set(), Repo(git_init=True)
        end = "d" * (R.BODY_MAX - ("d" in shuts) - len(JCS.canon(dict(body, state="", o={} if "d" in shuts else 0))))     # NW14: a root fits in `o` alone, whatever it holds
        body = dict(body, **{k: w.schemas["goal@1"] for k in body if k.startswith("r")})
        w.put("alice", "schema", {"name": "edge@1", "fields": dict(some, state="str"), "pinned": "o", "states": {"o": owes, end: None}, "closed": [x for x in (end, "o") if x[0] in shuts], "successors": {end: ["f"]}})
        refs, later, fit = [w.schemas["goal@1"]], [], {}
        pinned = one if "d" in shuts else None             # an open state's guard holds nothing of the pin (docs/V3.md §4)
        for pin, state in itertools.product((None, {}), ("o", end)):
            try:
                fit[json.dumps(pin), state[:1]] = w.put("alice", "entity", dict(body, state=state, o=pin), "edge@1", refs=refs, guard=owes if state == "o" else pinned if pin == {} else None)
            except R.Invalid:
                pass
        for (pin, state), root in list(fit.items()):
            later += [w.put("alice", "entity", dict(body, state=end, o={} if pin == "{}" and pinned else 0), "edge@1", root, refs=refs, guard=pinned if pin == "{}" else None)] if state == "o" or pin == "{}" else []
        first = [w.put("bob", "entity", dict(body, state=end, o={}), "edge@1", refs=refs, guard=pinned)] if pinned else []
        for x, a in itertools.product(later + first, ("alice", "bob")):
            w.put(a, "attest", {"target": x, "verdict": "accept"}, refs=[x])
        for v, f in itertools.product(([], ["bob"], ["alice", "bob"]), (["alice"], ["bob"], [])):
            roles = {"warrant": "profile/3", "roles": {"schema/author": ["alice"], "v": v, "f": f}}
            rep = E.assess(w.store.snapshot(), w.trust, roles)
            stand = {lin["effective"] for lin in rep["lineages"].values()}
            said = {o["state"][:1]: o["begins"] for o in CLI.out_of_reach(rep, w.trust, roles, RP.Repo(w.root).report()["_recs"]) if o["schema"] == "edge@1"}
            alone = f == ["alice"] and not v               # bob may file none of them, and nobody else accepts alice's
            seen.add((alone, said.get("d")))
            wrong += [] if f != ["alice"] or ("d" in said) == (not stand & set(later)) else [(v, f, said)]
        check(case, set(fit) == {("null", "o"), ("{}", "o"), *([("{}", "d")] if pinned else [])} and not wrong and sees <= seen, (sorted(fit), wrong, seen))
    r.profile["roles"].update({"x": ["alice"], "y": ["alice"]})
    r.write_config()
    one = cli(r.root, "status")[1]
    r.trust["ended"] = {r.trust["keys"]["alice"][0]: sorted(recs)}
    r.write_config()
    ended = cli(r.root, "status")[1]
    check("NW3 who alone may file it cannot accept it, and that is said by name; whoever's every key has ended holds a role to no use",
          "way@1 both: alice alone may file it, no acceptance of one's own counts, and too few others hold x; a new lineage may still begin there; 4 wait(s) there" in one
          and "way@1 held" not in one and "way@1 held: nobody who may sign holds y, who alone may file it" in ended
          and "way@1 one: it asks for 1 of x, and nobody who may sign holds that" in ended, (one, ended))
    bare = Repo(git_init=True)
    bare.profile["roles"] = {}
    bare.write_config()
    odd = Repo(git_init=True)                             # Codex e8dea90a on #906: a list that names nobody is a rule of the schema, not a store with no signers
    odd.put("alice", "schema", {"name": "way@1", "fields": {"state": "str"}, "states": {"new": None, "told": R.guard(1, [], accept), "ready": None}, "closed": [], "successors": {"new": []}})
    odd.put("bob", "entity", {"state": "new"}, "way@1")
    odd.commit("begun")
    said = cli(odd.root, "status")[1]
    odd.trust["ended"] = {k: sorted(RP.Repo(odd.root).report()["_recs"]) for keys in odd.trust["keys"].values() for k in keys}
    odd.write_config()
    silent = cli(odd.root, "status")[1]
    check("NW5 a state its schema lets no role enter, or whose guard names no role, is told as that; that nobody may sign is said where nobody may",
          "way@1 new: its schema names no role that may file a next version there; a new lineage may still begin there" in said
          and "way@1 told: it asks for 1 and names no role whose acceptance counts" in said and "way@1 ready" not in said and "nobody here may sign" not in said
          and "way@1 ready: nobody here may sign" in silent and "way@1 new: its schema names no role" in silent, (said, silent))
    check("NW4 a store that gives nobody a role says that alone, not every state of every schema", "no way in" not in cli(bare.root, "status")[1])


def outside_checker_repo():
    """drift_repo's claim, its guard held by carol, who accepts it naming no files; the claims checker accepts beside it."""
    r = checker_repo()
    r.profile["roles"]["claim/verifier"] = ["carol"]
    r.write_config()
    (r.root / "lib").mkdir()
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    L = claim(r)
    x = r.commit("a claim")
    r.attest("carol", L)
    put_as(r, CL.CHECKER, {"target": L, "verdict": "accept", "commit": x, "closure": CL.CLOSURE,
                           "files": {"lib/code.py": git(r.root, "rev-parse", f"{x}:lib/code.py")}}, [L])
    r.commit("its acceptances")
    return r, L


def gated(r, L):
    """(drift answer, reliance) of claim lineage L at r's head: the reliance the gate sets, which reads no history, and
    the answer `warrant drift` gives, which does; their verdicts are one (DR33)."""
    rep = RP.Repo(r.root).report()
    g = D.gate(rep, r.root)
    d = D.drift(rep, r.root)
    check("DR33 the gate's verdicts are the drift answer's, read with no history: no `log` or `rev-list` runs for it",
          {k: x["verdict"] for k, x in g.items()} == {k: x["verdict"] for k, x in d.items()} and gate_reads(r) == [],
          (g, d))
    return d.get(L, {}), rep["lineages"][L]["reliance"]


def gate_reads(r):
    """The history commands (`log`, `rev-list`) the gate runs reading r at its head."""
    from warrant import pins as PN
    ran, real = [], PN.git
    def spy(root, *a, raw=False):
        ran.extend(x for x in a if x in ("log", "rev-list"))
        return real(root, *a, raw=raw)
    PN.git = spy
    try:
        D.gate(RP.Repo(r.root).report(), r.root)
    finally:
        PN.git = real
    return ran


def pinned_by_lead():
    """A repository with no .warrant/claims.json: bob (roadmap/acceptor) accepts goal G1 met on lib/a.py's bytes at a
    commit (`files`, `commit`), the analysis session's case of 2026-11-13. Returns (repo, lineage, met version)."""
    r = Repo(git_init=True)
    (r.root / "lib").mkdir()
    (r.root / "lib" / "a.py").write_text("A = 1\n")
    x = r.commit("the file")
    goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "a question"})
    met = r.entity("alice", "goal@1", {"state": "met", "key": "G1", "text": "a question", "established": ["held"]}, lineage=goal)
    blob = git(r.root, "rev-parse", f"{x}:lib/a.py")
    r.attest("bob", met, commit=x, files={"lib/a.py": blob})
    r.commit("accepted on lib/a.py at its commit")
    return r, goal, met


def assessed(r, L):
    """(drift verdict, gate reliance, status's reliance counts, assess CLI reliance) of lineage L at r's head."""
    d, rel = gated(r, L)
    out = io.StringIO()
    with contextlib.chdir(r.root):
        st = CLI.status(CLI._parser().parse_args(["status", "--store", ".warrant"]))
        with contextlib.redirect_stdout(out):
            CLI.main(["assess", "--store", ".warrant"])
    return d.get("verdict"), rel, st["reliance"], json.loads(out.getvalue())["lineages"][L]["reliance"]


def pinned_cases():
    r, L, met = pinned_by_lead()
    before = assessed(r, L)
    (r.root / "lib" / "a.py").write_text("A = 2\n")
    r.commit("the file changes")
    after = assessed(r, L)
    check("DR30 any signed acceptance naming files at a commit that the version's guard counts pins the version, whatever "
          "its schema, with no .warrant/claims.json: a lead's acceptance of a goal on a file reads ELIGIBLE while the file "
          "holds its bytes and STALE once it changes, in drift, status and assess alike (the analysis session, 2026-11-13: "
          "STALE needed claims.json and the claims checker's name, and `assess` printed ELIGIBLE where status said STALE)",
          not (r.dot / "claims.json").exists() and before[:2] == ("UNCHANGED", "ELIGIBLE") and before[3] == "ELIGIBLE"
          and after[:2] == ("CHANGED", D.STALE) and after[2].get(D.STALE) == 1 and after[3] == D.STALE, (before, after))
    rules = (r.dot / "v3.json").read_bytes()
    (r.root / "state").mkdir()
    r.dot.rename(r.root / "state" / ".warrant")
    r.dot.symlink_to("state/.warrant", target_is_directory=True)
    r.commit("the store lies elsewhere")
    said = [cli(r.root, *x)[0] for x in (("status",), ("status", "--store", ".warrant"), ("assess",), ("show", L), ("fmt", "--store", ".warrant"), ("end", KEYS["bob"].public))]
    r.dot.unlink()
    r.dot.symlink_to("../kept", target_is_directory=True)
    (r.root / "state" / ".warrant").rename(r.home / "kept")
    said += [cli(r.home, "fmt", "--store", str(r.dot.relative_to(r.home)))[0]]
    try:                                             # whoever opens the store by its name, not through `dot_of`: ownstore, commons, the waker
        said += [len(Store(r.dot).lines())]
    except Refused:
        said += [2]
    alone = r.home / "kept" / "blobs" / ("0" * 64)
    alone.symlink_to(r.root / "lib")
    said += [cli(r.home, "status", "--store", "kept")[0]]
    from world import linked_stores
    from warrant import gate as GT
    from warrant import snapshot as SN
    from warrant.repo import Failed
    from warrant import sources as SRC
    lr, seen = Repo(git_init=True), {}
    doc = {"warrant": "sources/1", "sources": [{"name": "far", "actors": ["alice"], "ref": "refs/heads/stores/far"}]}

    def readers(commit):
        """What each reader of a commit answers: (the gate names a problem, a source gives records, the snapshot of a witness is made)."""
        git(lr.root, "update-ref", "refs/heads/stores/far", commit)
        snap, rows = SRC.with_sources(lr.root, Snapshot([], {}), doc)
        try:
            SN.at_commit(lr.root, commit)
            made = True
        except Failed:
            made = False
        try:
            flagged = bool(GT.store_at(lr.root, commit)[1])
        except GT.Refused:
            flagged = True
        return flagged, len(snap.lines) > 0 or not SRC.unread(rows), made
    for where in linked_stores(lr):
        try:
            Store(lr.dot)
            opened = True
        except Refused:
            opened = False
        seen[where] = (opened, *readers(lr.commit(str(where))))
    whole = (Store(lr.dot).lines() != [], *readers(lr.commit("no link")))
    check("LNK2 a store with a link in it, wherever, is refused in a commit as it is in the folder: by the gate, by who joins a source and by a "
          "witness's snapshot (Codex on #906)", len(seen) == 16 and set(seen.values()) == {(False, True, False, False)} and whole == (True, False, True, True), (seen, whole))
    from warrant import claims as CL
    from warrant import differential as DF
    from warrant import public_anchor as PA
    from warrant import review as RV
    from warrant import roadmap as RM
    from unittest import mock
    from warrant import merkle as MK
    from warrant.repo import Repo as Reader
    br = Repo(git_init=True)
    r_ids = {}

    def grow(word, link=False):
        """The next commit: one record more, with a link beside the shelves of the store or with none."""
        r_ids[word] = br.entity("alice", "obligation@1", {"state": "open", "statement": word, "serves": []})
        (br.dot / "archive").mkdir(exist_ok=True)
        if link:
            (br.dot / "archive" / "current").symlink_to("../records.jsonl")
        root, commit = MK.roots(Snapshot((br.dot / "records.jsonl").read_bytes().splitlines(True), {}))["records"], br.commit(word)
        (br.dot / "archive" / "current").unlink(missing_ok=True)
        return root, commit

    def answer(fn):
        try:
            return fn()
        except (Failed, DF.Unmade, Refused, GT.Refused) as e:
            return "a link; " in str(e) or " is a link" in str(e) or repr(e)
    (r0, c0), (r1, c1), (r2, c2) = grow("whole"), grow("linked", link=True), grow("whole again")
    fake = {"lineages": {"o": {"schema": "obligation@1", "leaf": "o", "versions": ["o"]}},
            "_recs": {"o": {"body": {"state": "open"}}, "h": {"body": {"serves": ["o"]}}}}
    reader, asked = Reader(br.root), {}
    for name, c in (("whole", c0), ("linked", c1)):
        asked[name] = [answer(fn) for fn in (lambda: CL.verify(reader, c), lambda: RV.verify(reader, c), lambda: len(RV.range_snapshots(br.root, f"{c}..{c2}")),
                                           lambda: len(DF.rewritten(br.root, c)["records"]))]
    brought = [RM.filed_in(br.root, fake, {"h": (1, c)})["h"] for c in (c0, c1, c2)]
    check("LNK5 a commit whose store has a link in it is no baseline: claims verify, review verify, a range and the differential refuse it by name, "
          "and what a merge brought is not counted from it or against it (Codex 90ed3ad6 on #906)",
          asked == {"whole": [0, 0, 4, 0], "linked": [True] * 4} and brought == [{r_ids["whole"]}, set(), set()], (asked, brought))
    (br.dot / "blobs").mkdir(exist_ok=True)
    (br.dot / "blobs" / ("0" * 64)).write_bytes(b"other bytes")
    spoiled = br.commit("a blob under another's name")
    (br.dot / "blobs" / ("0" * 64)).unlink()
    try:
        baseline = RV.verify(reader, spoiled)
    except Failed as e:
        baseline = e.code
    check("LNK11 nor is one whose store has a problem of another kind, for review verify", baseline == "STORE", baseline)
    found = PA.stamped(br.root, {r0: None, r1: None, r2: None})
    link = br.dot / "archive" / "current"
    br.entity("alice", "obligation@1", {"state": "open", "statement": "first beside a link", "serves": []})
    link.symlink_to("../records.jsonl")
    br.commit("the records come beside a link")
    link.unlink()
    clean = br.commit("the link alone goes")
    root = MK.roots(SN.at_commit(br.root, clean))["records"]
    grow("and the store grows")
    mended = {k: v[0] for k, v in PA.stamped(br.root, {root: None}).items()}
    check("LNK12 the commit that takes the link out, and changes no record, holds the root of what can be read from then on (Codex e0a7a8e0 on #906)",
          mended == {root: clean}, (mended, clean))
    # what was opened before the link came: each reading and each write asks again
    kept, line = br.store, br.store.lines()[0]
    before = {p: p.read_bytes() for p in sorted(br.dot.rglob("*")) if p.is_file()}

    def under_lock():
        with kept.locked():
            return "locked"
    calls = {"lines": kept.lines, "snapshot": kept.snapshot, "put_blob": lambda: kept.put_blob(b"after the link"), "locked": under_lock,
             "add_lines": lambda: kept.add_lines([line]), "write_lines": lambda: kept.write_lines([line]), "init": kept.init, "config": reader.config, "sources.json": lambda: SRC.config_doc(br.root),
             "read": reader.read}
    link.symlink_to("../records.jsonl")
    shut = {name: answer(fn) for name, fn in calls.items()}
    link.unlink()
    after = {p: p.read_bytes() for p in sorted(br.dot.rglob("*")) if p.is_file()}
    check("LNK14 a store opened before a link came into it is refused at its next reading or write, and is read again once the link is out (Codex 61d20cbc on #906)",
          set(map(str, shut.values())) == {"True"} and after == before and all(answer(calls[n]) not in (True,) for n in ("lines", "snapshot", "locked", "config")), shut)
    # the stores of one writer, made where they are not: refused before a byte of theirs is written, the second time as the first
    from warrant import bridge as BRG
    from warrant import receipt as RCT
    from warrant_agent import commons as ACM
    given = br.home / "given"
    given.mkdir()
    for name, doc in (("event", {"action": "opened"}), ("merge", {}), ("pull", {}), ("commit", {})):
        (given / name).write_text(json.dumps(doc))
    makers = {"commons": lambda at: ACM.main(["--store", str(at), "init"]),
              "bridge": lambda at: BRG.main(["file", "--event", str(given / "event"), "--store", str(at)]),
              "receipt": lambda at: RCT.main(["file", *(x for n in ("merge", "pull", "commit") for x in ("--" + n, str(given / n))), "--repository", "a/b", "--store", str(at)])}
    made = {}
    with mock.patch.dict(os.environ, {BRG.SEED_ENV: "0b" * 32, RCT.SEED_ENV: "0b" * 32}), mock.patch.object(BRG, "voice", lambda e: ("challenge", {"github": {"repository": "a/b", "issue": 1}, "target": "ab" * 32, "stance": "x"})), \
            mock.patch.object(RCT, "body_of", lambda *a: {"target": "ab" * 32, "merge": "1" * 40, "how": "solo"}), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        def code(make, at):
            try:
                return make(at)
            except (Refused, GT.Refused) as e:                 # a command answers in words, never with its store's own exception
                return repr(e)[:40]
        for name, make in makers.items():
            at = br.home / name
            shelf = at / ".warrant" / "archive"
            shelf.mkdir(parents=True)
            (shelf / "current").symlink_to("first")
            codes = [code(make, at), code(make, at)]
            wrote = sorted(p.name for p in (at / ".warrant").iterdir())
            (shelf / "current").unlink()
            made[name] = codes, wrote, code(make, at), (at / ".warrant" / "records.jsonl").is_file()
    check("LNK15 who keeps a store of its own makes none where a link is: refused each time, nothing written, and made once the link is out (Codex 7cff5c73 on #906)",
          made == {n: ([c, c], ["archive"], 0, True) for n, c in (("commons", 1), ("bridge", 2), ("receipt", 2))}, made)
    check("LNK6 nor does a stamped root found in such a commit alone stand for a store (Codex dce0247c on #906)",
          {k: v[0] for k, v in found.items()} == {r0: c0, r2: c2}, (found.keys(), c0, c1, c2))
    fetched = {}
    for name, c in (("whole", c0), ("linked", c1)):
        with mock.patch.object(SN, "git", wraps=SN.git) as shows, mock.patch.object(GT, "objects", wraps=GT.objects) as loads:
            answer(lambda: SN.at_commit(br.root, c)), answer(lambda: GT.store_at(br.root, c))
        fetched[name] = shows.called, loads.called
    check("LNK7 and nothing of its files is fetched before the refusal (Codex 41a9b22f on #906)", fetched == {"whole": (True, True), "linked": (False, False)}, fetched)
    check("LNK1 a checkout whose `.warrant` is a link, and a store alone with a link in it, is refused by every command that reads or writes its store: what "
          "HEAD holds of it could not be compared (Codex on #906)", said == [2] * 9 and (r.dot / "v3.json").read_bytes() == rules, said)
    r2 = Repo(roles=dict(ROLES, migrator=["carol"]), git_init=True)
    (r2.root / "lib").mkdir()
    (r2.root / "lib" / "a.py").write_text("A = 1\n")
    x = r2.commit("the file")
    L2 = r2.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "a question"})
    met2 = r2.entity("alice", "goal@1", {"state": "met", "key": "G1", "text": "a question", "established": ["held"]}, lineage=L2)
    r2.attest("bob", met2)                                                # counted, naming no files: not pinned
    rec = R.record("attest", "eve", r2.t + 1, {"verdict": "accept", "target": met2, "commit": x,
                                               "files": {"lib/a.py": "1" * 40}}, refs=[met2])
    r2.store.append(rec, K.Key.from_seed_hex("ab" * 32), r2.trust)        # other bytes, under a key not trusted
    vouched = R.record("attest", "bob", r2.t + 2, {"verdict": "accept", "target": met2, "commit": x,
                                                   "files": {"lib/a.py": "2" * 40}}, refs=[met2])
    vid, line = R.line(vouched, None)                                     # other bytes, unsigned, vouched by a migration
    with open(r2.dot / "records.jsonl", "ab") as f:
        f.write(line)
    m = r2.blob(JCS.canon({"map": [[vid, ["11" * 32], []]]}))
    r2.put("carol", "attest", {"target": m, "verdict": "migrated"}, R.MIGRATION, refs=[m])
    r2.commit("an unpinned acceptance, an untrusted pinned attest, a migrated one")
    d2, rel2 = gated(r2, L2)
    basis2 = RP.Repo(r2.root).report()["_basis"].get(vid)
    check("DR31 only a signed acceptance that names files pins: one naming other bytes under a key the receiver does not "
          "trust, or carried unsigned by a migration (MIGRATED, as claims.acceptances reads only SIGNED), lowers nothing, "
          "and an acceptance naming no files leaves no drift answer",
          basis2 == "MIGRATED" and d2 == {} and rel2 == "ELIGIBLE", (basis2, d2, rel2))
    r3, L3, met3 = pinned_by_lead()
    (r3.root / "lib" / "a.py").write_text("A = 2\n")
    c2 = r3.commit("the file changes")
    stale3 = assessed(r3, L3)
    r3.attest("eve", met3, commit=c2, files={"lib/a.py": git(r3.root, "rev-parse", f"{c2}:lib/a.py")})   # trusted, no role
    r3.commit("an acceptance of the new bytes by an actor whose word does not count here")
    after3 = assessed(r3, L3)
    r4 = Repo(git_init=True)
    (r4.root / "lib").mkdir()
    (r4.root / "lib" / "a.py").write_text("A = 1\n")
    x4 = r4.commit("the file")
    L4 = r4.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "a question"})
    met4 = r4.entity("alice", "goal@1", {"state": "met", "key": "G1", "text": "a question", "established": ["held"]}, lineage=L4)
    r4.attest("bob", met4)
    r4.attest("eve", met4, commit=x4, files={"lib/a.py": "3" * 40})                                      # other bytes, no role
    r4.commit("a counted acceptance naming no files, and a word with no role naming other bytes")
    d4, rel4 = gated(r4, L4)
    check("DR32 an acceptance the version's guard does not count pins nothing: eve, trusted with no role, accepting the "
          "changed bytes leaves the stale lineage STALE in drift, status and assess; naming other bytes on a lineage no "
          "counted acceptance pins, she gives it no drift answer and it stays ELIGIBLE (the analysis session on #386, "
          "08b2276f)", stale3[:2] == ("CHANGED", D.STALE) and after3[:2] == ("CHANGED", D.STALE)
          and after3[2].get(D.STALE) == 1 and after3[3] == D.STALE and d4 == {} and rel4 == "ELIGIBLE",
          (stale3, after3, d4, rel4))


def quorum_pin_cases():
    """A guard of two, each acceptance on a file of its own, and one file changes (Codex 4eecd99e)."""
    both = dict(ROLES, **{"roadmap/acceptor": ["bob", "carol", "dave"]})

    def closed(quorum, **pins):
        """A goal met under a guard of `quorum`; each actor accepts it on the file named, or on none."""
        r = Repo(roles=both, git_init=True)
        for p in ("a.txt", "b.txt"):
            (r.root / p).write_text("old\n")
        x = r.commit("two files")
        L = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "a question"})
        met = r.entity("alice", "goal@1", {"state": "met", "key": "G1", "text": "a question", "established": ["held"]}, lineage=L,
                       guard={"roles": ["roadmap/acceptor"], "quorum": quorum, "match": {"verdict": "accept"}, "requires": []})
        for actor, p in pins.items():
            r.attest(actor, met, **({"commit": x, "files": {p: git(r.root, "rev-parse", f"{x}:{p}")}} if p else {}))
        r.commit("accepted")
        return r, L, met

    def change(r, p):
        (r.root / p).write_text("changed\n")
        return r.commit(f"{p} changes")

    r, L, met = closed(2, bob="a.txt", carol="b.txt")
    before = assessed(r, L)
    x = change(r, "b.txt")
    after, (d, _) = assessed(r, L), gated(r, L)
    from warrant import envelope as EN
    rep = RP.Repo(r.root).report()
    D.gate(rep, r.root)
    card = EN.envelope_of(rep, met, root=r.root)["drift"]
    asked = {a: [y["version"] for y in D.again(rep, a)] for a in ("alice", "bob", "carol", "dave")}
    check("DR64 of two whose acceptances a guard needs, only the one whose file changed is asked to read again; the other's word holds",
          asked == {"alice": [], "bob": [], "carol": [met], "dave": []}, asked)
    r1, L1, met1 = closed(1, bob="a.txt", carol="b.txt")
    change(r1, "b.txt")
    rep1 = RP.Repo(r1.root).report()
    D.gate(rep1, r1.root)
    check("DR66 nobody is asked to read again what still stands: one acceptance is enough and the other's file did not change", rep1["lineages"][L1]["reliance"] == "ELIGIBLE"
          and [D.again(rep1, a) for a in ("bob", "carol")] == [[], []] and met1, (rep1["lineages"][L1], D.again(rep1, "carol")))
    printed = json.loads(subprocess.run([sys.executable, "-P", "-m", "warrant", "assess"], cwd=r.root, env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True, text=True).stdout)
    check("DR65 `warrant assess` prints no note that only its own process reads", printed["lineages"] and not [k for k in printed if k.startswith("_")], sorted(printed))
    r.attest("carol", met, commit=x, files={"b.txt": git(r.root, "rev-parse", f"{x}:b.txt")})
    r.commit("carol accepts the new bytes")
    again = assessed(r, L)
    check("DR50 a guard of two whose acceptances name a file each: once one file changes the lineage reads STALE in drift, "
          "status and assess, the answer and the card name that file, not the one still fresh, and it is ELIGIBLE again when "
          "the second actor accepts the new bytes (Codex 4eecd99e: the freshest acceptance alone was read)",
          before[:2] == again[:2] == ("UNCHANGED", "ELIGIBLE") and after[:2] == ("CHANGED", D.STALE) and after[3] == D.STALE
          and [f["path"] for f in d["files"]] == ["b.txt"] and card["changed_files"] == ["b.txt"] and card["status"] == "CHANGED",
          (before, after, d, card, again))
    got = {}
    for name, quorum, pins in (("a third fills the place", 2, {"bob": "a.txt", "carol": "b.txt", "dave": "a.txt"}),
                               ("one who pinned nothing fills it", 2, {"bob": "a.txt", "carol": "b.txt", "dave": None}),
                               ("one is enough", 1, {"bob": "a.txt", "carol": "b.txt"}),
                               ("three are asked for", 3, {"bob": "a.txt", "carol": "b.txt", "dave": None}),
                               ("no pin is fresh", 1, {"bob": "b.txt", "carol": "b.txt"}),
                               ("one who pinned nothing is enough", 1, {"carol": "b.txt", "dave": None})):
        r, L, _ = closed(quorum, **pins)
        change(r, "b.txt")
        got[name] = assessed(r, L)[:2]
    fresh, stale = ("UNCHANGED", "ELIGIBLE"), ("CHANGED", D.STALE)
    check("DR51 a stale acceptance lowers a lineage only where its guard needs it: a third acceptor, or one who pinned "
          "nothing, fills the place and the lineage stays ELIGIBLE, as it does where one is enough; not where all three are "
          "asked for, nor where every one pinned and none is fresh; and one who pinned nothing is enough alone (Codex 3e1efe67), no "
          "drift to tell", got == {
              "a third fills the place": fresh, "one who pinned nothing fills it": fresh, "one is enough": fresh,
              "three are asked for": stale, "no pin is fresh": stale, "one who pinned nothing is enough": (None, "ELIGIBLE")}, got)
    r, L = outside_checker_repo()
    before = gated(r, L)
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    r.commit("the mutated file changes")
    d, rel = gated(r, L)
    check("DR52 a claim accepted by a verifier who named no files, with the claims checker outside its guard: the checker's "
          "acceptance still has to hold, so the claim reads STALE once its file changes, as `warrant_verify` reads it (VP8)",
          (before[0].get("verdict"), before[1]) == ("UNCHANGED", "ELIGIBLE") and (d.get("verdict"), rel) == ("CHANGED", D.STALE), (before, d, rel))


def drift_cases():
    from warrant_agent import api
    from warrant_agent.config import Config
    def agent(r):
        return Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(r.root), "operations": ["context", "graph"]}}})
    r, L = drift_repo()
    rep = RP.Repo(r.root).report()
    pin = P.resolve_files(next(x["body"].get("files") for x in rep["_recs"].values() if x["kind"] == "attest" and x["actor"] == CL.CHECKER), rep.get("_blobs"))
    (r.root / "README").write_text("unrelated\n")
    r.commit("an unrelated file")
    d0, rel0 = gated(r, L)
    home = {"repositories": {"r": {"path": str(r.root)}}}
    lens0 = A.answer(A.home_readings(home), {"query": "stores"})["lens"]
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    x = r.commit("the mutated file changes")
    d1, rel1 = gated(r, L)
    far = tuple((x.verdict(L) or {}).get("reliance") if x.view else None for x in (A.home_readings(home)[0], api._reading(agent(r).workspaces["w"])))
    lens1 = A.answer(A.home_readings(home), {"query": "stores"})["lens"]
    ctx = api.call(agent(r), "context", {"workspace": "w", "targets": [L]})
    seen = ctx.get("ok", {}).get("targets", {}).get(L, {}).get("lineage", {}).get("reliance")
    ctx_drift = ctx.get("ok", {}).get("targets", {}).get(L, {}).get("drift")
    text = D.lines({L: d1})
    shown = CL.view(RP.Repo(r.root).report(), r.root)
    CL.replay(RP.Repo(r.root), CHECKER_KEY)
    r.commit("accepted again")
    d2, rel2 = gated(r, L)
    check("DR1 a claim whose accepted mutant or witness files are other bytes at HEAD is STALE, not ELIGIBLE, in the drift answer, "
          "in claims view and in the agent's context, until the claims checker accepts it again (G14 obligation 055751e2); the "
          "acceptance names the files it ran on", set(pin or {}) == {"lib/code.py", "tests/q_test.py"}
          and d0.get("verdict") == "UNCHANGED" and rel0 == "ELIGIBLE" and d1.get("verdict") == "CHANGED" and rel1 == D.STALE
          and seen == D.STALE and ctx_drift == "CHANGED" and f"; {D.STALE}; leaf `{rep['lineages'][L]['leaf'] or L}`)" in shown and d2.get("verdict") == "UNCHANGED" and rel2 == "ELIGIBLE",
          (pin, d0, rel0, d1, rel1, seen, d2, rel2))
    check("DR16 `across` reads a stale claim STALE as context does, through Home and through the agent, and its lens binds the "
          "tree it read: the same store answers differently at two heads", far == (D.STALE, D.STALE) and lens0 != lens1, (far, lens0, lens1))
    check("DR2 the drift answer leads with the verdict on the bytes and names the first commit after the accepted one that "
          "changed the file (obligation a476855f)",
          text.startswith("CHANGED ") and {"verdict": "CHANGED", "path": "lib/code.py", "detail": f"since {x[:12]}"} in d1.get("files", [])
          and "lib/code.py" in text.splitlines()[1] and "STALE" in text.splitlines()[0], (text, d1))
    r, L = drift_repo()
    words = lambda: [i for i, x in RP.Repo(r.root).report()["_recs"].items() if x["kind"] == "attest" and x["actor"] == CL.CHECKER]   # noqa: E731
    for n in range(2, 40):                       # until the last word is not the least id, which the order of ids would show
        (r.root / "lib" / "code.py").write_text(f"X = {n}\n")
        accepted, had = r.commit(f"the mutated file changes, {n}"), set(words())
        with mock.patch("time.time", return_value=time.time() + 100 * n):
            CL.replay(RP.Repo(r.root), CHECKER_KEY)
        r.commit("accepted again")
        if min(words()) in had:
            break
    (r.root / "lib" / "code.py").write_text("X = 'last'\n")
    last = r.commit("and once more")
    d, _ = gated(r, L)
    check("DR90 of several stale acceptances the answer names the last, and what changed since it",
          d.get("commit") == accepted and [f["detail"] for f in d["files"] if f["path"] == "lib/code.py"] == [f"since {last[:12]}"], (d, accepted, last))
    r = Repo(git_init=True)
    works, words = [r.entity("alice", "obligation@1", {"state": "done", "statement": f"w{n}", "serves": []}) for n in range(8)], {}
    then = r.t + 1
    for x in ("one", "two"):
        (r.root / "lib").write_text(x)
        accepted = r.commit(x)
        for v in works:                                  # both of a version's acceptances in one second
            words.setdefault(v, []).append(r.put("bob", "attest", {"target": v, "verdict": "accept", "commit": accepted, "files": {"lib": P.blobs(r.root, accepted)["lib"]}}, refs=[v], at=then))
    (r.root / "lib").write_text("three")
    last = r.commit("three")
    ds = D.drift(RP.Repo(r.root).report(), r.root)
    check("DR91 of an actor's two stale acceptances in one second the answer names the later on its own chain, and what changed since it",
          {(ds[v]["commit"], ds[v]["files"][0]["detail"]) for v in works} == {(accepted, f"since {last[:12]}")} and {a < b for a, b in words.values()} == {True, False}, ds)
    r, L = drift_repo()
    git(r.root, "mv", "lib/code.py", "lib/moved.py")
    (r.root / "tests" / "mutants.py").write_text(HARNESS.replace("warrant/engine.py", "lib/moved.py"))
    r.commit("the mutated file moves, its bytes unchanged")
    d, rel = gated(r, L)
    text = D.lines({L: d})
    check("DR3 a file moved with its bytes unchanged reads as unchanged, at its new path, and the claim stays ELIGIBLE",
          d.get("verdict") == "UNCHANGED" and rel == "ELIGIBLE" and text.startswith("unchanged ")
          and {"verdict": "MOVED", "path": "lib/code.py", "detail": "now at lib/moved.py"} in d.get("files", [])
          and "unchanged, moved: now at lib/moved.py (was lib/code.py)" in text, (d, rel, text))
    r, L = drift_repo()
    os.chmod(r.root / "lib" / "code.py", 0o755)
    r.commit("the accepted file's mode changes, its bytes do not")
    mid, mid_rel = gated(r, L)
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    edit = r.commit("the accepted file's bytes change")
    (r.root / "lib" / "code.py").write_text("X = 3\n")
    r.commit("and change again")
    d, rel = gated(r, L)
    check("DR26 a commit that changes only a file's mode changes no bytes: CHANGED names the first commit that changed them "
          "(Codex finding e895d8cad992)", mid.get("verdict") == "UNCHANGED" and mid_rel == "ELIGIBLE" and rel == D.STALE
          and {"verdict": "CHANGED", "path": "lib/code.py", "detail": f"since {edit[:12]}"} in d.get("files", []), (mid, d))
    seen = {}
    r, L = drift_repo()
    (r.root / "lib" / "code.py").unlink()
    r.commit("the accepted file is deleted")
    seen["deleted"] = gated(r, L)[0].get("verdict")
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    r.commit("restored with the same bytes")
    seen["restored"] = gated(r, L)[0].get("verdict")
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    edit = r.commit("its bytes change")
    seen["edited"] = next((f["detail"] for f in gated(r, L)[0].get("files", []) if f["path"] == "lib/code.py"), None)
    r, L = drift_repo()
    git(r.root, "mv", "lib/code.py", "lib/moved.py")
    r.commit("the accepted file moves, its bytes unchanged")
    seen["moved"] = gated(r, L)[0].get("verdict")
    (r.root / "lib" / "moved.py").write_text("X = 2\n")
    gone = r.commit("its bytes change at the new path")
    seen["gone"] = next((f["detail"] for f in gated(r, L)[0].get("files", []) if f["path"] == "lib/code.py"), None)
    check("DR27 CHANGED and GONE name the commit since which the file has read other bytes: not one before a commit at which "
          "it read unchanged again (deleted then restored, or moved with its bytes)",
          seen == {"deleted": "CHANGED", "restored": "UNCHANGED", "edited": f"since {edit[:12]}", "moved": "UNCHANGED",
                   "gone": f"not at HEAD, since {gone[:12]}"}, seen)
    r = checker_repo()
    (r.root / "lib").mkdir()
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    (r.root / "tests" / "mutants.py").write_text(HARNESS.replace("warrant/engine.py", "lib/code.py"))
    L = claim(r)
    base = r.commit("a claim")
    plain = {"target": L, "verdict": "accept", "commit": base, "tree": git(r.root, "rev-parse", f"{base}^{{tree}}"), **RP.identity(r.root),
             "witnesses": ["q_test:Q1"], "mutants": ["Z1"]}
    put_as(r, CL.CHECKER, plain, [L])
    r.commit("an acceptance naming no files")
    d, rel = gated(r, L)
    again = CL.replay(RP.Repo(r.root), CHECKER_KEY)
    r.commit("accepted again")
    d2, rel2 = gated(r, L)
    bare = Repo()
    check("DR4 an acceptance naming no files compares nothing: UNKNOWN, the claim is not ELIGIBLE, and the checker accepts it again "
          "though its tree is unchanged; a store with no pinned acceptance has no drift answer",
          d.get("verdict") == "UNKNOWN" and rel == D.STALE and len(again) == 1 and d2.get("verdict") == "UNCHANGED" and rel2 == "ELIGIBLE"
          and D.drift(RP.Repo(bare.root).report(), bare.root) == {}, (d, rel, again, d2, rel2))
    def accepted_with(**named):
        """(drift answer, reliance) of a fresh claim whose one acceptance names these members."""
        r = checker_repo()
        (r.root / "lib").mkdir()
        (r.root / "lib" / "code.py").write_text("X = 1\\n")
        (r.root / "tests" / "mutants.py").write_text(HARNESS.replace("warrant/engine.py", "lib/code.py"))
        L = claim(r)
        base = r.commit("a claim")
        put_as(r, CL.CHECKER, {"target": L, "verdict": "accept", "commit": base, "tree": git(r.root, "rev-parse", f"{base}^{{tree}}"),
                               **RP.identity(r.root), "witnesses": ["q_test:Q1"], "mutants": ["Z1"],
                               "closure": CL.CLOSURE, **named}, [L])          # named by the rule: the read reaches pins
        (r.root / "lib" / "code.py").write_text("X = 2\\n")
        r.commit("an acceptance, and the file changes")
        return (r, L, *gated(r, L))
    _, _, empty, empty_rel = accepted_with(files={})
    check("DR8 an acceptance naming an empty list of files is UNKNOWN, not vacuously fresh", empty.get("verdict") == "UNKNOWN"
          and empty_rel == D.STALE, (empty, empty_rel))
    def crashless(files):                # the case is that the read does not crash: a crash is its FAIL, not the file's end
        try:
            return accepted_with(files=files)[2:]
        except Exception as e:           # noqa: BLE001
            return {"crashed": repr(e)}, None
    shaped, shaped_rel = crashless("lib/code.py")
    listed, listed_rel = crashless({"lib/code.py": ["not a blob"]})
    check("DR9 an acceptance whose files are not {path: blob} is UNKNOWN: the read does not crash on a record",
          shaped.get("verdict") == "UNKNOWN" and shaped_rel == D.STALE and listed.get("verdict") == "UNKNOWN" and listed_rel == D.STALE,
          (shaped, listed))
    r, L = drift_repo()
    out = r.home / "written-by-git"
    (r.root / "lib" / "code.py").write_text("X = 3\\n")
    r.commit("the file changes")
    put_as(r, CL.CHECKER, {"target": L, "verdict": "accept", "commit": f"--output={out}", "witnesses": ["q_test:Q1"], "mutants": ["Z1"],
                           "files": {"lib/code.py": "0" * 40}, "closure": CL.CLOSURE}, [L])
    r.commit("an acceptance whose commit is an option")
    d, rel = gated(r, L)
    from warrant import pins as PN
    asked = PN.first_change(r.root, f"--output={out}", "lib/code.py", "0" * 40)   # whichever acceptance drift reads
    check("DR10 a commit named by a record reaches Git only as a commit id: one shaped as an option writes nothing",
          not list(r.home.glob("written-by-git*")) and rel == D.STALE and asked is None, (d, rel, asked))
    r = checker_repo()
    (r.root / "lib").mkdir()
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    (r.root / "tests" / "mutants.py").write_text(HARNESS.replace("warrant/engine.py", "lib/code.py"))
    (r.root / "tests" / "q_test.py").rename(r.root / "tests" / "witness_body.py")
    (r.root / "tests" / "q_test.py").symlink_to("witness_body.py")
    L = claim(r)
    r.commit("a witness reached through an internal link")
    CL.replay(RP.Repo(r.root), CHECKER_KEY)
    r.commit("its acceptance")
    before, rel_before = gated(r, L)
    (r.root / "tests" / "witness_body.py").write_text(TEST.replace("Q2 another", "Q2 changed"))
    r.commit("the file the link ends at changes, the link does not")
    after, rel_after = gated(r, L)
    check("DR11 an acceptance names the file a symlink witness ends at, not only the link: changing it is STALE (Codex finding "
          "f4729a41b788 on #266)", before.get("verdict") == "UNCHANGED" and rel_before == "ELIGIBLE" and after.get("verdict") == "CHANGED"
          and rel_after == D.STALE and {"verdict": "CHANGED", "path": "tests/witness_body.py"}.items() <= next(
              (f for f in after.get("files", []) if f["path"] == "tests/witness_body.py"), {}).items(), (before, after, rel_after))
    r = checker_repo()
    (r.root / "real").mkdir()
    (r.root / "real" / "code.py").write_text("X = 1\n")
    (r.root / "lib").symlink_to("real")
    (r.root / "tests" / "mutants.py").write_text(HARNESS.replace("warrant/engine.py", "lib/code.py"))
    claim(r)
    r.commit("a mutated file reached through a linked directory")
    named = CL.replay(RP.Repo(r.root), CHECKER_KEY)
    check("DR12 a file reached through a linked directory cannot be named, so the checker accepts nothing on it", named == [], named)
    r, L = drift_repo()
    cfg = agent(r)
    req = {"workspace": "w", "op": "around", "target": L}
    g0 = api.call(cfg, "graph", req)["ok"]
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    r.commit("only the head's source changes, the store stays the same")
    g1 = api.call(cfg, "graph", req)["ok"]
    c1 = api.call(cfg, "context", {"workspace": "w", "targets": [L]})["ok"]
    check("DR13 a graph answer's identity binds the checkout that decided STALE: same root, another lens; context names the checkout "
          "too (Codex finding ccc4e8145ed2 on #266)", g0["data"]["node"]["lineage"]["reliance"] == "ELIGIBLE"
          and g1["data"]["node"]["lineage"]["reliance"] == D.STALE and g0["root"] == g1["root"] and g0["lens"] != g1["lens"]
          and c1.get("checkout", {}).get("tree") == git(r.root, "rev-parse", "HEAD^{tree}"), (g0["lens"], g1["lens"], c1.get("checkout")))
    r, L = drift_repo()
    held_bytes = (r.root / "lib" / "code.py").read_text()
    (r.root / "lib" / "code.py").unlink()
    (r.root / "lib" / "code.py").symlink_to(held_bytes)
    (r.root / "lib" / held_bytes).write_text("X = 999\n")
    r.commit("an accepted file becomes a link with the same blob id, reading other bytes")
    same, same_rel = gated(r, L)
    check("DR14 a regular file turned into a symlink with the same blob id is not unchanged (Codex finding ea6300ecf5d5 on #266)",
          same.get("verdict") == "CHANGED" and same_rel == D.STALE, (same, same_rel))
    def named_as(path):
        """(acceptances, drift verdict after lib/code.py changes) of a harness naming the mutated file as `path`."""
        r = checker_repo()
        (r.root / "lib").mkdir()
        (r.root / "lib" / "code.py").write_text("X = 1\n")
        (r.root / "tests" / "mutants.py").write_text(HARNESS.replace("warrant/engine.py", path))
        L = claim(r)
        r.commit("a claim")
        filed = CL.replay(RP.Repo(r.root), CHECKER_KEY)
        r.commit("its acceptance, if any")
        (r.root / "lib" / "code.py").write_text("X = 2\n")
        r.commit("the mutated file changes")
        return len(filed), gated(r, L)[1]
    dotted, absent = named_as("./lib/code.py"), named_as("lib/no-such-file.py")
    check("DR15 a path is pinned as the tree spells it, and a named file not in the tree makes no acceptance: a partial list is never "
          "signed (Codex finding f328c7477354 on #266)", dotted == (1, D.STALE) and absent[0] == 0, (dotted, absent))
    r, L = drift_repo()
    marker = r.home / "ran-repository-code"
    (r.root / "tests" / "mutants.py").write_text(f"from pathlib import Path\nPath({str(marker)!r}).write_text('x')\nprint('{{}}')\n")
    r.commit("a harness that leaves a mark when it is run")
    api.call(agent(r), "context", {"workspace": "w", "targets": [L]})
    api.call(agent(r), "graph", {"workspace": "w", "op": "around", "target": L})
    d, rel = gated(r, L)
    D.lines({L: d})
    check("DR5 reading context, graph and the drift answer runs no code of the repository's: its mutant harness is not executed "
          "(Codex finding c589d17da0f3 on #266)", not marker.exists() and d.get("verdict") == "UNCHANGED" and rel == "ELIGIBLE", (d, rel))
    r, L = drift_repo()
    (r.root / "lib" / "old.py").write_text("X = 1\n")
    r.commit("a copy of the accepted bytes")
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    r.commit("the accepted file changes")
    _, before = gated(r, L)
    (r.root / "tests" / "mutants.py").write_text(HARNESS.replace("warrant/engine.py", "lib/old.py"))
    r.commit("the harness retargets the mutant to the copy, no acceptance")
    d, after = gated(r, L)
    check("DR6 editing the mutant harness does not refresh an acceptance: the file it ran on still changed (Codex finding "
          "0e7a05e8832c on #266)", before == D.STALE and after == D.STALE and d.get("verdict") == "CHANGED", (before, after, d))
    r, L = drift_repo()
    rp = RP.Repo(r.root)
    base = git(r.root, "rev-parse", "HEAD")
    tree = git(r.root, "rev-parse", "HEAD^{tree}")
    honest = {"target": L, "verdict": "accept", "commit": base, "tree": tree, **RP.identity(r.root), "witnesses": ["q_test:Q1"], "mutants": ["Z1"]}
    true_pin = CL.files_of({"witnesses": ["q_test:Q1"], "mutants": ["Z1"]}, r.root, CL.harness(r.root), CL.blobs(r.root, base))
    put_as(r, CL.CHECKER, dict(honest, files=true_pin), [L])
    r.commit("an acceptance naming what its commit lists")
    kept = refused_code(CL.verify, rp, base)
    new = git(r.root, "rev-parse", "HEAD")
    put_as(r, CL.CHECKER, dict(honest, files={"lib/code.py": "0" * 40}), [L])
    r.commit("an acceptance naming other files")
    why = refused_code(CL.verify, rp, new)
    check("DR7 CI re-executes an acceptance's `files` too: one naming other files than its commit lists for the claim is refused",
          kept is None and why is not None and "names other files" in why, (kept, why))


def review_repo():
    r = Repo()
    (r.root / "tests").mkdir()
    (r.root / "tests" / "world.py").write_text((ROOT / "tests" / "world.py").read_text())
    (r.root / "code.py").write_text("X = 1\n")
    git(r.root, "init", "-q", "-b", "master")
    r.commit("base")
    return r


JAILED = '''diff --git a/tests/bug_test.py b/tests/bug_test.py
new file mode 100644
--- /dev/null
+++ b/tests/bug_test.py
@@ -0,0 +1,2 @@
+import sys
+print("@@LINE@@", file=sys.stderr)
'''
PATCH = '''diff --git a/tests/bug_test.py b/tests/bug_test.py
new file mode 100644
--- /dev/null
+++ b/tests/bug_test.py
@@ -0,0 +1,6 @@
+import sys
+sys.path.insert(0, ".")
+import code
+print(("ok   " if code.X == 1 else "FAIL ") + "F1 X is one")
+print("FAIL F2 always")
+print("ok   F3 always")
'''


SHARED_TEST = '''import helper


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)


check("%s1 a case", helper.ONE == 1)
'''
SHARED_HARNESS = '''import json, sys
M = {"Z1": ["mutated.py", "tests/q_test.py", ["Q1"]], "Y1": ["mutated.py", "tests/p_test.py", ["P1"]],
     "X1": ["other.py", "tests/s_test.py", ["S1"]]}
if "--matrix" not in sys.argv:
    print(json.dumps(M))
else:
    ids = sys.argv[1:sys.argv.index("--matrix")]
    open(sys.argv[sys.argv.index("--matrix") + 1], "w").write(json.dumps({"rows": [{"id": i, "outcome": "KILLED"} for i in ids]}))
'''


def shared_repo():
    """Three claims accepted by the claims checker: two whose witnesses import one helper (tests/helper.py), one whose
    witness imports nothing of the repository (Codex's counterexample on G14, 2026-11-13)."""
    r = checker_repo()
    (r.root / "other.py").write_text("Y = 0\n")
    (r.root / "tests" / "helper.py").write_text("ONE = 1\n")
    (r.root / "tests" / "q_test.py").write_text(SHARED_TEST % "Q")
    (r.root / "tests" / "p_test.py").write_text(SHARED_TEST % "P")
    (r.root / "tests" / "s_test.py").write_text(TEST.replace("Q1", "S1").replace("Q2", "S2"))
    (r.root / "tests" / "mutants.py").write_text(SHARED_HARNESS)
    Ls = {"q": claim(r, id="V3-3-1"), "p": claim(r, id="V3-3-2", witnesses=["p_test:P1"], mutants=["Y1"]),
          "s": claim(r, id="V3-3-3", witnesses=["s_test:S1"], mutants=["X1"])}
    r.commit("three claims")
    CL.replay(RP.Repo(r.root), CHECKER_KEY)
    r.commit("their acceptances")
    return r, Ls


def freshness_cases():
    r, Ls = shared_repo()
    before = {k: gated(r, L) for k, L in Ls.items()}
    (r.root / "tests" / "helper.py").write_text("ONE = 1  # the shared helper changes\n")
    r.commit("the helper both witnesses import changes")
    after = {k: gated(r, L) for k, L in Ls.items()}
    _, out = cli(r.root, "status", "--json")
    counted = json.loads(out or "{}").get("reliance", {})

    def changed(k):
        return [f["path"] for f in after[k][0].get("files", []) if f["verdict"] == "CHANGED"]
    check("CF1 a claim's acceptance names every file its witnesses load, not only its test and mutated files: a change "
          "to a helper two claims' witnesses import makes both STALE, and the claim whose witness does not import it stays "
          "ELIGIBLE (Codex's counterexample on G14, 2026-11-13)",
          [before[k][1] for k in "qps"] == ["ELIGIBLE"] * 3 and [after[k][1] for k in "qps"] == [D.STALE, D.STALE, "ELIGIBLE"]
          and changed("q") == changed("p") == ["tests/helper.py"], (before, after))
    check("CF5 `warrant status` in a checkout counts those claims STALE as G14 reads them, not ELIGIBLE (observed on master "
          "9e183284: status said ELIGIBLE 612 while 96 claims read STALE)", counted.get(D.STALE) == 2, counted)
    rep = RP.Repo(r.root).report()
    leaves = {k: rep["lineages"][L]["leaf"] for k, L in Ls.items()}
    r3 = shutil.copytree(r.root, r.root.parent / (r.root.name + "-retiring"))
    given = R.record("entity", "alice", r.t + 1, dict(rep["_recs"][leaves["q"]]["body"], state="retired", reason="no longer said"), CL.CLAIM,
                     lineage=leaves["q"], guard=CL.schema_guard(rep, "backed"))
    given = RP.Repo(r3).store.append(given, KEYS["alice"], r.trust)
    waits = gated(RP.Repo(r3), Ls["q"])[1]
    RP.Repo(r3).store.append(R.record("attest", CL.CHECKER, r.t + 2, {"target": given, "verdict": "accept", "commit": "ab" * 20},
                                      refs=[given]), CHECKER_KEY, r.trust)
    done = gated(RP.Repo(r3), Ls["q"])[1]
    check("CF7 a retirement nobody accepted yet frees no claim from the freshness gate: the version that stands is the accepted one, "
          "and its files changed, so it reads STALE; the retirement accepted, the gate does not ask (antigravity, on 1645ac41)",
          [waits, done] == [D.STALE, "ELIGIBLE"], (waits, done))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        filed = CL.replay(RP.Repo(r.root), CHECKER_KEY)
    recs = RP.Repo(r.root).report()["_recs"]
    check("CF2 the checker runs again only the claims whose files changed: both claims resting on the helper are accepted "
          "again, the third keeps its acceptance and is not run",
          sorted(recs[i]["body"]["target"] for i in filed) == sorted([leaves["q"], leaves["p"]])
          and "2 of 3 backed claims run" in out.getvalue(), (filed, out.getvalue()))
    r, Ls = shared_repo()
    rep = RP.Repo(r.root).report()
    leaf = rep["lineages"][Ls["q"]]["leaf"]
    body = next(x["body"] for x in rep["_recs"].values() if x["kind"] == "attest" and x["body"].get("target") == leaf)
    r2 = checker_repo()
    for f in ("other.py", "tests/helper.py", "tests/q_test.py", "tests/p_test.py", "tests/s_test.py", "tests/mutants.py"):
        shutil.copy(r.root / f, r2.root / f)
    L2 = claim(r2, id="V3-3-1")
    x = r2.commit("a claim")
    put_as(r2, CL.CHECKER, {**{k: v for k, v in body.items() if k != "closure"},
                            "files": P.resolve_files(body.get("files"), rep.get("_blobs")),
                            "target": L2, "commit": x, "tree": git(r2.root, "rev-parse", f"{x}^{{tree}}")}, [L2])
    r2.commit("an acceptance whose files carry no closure rule")
    d, rel = gated(r2, L2)
    with contextlib.redirect_stdout(io.StringIO()):
        again = CL.replay(RP.Repo(r2.root), CHECKER_KEY)
    check("CF3 an acceptance that does not say its files are the import closure (one signed before the rule) reads "
          "UNKNOWN and its claim STALE, though every file it names is unchanged: it may omit a module its witness ran; "
          "the checker runs that claim again",
          body.get("closure") == CL.CLOSURE and d.get("verdict") == "UNKNOWN" and rel == D.STALE and len(again) == 1,
          (body.get("closure"), d, rel, again))
    r = checker_repo()
    (r.root / ".gitignore").write_text("/build/\n/tests/ignored.py\n")
    (r.root / "tests" / "ignored.py").write_text("ONE = 1\n")
    (r.root / "tests" / "q_test.py").write_text("import ignored\n" + TEST)
    claim(r)
    r.commit("a witness importing a file the tree does not hold")
    with contextlib.redirect_stdout(io.StringIO()):
        named = CL.replay(RP.Repo(r.root), CHECKER_KEY)
    check("CF4 a module a witness imports that the commit does not hold (an ignored file) cannot be named, so the checker "
          "accepts nothing on that witness", named == [], named)


# A witness of another language: a shell script that reads a file as data, as myc's Deno tests read their vectors.
SH_TEST = """# check("R1"
if [ "$(cat lib/data.txt 2>/dev/null)" = one ]; then echo "ok   R1 the data is read"; else echo "FAIL R1"; fi
echo "ok   R2 $(ls | tr '\\n' ' ')"      # check("R2"
"""
# Its harness kills Z1 only in a directory that lists the script's data and not the whole tree, and Z2 anywhere.
SH_HARNESS = """import json, os, subprocess, sys
M = {"Z1": ["lib/data.txt", "tests/r_test.sh", ["R1"]], "Z2": ["mutated.py", "tests/r_test.sh", ["R1"]],
     "Z3": ["lib/data.txt", "tests/q_test.py", ["Q1"]]}
if "--matrix" not in sys.argv:
    print(json.dumps(M))
else:
    ids = sys.argv[1:sys.argv.index("--matrix")]
    listed = subprocess.run(["git", "ls-files"], capture_output=True, text=True).stdout.split()
    whole = "lib/data.txt" in listed and "NOTES.md" not in listed
    open(sys.argv[sys.argv.index("--matrix") + 1], "w").write(
        json.dumps({"rows": [{"id": i, "outcome": "KILLED" if whole or i == "Z2" else "SURVIVED"} for i in ids]}))
"""


def runner_repo(run=("sh", "{}"), files=("tests/*.sh", "lib/*"), **kw):
    """A checker's repository with one claim whose witness is a shell script, run by a declared runner."""
    r = checker_repo()
    (r.root / "lib").mkdir()
    (r.root / "lib" / "data.txt").write_text("one\n")
    (r.root / "NOTES.md").write_text("read by no test\n")
    (r.root / "tests" / "r_test.sh").write_text(SH_TEST)
    (r.root / "tests" / "mutants.py").write_text(SH_HARNESS)
    (r.root / ".warrant" / "claims.json").write_text(json.dumps(dict(
        CLAIMS, witnesses=["tests/*_test.py", "tests/*_test.sh"], runner={"run": list(run), "files": list(files)})))
    L = claim(r, **dict({"witnesses": ["r_test:R1"], "mutants": ["Z1"]}, **kw))
    return r, L, r.commit("a claim with a witness in another language")


def replayed(r):
    """(the acceptances' bodies, what the checker printed) of one replay; none and the reason when it ends by one."""
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            filed = CL.replay(RP.Repo(r.root), CHECKER_KEY)
    except (RP.Failed, OSError, subprocess.CalledProcessError) as e:
        return [], f"{getattr(e, 'code', type(e).__name__)} {e}"
    recs = RP.Repo(r.root).report()["_recs"]
    return [recs[i]["body"] for i in filed], out.getvalue()


def runner_cases():
    """Claims whose witnesses are not Python (a declared runner): what they run on is held by running them alone with it."""
    was = tempfile.tempdir
    if any((p / ".git").exists() for p in Path(tempfile.gettempdir()).resolve().parents):
        tempfile.tempdir = "/tmp"           # NOSONAR S5443: the mutant harness gives a TMPDIR in the checkout, where no such claim runs
    try:
        _runner_cases()
    finally:
        tempfile.tempdir = was


def _runner_cases():
    r, L, base = runner_repo()
    got, said = replayed(r)
    r.commit("its acceptance")
    a = got[0] if got else {}
    names = sorted(P.resolve_files(a.get("files"), RP.Repo(r.root).report().get("_blobs")) or {})
    d, rel = gated(r, L)
    again = replayed(r)
    check("RU1 a claim whose witness is not Python is accepted through the declared runner: the acceptance names the files "
          "the runner lists and the configuration, says they were named by running alone with them, and carries the command "
          "and the program's hash; `claims verify` re-executes it, the gate reads it ELIGIBLE and a second replay runs nothing",
          len(got) == 1 and names == [".warrant/claims.json", "lib/data.txt", "tests/r_test.sh"] and a.get("closure") == CL.ALONE
          and a["runner"]["run"] == ["sh", "{}"] and len(a["runner"]["program"]) == 64
          and CL.verify(RP.Repo(r.root), base) == 1 and rel == "ELIGIBLE" and again[0] == [] and "0 of 1" in again[1],
          (got, said, names, rel, again))
    (r.root / "NOTES.md").write_text("changed\n")
    r.commit("a file no run reads")
    kept = gated(r, L)[1]
    (r.root / "lib" / "data.txt").write_text("one\n\n")
    r.commit("the data the witness reads")
    d, rel = gated(r, L)
    check("RU2 a change to a file the runner lists, data the witness reads and no import names, makes the claim STALE; a "
          "change to a file it does not list does not", kept == "ELIGIBLE" and rel == D.STALE
          and [f["path"] for f in d["files"] if f["verdict"] == "CHANGED"] == ["lib/data.txt"], (kept, rel, d))

    r, L, _ = runner_repo(files=["tests/*.sh"], mutants=["Z1"])
    unnamed = replayed(r)
    r2, _, _ = runner_repo(files=["tests/*.sh", "mutated.py"], mutants=["Z2"])
    here = CL.run_checks(r2.root, ["r_test:R1"], [])[0]
    forgot = replayed(r2)
    check("RU3 a file the list forgot is not there when the witness runs, so the witness that reads it fails and nothing is "
          "accepted, though it passes in the checkout; a mutated file the list leaves out cannot be named at all",
          "R1" in here["r_test"] and forgot[0] == [] and "HELD" in forgot[1] and "named" not in forgot[1]
          and unnamed[0] == [] and "cannot be named" in unnamed[1], (here, forgot, unnamed))

    r, L, _ = runner_repo()
    (r.root / "tests" / "r_test.sh").write_text('. ./NOTES.md\n' + SH_TEST)
    r.commit("a witness that cannot start without an unlisted file")
    lost = replayed(r)
    check("RU9 when a witness file prints no case the checker says so with the file's last words, so the file its list "
          "forgot can be read there", lost[0] == [] and "r_test printed no case" in lost[1] and "NOTES.md" in lost[1], lost)

    r, L, _ = runner_repo(files=["tests/*.sh", "tests/*.py", "lib/*"], witnesses=["r_test:R1", "q_test:Q1"])
    mixed = replayed(r)
    check("RU4 a claim resting on a Python witness and on one of the runner's is not accepted: its files would be named by "
          "two rules and the acceptance says one", mixed[0] == [] and "cannot be named" in mixed[1], mixed)

    r, L, _ = runner_repo()
    known, tree = CL.harness(r.root), P.blobs(r.root, "HEAD")
    b = CL.live(RP.Repo(r.root).report())[L]
    os.environ["OLDPWD"] = str(r.root)
    with CL.alone(r.root, CL.files_of(b, r.root, known, tree)) as d:
        held = sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file() and ".git" not in p.relative_to(d).parts)
        cmd, env = CL._command("r_test", d)
        far = not d.is_relative_to(r.root.resolve())
    check("RU5 the directory a runner's witnesses run in holds the listed files, the configuration and the harness, nothing "
          "else of the tree; it lies outside the checkout, and the run's environment does not name the checkout",
          held == [".warrant/claims.json", "lib/data.txt", "tests/mutants.py", "tests/r_test.sh"] and far
          and cmd == ["sh", "tests/r_test.sh"] and env.get("PWD") == str(d) and "OLDPWD" not in env, (held, cmd, far))

    r, L, _ = runner_repo(files=["tests/*.sh", "mutated.py"], mutants=["Z2"])      # lib/data.txt forgotten, and looked for upward
    (r.root / "tests" / "r_test.sh").write_text(
        'd=$PWD; while [ "$d" != / ]; do [ -f "$d/lib/data.txt" ] && cd "$d" && break; d=$(dirname "$d"); done\n' + SH_TEST)
    r.commit("a witness that looks upward for its data")
    tree, there, base = r.root.parent / "tree", {}, tempfile.tempdir
    git(r.root, "worktree", "add", "-q", "--detach", str(tree))
    for name, at in (("outside", None), ("this checkout", r.root / "build" / "tmp"), ("its .git", r.root / ".git" / "tmp"),
                     ("another worktree", tree / "tmp")):
        if at:
            at.mkdir(parents=True)
        tempfile.tempdir = str(at) if at else base
        try:
            there[name] = replayed(r)
        finally:
            tempfile.tempdir = base
    check("RU11 where the directory for temporary files lies in a checkout, this one, its .git or another worktree, a claim "
          "of a declared runner is refused and not run: its witness would find the file the list forgot by looking upward; "
          "outside every checkout the same witness runs and fails (Codex dfd0f4fb)",
          there["outside"][0] == [] and "HELD" in there["outside"][1]
          and all(got == [] and said.startswith("RUNNER ") and "TMPDIR" in said for k, (got, said) in there.items() if k != "outside"), there)
    git(r.root, "worktree", "remove", "--force", str(tree))

    bad = []
    for x in ("sh {}", {"run": ["sh"], "files": ["lib/*"]}, {"run": ["{}"], "files": ["lib/*"]}, {"run": ["sh", "{}", "{}"], "files": ["lib/*"]},
              {"run": ["/bin/sh", "{}"], "files": ["lib/*"]}, {"run": ["sh", "{}"], "files": []}, {"run": ["sh", "{}"], "files": ["../x"]},
              {"run": ["sh", "{}"]}, {"run": ["sh", "{}"], "files": ["lib/*"], "env": {}}, {"run": ["sh", "{}", 1], "files": ["lib/*"]}, None):
        (r.root / ".warrant" / "claims.json").write_text(json.dumps(dict(CLAIMS, runner=x)))
        bad.append((refused_code(CL.config, r.root) or "")[:6])
    check("RU6 a runner that is no command with one place for the witness file, or lists no file or one outside the "
          "repository, is refused", bad == ["CONFIG"] * 11, bad)

    r, L, _ = runner_repo(run=["no-such-program-here", "{}"])
    gone = replayed(r)[1]
    check("RU7 a runner whose program this machine does not have is refused before anything runs, by its name",
          gone.startswith("RUNNER no-such-program-here"), gone)
    r, L, _ = runner_repo(run=["lib/run", "{}"])
    (r.home / "outside").write_text("#!/bin/sh\n. ./$1\n")
    (r.home / "outside").chmod(0o755)
    (r.root / "lib" / "run").symlink_to(r.home / "outside")
    r.commit("a runner that is a link out of the repository")
    out = replayed(r)
    (r.root / "lib" / "run").unlink()
    shutil.copy2(r.home / "outside", r.root / "lib" / "run")
    r.commit("a runner of the tree")
    within = replayed(r)
    check("RU10 a runner that is a file of the tree runs from it; one that is a link out of the repository is refused",
          out == ([], "CONFIG lib/run leads outside the repository") and len(within[0]) == 1, (out, within))

    r, L, base = runner_repo()
    body = (replayed(r)[0] or [{"files": {}}])[0]
    files = P.resolve_files(body["files"], RP.Repo(r.root).report().get("_blobs"))
    q, L2, base2 = runner_repo()
    put_as(q, CL.CHECKER, dict(body, target=L2, commit=base2, tree=git(q.root, "rev-parse", f"{base2}^{{tree}}"), files=files,
                               closure=CL.CLOSURE), [L2])
    q.commit("an acceptance that calls the list an import closure")
    lied = refused_code(CL.verify, RP.Repo(q.root), base2) or ""
    check("RU8 CI refuses an acceptance that says its files are an import closure when a declared runner's list named them",
          "CLAIM_REPLAY_DIFFERS" in lied and "says imports/1" in lied, lied)


def drift_merge_cases():
    """The first change since an acceptance is read over the whole history: after the accepted bytes were restored, a
    merge that brings the changed bytes back is the change, never the acceptance's own commit (Codex ce0721c1)."""
    r, L = drift_repo()
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    r.commit("the bytes change")
    git(r.root, "checkout", "-qb", "side")
    (r.root / "side.txt").write_text("unrelated\n")
    r.commit("an unrelated change on a side line")
    git(r.root, "checkout", "-q", "master")
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    r.commit("the accepted bytes restored")
    fresh, _ = gated(r, L)
    git(r.root, "merge", "--no-ff", "--no-commit", "side")
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    merge = r.commit("a merge that brings the changed bytes back")
    d, _ = gated(r, L)
    row = next((f for f in d["files"] if f["path"] == "lib/code.py"), {})
    check("DR35 restored bytes read UNCHANGED, and a merge that brings the changed bytes back is named as the change "
          "(`since` the merge), not the acceptance's commit that held the accepted bytes (Codex ce0721c1)",
          fresh["verdict"] == "UNCHANGED" and row.get("verdict") == "CHANGED" and row.get("detail") == f"since {merge[:12]}",
          (fresh["verdict"], row))


def drift_impact_cases():
    """`warrant drift --impact` (G14): what a change bears on, from the claims it makes stale."""
    r, L = drift_repo()
    rep = RP.Repo(r.root).report()
    eff = rep["lineages"][L]["effective"]
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "rests on the claim", "serves": [], "evidence": [eff]})
    o2 = r.entity("alice", "obligation@1", {"state": "open", "statement": "serves the first", "serves": [o]})
    free = r.entity("alice", "obligation@1", {"state": "open", "statement": "rests on nothing", "serves": []})
    base = r.commit("two obligations rest on the claim")
    m0 = IMP.impact(RP.Repo(r.root).report(), r.root)
    (r.root / "README").write_text("unrelated\n")
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    head = r.commit("the mutated file changes, and a file no acceptance names")
    m = IMP.impact(RP.Repo(r.root).report(), r.root, head, base)
    text = IMP.impact_lines(m)
    check("DR18 the impact answer names each claim a change made stale and every lineage resting on it, transitively, "
          "and leads with the count; nothing stale reads `impact: 0 affected`",
          IMP.impact_lines(m0).startswith("impact: 0 affected\n") and [s["lineage"] for s in m["stale"]] == [L]
          and m["affected"] == sorted([o, o2]) and free not in m["affected"]
          and text.startswith("impact: 1 stale claim(s) -> 2 lineage(s) resting on them\n")
          and {"verdict": "CHANGED", "path": "lib/code.py", "detail": ""} in m["stale"][0]["files"], (m0, m, text))
    check("DR19 given BASE, the changed files no acceptance names are listed, since nothing resting on them can be seen",
          m["changed"] == ["README", "lib/code.py"] and m["in_no_acceptance"] == ["README"]
          and "2 file(s), 1 in no acceptance: README" in text, m)
    from warrant import graph as GR
    cap = GR.MAX_NODES
    try:
        GR.MAX_NODES = 2                  # a walk that stops before the end: what rests on the claim is not all listed
        cut = IMP.impact(RP.Repo(r.root).report(), r.root, head, base)
    finally:
        GR.MAX_NODES = cap
    check("DR34 an impact whose walk stopped at the node bound says so: `complete` false and PARTIAL in its first line, "
          "never a partial count read as the whole (Codex e8a6dfdd); a whole walk is complete",
          m["complete"] is True and m["stale"][0]["complete"] is True and cut["complete"] is False
          and "PARTIAL" in IMP.impact_lines(cut).splitlines()[0] and "PARTIAL" not in text, (cut, text))
    import importlib.util
    spec = importlib.util.spec_from_file_location("graph_tool", ROOT / "tools" / "graph.py")
    TG = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(TG)
    _, roots, g = TG.impact(RP.Repo(r.root), f"{base}..{head}")
    check("DR25 `tools/graph.py impact BASE..HEAD` gives under `drift` the answer `warrant drift --impact BASE..HEAD` gives: "
          "one definition of what a change makes stale, read from the commits, with no harness run",
          g.get("drift") == m and "claims_by_mutated_file" not in g and roots == {"base": base, "head": head}, (g.get("drift"), m))
    shallow = Path(tempfile.mkdtemp()) / "shallow"
    git(r.root, "clone", "-q", "--depth", "1", f"file://{r.root}", str(shallow))
    full_m, shallow_m = (json.dumps(IMP.impact(RP.Repo(x).report(), x), sort_keys=True) for x in (r.root, shallow))
    check("DR43 impact reads no history: a clone holding HEAD alone (--depth 1, the accepted commit not in it) gives the "
          "bytes the full clone gives, its stale file's detail empty in both (Codex 609bf20e: with history read, the "
          "detail named a different commit under the same root and lens); when each file changed is `warrant drift`'s",
          full_m == shallow_m and '"verdict": "CHANGED"' in full_m and git(shallow, "rev-parse", "--is-shallow-repository") == "true",
          (full_m[:400], shallow_m[:400]))
    shutil.rmtree(shallow.parent, ignore_errors=True)
    from warrant import gate as GT
    from warrant import graph as G
    _, droots, dq, dd = TG.ask(RP.Repo(r.root), "delta", [f"{base}..{head}"])
    rep_b, rep_h = (RP.Repo(r.root).report(GT.store_at(r.root, c)[0]) for c in (base, head))
    for rp_, c in ((rep_b, base), (rep_h, head)):
        D.reading(rp_, r.root, c)    # each end read against its own commit's tree, as the tool reads it (Codex 2e8f6421)
    _, _, eq, dots = TG.ask(RP.Repo(r.root), "export", ["--format", "dot"])
    _, _, jq0, js0 = TG.ask(RP.Repo(r.root), "export", [])
    _, _, jq1, js1 = TG.ask(RP.Repo(r.root), "export", ["--format", "json"])
    graph_h = RP.Repo(r.root).report()["graph"]
    check("DR25b `tools/graph.py delta BASE..HEAD` is warrant.graph.delta of the two commits' stores, each gated at its "
          "own commit (its query names both "
          "commits), and `export --format dot` names every node and edge of the record graph as Graphviz text",
          dd == G.delta(rep_b, rep_h) and dq == {"op": "delta", "range": f"{base}..{head}"} and droots == {"base": base, "head": head}
          and eq == {"op": "export", "format": "dot"} and dots.startswith("digraph warrant {\n") and dots.endswith("}\n")
          and js0 == js1 == RP.Repo(r.root).report()["graph"] and jq0 == jq1 == {"op": "export", "format": "json"}
          and all(f'"{n[0]}" [label=' in dots for n in graph_h["nodes"]) and all(f'"{a}" -> "{b}" [label="{rel}"]' in dots for a, rel, b in graph_h["edges"]),
          (dq, dots[:200]))
    g0 = Repo(git_init=True)
    o = g0.entity("alice", "obligation@1", {"state": "open", "statement": "delta", "serves": []})
    b0 = g0.commit("open")
    d1 = g0.entity("alice", "obligation@1", {"state": "done", "statement": "delta", "serves": []}, lineage=o)
    g0.attest("bob", d1)
    h0 = g0.commit("done, accepted")
    _, _, _, dd0 = TG.ask(RP.Repo(g0.root), "delta", [f"{b0}..{h0}"])
    states = [RP.Repo(g0.root).report(GT.store_at(g0.root, c)[0])["lineages"][o]["state"] for c in (b0, h0)]
    one = G.dot({"nodes": [["a" * 64, "entity", "obligation@1", "alice", 0, "SIGNED"], ["b" * 64, "schema", None, "alice", 0, "SIGNED"]],
                 "edges": [["a" * 64, "schema", "b" * 64]]})
    check("DR38 delta's `changed` names a lineage whose state moved between the commits, read against the two reports' "
          "own states, not against delta itself; DOT labels each node with its kind and schema exactly (Codex 76fb5d27: "
          "both could be emptied with every other check green)",
          states == ["open", "done"] and o in dd0.get("changed", []) and one == 'digraph warrant {\n'
          f'  "{"a" * 64}" [label="entity obligation@1"];\n  "{"b" * 64}" [label="schema"];\n'
          f'  "{"a" * 64}" -> "{"b" * 64}" [label="schema"];\n}}\n', (states, dd0.get("changed"), one))
    g1 = Repo(git_init=True)
    o1 = g1.entity("alice", "obligation@1", {"state": "open", "statement": "relied on", "serves": []})
    v1 = g1.entity("alice", "obligation@1", {"state": "done", "statement": "relied on", "serves": []}, lineage=o1)
    g1.attest("bob", v1)
    b1 = g1.commit("done, accepted")
    g1.put("bob", "challenge", {"statement": "an objection, no new version", "target": v1}, refs=[v1])
    h1 = g1.commit("challenged")
    reps1 = [RP.Repo(g1.root).report(GT.store_at(g1.root, c)[0])["lineages"][o1] for c in (b1, h1)]
    _, _, _, dd1 = TG.ask(RP.Repo(g1.root), "delta", [f"{b1}..{h1}"])
    check("DR39 delta's `changed` names a lineage whose reliance alone moved (a standing challenge, no new version: the "
          "same state and leaf), read against the two reports, through `tools/graph.py delta` (Codex df9befb1)",
          [(x["state"], x["leaf"]) for x in reps1] == [("done", v1)] * 2 and reps1[0]["reliance"] != reps1[1]["reliance"]
          and o1 in dd1.get("changed", []), (reps1, dd1.get("changed")))
    g2 = Repo(git_init=True)
    o2 = g2.entity("alice", "obligation@1", {"state": "open", "statement": "both ways", "serves": []})
    b2 = g2.commit("open")
    p2 = g2.entity("alice", "obligation@1", {"state": "open", "statement": "a new lineage", "serves": []})
    c2 = g2.put("bob", "challenge", {"statement": "an objection", "target": o2}, refs=[o2])
    h2 = g2.commit("a lineage and a challenge")
    fwd, rev = (TG.ask(RP.Repo(g2.root), "delta", [rng])[3] for rng in (f"{b2}..{h2}", f"{h2}..{b2}"))
    check("DR40 delta both ways over one signed-store range: forward names the new records in `added` and the new "
          "lineage in `lineages_added`, the reverse range names the same ones in `removed` and `lineages_removed`, "
          "each side's opposite field empty (Codex be147659: `removed` could be emptied with every check green)",
          {p2, c2} <= set(fwd.get("added", [])) and fwd.get("removed") == [] and fwd.get("lineages_added") == [p2]
          and fwd.get("lineages_removed") == [] and {p2, c2} <= set(rev.get("removed", [])) and rev.get("added") == []
          and rev.get("lineages_removed") == [p2] and rev.get("lineages_added") == [], (fwd, rev))
    g3 = Repo(git_init=True)
    o3 = g3.entity("alice", "obligation@1", {"state": "open", "statement": "a successor", "serves": []})
    b3 = g3.commit("open")
    s3 = g3.entity("alice", "obligation@1", {"state": "open", "statement": "a successor, reworded", "serves": []}, lineage=o3)
    h3 = g3.commit("same state, new version")
    reps3 = [RP.Repo(g3.root).report(GT.store_at(g3.root, c)[0])["lineages"][o3] for c in (b3, h3)]
    _, _, _, dd3 = TG.ask(RP.Repo(g3.root), "delta", [f"{b3}..{h3}"])
    check("DR41 delta's `changed` names a lineage whose leaf alone moved (a successor in the same state, the same "
          "reliance), read against the two reports, through `tools/graph.py delta` (Codex 2d69a8e6 on G11)",
          [(x["state"], x["reliance"]) for x in reps3][0] == [(x["state"], x["reliance"]) for x in reps3][1]
          and [x["leaf"] for x in reps3] == [o3, s3] and o3 in dd3.get("changed", []), (reps3, dd3.get("changed")))
    g4 = Repo(git_init=True)
    o4 = g4.entity("alice", "obligation@1", {"state": "open", "statement": "accepted later", "serves": []})
    d4 = g4.entity("alice", "obligation@1", {"state": "done", "statement": "accepted later", "serves": []}, lineage=o4)
    b4 = g4.commit("a done version waiting")
    g4.attest("bob", d4)
    h4 = g4.commit("accepted")
    reps4 = [RP.Repo(g4.root).report(GT.store_at(g4.root, c)[0])["lineages"][o4] for c in (b4, h4)]
    _, _, _, dd4 = TG.ask(RP.Repo(g4.root), "delta", [f"{b4}..{h4}"])
    check("DR42 delta's `changed` names a lineage whose state alone moved (the waiting leaf accepted: the same leaf, the "
          "same reliance), so each of state, reliance and leaf is compared on its own (DR39, DR41, DR42)",
          [x["state"] for x in reps4] == ["open", "done"] and [x["leaf"] for x in reps4] == [d4, d4]
          and reps4[0]["reliance"] == reps4[1]["reliance"] and o4 in dd4.get("changed", []), (reps4, dd4.get("changed")))
    g5 = Repo(git_init=True)
    x5 = g5.entity("alice", "obligation@1", {"state": "open", "statement": "target", "serves": []})
    y5 = g5.entity("alice", "obligation@1", {"state": "open", "statement": "dependent", "serves": []}, refs=[x5])
    b5 = g5.commit("before an attest")
    g5.attest("bob", x5)
    m5 = g5.commit("an attest, no state change")
    g5.put("carol", "challenge", {"statement": "an objection", "target": y5}, refs=[y5])
    h5 = g5.commit("a challenge, no new version")
    imp = {rng: TG.ask(RP.Repo(g5.root), "impact", [rng])[3] for rng in (f"{b5}..{m5}", f"{m5}..{b5}", f"{m5}..{h5}")}
    named = {rng: [(x["lineage"], x["rests_on_it"]) for x in d.get("lineages", [])] for rng, d in imp.items()}
    dl = TG.ask(RP.Repo(g5.root), "delta", [f"{b5}..{m5}"])[3]
    check("DR44 impact follows an attest or a challenge to its target's lineage when nothing else moved (no lineage in "
          "delta's changed, added or removed): an added attest names its target with what rests on it, the reverse "
          "range names it from the removed attest in the earlier report, a challenge-only range names the challenged "
          "lineage (Codex 0ae33889 on G11)",
          dl.get("changed") == [] and dl.get("lineages_added") == [] and named[f"{b5}..{m5}"] == [(x5, [y5])]
          and named[f"{m5}..{b5}"] == [(x5, [y5])] and named[f"{m5}..{h5}"] == [(y5, [])], (dl, named))
    g6 = Repo(git_init=True)
    o6 = g6.entity("alice", "obligation@1", {"state": "open", "statement": "accepted, then challenged", "serves": []})
    d6 = g6.entity("alice", "obligation@1", {"state": "done", "statement": "accepted, then challenged", "serves": []}, lineage=o6)
    g6.attest("bob", d6)
    b6 = g6.commit("accepted")
    g6.put("bob", "challenge", {"statement": "a counted objection", "target": d6}, refs=[d6])
    h6 = g6.commit("a counted challenge")
    row = next((x for x in TG.ask(RP.Repo(g6.root), "impact", [f"{b6}..{h6}"])[3].get("lineages", []) if x["lineage"] == o6), {})
    at5 = RP.Repo(g6.root).report(GT.store_at(g6.root, h6)[0])["lineages"][o6]
    check("DR46 an impact row carries its lineage's schema, state and reliance as the later report reads them: a "
          "lineage under a counted challenge reads CHALLENGED there, never ELIGIBLE (Codex 7a789347: reliance forced to "
          "ELIGIBLE survived every check)",
          at5["reliance"] == "CHALLENGED" and (row.get("schema"), row.get("state"), row.get("reliance"))
          == ("obligation@1", "done", "CHALLENGED") and at5["state"] == "done", (row, at5))
    gone = {x["lineage"]: x["gone"] for x in TG.ask(RP.Repo(g2.root), "impact", [f"{h2}..{b2}"])[3].get("lineages", [])}
    check("DR45 impact over a range that removes a lineage reads it in the earlier report and says it is gone; a "
          "lineage still there is not",
          gone.get(p2) is True and gone.get(o2) is False, gone)
    views = TG.render(RP.Repo(r.root))
    snap = RP.Repo(r.root).report()["snapshot"]
    lines = {n: t.split("\n")[2] for n, t in views.items()}
    lenses = {n: ln.split("lens `")[-1].rstrip("`") for n, ln in lines.items()}
    check("DR25c each generated view names what decided it, as a query's result does: the store's full snapshot as root "
          "and a lens of its own, the view's name in it (Codex b26d7983)",
          sorted(views) == ["CLAIMS.md", "REVIEWS.md", "ROADMAP.md", "WITNESSES.md"]
          and all(ln.startswith(f"root `{snap}` · lens `") for ln in lines.values())
          and all(len(x) == 64 for x in lenses.values()) and len(set(lenses.values())) == 4, lines)
    (r.root / "README").write_text("unrelated again\n")
    later = r.commit("another unrelated change")
    m2 = IMP.impact(RP.Repo(r.root).report(), r.root, later, head)
    check("DR20 a claim already stale at BASE is not the change's: it is listed apart and counts nothing",
          m2["stale"] == [] and [a["lineage"] for a in m2["already_stale"]] == [L] and IMP.impact_lines(m2).startswith("impact: 0 affected"), m2)
    m3 = IMP.impact(RP.Repo(r.root).report(), r.root, base)
    check("DR24 the answer is of the commit it names, not of HEAD: at a commit before the change nothing is stale",
          m3["stale"] == [] and m3["head"] == base and D.checkout(r.root, base)["tree"] == git(r.root, "rev-parse", f"{base}^{{tree}}"), m3)
    out = r.home / "written"
    with contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()):
        try:                                 # an exit here must fail DR21, not end the suite before the cases after it
            code = CLI.main(["drift", "--root", str(r.root), f"--impact=--output={out}"])
        except SystemExit as e:
            code = ("exit", e.code)
    try:
        D.resolve(r.root, f"--output={out}")
        shaped = None
    except RP.Failed as e:
        shaped = e.code
    check("DR21 a revision shaped as an option never reaches Git as one: it is refused as no revision and writes nothing",
          shaped == "BAD_REVISION" and code == 2 and "not a revision" in err.getvalue() and not out.exists(), (shaped, code, err.getvalue()))
    r, L = drift_repo()
    rep = RP.Repo(r.root).report()
    v2 = r.put("alice", "entity", dict(rep["_recs"][L]["body"], because="a second version"), "claim@1", lineage=L,
               guard=CL.schema_guard(rep, "backed"))
    r.commit("a second version")
    CL.replay(RP.Repo(r.root), CHECKER_KEY)
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "cites the first version", "serves": [], "evidence": [L]})
    base = r.commit("a second version, accepted; an obligation cites the first")
    (r.root / "lib" / "code.py").write_text("X = 3\n")
    head = r.commit("the mutated file changes")
    rep = RP.Repo(r.root).report()
    m = IMP.impact(rep, r.root, head, base)
    check("DR22 what rests on a claim is read from every version of it: a record citing an earlier version than the "
          "effective one is affected, and the claim's own versions are not", rep["lineages"][L]["effective"] == v2
          and [s["lineage"] for s in m["stale"]] == [L] and m["affected"] == [o], m)
    other = Repo()
    far = other.entity("bob", "obligation@1", {"state": "open", "statement": "in another store, cites the effective version",
                                              "serves": [], "evidence": [v2]})
    first = other.entity("bob", "obligation@1", {"state": "open", "statement": "in another store, cites the first version",
                                                "serves": [], "evidence": [L]})
    home = {"repositories": {"here": {"path": str(r.root)}, "there": {"path": str(other.root)}}}
    m = IMP.impact(RP.Repo(r.root).report(), r.root, head, base, A.home_readings(home))
    text = IMP.impact_lines(m)
    check("DR23 with Home's stores, a record in another store resting on any version of a stale claim is named with its "
          "store, and this checkout's own store is not counted twice",
          m["stores"] == ["there"] and [(e["store"], e["lineage"]) for e in m["stale"][0]["elsewhere"]] == sorted([("there", far), ("there", first)])
          and text.startswith("impact: 1 stale claim(s) -> 1 lineage(s) resting on them -> 1 other store(s)"), (m, text))
    r, L = drift_repo()
    here = r.entity("alice", "obligation@1", {"state": "open", "statement": "here, cites the claim", "serves": [], "evidence": [L]})
    other = Repo()
    far = other.entity("bob", "obligation@1", {"state": "open", "statement": "there, cites the record here", "serves": [], "evidence": [here]})
    back = r.entity("alice", "obligation@1", {"state": "open", "statement": "here, cites the record there", "serves": [], "evidence": [far]})
    base = r.commit("a chain through two stores")
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    head = r.commit("the mutated file changes")
    home = {"repositories": {"here": {"path": str(r.root)}, "there": {"path": str(other.root)}}}
    m = IMP.impact(RP.Repo(r.root).report(), r.root, head, base, A.home_readings(home))
    alone = IMP.impact(RP.Repo(r.root).report(), r.root, head, base)
    check("DR28 with Home's stores the walk goes on through every store, this one too: a record elsewhere resting on a record "
          "here that rests on the claim is named, and so is a record here resting on it (Codex finding 72595e2154fd)",
          [(e["store"], e["lineage"]) for e in (m["stale"] or [{}])[0].get("elsewhere", [])] == [("there", far)]
          and m["affected"] == sorted([here, back]) and alone["affected"] == [here], (m, alone))
    env = os.environ.get("WARRANT_HOME")
    os.environ["WARRANT_HOME"] = str(r.home / "config" / "drift-home.json")
    try:
        H.save(dict(H.empty(), repositories={"here": {"path": str(r.root)}, "there": {"path": str(other.root)}}))
        def answered():                  # a refusal or crash reads as no answer, so the case fails on its own line
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                try:
                    CLI.main(["drift", "--root", str(r.root), f"--impact={base}..{head}", "--across", "--json"])
                    return json.loads(out.getvalue())
                except (SystemExit, Exception) as e:         # noqa: BLE001
                    return {"crashed": repr(e)}
        a = answered()
        other.entity("bob", "obligation@1", {"state": "open", "statement": "there, cites the claim", "serves": [], "evidence": [L]})
        b = answered()
        H.save(dict(H.empty(), repositories={"here": {"path": str(r.root)}, "there": {"path": str(other.root)},
                                             "gone": {"path": str(r.home / "no-such-store")}}))
        c = answered()
    finally:
        if env is None:
            os.environ.pop("WARRANT_HOME", None)
        else:
            os.environ["WARRANT_HOME"] = env
    readings = {x.name: x for x in A.home_readings({"repositories": {"here": {"path": str(r.root)}, "there": {"path": str(other.root)}}})}
    rep = RP.Repo(r.root).report()
    D.gate(rep, r.root, head)
    q = {"query": "impact", "head": head, "base": base, "across": True}
    want = A.identity({"here": rep, "there": readings["there"].rep}, [], rep["code"], None, q,
                      {"there": readings["there"].shown()}) if hasattr(A, "identity") else None
    check("DR29 an answer with Home's stores binds every store it read as `across` does: a record added in another store "
          "changes its root, a store that cannot be read is named and changes it too",
          "crashed" not in a and "crashed" not in b and "crashed" not in c
          and a["data"]["stale"][0]["elsewhere"] != b["data"]["stale"][0]["elsewhere"] and a["root"] != b["root"]
          and (b["root"], b["lens"]) == want and [u["store"] for u in c["data"].get("unavailable", [])] == ["gone"]
          and c["root"] != b["root"], (a.get("root"), b.get("root"), want, c.get("data", {}).get("unavailable")))


def across_metadata_cases():
    """Codex 45e127f4: an across answer's header names each store's repository and the names it was read as; its lens
    binds them, so two answers that print other headers never share a root and a lens. Only the repository named in
    .warrant/v3.json changes here (no record, no trust, no profile)."""
    r = Repo(name="s0fractal/one")
    r.entity("alice", "obligation@1", {"state": "open", "statement": "a record", "serves": []})
    home = {"repositories": {"r": {"path": str(r.root)}}}
    a1 = A.answer(A.home_readings(home), {"query": "stores"})
    doc = json.loads((r.dot / "v3.json").read_text())
    (r.dot / "v3.json").write_text(json.dumps(dict(doc, repository="s0fractal/two")))
    a2 = A.answer(A.home_readings(home), {"query": "stores"})
    heads = [[x.get("repository") for x in a["stores"]] for a in (a1, a2)]
    check("DR47 across binds the repository a store's header names: renaming it alone keeps the root and changes the "
          "lens, the headers differing as the lens does",
          heads == [["s0fractal/one"], ["s0fractal/two"]] and a1["root"] == a2["root"] and a1["lens"] != a2["lens"],
          (heads, a1["root"] == a2["root"], a1["lens"] == a2["lens"]))


def replace_refs_cases():
    """Codex da4e7577 (its reproducer, in process): a local `git replace` of BASE by a commit with HEAD's tree changed an
    impact answer under the same root and lens. Every Git read of warrant passes --no-replace-objects, so the answer is
    the bytes the named commits hold, with or without the replacement."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("graph_tool", ROOT / "tools" / "graph.py")
    TG = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(TG)
    r, L = drift_repo()
    base = r.commit("fresh base")
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    head = r.commit("changed head")
    r.entity("alice", "obligation@1", {"state": "open", "statement": "only in the replacement", "serves": []})
    later = r.commit("a tree with another record")   # the replacement holds HEAD's code and another store
    other = git(r.root, "commit-tree", git(r.root, "rev-parse", f"{later}^{{tree}}"), "-m", "a different base tree")
    ask = lambda: json.dumps(TG.ask(RP.Repo(r.root), "impact", [f"{base}..{head}"])[1:], sort_keys=True)
    plain = ask()
    git(r.root, "replace", base, other)
    try:
        replaced = ask()
    finally:
        git(r.root, "replace", "-d", base)
    check("DR48 a local Git replace ref does not change what warrant reads: an impact answer over BASE..HEAD is the same "
          "bytes with BASE replaced by a commit holding HEAD's code and another store (the pins and the store at BASE "
          "both read as named), its newly stale claim still stale (Codex da4e7577)",
          plain == replaced and L in plain and '"already_stale": []' in plain, (plain[:300], replaced[:300]))


def lens_as_of_cases():
    """Codex 943a49fe: the assessment's as_of cutoff decides which records a query reads, so it is in the lens: the same
    snapshot and why query at two cutoffs give two lenses (and two answers); at one cutoff, one lens."""
    from warrant import engine as E
    from warrant import graph as G
    r = Repo()
    a = r.entity("alice", "obligation@1", {"state": "open", "statement": "A", "serves": []})
    early = r.t
    r.entity("alice", "obligation@1", {"state": "open", "statement": "B rests on A", "serves": []}, refs=[a])
    late = r.t
    snap = r.store.snapshot()
    q = {"op": "why", "target": a}
    ans = [G.answer(rep, q, G.why(rep, a), None) for rep in (E.assess(snap, r.trust, r.profile, as_of=t) for t in (early, late, late))]
    check("DR49 a query's lens binds the assessment's as_of: one snapshot and why query at two cutoffs give one root, "
          "two lenses and two answers; the same cutoff twice gives the same bytes (Codex 943a49fe)",
          ans[0]["root"] == ans[1]["root"] and ans[0]["lens"] != ans[1]["lens"] and ans[0]["data"] != ans[1]["data"]
          and ans[1] == ans[2], [x["lens"][:12] for x in ans])


def cli_view_binding_cases():
    """Codex e283140f: the public `warrant roadmap view`, `warrant claims view` and `warrant review view` carry under
    their title the full root and lens tools/graph.py render puts there (warrant.views.bound), not a 12-character
    snapshot prefix alone."""
    import re
    r = claims_repo()
    git(r.root, "init", "-q", "-b", "master")
    r.commit("a store")
    env = dict(os.environ, PYTHONPATH=str(ROOT), WARRANT_REPO_ROOT=str(r.root))
    snap = RP.Repo(r.root).report()["snapshot"]
    lines = {}
    for m in ("roadmap", "claims", "review"):
        out = subprocess.run([sys.executable, "-m", f"warrant.{m}", "view"], cwd=r.root, capture_output=True, text=True, env=env)
        lines[m] = (out.returncode, out.stdout.split("\n")[2] if out.stdout.count("\n") > 2 else out.stderr[-200:])
    pat = re.compile(r"root `([0-9a-f]{64})` · lens `([0-9a-f]{64})`\Z")
    check("BD23 `warrant roadmap view`, `warrant claims view` and `warrant review view` each carry the store's full root "
          "and a lens under the title, three views, three lenses (Codex e283140f)",
          all(c == 0 and pat.fullmatch(x) and pat.fullmatch(x).group(1) == snap for c, x in lines.values())
          and len({pat.fullmatch(x).group(2) for _, x in lines.values() if pat.fullmatch(x)}) == 3, lines)


def view_binding_cases():
    """A view's lens binds every byte that decides it besides the records, trust and profile: the working tree outside
    the store (two different uncommitted edits are two lenses, not one `dirty` flag), .warrant/claims.json (which shapes
    CLAIMS.md and lies outside that tree) and the tools/graph.py that runs (Codex 21eb439d on G11)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("graph_tool", ROOT / "tools" / "graph.py")
    TG = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(TG)
    r, _ = drift_repo()
    r.commit("the claim, accepted")
    rep = RP.Repo(r.root).report()
    from warrant import graph as GR
    lens = lambda: GR.answer(rep, {"op": "view", "name": "CLAIMS.md"}, None, json.dumps(TG.code_id(r.root), sort_keys=True))["lens"]  # noqa: E731
    seen = {"clean": lens(), "clean again": lens()}
    (r.root / "lib" / "code.py").write_text("X = 7\n")
    seen["edit one"] = lens()
    (r.root / "lib" / "code.py").write_text("X = 8\n")
    seen["edit two"] = lens()
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    seen["edit undone"] = lens()
    (r.root / "notes.txt").write_text("an untracked file\n")
    seen["untracked"] = lens()
    (r.root / "notes.txt").unlink()
    claims = r.dot / "claims.json"
    held = claims.read_bytes() if claims.exists() else None
    claims.write_text(json.dumps(dict(json.loads(held or b"{}"), note="another configuration")))
    seen["claims config"] = lens()
    if held is None:
        claims.unlink()
    else:
        claims.write_bytes(held)
    seen["restored"] = lens()
    status = subprocess.run(["git", "-C", str(r.root), "diff", "--cached", "--name-only"], capture_output=True, text=True).stdout
    check("VB1 a view's lens binds the working tree outside the store, .warrant/claims.json and the running tools/graph.py: "
          "the same state gives the same lens; each of two different edits, an untracked file and another claims "
          "configuration gives its own; undoing restores it; reading stages nothing (Codex 21eb439d on G11)",
          seen["clean"] == seen["clean again"] == seen["edit undone"] == seen["restored"]
          and len({seen[k] for k in ("clean", "edit one", "edit two", "untracked", "claims config")}) == 5
          and "tool" in TG.code_id(r.root) and status == "", (seen, status))
    (r.root / ".gitignore").write_text("hidden.py\n")
    odd = r.root / "hidden.py"
    odd.write_text("X = 1\n")
    git(r.root, "add", "-f", "hidden.py")
    r.commit("a file that Git keeps though .gitignore names it")
    objects = lambda: sorted(str(x) for x in (r.root / ".git" / "objects").rglob("*"))  # noqa: E731
    was, seen = objects(), {"kept": lens()}
    odd.write_text("X = 2\n")
    (r.root / "lib" / "code.py").write_text("X = 9\n")
    seen["edited"] = lens()
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    seen["the kept one alone"] = lens()
    odd.unlink()
    seen["gone"], trees = lens(), [TG.code_id(r.root)["tree"]]
    odd.mkdir()                             # and a directory in its place
    trees.append(TG.code_id(r.root)["tree"])
    odd.rmdir()
    odd.write_text("X = 1\n")
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    seen["back"] = lens()
    check("VB3 a file that Git tracks though .gitignore names it is in the lens, its edit and its loss too, and to ask writes no object into the repository "
          "(antigravity's reading of #591)", seen["kept"] == seen["back"] and len(set(seen.values())) == 4 and objects() == was and trees[0] == trees[1] is not None, (seen, trees, len(was), len(objects())))
    odd.unlink()
    (r.root / "away").mkdir()
    (r.root / "away" / "in.py").write_text("X = 5\n")
    odd.symlink_to("lib")
    (r.root / ".gitignore").write_text("hidden.py\nkept/\n")
    (r.root / "kept").mkdir()
    (r.root / "kept" / "in.py").write_text("X = 4\n")
    git(r.root, "add", "-f", "hidden.py", "kept/in.py")
    r.commit("a kept link to a directory, and a kept file in one")
    tree, seen = lambda: TG.code_id(r.root)["tree"], {}                # noqa: E731
    seen["to lib"] = tree()
    odd.unlink()
    odd.symlink_to("away")
    seen["to away"] = tree()
    odd.unlink()
    odd.symlink_to("nowhere")
    seen["to nothing"] = tree()
    odd.unlink()
    seen["no link"] = tree()
    shutil.rmtree(r.root / "kept")
    seen["no file in it"] = tree()
    (r.root / "kept").symlink_to("away")
    seen["its directory a link"] = tree()
    check("VB4 a link that Git tracks though .gitignore names it is in the lens by where it points, to a directory too; a file whose directory became a link is gone, and leaves "
          "the lens a tree (antigravity on #914)", None not in seen.values() and len(set(seen.values())) >= 5
          and len({seen[k] for k in ("to lib", "to away", "to nothing", "no link", "no file in it")}) == 5, seen)
    r2, _ = drift_repo()
    r2.commit("records after the acceptance: HEAD is not the accepted commit")
    shallow = r2.home / "shallow"
    git(r2.home, "clone", "-q", "--depth", "1", f"file://{r2.root}", str(shallow))
    full, thin = TG.render(RP.Repo(r2.root))["CLAIMS.md"], TG.render(RP.Repo(shallow))["CLAIMS.md"]
    lens_of = lambda t: t.split("\n")[2]  # noqa: E731
    check("VB2 a view's lens binds which acceptance commits the clone can read: a depth-1 clone of the same HEAD, which "
          "renders the accepted claim 'not this tree', gives another lens than the full clone, which renders it 'at this "
          "tree' (Codex 7f4a36c5 on G11: same root and lens, other bytes)",
          "checked at this tree" in full and "not this tree" in thin and lens_of(full) != lens_of(thin),
          (lens_of(full), lens_of(thin)))


def impact_foreign_verdict_cases():
    """--impact --across names a foreign attest or challenge on a version of the stale claim, which no lineage holds, as
    a record resting on it; the text answer ends with what binds it, as --json does (Codex 9319a330 on G14)."""
    r, L = drift_repo()
    base = r.commit("the claim, accepted")
    (r.root / "lib" / "code.py").write_text("X = 4\n")
    head = r.commit("the mutated file changes")
    other = Repo()
    said = other.attest("bob", L, verdict="accept")
    objected = other.put("bob", "challenge", {"statement": "there, an objection to the claim", "target": L}, refs=[L])
    home = {"repositories": {"here": {"path": str(r.root)}, "there": {"path": str(other.root)}}}
    m = IMP.impact(RP.Repo(r.root).report(), r.root, head, base, A.home_readings(home))
    seen = sorted((e["store"], e.get("record"), e.get("kind")) for e in (m["stale"] or [{}])[0].get("elsewhere", []))
    res = {"root": "a" * 64, "lens": "b" * 64, "checkout": {"tree": "c" * 40, "claims": True}}
    try:
        last = IMP.impact_lines(m, res).splitlines()[-1]
    except TypeError:                     # a text answer that takes no binding: a failure on the line below, not a crash
        last = None
    check("DR36 with Home's stores a foreign attest and a foreign challenge on the stale claim, in no lineage, are named "
          "as resting on it with store, kind and actor; the text answer's last line names root, lens and the checkout "
          "read, each in full (Codex 9319a330 on G14; ca975fe9: they were cut to 12 characters)",
          seen == sorted([("there", said, "attest"), ("there", objected, "challenge")]) and m["stores"] == ["there"]
          and last == f"root {'a' * 64} · lens {'b' * 64} · checkout tree {'c' * 40} with claims"
          and IMP.impact_lines(m).splitlines()[-1] != last, (seen, last))
    from warrant import bootstrap as BS
    far = Repo()
    sch = far.put("alice", "schema", dict(next(x for x in BS.SCHEMAS if x["name"] == "obligation@1"), name="foreign@1"), refs=[L])
    home2 = {"repositories": {"here": {"path": str(r.root)}, "far": {"path": str(far.root)}}}
    m2 = IMP.impact(RP.Repo(r.root).report(), r.root, head, base, A.home_readings(home2))
    got = sorted((e["store"], e.get("record"), e.get("kind")) for e in (m2["stale"] or [{}])[0].get("elsewhere", []))
    check("DR37 a counted schema in another store that cites the stale claim rests on it too: --across names it, with its "
          "store, as it names a foreign attest (Codex 692bdd73: it was reached and dropped, the answer complete)",
          got == [("far", sch, "schema")] and m2["stores"] == ["far"], (got, m2["stores"]))


def review_join_cases():
    r = review_repo()
    rp = RP.Repo(r.root)
    k = RP.load_key(str(r.seed("alice")), r.root)
    rp.file("alice", k, [R.record("entity", "alice", 0, {"state": "open", "repository": "s0fractal/warrant", "pr": 3,
                                                         "title": "t", "serves": []}, "pr-head@1")])
    sys.argv = ["review.py"]
    base = r.store.lines()                                        # alice files on two branches; the merge holds both
    r.entity("alice", "obligation@1", {"state": "open", "statement": "one branch", "serves": []})
    one = r.store.lines()
    r.store.write_lines(base)
    r.entity("alice", "obligation@1", {"state": "open", "statement": "the other", "serves": []})
    r.store.add_lines(one)
    forked, had, said, me = len(CH.loose(rp.view(), "alice")), r.store.lines(), io.StringIO(), ["--actor", "alice", "--key", str(r.seed("alice"))]
    with contextlib.redirect_stderr(said):
        RV.run(["--root", str(r.root), "head", "--pr", "3", *me])
    new = [json.loads(x)["record"] for x in r.store.lines() if x not in had]
    check("R01g `head` after a merge that forked its signer's chain files the head version alone, as the gate admits no "
          "`joined` attest of another lineage in a head's tail, and says how to take the branch in",
          forked == 1 and [(x["kind"], x["schema"]) for x in new] == [("entity", "pr-head@1")]
          and len(CH.loose(rp.view(), "alice")) == 1 and said.getvalue().startswith("1 branch(es) of alice's chain")
          and "`warrant join`, commit" in said.getvalue(), (forked, new, said.getvalue()))
    with contextlib.redirect_stderr(io.StringIO()):
        RV.run(["--root", str(r.root), "head", "--pr", "3", "--awaits", "test", *me])
    left = [x["body"].get("residual") for x in (json.loads(y)["record"] for y in r.store.lines()) if x["schema"] == "pr-head@1" and "commit" in x["body"]]
    check("R01h `head --awaits CHECK` says in the head version's residual which required check waits for the verdict; without it none does",
          sorted(left, key=str) == [None, ["awaits a verdict: test"]], left)
    with contextlib.redirect_stderr(io.StringIO()):
        RV.run(["--root", str(r.root), "head", "--pr", "3", "--awaits", "test", "--awaits-family", *me])
    both = [x["body"].get("residual") for x in (json.loads(y)["record"] for y in r.store.lines()) if x["schema"] == "pr-head@1" and "commit" in x["body"]]
    check("R01i `head --awaits-family` says in the residual, beside the checks named, that no silence merges this one",
          sorted(both, key=lambda x: len(x or ())) == [None, ["awaits a verdict: test"], ["awaits a verdict: test", GT.AWAITS_FAMILY]], both)
    RV.run(["--root", str(r.root), "open", "--pr", "4", "--title", "t", *me])
    check("R01c `open` after a merge that forked its signer's chain takes the loose tip in with a `joined` attest first, "
          "re-signing nothing: the fork is closed and the version lands on one chain",
          CH.loose(rp.view(), "alice") == [] and not CH.forks(rp.view())["open"], CH.forks(rp.view()))


def carried_head_case():
    r = review_repo()
    rp = RP.Repo(r.root)
    top = r.entity("alice", "pr-head@1", {"state": "open", "repository": "s0fractal/warrant", "pr": 3, "title": "t", "serves": []})
    sys.argv = ["review.py"]

    def head(who):
        try:
            RV.run(["--root", str(r.root), "head", "--pr", "3", "--actor", who, "--key", str(r.seed(who))])
        except (RP.Failed, ValueError) as e:
            return str(e)
        rep = rp.report()
        leaf = rep["_recs"][rep["lineages"][top]["leaf"]]
        return leaf["actor"], leaf["body"]["state"]
    first, before = head("alice"), head("bob")
    r.put("alice", "schema", RV.PR_HEAD_SCHEMA, lineage=rp.report()["schemas"]["pr-head@1"])
    after = [head("bob"), head("dave"), head("alice")]
    rep = rp.report()
    shown = RV.view(rep)
    bad = {c for c, _, _ in rep["problems"]} - {"LINEAGE_BACKDATED"}      # the fixture's clock is ahead of this one
    try:
        barred = RV._head_state(rp, "alice", argparse.Namespace(actor="bob", pr=3), {"states": None, "successors": {"carried": []}})       # a state it names no role for
    except RP.Failed as e:
        barred = str(e)
    s = Repo(git_init=True)                    # and by a rule of the schema's own on who files a head: `open` and `head` go by it, whoever opened the pull request
    s.profile["roles"]["roadmap/owner"] = ["carol"]
    s.write_config()
    asks = R.guard()
    s.put("alice", "schema", dict(RV.PR_HEAD_SCHEMA, states=dict(RV.PR_HEAD_SCHEMA["states"], open=asks), successors={"head": ["roadmap/owner"], "carried": []}),
          lineage=s.schemas["pr-head@1"])
    s.commit("a rule")
    ruled = []
    for who, *argv in (("alice", "open", "--pr", "9", "--title", "t"), ("alice", "head", "--pr", "9"), ("carol", "head", "--pr", "9")):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:
            ruled.append((RP.main(RV.run, ["--root", str(s.root), *argv, "--actor", who, "--key", str(s.seed(who))]), said.getvalue()))
    own = RP.Repo(s.root).report()
    lin = next((x for x in own["lineages"].values() if x["schema"] == "pr-head@1"), {"versions": []})
    check("R01f where the schema names who files a head, its holder does and who opened the pull request is refused and told who may; `open` waits for what the schema asks of it",
          [c for c, _ in ruled] == [0, 2, 0] and "lets only carol file #9" in ruled[1][1] and [(own["_recs"][v]["actor"], own["_recs"][v]["body"]["state"]) for v in lin["versions"]] == [("alice", "open"), ("carol", "head")], (ruled, lin))
    check("R01d `head` by another actor than the one who opened the pull request files `carried` when the store's schema has it and the "
          "actor holds its role, else it is refused unsigned; who opened it goes on with `head`, and no earlier head is lost",
          first == ("alice", "head") and "lets no other actor" in before and "lets no other actor" in barred and after[0] == ("bob", "carried") and "only a holder of pr/acceptor" in after[1]
          and after[2] == ("alice", "head") and len(rep["lineages"][top]["path"]) == 4 and "carried by bob" in shown and not bad,
          (first, before, after, rep["problems"], shown))
    here = RP.Repo(ROOT).report()
    filed = [x["body"] for x in here["_recs"].values() if x["kind"] == "schema" and x["body"].get("name") == "pr-head@1" and x["lineage"]]
    check("R01e the pr-head@1 this repository files as its next version is the one the tools write", filed in ([], [RV.PR_HEAD_SCHEMA]), filed)


def review_cases():
    r = review_repo()
    rp = RP.Repo(r.root)
    k = RP.load_key(str(r.seed("alice")), r.root)
    [root] = rp.file("alice", k, [R.record("entity", "alice", 0, {"state": "open", "repository": "s0fractal/warrant", "pr": 3,
                                                                    "title": "t", "serves": []}, "pr-head@1")])
    x1 = git(r.root, "rev-parse", "HEAD")
    sys.argv = ["review.py"]
    RV.run(["--root", str(r.root), "head", "--pr", "3", "--actor", "alice", "--key", str(r.seed("alice"))])
    rep = rp.report()
    h1 = rep["lineages"][root]["leaf"]
    hb = rep["_recs"][h1]["body"]
    check("R01 `head` files a head version naming the commit, its tree and the schema's guard",
          hb["state"] == "head" and hb["commit"] == x1 and hb["tree"] == git(r.root, "rev-parse", f"{x1}^{{tree}}")
          and rep["_recs"][h1]["guard"]["roles"] == ["pr/acceptor"])
    carried_head_case()
    test = {"file": "bug_test", "case": "F1", "patch": PATCH}
    f = r.put("bob", "challenge", {"target": h1, "statement": "P1 x", "severity": "P1", "what": "w", "where": [],
                                   "commit": x1, "tree": hb["tree"], "test": test}, "finding@1", refs=[h1])
    r.commit("finding")
    (r.root / "code.py").write_text("X = 2\n")
    x2 = r.commit("break it")
    v2 = r.entity("alice", "pr-head@1", {"state": "head", "commit": x2, "tree": git(r.root, "rev-parse", f"{x2}^{{tree}}")}, lineage=h1)
    rep = rp.report()
    todo = [(c, h) for c, h, _ in RV.to_replay(rep, {"carol"})]
    check("R02 a finding's test is due for replay at each head version from its target on", todo == [(f, h1), (f, v2)], todo)
    verdicts = (RV.run_test(r.root, "bug_test", "F1", PATCH), RV.run_test(r.root, "bug_test", "F3", PATCH),
                RV.run_test(r.root, "bug_test", "F9", PATCH))
    check("R03 a test's verdict is its own case's line: FAIL reproduces, ok does not, absent is no result (another case's FAIL is not)",
          verdicts == ("reproduces", "does_not_reproduce", "no_result") and not (r.root / "tests" / "bug_test.py").exists(), verdicts)
    denied = [RV.run_test(r.root, "bug_test", "F1", JAILED.replace("@@LINE@@", x)) for x in (
        "PermissionError: [Errno 1] Operation not permitted", "Error: listen EPERM: operation not permitted 127.0.0.1",
        "PermissionError: [Errno 13] Permission denied: 'x'")]
    check("R03b a run its jail refused (a test that could not bind or connect: the waker's sandbox denies network) is "
          "denied, not no result; another permission error is still no result", denied == [RV.DENIED, RV.DENIED, "no_result"], denied)
    wide = PATCH.replace("+++ b/tests/bug_test.py", "+++ b/code.py")
    check("R04 a finding's test may add one new file under tests/, nothing else",
          RV.finding_test({"test": test}) and RV.finding_test({"test": dict(test, patch=wide)}) is None
          and RV.finding_test({"test": dict(test, patch=PATCH + PATCH.replace("bug_test", "two_test"))}) is None)
    printed = "\n".join(("+import sys", "+print('FAIL F1: it is there')", "+print('ok F3:')", "+print('FAIL F33: another')", "+print('FAILF5: no')")) + "\n"
    colon = "--- /dev/null\n+++ b/tests/bug_test.py\n@@ -0,0 +1,5 @@\n" + printed
    said = [RV.run_test(r.root, "bug_test", c, colon) for c in ("F1", "F3", "F33", "F5", "F")]
    check("R03c a colon after the case is no part of its name: `FAIL F1: ...` reproduces, `ok F3:` does not; another case's name is still another's",
          said == ["reproduces", "does_not_reproduce", "reproduces", "no_result", "no_result"], said)
    base = r.commit("before the replays")
    ran = {"commit": x2, "tree": git(r.root, "rev-parse", f"{x2}^{{tree}}"), "code": RP.checker_code(x2, r.root),
           "env": {"python": "3.11.9", "cryptography": "46.0.0"}, "test": "bug_test:F1", "window": [1, 2]}
    r.put("carol", "attest", {"target": f, "verdict": "reproduces", "on": v2, **ran}, refs=[f, v2])
    true = r.commit("a true replay")
    ok = refused_code(RV.verify, rp, base)
    r.put("carol", "attest", {"target": f, "verdict": "does_not_reproduce", "on": v2, **ran}, refs=[f, v2])
    r.commit("a false replay")
    why = refused_code(RV.verify, rp, true)
    check("R05 CI re-executes every replay new since the base at its commit and refuses a different result",
          ok is None and why is not None and why.startswith("REPLAY_DIFFERS") and "re-executed reproduces" in why, (ok, why))
    r.put("carol", "attest", {"target": f, "verdict": "reproduces", "on": v2, **dict(ran, code="0" * 64)}, refs=[f, v2])
    late = r.commit("a replay naming other code")
    why = refused_code(RV.verify, rp, late + "^")
    check("R07 CI refuses a replay whose code is not the replayer's code at the commit it names", why is not None and "CODE_DIFFERS" in why, why)
    r.put("carol", "attest", {"target": f, "verdict": "does_not_reproduce", "on": v2,
                              **dict(ran, commit=x1, tree=hb["tree"], code=RP.checker_code(x1, r.root))}, refs=[f, v2])
    off = r.commit("a replay of the second head run at the first head's commit")
    why = refused_code(RV.verify, rp, off + "^")
    check("R09 CI refuses a replay that names a commit other than its head version's", why is not None and "REPLAY_NOT_DUE" in why, why)
    r.trust["keys"][RV.REPLAYER] = [CHECKER_KEY.public]
    r.profile["roles"]["replayer"] = sorted(["carol", RV.REPLAYER])
    r.write_config()
    f2 = r.put("bob", "challenge", {"target": v2, "statement": "P1 y", "severity": "P1", "what": "w", "where": [],
                                    "commit": x2, "tree": ran["tree"], "test": test}, "finding@1", refs=[v2])
    r.commit("a second finding")
    out = subprocess.run([sys.executable, "-B", "-m", "warrant.review", "--root", str(r.root), "replay", "--key", "-"],
                         input=CHECKER_KEY.seed_hex() + "\n", capture_output=True, text=True, cwd=ROOT, timeout=120)
    got = [x for x in rp.report()["_recs"].values() if x["actor"] == RV.REPLAYER]
    me = json.loads(subprocess.run([sys.executable, "-B", "-m", "warrant.review", "--root", str(ROOT), "identity"], capture_output=True,
                                   text=True, check=True, cwd=ROOT).stdout)
    check("R08 the replayer signs each replay as `review-replayer`, naming the code that ran (its own tool's) and its environment",
          out.returncode == 0 and len(got) == 1 and got[0]["body"]["target"] == f2 and got[0]["body"]["on"] == v2
          and got[0]["body"].get("code") == me["code"] and got[0]["body"].get("env") == me["env"], (out.stderr[-300:], got))
    check("R08c a finding's test at a head whose code this checkout does not hold is said not run, never skipped in "
          "silence (Codex on #501)", "holds another head's code" in out.stdout, out.stdout[-400:])
    f3 = r.put("bob", "challenge", {"target": v2, "statement": "P1 z", "severity": "P1", "what": "w", "where": [],
                                    "commit": x2, "tree": ran["tree"], "test": {"file": "bug_test", "case": "F1",
                                    "patch": JAILED.replace("@@LINE@@", "PermissionError: [Errno 1] Operation not permitted")}},
               "finding@1", refs=[v2])
    r.commit("a finding whose test its jail refuses")
    out3 = subprocess.run([sys.executable, "-B", "-m", "warrant.review", "--root", str(r.root), "replay", "--key", "-"],
                          input=CHECKER_KEY.seed_hex() + "\n", capture_output=True, text=True, cwd=ROOT, timeout=120)
    on3 = [x for x in rp.report()["_recs"].values() if x["actor"] == RV.REPLAYER and x["body"]["target"] == f3]
    check("R08b a replay its jail refused is not filed: no attest on that finding, and the run says it was not run",
          out3.returncode == 0 and on3 == [] and f"not run {f3[:12]}" in out3.stdout, (out3.stdout[-300:], out3.stderr[-300:], on3))
    carrier_cases(r)
    try:
        RP.identity(ROOT)
        refused = False
    except RP.Failed as e:
        refused = e.code == "IDENTITY"
    check("R06 a checker identity is refused when a module loaded from the repository is not hashed", refused)
    link, codes = Path(tempfile.mkdtemp()) / "link", []
    link.symlink_to(ROOT)
    for named in (".", link):
        with contextlib.chdir(ROOT):
            try:
                codes.append(RP.identity(named)["code"])
            except RP.Failed as e:
                codes.append(e.code)
    check("DL19 so it is when the repository is named from where one stands, or by a link to it", codes == ["IDENTITY"] * 2, codes)
    shutil.rmtree(link.parent, ignore_errors=True)


def carrier_cases(r):
    """In a repository that carries the package's source, a checker's code is the package at the commit it names, not
    the one running; the commands run on the checkout they are started in (the package from elsewhere: PYTHONPATH)."""
    out = subprocess.run([sys.executable, "-B", "-m", "warrant.review", "head", "--pr", "3", "--actor", "alice", "--key",
                          str(r.seed("alice"))], cwd=r.root, capture_output=True, text=True,
                         env={**{k: v for k, v in os.environ.items() if k != "WARRANT_REPO_ROOT"}, "PYTHONPATH": str(ROOT)})
    rep = RP.Repo(r.root).report()
    here = git(r.root, "rev-parse", "HEAD")
    heads = [v for v in rep["_recs"].values() if v["schema"] == "pr-head@1" and v["body"].get("commit") == here]
    check("R11 the review commands run on the checkout around the current directory: its store, its repository's name "
          "and its HEAD", out.returncode == 0 and len(heads) == 1, (out.stdout[-200:], out.stderr[-300:]))
    out = subprocess.run([sys.executable, "-B", "-m", "warrant.review", "--root", str(r.root), "due", "--base", here, "--json"],
                         cwd=ROOT, capture_output=True, text=True, timeout=60)
    check("R12 `due` at a base with no .warrant/merge.json is refused, exit 2 (the waker goes on to the roadmap's closures)",
          out.returncode == 2 and out.stderr.startswith("REFUSED BASE_CONFIG .warrant/merge.json"), (out.returncode, out.stderr[-300:]))
    shutil.copytree(ROOT / "warrant", r.root / "warrant", ignore=shutil.ignore_patterns("__pycache__"))
    with open(r.root / "warrant" / "repo.py", "a") as f:
        f.write("# another package\n")
    x = r.commit("a package that differs from the running one")
    body = {"commit": x, "tree": git(r.root, "rev-parse", f"{x}^{{tree}}"), "env": {"python": "3.11.9", "cryptography": "46.0.0"}}
    running = RP.checker_problem(dict(body, code=RP.package_code()), r.root)
    carried = RP.checker_problem(dict(body, code=RP.code_at(x, r.root)), r.root)
    check("R10 in a repository that carries the package, a checker's code must be the package at the commit it names, "
          "not the package that runs", running is not None and "CODE_DIFFERS" in running and carried is None, (running, carried))
    # R18: `warrant.review join` takes in open chain forks append-only and is idempotent.
    rf = Repo()
    g_join = rf.entity("alice", "goal@1", {"state": "open", "key": "GJ", "text": "join forks"})
    head0 = E.head(rf.store.snapshot(), rf.trust, "alice")["id"]
    fork_lines = []
    for k, dt in (("a", 10), ("b", 11)):
        rec = R.record("entity", "alice", rf.t + dt,
                       {"state": "open", "statement": f"branch {k}", "answers": g_join, "serves": []},
                       "obligation@1", prev=head0, refs=[g_join])
        _, raw_ln = R.line(rec, KEYS["alice"])
        fork_lines.append(raw_ln)
    rf.store.write_lines(rf.store.lines() + fork_lines)
    j_before = CH.forks(RP.Repo(rf.root).view())["open"]
    j_rc1, j_out1 = cli(rf.root, "review", "--root", str(rf.root), "join", "--actor", "alice", "--key", str(rf.seed("alice")))
    j_rc2, j_out2 = cli(rf.root, "review", "--root", str(rf.root), "join", "--actor", "alice", "--key", str(rf.seed("alice")))
    j_doc1, j_doc2 = json.loads(j_out1), json.loads(j_out2)
    j_after = CH.forks(RP.Repo(rf.root).view())["open"]
    check("R18 `warrant review join` files append-only `joined` attests clearing open chain forks idempotently",
          len(j_before) == 1 and j_rc1 == 0 and j_doc1.get("joined") == 1 and len(j_doc1.get("filed", [])) == 1
          and j_after == [] and j_rc2 == 0 and j_doc2 == {"filed": [], "joined": 0},
          (j_before, j_doc1, j_doc2, j_after))
    # R19: `warrant.review due` accepts branch/ref names via _resolve_base, leaving flags/unknowns for gate to refuse.
    due_head = refused_code(RV.run, ["--root", str(r.root), "due", "--base", "HEAD", "--json"])
    due_bad = refused_code(RV.run, ["--root", str(r.root), "due", "--base", "no-such-ref", "--json"])
    check("R19 `warrant review due` resolves branch/ref names via _resolve_base and refuses unknown refs as GATE_INPUT",
          RV._resolve_base(r.root, "HEAD") == x and RV._resolve_base(r.root, x) == x
          and RV._resolve_base(r.root, "--bad") == "--bad"
          and RV._resolve_base(r.root, "no-such-ref") == "no-such-ref"
          and due_head is not None and due_head.startswith("BASE_CONFIG")
          and due_bad is not None and due_bad.startswith("GATE_INPUT"),
          (due_head, due_bad, x))
    # R19b: all four gate entry points keep strict 40-hex SHAs and give an actionable git rev-parse hint on non-SHA inputs.
    gate_rv = refused_code(RV.run, ["--root", str(r.root), "gate", "--base", "HEAD", "--json"])
    gate_msgs = [gate_rv]
    for cmd, flag in (("due", "--base"), ("gate", "--base"), ("brakes", "--at")):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = GT.main(["--root", str(r.root), cmd, flag, "HEAD"])
        gate_msgs.append((rc, err.getvalue()))
    check("R19b `review gate`, `gate due`, `gate gate` and `gate brakes` refuse non-SHA refs with GATE_INPUT and an actionable hint",
          gate_rv is not None and gate_rv.startswith("GATE_INPUT")
          and "40-char commit SHA" in gate_rv and "git rev-parse" in gate_rv
          and all(isinstance(item, tuple) and item[0] == 2 and "REFUSED GATE_INPUT" in item[1]
                  and "40-char commit SHA" in item[1] and "git rev-parse" in item[1]
                  for item in gate_msgs[1:]),
          gate_msgs)


def roadmap_cases():
    r = Repo()
    g = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "goal"})
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "owed", "answers": g, "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "owed", "answers": g, "serves": [], "evidence": []}, lineage=o)
    rp = RP.Repo(r.root)
    due = RM.due(rp.report(), r.profile, "bob")
    r.attest("bob", d)
    after = RM.due(rp.report(), r.profile, "bob")
    check("P01 a closure waiting for the acceptor is due for it, with its goal; once accepted, no longer",
          [(x["closure"], x["duty"], x["goal"]) for x in due] == [(d, o, "G1")] and after == [], due)
    r.entity("alice", "obligation@1", {"state": "open", "statement": "stray", "answers": o, "serves": []})
    check("P02 an obligation answering no goal is a roadmap problem", len(RM.check(rp.report())) == 1)
    v = Repo()
    for key in ("G10", "EXP-ADOPT-1", "G2", "G", "9 lives"):
        v.entity("alice", "goal@1", {"state": "open", "key": key, "text": f"goal {key}"})
    try:
        heads = [ln.split(" (")[0][3:] for ln in RM.view(RP.Repo(v.root).report()).splitlines() if ln.startswith("## ")]
    except ValueError as e:
        heads = f"view raised {e}"
    check("P02b the roadmap view names every goal whatever its key: G<number> ones in the order of their numbers, then "
          "the others by their key (a goal keyed EXP-ADOPT-1 ended the view: int() of what was left of the key)",
          heads == ["G2", "G10", "9 lives", "EXP-ADOPT-1", "G"], heads)
    r = Repo()
    rp = RP.Repo(r.root)
    g = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "goal"})
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "old words", "answers": g, "serves": []})
    tool = lambda *argv: RP.main(RM.run, ["--root", str(r.root), *argv])           # noqa: E731
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:
        by_other = tool("revise", "--obligation", o, "--statement", "x", "--actor", "bob", "--key", str(r.seed("bob")))
        by_root = tool("revise", "--obligation", o, "--statement", "new words", "--actor", "alice", "--key", str(r.seed("alice")))
    rep = rp.report()
    lin = rep["lineages"][o]
    told, was = [], r.store.lines()
    who = ("--actor", "alice", "--key", str(r.seed("alice")))
    for argv in (("close", "--obligation", o, "--evidence", "it was seen to work"), ("close", "--obligation", o, "--requires", o[:12]),
                 ("oblige", "--goal", "G1", "--statement", "s", "--serves", o[:12])):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            told.append((tool(*argv, *who), f"REFUSED ID {argv[-2]} takes the whole id of a record" in err.getvalue(), "--established" in err.getvalue()))
    check("P03i an option that takes ids refuses a sentence or a prefix by the option's name, and says where a sentence goes; nothing is filed",
          told == [(2, True, True), (2, True, False), (2, True, False)] and r.store.lines() == was, told)
    check("P03 `revise` files an open version with the new statement by the lineage's root actor, and refuses anyone else",
          by_other == 2 and "only that actor revises it" in said.getvalue() and by_root == 0 and lin["state"] == "open" and len(lin["versions"]) == 2
          and rep["_recs"][lin["effective"]]["body"]["statement"] == "new words", (by_other, by_root, lin))
    s = Repo()                                          # Codex ba70e43b on #906: who files the next version is the schema's to say
    was = next(x["body"] for x in RP.Repo(s.root).report()["_recs"].values() if x["kind"] == "schema" and x["body"]["name"] == "obligation@1")
    s.put("alice", "schema", dict(was, successors=dict(was["successors"], open=["roadmap/acceptor"], done=["roadmap/acceptor"])), lineage=s.schemas["obligation@1"])
    s.profile["roles"]["roadmap/acceptor"] = ["bob"]
    s.write_config()
    duty = s.entity("alice", "obligation@1", {"state": "open", "statement": "old words", "serves": []})
    does = lambda who, *argv: RP.main(RM.run, ["--root", str(s.root), *argv, "--obligation", duty, "--actor", who, "--key", str(s.seed(who))])           # noqa: E731
    waits = RM.unreachable(RP.Repo(s.root).report(), s.profile, s.t + 40 * 86400).get(duty, {})
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:
        got = [does(who, *argv) for who in ("alice", "bob") for argv in (("revise", "--statement", "new words"), ("close", "--established", "x"))]
    check("P03c where the schema names roles for the next version, a holder of them files it whoever began the duty, and its root's actor is told so and refused; the view waits for the holder",
          got == [2, 2, 0, 0] and all(f"only a holder of roadmap/acceptor {x} it" in said.getvalue() for x in ("revises", "closes")) and (waits.get("actor"), waits.get("act")) == ("bob", "close"),
          (got, said.getvalue(), waits))
    got = {}                                            # Codex d597a0b1, fd7a5e25 on #906: a schema that asks no guard of `done`, and one that lets nobody enter it
    for name, states, done in (("bare", {"done": None}, ["roadmap/acceptor"]), ("shut", {}, []), ("less", None, None)):      # and one with no such state (185144be)
        s = Repo()
        s.put("alice", "schema", dict(was, states=dict(was["states"], **states), successors=dict(was["successors"], open=["roadmap/acceptor"], done=done)) if states is not None else
              dict(was, states={k: g for k, g in was["states"].items() if k != "done"}, closed=[], successors=dict(was["successors"], open=["roadmap/acceptor"])),
              lineage=s.schemas["obligation@1"])
        s.profile["roles"]["roadmap/acceptor"] = ["bob"]
        s.write_config()
        one, two = (s.entity("alice", "obligation@1", {"state": "open", "statement": x, "serves": []}) for x in ("one", "two"))
        away = {x["act"] for x in RM.unreachable(RP.Repo(s.root).report(), s.profile, s.t + 40 * 86400).values()}
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            codes = [RP.main(RM.run, ["--root", str(s.root), "close", "--obligation", x, "--established", "x", *more, "--actor", "bob", "--key", str(s.seed("bob"))])
                     for x, more in ((two, ("--requires", one)), (one, ()))]
        rep = RP.Repo(s.root).report()
        leaves = [rep["_recs"][rep["lineages"][x]["leaf"]]["guard"] for x in (one, two)]
        got[name] = away, codes, [rep["lineages"][x]["state"] for x in (one, two)], [g and (g["quorum"], g["requires"]) for g in leaves], one
    s = Repo()
    s.put("alice", "schema", dict(was, states=dict(was["states"], open=R.guard())), lineage=s.schemas["obligation@1"])
    s.entity("alice", "goal@1", {"state": "open", "key": "G", "text": "x"})
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:
        begun = RP.main(RM.run, ["--root", str(s.root), "oblige", "--goal", "G", "--statement", "x", "--actor", "alice", "--key", str(s.seed("alice"))])
    check("P03f `oblige` files the guard the schema asks of an open obligation", begun == 0, said.getvalue())
    check("P03d `close` files a version with no guard where the schema asks none of `done`, and with what it is to wait for where that is named; where nobody may enter `done`, or there is no such state, "
          "the one who may go on is told to revise, not to close",
          got["bare"][:3] == ({"close"}, [0, 0], ["done", "done"]) and got["bare"][3] == [None, (0, [got["bare"][4]])]
          and got["shut"][:3] == got["less"][:3] == ({"revise"}, [2, 2], ["open", "open"]), got)
    bare = {"schemas": {"x@1": "i"}, "_recs": {"i": {"body": {"states": None}}}}
    check("P03e the least guard of a state is none where the schema names no states, or not this one, or is not counted",
          [RP.least_guard(bare, n, "done") for n in ("x@1", "y@1")] == [None, None]
          and RP.least_guard({"schemas": {"x@1": "i"}, "_recs": {"i": {"body": {"states": {"open": {}}}}}}, "x@1", "done") is None)
    lines = (r.dot / "records.jsonl").read_bytes()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:
        closed = tool("close", "--obligation", o, "--established", "x", "--actor", "bob", "--key", str(r.seed("bob")))
    check("P03b `close` by anyone but the lineage's root actor is refused before it is signed: the assessment would exclude it",
          closed == 2 and "only that actor closes it" in said.getvalue() and (r.dot / "records.jsonl").read_bytes() == lines, (closed, said.getvalue()))
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:
        by_holder = tool("release", "--obligation", o, "--reason", "r", "--actor", "alice", "--key", str(r.seed("alice")))
        by_owner = tool("release", "--obligation", o, "--reason", "no longer wanted", "--actor", "dave", "--key", str(r.seed("dave")))
    rep = rp.report()
    lin = rep["lineages"][o]
    check("P04 `release` files the released version by a roadmap/owner, its reason as the residual, and refuses the holder",
          by_holder == 2 and "only a holder of roadmap/owner releases it, and alice is none" in said.getvalue() and by_owner == 0 and lin["state"] == "released"
          and rep["_recs"][lin["effective"]]["body"].get("residual") == ["no longer wanted"], (by_holder, by_owner, lin))

    r = Repo()
    rp = RP.Repo(r.root)
    tool = lambda *argv: RP.main(RM.run, ["--root", str(r.root), *argv])           # noqa: E731
    g = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "goal"})
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        tool("oblige", "--goal", "G1", "--statement", "before", "--actor", "alice", "--key", str(r.seed("alice")))
    r.put("alice", "schema", RM.OBLIGATION2_SCHEMA)                    # the receiver counts obligation@2 from here
    r.profile["roles"]["roadmap/acceptor"] = ["bob", "dave"]          # the releasing owner also an acceptor
    r.write_config()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        tool("oblige", "--goal", "G1", "--statement", "after", "--actor", "alice", "--key", str(r.seed("alice")))
    rep = rp.report()
    by = {rep["_recs"][L]["body"]["statement"]: L for L, lin in rep["lineages"].items() if lin["schema"] in RM.OBLIGATIONS}
    old, new = by.get("before"), by.get("after")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        tool("release", "--obligation", old, "--reason", "r1", "--actor", "dave", "--key", str(r.seed("dave")))
        tool("release", "--obligation", new, "--reason", "r2", "--actor", "dave", "--key", str(r.seed("dave")))
    rep = rp.report()
    leaf = rep["lineages"][new]["leaf"]
    r.attest("dave", leaf)                                               # the releaser's own acceptance
    own = rp.report()["lineages"][new]
    due_bob = {x["closure"]: x["state"] for x in RM.due(rp.report(), r.profile, "bob") if "state" in x}
    r.attest("bob", leaf)
    done = rp.report()["lineages"][new]
    check("P05 obligation@2: once the receiver counts it, `oblige` files on it (an earlier lineage stays obligation@1); its "
          "release waits for a roadmap/acceptor other than the releasing owner, whose own acceptance does not count, is due "
          "for that acceptor, with its state, and then takes effect; an obligation@1 release takes effect as filed (d485438a)",
          rep["lineages"][old]["schema"] == "obligation@1" and rep["lineages"][new]["schema"] == "obligation@2"
          and rep["lineages"][old]["state"] == "released" and own["state"] == "open" and due_bob.get(leaf) == "released"
          and done["state"] == "released" and done["effective"] == leaf,
          (rep["lineages"].get(old, {}).get("state"), own.get("state"), due_bob, done.get("state")))

    def checked(text):
        """`roadmap check` with .warrant/merge.json as `text`: (status, whether it names the release)."""
        (r.dot / "merge.json").write_text(text)
        code, out = cli(r.root, "roadmap", "--root", str(r.root), "check")
        return code, f"PROBLEM release {leaf[:12]} by dave" in out
    fam = lambda **af: checked(json.dumps({"actor_families": af}))      # noqa: E731
    got = {"another family": fam(dave="anthropic", bob="openai"), "the same family": fam(dave="anthropic", bob="anthropic"),
           "the acceptor's not declared": fam(dave="anthropic"), "the releaser's not declared": fam(bob="openai"),
           "a holder of no role is another's": fam(dave="anthropic", bob="anthropic", alice="openai"),
           "none declared": checked("{}")}
    r.attest("alice", leaf)
    got["and accepts it"] = fam(dave="anthropic", bob="anthropic", alice="openai")
    broken = [checked(x)[0] for x in ("{", "[]", '{"actor_families": {"bob": 1}}')]
    (r.dot / "merge.json").unlink()
    bare = cli(r.root, "roadmap", "--root", str(r.root), "check")[0]
    check("P05b `roadmap check`, which CI requires, names a release in force that no roadmap/acceptor of another family than the "
          "releasing actor's accepted, by the families merge.json declares (one not declared is not known to be another); with "
          "none declared it checks nothing, and a file it cannot read is refused (Codex 10bb8dab)",
          got == {"another family": (0, False), "the same family": (1, True), "the acceptor's not declared": (1, True),
                  "the releaser's not declared": (1, True), "a holder of no role is another's": (1, True), "none declared": (0, False),
                  "and accepts it": (1, True)} and broken == [2, 2, 2] and bare == 0, (got, broken, bare))
    reconcile_cases()
    standing_cases()


def git_merge_cases():
    """P06f: a merge no one filed an observation of (the gate's) is read from Git (2026-12-15: this repository's sweep
    had seen none since 2026-11-14)."""
    r, hour = Repo(), 3600
    git(r.root, "init", "-q", "-b", "master")
    tree, t0 = git(r.root, "write-tree"), r.t

    def commit(hours, *parents):
        who = {f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER")
               for k, v in (("NAME", "t"), ("EMAIL", "t@t"), ("DATE", f"{t0 + hours * hour} +0000"))}
        return subprocess.run(["git", "-C", str(r.root), "commit-tree", tree, "-m", f"at {hours}", *(x for p in parents for x in ("-p", p))],
                              capture_output=True, text=True, check=True, env=dict(os.environ, **who)).stdout.strip()
    base = commit(0)
    work = commit(1, base)
    unmerged = commit(2, work)
    merge = commit(10, base, work)
    git(r.root, "update-ref", "refs/heads/master", commit(30, merge))
    oblige = lambda s: r.entity("alice", "obligation@1", {"state": "open", "statement": s, "serves": []})  # noqa: E731

    def pull(n, serves, *commits):
        top = r.entity("alice", "pr-head@1", {"state": "open", "pr": n, "title": f"pr {n}", "serves": [serves]})
        at = top
        for c in commits:
            r.t += 1
            at = r.entity("alice", "pr-head@1", {"state": "head", "commit": c, "tree": tree}, lineage=at)
        return at
    before, after, partly, seen = (oblige(s) for s in ("served", "revised after the merge", "its last head is not merged", "observed"))
    pull(1, before, work)
    pull(2, after, base, work)
    pull(3, partly, work, unmerged)
    r.attest("bob", pull(4, seen), verdict="merged")
    r.t = t0 + 5 * hour                             # after the commit was made, before it was merged
    r.entity("alice", "obligation@1", {"state": "open", "statement": "served, revised in between", "serves": []}, lineage=before)
    r.t = t0 + 20 * hour                            # after the merge, before master's next commit
    r.entity("alice", "obligation@1", {"state": "open", "statement": "what is still owed", "serves": []}, lineage=after)
    code, out = cli(r.root, "roadmap", "--root", str(r.root), "reconcile", "--now", str(t0 + 40 * hour), "--json")
    got = {x["id"]: x["pulls"] for x in json.loads(out)["reconcile"] if x["kind"] == "CLOSE"} if code == 0 else out
    check("P06f `reconcile` reads merges from HEAD's history: a pull request whose last head is in it was merged when the "
          "first-parent commit that brought it was made, with no `merged` observation; one whose last head is not was "
          "not; an observation still counts where Git shows no merge", got == {before: [1], seen: [4]}, got)
    newest = json.loads(out)["merges"] if code == 0 else out
    # P06i (Codex on the closure of b9345594, 2026-12-17): a merged pull request kept an obligation revised after it out of IDLE for good
    fresh, r.t = oblige("a pull request is at work on it"), t0 + 30 * RM.DAY
    pull(5, fresh, unmerged)

    def idle(day):
        code, out = cli(r.root, "roadmap", "--root", str(r.root), "reconcile", "--now", str(t0 + day * RM.DAY), "--json")
        return {x["id"] for x in json.loads(out)["reconcile"] if x["kind"] == "IDLE"} if code == 0 else out
    idles = [idle(d) for d in (10, 31, 60)]
    check("P06i an open obligation is IDLE once it and every pull request that serves it are untouched for the window: the one "
          "revised after its pull request was merged too, and one whose unmerged pull request was left; not while one is at work",
          idles == [set(), {after, partly}, {after, partly, fresh}], (idles, after, partly, fresh))
    # P06g (MAN-1, IM-1 and the duty of 3.0.0a11, 2026-12-15): the pull request that filed an obligation, or revised it,
    # and left it open is not what answers it. Real commits here: each merge brings the store as it then stood.
    r = Repo()
    git(r.root, "init", "-q", "-b", "master")
    (r.dot / "records.jsonl").touch()

    def land(n, serves, *made):
        """PR n, its branch holding what `made` filed and its own records, merged into master."""
        git(r.root, "switch", "-q", "-c", f"pr{n}")
        serves = serves or [f(r) for f in made]
        (r.root / "work").write_text(str(n))
        git(r.root, "add", "-A")
        git(r.root, "commit", "-q", "-m", f"work {n}")
        head = git(r.root, "rev-parse", "HEAD")
        top = r.entity("alice", "pr-head@1", {"state": "open", "pr": n, "title": f"pr {n}", "serves": serves})
        r.entity("alice", "pr-head@1", {"state": "head", "commit": head, "tree": tree}, lineage=top)
        git(r.root, "add", "-A")
        git(r.root, "commit", "-q", "-m", f"records {n}")
        git(r.root, "switch", "-q", "master")
        r.t += 60                                   # merged after its records were filed; world.git gives one fixed date
        who = {f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER")
               for k, v in (("NAME", "t"), ("EMAIL", "t@t"), ("DATE", f"{r.t} +0000"))}
        subprocess.run(["git", "-C", str(r.root), "merge", "-q", "--no-ff", "-m", f"merge {n}", f"pr{n}"],
                       capture_output=True, check=True, env=dict(os.environ, **who))
        return serves[0]
    git(r.root, "add", "-A")
    git(r.root, "commit", "-q", "-m", "base")
    filed = land(1, [], lambda r: r.entity("alice", "obligation@1", {"state": "open", "statement": "filed here", "serves": []}))

    def sweep(days):
        code, out = cli(r.root, "roadmap", "--root", str(r.root), "reconcile", "--now", str(r.t + days * RM.DAY), "--json")
        return [(x["kind"], x["id"], x.get("pulls")) for x in json.loads(out)["reconcile"] if x["kind"] in ("CLOSE", "IDLE")] if code == 0 else out
    alone, later = sweep(1), sweep(30)
    land(2, [filed])
    served = sweep(1)
    check("P06g a pull request whose own merge brought an obligation's last version is not listed as answering it: filed "
          "and left open it is no CLOSE, and IDLE once the window passes; the next pull request that serves it is a CLOSE",
          (alone, later, served) == ([], [("IDLE", filed, None)], [("CLOSE", filed, [2])]), (alone, later, served))
    code, out = cli(r.root, "roadmap", "--root", str(r.root), "reconcile", "--now", str(r.t))
    _, two = cli(r.root, "roadmap", "--root", str(r.root), "reconcile", "--now", str(r.t), "--json")
    bare = Repo()
    _, none = cli(bare.root, "roadmap", "--root", str(bare.root), "reconcile", "--now", str(bare.t))
    check("P06h `reconcile` says how far it saw: the merges read from Git and the newest one's time, or that there were none",
          newest == {"git": 2, "newest": t0 + 10 * hour, "unread": 0} and json.loads(two)["merges"] == {"git": 2, "newest": r.t, "unread": 0} and f"; 2 merge(s) read from Git, newest {time.strftime('%Y-%m-%d', time.gmtime(r.t))}" in out
          and "; 0 merge(s) read from Git, none" in none, (newest, two, out[-200:], none))


def standing_cases():
    """An author who disagrees with a challenge goes on under their own word (antigravity, WAR-11): an answer, not a retreat."""
    from warrant import roadmap as RM
    day = 86400
    s = Repo()
    ob = s.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    dv = s.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": [], "evidence": []}, lineage=ob)
    c1, c2 = (s.put("bob", "challenge", {"target": dv, "statement": x}, refs=[dv]) for x in ("not done", "nor that"))
    at = lambda: [x.get("challenges") for x in RM.reconcile(RP.Repo(s.root).report(), s.t + day) if x["kind"] == "ANSWER"]  # noqa: E731
    was = s.report()["lineages"][ob]
    s.attest("eve", dv, verdict="stand", answers=c1, reason="not hers to say")
    s.attest("alice", dv, verdict="stand", answers=c1)
    s.attest("alice", dv, verdict="stand", answers=c1, reason=" ")
    s.attest("alice", dv, verdict="disagree", answers=c1, reason="another word")
    unmoved = at()
    s.attest("alice", dv, verdict="stand", answers=c1, reason="the condition asks for less:\nI go on")
    one = at()
    s.attest("alice", dv, verdict="stand", answers=c2, reason="nor for that")
    both, seen, now = at(), RM.view(RP.Repo(s.root).report()), s.report()["lineages"][ob]
    check("P06r an author who stands by a challenged version and says why has answered: reconcile asks no more about that challenge, and still "
          "about another; without a reason, by another actor or under another word it is no answer. The view gives the reason in "
          "one line, and the lineage's state and reliance stay what the challenge made them",
          unmoved == [sorted([c1, c2])] and one == [[c2]] and both == [] and f"alice stands against {c1[:12]}: the condition asks for less: I go on" in seen
          and (was["state"], was["reliance"]) == (now["state"], now["reliance"]) and now["state"] == "open", (unmoved, one, both, was["reliance"], now["reliance"]))


def unreachable_cases():
    """What waits for one actor who has gone silent is said to wait for that actor (a98d5c702389): shown, never moved."""
    from warrant import roadmap as RM
    s, day = Repo(), 86400
    s.profile["roles"]["challenger"] = ["carol"]
    s.write_config()
    duty = lambda who, what, **kw: s.entity(who, "obligation@1", {"state": "open", "statement": what, "serves": []}, **kw)  # noqa: E731
    done = lambda who, what, root, **kw: s.entity(who, "obligation@1", {"state": "done", "statement": what, "serves": [], "evidence": []},  # noqa: E731
                                                  lineage=root, **kw)
    first, t0 = duty("alice", "hers to close"), s.t
    argued = duty("alice", "challenged")
    a2 = done("alice", "challenged", argued)
    s.put("carol", "challenge", {"target": a2, "statement": "not done"}, refs=[a2])
    settled = duty("alice", "accepted")
    s.attest("bob", done("alice", "accepted", settled))
    s.t = t0 + 15 * day
    waits = duty("carol", "waits for bob")
    w2 = done("carol", "waits for bob", waits)
    after = duty("carol", "after the other")
    done("carol", "after the other", after, requires=[w2])
    own = duty("bob", "bob is back")
    b2 = done("bob", "bob is back", own)
    def look(now, acceptors=("bob",)):
        return RM.unreachable(RP.Repo(s.root).report(), {"roles": {"roadmap/acceptor": list(acceptors)}}, now)
    now = s.t + 14 * day
    early, late = look(now - 2 * day), look(now)
    want = {first: ("alice", "close", first), argued: ("alice", "answer", a2), waits: ("bob", "accept", w2)}
    of = lambda got: {k: (x["actor"], x["act"], x["on"]) for k, x in got.items() if k in (first, argued, settled, waits, after, own)}  # noqa: E731
    check("P06s an obligation whose next act one actor alone may file, silent here for 14 days, is unreachable, and the act is "
          "named: to close what is open, to answer a challenge, to accept what waits. Two days short of it the acceptor is not; an accepted "
          "one, one that waits for another obligation and one nobody else may accept are not listed",
          {k: v for k, v in of(early).items() if v[0] == "bob"} == {} and set(of(early)) == {first, argued} and of(late) == want
          and late[waits]["silent"] == 14, (early, late, want))
    two, never = look(now, ("bob", "dave")), look(now, ("dave",))
    s.attest("alice", a2, verdict="stand", answers=next(i for i, r in RP.Repo(s.root).report()["_recs"].items() if r["kind"] == "challenge" and r["body"]["target"] == a2),
             reason="it is done")
    s.t = now
    stood = look(s.t + day)
    check("P06t where a second actor may give the acceptance nobody is waited for alone; one who has never filed here counts from "
          "the version that waits; an author who stood by a challenged version owes no answer, and the acceptor is waited for",
          waits not in two and never[waits] == {"actor": "dave", "act": "accept", "on": w2, "silent": None}
          and waits not in look(RP.Repo(s.root).report()["_recs"][w2]["at"] + 13 * day, ("dave",))
          and stood[argued]["act"] == "accept" and stood[argued]["actor"] == "bob", (two, never, stood))
    s2 = Repo()                                                   # a word on it is no acceptance (Codex 13dde9470438)
    ob = s2.entity("alice", "obligation@1", {"state": "open", "statement": "noted", "serves": []})
    v = s2.entity("alice", "obligation@1", {"state": "done", "statement": "noted", "serves": [], "evidence": []}, lineage=ob)
    def may(*acceptors):
        return RM.unreachable(RP.Repo(s2.root).report(), {"roles": {"roadmap/acceptor": list(acceptors)}}, s2.t + 15 * day).get(ob, {})
    s2.attest("bob", v, verdict="noted")
    noted = may("bob").get("actor"), may("bob", "carol")
    s2.put("bob", "challenge", {"target": v, "statement": "not done"}, refs=[v])
    c = next(i for i, r in RP.Repo(s2.root).report()["_recs"].items() if r["kind"] == "challenge")
    s2.attest("alice", v, verdict="stand", answers=c, reason="it is")
    argued2 = may("bob").get("actor"), may("bob", "carol")
    taken = RM.unreachable({**(rep := RP.Repo(s2.root).report()), "versions": {**rep["versions"], v: {**rep["versions"][v], "accepted_by": ["bob"]}}},
                           {"roles": {"roadmap/acceptor": ["bob", "carol"]}}, s2.t + 15 * day).get(ob, {})
    check("P06v whoever noted a closing, or challenged it and was answered, may still accept it: alone it is waited for, beside another "
          "nobody is; one whose acceptance is counted is not waited for again",
          noted == ("bob", {}) and argued2 == ("bob", {}) and taken.get("actor") == "carol", (noted, argued2, taken))
    at = ["--now", str(s.t + day)]
    seen = cli(s.root, "roadmap", "--root", str(s.root), "view", *at)[1]
    listed = cli(s.root, "roadmap", "--root", str(s.root), "reconcile", "--days", "40", *at)[1]
    idle = cli(s.root, "roadmap", "--root", str(s.root), "reconcile", *at, "--json")[1]
    items = {x["id"]: x for x in json.loads(idle)["reconcile"]}
    words = f"executor unreachable: bob, who alone may accept {w2[:12]}, has filed nothing for 15 days"
    check("P06u the view and `reconcile` say so in the obligation's line, with the actor, the act and the days; one no other list "
          "holds is listed AWAY, once",
          any(ln.startswith(f"- `{waits[:12]}` **open**") and words in ln for ln in seen.splitlines())
          and [ln.split()[0] for ln in listed.splitlines() if waits[:12] in ln.split()[1:2]] == ["AWAY"] and words in listed
          and items[waits]["kind"] == "IDLE" and items[waits].get("unreachable", {}).get("act") == "accept"
          and b2[:12] not in listed, (seen, listed, items.get(waits)))


def reconcile_cases():
    """`warrant roadmap reconcile` (owner, 2026-12-01: the plan lives in the ledger and is reconciled with the work on a
    regular sweep, with the right to drop part of it or take up what was put off): each kind on its own record."""
    r = Repo()
    day = RM.DAY
    pr = lambda n, serves: r.entity("alice", "pr-head@1", {"state": "open", "pr": n, "title": f"pr {n}", "serves": serves})  # noqa: E731
    g1 = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "work goes on"})
    g2 = r.entity("alice", "goal@1", {"state": "open", "key": "G2", "text": "nothing owed under it"})
    idle = r.entity("alice", "obligation@1", {"state": "open", "statement": "old and unstarted", "answers": g1, "serves": []})
    old = pr(1, [])
    r.attest("bob", old, verdict="merged")
    r.t += 20 * day
    close = r.entity("alice", "obligation@1", {"state": "open", "statement": "a merged pull request serves it", "answers": g1, "serves": []})
    fresh = r.entity("alice", "obligation@1", {"state": "open", "statement": "a pull request is under way", "answers": g1, "serves": []})
    rel = r.entity("alice", "obligation@1", {"state": "open", "statement": "put off", "answers": g1, "serves": []})
    r.entity("dave", "obligation@1", {"state": "released", "statement": "put off", "answers": g1, "serves": [],
                                       "residual": ["not before the pilot"]}, lineage=rel)
    r.attest("bob", pr(2, [close]), verdict="merged")
    unplanned = pr(3, [])
    r.attest("bob", unplanned, verdict="merged")
    pr(4, [fresh])
    done = r.entity("alice", "obligation@1", {"state": "open", "statement": "accepted once", "answers": g1, "serves": []})
    d2 = r.entity("alice", "obligation@1", {"state": "done", "statement": "accepted once", "answers": g1, "serves": [], "evidence": []},
                  lineage=done)
    r.attest("bob", d2)
    now = r.t + day
    code, out = cli(r.root, "roadmap", "--root", str(r.root), "reconcile", "--now", str(now), "--json")
    got = [(x["kind"], x["id"]) for x in json.loads(out)["reconcile"]] if code == 0 else out
    want = [("CLOSE", close), ("UNPLANNED", unplanned), ("IDLE", idle), ("DEFERRED", rel), ("GOAL", g2)]
    check("P06 `reconcile` lists an open obligation a merged pull request serves (CLOSE), a pull request merged within the "
          "window serving no obligation (UNPLANNED; one merged before it ages out), an open obligation untouched for the "
          "window that no pull request serves (IDLE; one a pull request serves is not), a released one (DEFERRED, its "
          "reason kept) and an open goal with no open obligation (GOAL), in that order; a done one is not listed",
          got == want, (got, want))
    items = json.loads(out)["reconcile"] if code == 0 else []
    check("P06b a CLOSE names the merged pull request; a DEFERRED keeps the reason it was released for",
          [x.get("pulls") for x in items if x["kind"] == "CLOSE"] == [[2]]
          and [x.get("reason") for x in items if x["kind"] == "DEFERRED"] == ["not before the pilot"], items)
    rep = RP.Repo(r.root).report()
    rep["lineages"][done]["reliance"] = "STALE"
    stale = [x["id"] for x in RM.reconcile(rep, now) if x["kind"] == "STALE"]
    wide = [x["id"] for x in RM.reconcile(RP.Repo(r.root).report(), now, days=40) if x["kind"] in ("UNPLANNED", "IDLE")]
    check("P06c a done obligation whose acceptance went stale is listed STALE; a wider window takes in the older merge and "
          "lets the older obligation count as recent", stale == [done] and wide == [old, unplanned], (stale, wide))
    from warrant import bootstrap as BOOT
    # P06z (Codex 6ab735b8, 2026-12-26): of two entries only the last was told, and of a release under a challenged proposal neither
    z = Repo()
    z.put("alice", "schema", RM.OBLIGATION2_SCHEMA)
    apart = {}
    for name, said in (("two notes", ["no sponsor", "again when one signs"]), ("challenged after", ["no sponsor; again when one signs"])):
        first = z.put("alice", "entity", dict(state="open", statement=name, serves=[]), schema="obligation@2")
        apart[name] = dict(statement=name, serves=[], state="released", residual=said), first
        accepted = z.put("dave", "entity", apart[name][0], schema="obligation@2", lineage=first, guard=RM.OBLIGATION2_SCHEMA["states"]["released"])
        z.attest("bob", accepted)
    body, first = apart["challenged after"]
    later = z.put("dave", "entity", dict(body, residual=["a proposal"]), schema="obligation@2", lineage=accepted, guard=RM.OBLIGATION2_SCHEMA["states"]["released"])
    z.put("bob", "challenge", dict(target=later, statement="keep the first"), refs=[later])
    told = {x["id"]: (x["kind"], x.get("reason")) for x in json.loads(cli(z.root, "roadmap", "--root", str(z.root), "reconcile", "--json")[1])["reconcile"]}
    check("P06z a release says all of its reason and when to take it up again, also where a later proposal is challenged",
          told == {apart["two notes"][1]: ("DEFERRED", "no sponsor; again when one signs"), first: ("ANSWER", "no sponsor; again when one signs")}, told)
    # P07c (a reader of ACC-3): the goal an unaccepted version names is not the goal the obligation answers
    m = Repo()
    m.put("alice", "schema", RM.OBLIGATION2_SCHEMA)
    ones = [m.entity("alice", "goal@1", dict(state="open", key=k, text=k)) for k in ("G1", "G2")]
    owed = m.put("alice", "entity", dict(state="open", statement="mesh sync", serves=[], answers=ones[0]), schema="obligation@2", refs=ones[:1])
    m.put("alice", "entity", dict(state="done", statement="mesh sync", serves=[], answers=ones[1], evidence=[]), schema="obligation@2", lineage=owed,
          refs=ones[1:], guard=RM.OBLIGATION2_SCHEMA["states"]["done"])
    drawn = cli(m.root, "roadmap", "--root", str(m.root), "view")[1]
    check("P07c the view keeps an obligation under the goal its version in force answers, whatever goal a waiting one names",
          drawn.index("## G1") < drawn.index("mesh sync") < drawn.index("## G2"), drawn)
    # P06m (Codex 53abccf2, 2026-12-17): a met goal accepted at bytes since changed was not listed, the done obligation beside it was
    q = Repo(git_init=True)
    (q.root / "kept.txt").write_text("one\n")
    q.commit("the bytes")
    at = git(q.root, "rev-parse", "HEAD")
    blob = git(q.root, "rev-parse", "HEAD:kept.txt")
    q.put("alice", "schema", RM.OBLIGATION2_SCHEMA)
    ends, guards = {}, {x["name"]: x["states"] or {} for x in (*BOOT.SCHEMAS, RM.OBLIGATION2_SCHEMA)}
    for schema, first, last in (("obligation@2", {"state": "open", "statement": "put off", "serves": []}, {"state": "released", "residual": ["later"]}),
                                ("goal@1", {"state": "open", "key": "G1", "text": "held"}, {"state": "met"}),
                                ("goal@1", {"state": "open", "key": "G2", "text": "given up"}, {"state": "withdrawn"}),
                                ("obligation@1", {"state": "open", "statement": "owed", "serves": []}, {"state": "done", "evidence": []})):
        root = q.put("alice", "entity", first, schema=schema)
        end = q.put("dave" if last["state"] == "released" else "alice", "entity", dict(first, **last), schema=schema, lineage=root, guard=guards[schema].get(last["state"]))
        q.attest("bob", end, commit=at, files={"kept.txt": blob})
        ends[root] = schema

    def listed(kind="STALE"):
        return {x["id"]: x["goal"] for x in json.loads(cli(q.root, "roadmap", "--root", str(q.root), "reconcile", "--json")[1])["reconcile"] if x["kind"] == kind}
    held = listed()
    (q.root / "kept.txt").write_text("two\n")
    q.commit("other bytes")
    moved = listed()
    put_off = listed("DEFERRED")
    check("P06m a goal met or withdrawn, and an obligation done or released, whose acceptance names bytes since changed is listed STALE, a goal "
          "with its key; a released one is listed DEFERRED too (Codex c9183154)",
          held == {} and set(moved) == set(ends) and sorted(x or "" for x in moved.values()) == ["", "", "G1", "G2"]
          and [ends[x] for x in put_off] == ["obligation@2"], (held, moved, ends, put_off))
    # P06n: an accepted end that is challenged afterwards, and a fork, were in no list at all
    last = {}
    for root, schema in ends.items():
        leaf = RP.Repo(q.root).report()["lineages"][root]["leaf"]
        last[root] = q.put("bob", "challenge", {"target": leaf, "statement": "a counterexample"}, refs=[leaf])
    two = {}
    for schema, body in (("goal@1", {"state": "open", "key": "G3", "text": "forked"}), ("obligation@1", {"state": "open", "statement": "forked", "serves": []})):
        root = q.entity("alice", schema, body)
        two[root] = sorted(q.entity("alice", schema, dict(body, because=n) if schema == "goal@1" else dict(body, statement=n), lineage=root) for n in ("a", "b"))
    cited = q.entity("alice", "obligation@1", {"state": "open", "statement": "forked, gone on", "serves": []})
    more = [q.entity("alice", "obligation@1", {"state": "open", "statement": f"forked, gone on {n}", "serves": []}, lineage=cited) for n in ("a", "b")]
    q.entity("alice", "obligation@1", {"state": "open", "statement": "goes on", "serves": []}, refs=[more[1]])
    got = json.loads(cli(q.root, "roadmap", "--root", str(q.root), "reconcile", "--json")[1])["reconcile"]
    shown = cli(q.root, "roadmap", "--root", str(q.root), "reconcile")[1]
    check("P06n a goal or an obligation accepted as ended and then challenged is ANSWER, and one of which two versions succeed one is FORK until "
          "another cites it, at once and each once, with what holds it; the printed list names it too",
          {x["id"]: x.get("challenges") for x in got if x["kind"] == "ANSWER"} == {r_: [c] for r_, c in last.items()}
          and {x["id"]: x["versions"] for x in got if x["kind"] == "FORK"} == two and len(got) == len(last) + len(two)
          and all(f"[challenged by {c[:12]}]" in shown for c in last.values()) and all(f"two versions: {v[0][:12]}" in shown for v in two.values()), (got, shown))
    # P06o (Codex 7df0a620, 2026-12-17): an obligation that cited the goal before it forked read as the goal gone on
    f = Repo()
    goals, branches = {}, {}
    for key in ("early", "first branch", "other kind", "ancestor", "gone on"):
        g = goals[key] = f.entity("alice", "goal@1", {"state": "open", "key": key, "text": "forks"})
        if key == "early":
            f.entity("alice", "obligation@1", {"state": "open", "statement": "before the fork", "answers": g, "serves": []})
            f.entity("alice", "goal@1", {"state": "open", "key": "dependent", "text": "cites it before the fork"}, refs=[g])
        one = f.entity("alice", "goal@1", {"state": "open", "key": key, "text": "one"}, lineage=g)
        if key == "first branch":                                   # it cites a branch, when there was no other
            f.entity("alice", "goal@1", {"state": "open", "key": "dependent", "text": "cites the only version"}, refs=[one])
        two = f.entity("alice", "goal@1", {"state": "open", "key": key, "text": "two"}, lineage=g)
        branches[g] = sorted((one, two))
        if key == "other kind":                                     # work under a branch does not say which version holds
            f.entity("alice", "obligation@1", {"state": "open", "statement": "after the fork", "answers": one, "serves": []})
        if key == "ancestor":                                       # nor does what cites the version both succeed
            f.entity("alice", "goal@1", {"state": "open", "key": "dependent", "text": "cites the ancestor"}, refs=[g])
        if key == "gone on":                                        # the version cited may be a later one of its branch
            late = f.entity("alice", "goal@1", {"state": "open", "key": key, "text": "two, later"}, lineage=two)
            f.entity("alice", "goal@1", {"state": "open", "key": "went on", "text": "two holds"}, refs=[late])

    def swept(kind):
        return {x["id"]: x for x in json.loads(cli(f.root, "roadmap", "--root", str(f.root), "reconcile", "--json")[1])["reconcile"] if x["kind"] == kind}
    check("P06o a forked goal is FORK until a new goal, opened after the versions that part, cites one of them or a later version of its "
          "branch: what cited it before, an obligation, and one citing the version both succeed do not hide it",
          {k: x["versions"] for k, x in swept("FORK").items()} == {g: branches[g] for k, g in goals.items() if k != "gone on"}, swept("FORK"))
    g = f.entity("alice", "goal@1", {"state": "open", "key": "left", "text": "its one obligation forks"})
    o = f.entity("alice", "obligation@1", {"state": "open", "statement": "forks", "answers": g, "serves": []})
    a, b = (f.entity("alice", "obligation@1", {"state": "open", "statement": n, "answers": g, "serves": []}, lineage=o) for n in ("a", "b"))
    forked = (o in swept("FORK"), g in swept("GOAL"))
    n = f.entity("alice", "obligation@1", {"state": "open", "statement": "goes on", "serves": []}, refs=[b])
    check("P06p a forked obligation keeps its goal from GOAL while it waits for a decision, and no longer once another goes on from it",
          forked == (True, False) and o not in swept("FORK") and g in swept("GOAL"), (forked, swept("FORK"), swept("GOAL"), n))
    # P06q (Codex, challenge of 75d0fe89, 2026-12-17): two goals may take one key; work under one hid that nothing is under the other
    f = Repo()
    one, two = (f.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": t}) for t in ("has work", "has none"))
    o = f.entity("alice", "obligation@1", {"state": "open", "statement": "under the first", "answers": one, "serves": []})
    f.entity("alice", "goal@1", {"state": "open", "key": "G9", "text": "has work, renamed"}, lineage=one)
    bare, shown = set(swept("GOAL")), cli(f.root, "roadmap", "--root", str(f.root), "view")[1].split("## ")
    filed = [cli(f.root, "roadmap", "--root", str(f.root), "oblige", "--goal", g, "--statement", "s", "--actor", "alice",
                 "--key", str(f.seed("alice")))[0] for g in ("G1", two[:12], "G9")]
    check("P06q of two goals with one key, the one with nothing open under it is listed GOAL and its section of the view shows no work of "
          "the other's; a goal renamed keeps its work; a key two goals carry files nothing, an id says which",
          bare == {two} and {s[:2]: o[:12] in s for s in shown if s.startswith("G")} == {"G1": False, "G9": True} and filed == [2, 0, 0], (bare, shown, filed))
    # P06j (Codex 57d2f813, 2026-12-17): a closure nobody accepted read as completion, and hid what is still open
    p = Repo()
    p.put("alice", "schema", RM.OBLIGATION2_SCHEMA)
    made, goal = {}, {}
    for n, (schema, state, who, extra) in enumerate([("obligation@1", "done", "alice", {"evidence": []}),
                                                     ("obligation@2", "released", "dave", {"residual": ["later"]})]):
        goal[state] = p.entity("alice", "goal@1", {"state": "open", "key": f"G{n}", "text": "t"})
        body = {"state": "open", "statement": f"still open, {state}", "answers": goal[state], "serves": []}
        made[state] = p.put("alice", "entity", body, schema=schema, refs=[goal[state]])
        made[state, "v"] = p.put(who, "entity", dict(body, state=state, statement="as if it were over", **extra), schema=schema,
                                 lineage=made[state], refs=[goal[state]], guard=RM.OBLIGATION2_SCHEMA["states"][state])
        p.t += 60
        p.attest("bob", p.entity("alice", "pr-head@1", {"state": "open", "pr": n, "title": "t", "serves": [made[state]]}), verdict="merged")
    look = lambda days: RM.reconcile(RP.Repo(p.root).report(), p.t + days * day)  # noqa: E731
    soon, late = look(1), look(30)
    _, shown = cli(p.root, "roadmap", "--root", str(p.root), "reconcile", "--now", str(p.t + 30 * day))
    no = p.put("bob", "challenge", {"target": made["done", "v"], "statement": "not yet"}, refs=[made["done", "v"]])
    held = [(x["kind"], x["id"], x.get("challenges")) for x in look(1)]
    _, told = cli(p.root, "roadmap", "--root", str(p.root), "reconcile", "--now", str(p.t + day))
    again = p.put("alice", "entity", {"state": "done", "statement": "still open, done", "answers": goal["done"], "serves": [], "evidence": []},
                  schema="obligation@1", lineage=made["done", "v"], refs=[goal["done"]], guard=RM.OBLIGATION2_SCHEMA["states"]["done"])
    answered = look(1)
    check("P06k a closure a counted challenge holds is ANSWER at once, naming the challenge, until a later version answers it "
          "(645433d7, 3fdb9069 and 5b85ebb5 stood a month with no list naming them)",
          held == [("ANSWER", made["done"], [no])] and f"challenged by {no[:12]}]" in told and answered == [], (held, told, answered))
    p.attest("bob", again)
    p.attest("bob", made["released", "v"])
    over = [(x["kind"], x["id"]) for x in look(30)]
    check("P06j a closure or a release nobody accepted leaves its obligation open: no CLOSE asks for it again, its goal is not "
          "GOAL, and past the window it is IDLE by the statement in force, naming the version that waits; accepted, it is over",
          soon == [] and [(x["kind"], x["id"], x["text"], x.get("pending")) for x in late]
          == [("IDLE", made[s], f"still open, {s}", [s, made[s, "v"]]) for s in ("done", "released")]
          and f"[done {made['done', 'v'][:12]} waits for an acceptance" in shown
          and over == [("DEFERRED", made["released"]), ("GOAL", goal["done"]), ("GOAL", goal["released"])], (soon, late, shown, over))
    # P06e (found on 044f79ca, 2026-12-15): a revision saying what is still owed answers the merges before it; a later merge asks again
    close_items = lambda: [(x["id"], x["pulls"]) for x in RM.reconcile(RP.Repo(r.root).report(), r.t + day) if x["kind"] == "CLOSE"]
    r.t += 60
    r.entity("alice", "obligation@1", {"state": "open", "statement": "half of it is still owed", "answers": g1, "serves": []}, lineage=close)
    revised = close_items()
    r.t += 60
    r.attest("bob", pr(5, [close]), verdict="merged")
    again = close_items()
    check("P06e an obligation revised after the merge that served it is not listed CLOSE until another pull request "
          "serving it merges, which alone is named", (revised, again) == ([], [(close, [5])]), (revised, again))
    # P06p (found 2026-12-24 by comparing the sweep before and after a trusted actor that holds no role files): whose word a merge is
    r.t += 60
    owed = r.entity("alice", "obligation@1", {"state": "open", "statement": "nothing is merged yet", "answers": g1, "serves": []})
    served, loose = pr(6, [owed]), pr(7, [])
    for p in (served, loose):
        r.attest("eve", p, verdict="merged")
        r.attest("alice", p, verdict="merged")
    listed = lambda: {(x["kind"], x["id"]) for x in RM.reconcile(RP.Repo(r.root).report(), r.t + day)} & {("CLOSE", owed), ("UNPLANNED", loose)}  # noqa: E731
    said = listed()
    gate = K.Key.from_seed_hex("5a" * 32)
    r.trust["keys"]["merge-gate"] = [gate.public]
    r.write_config()
    r.append(R.record("attest", "merge-gate", r.t, {"target": served, "verdict": "merged"}, refs=[served]), gate)
    r.attest("bob", loose, verdict="merged")
    check("P06p a merge is observed by the gate's receipt or by an actor holding a role the head waits for; neither a trusted actor that "
          "holds none nor the pull request's own author ends an obligation or lists work by saying so",
          said == set() and listed() == {("CLOSE", owed), ("UNPLANNED", loose)}, (said, listed()))
    code, _ = cli(r.root, "roadmap", "--root", str(r.root), "reconcile", "--days", "0")
    check("P06d `reconcile --days 0` is refused: the window counts whole days", code == 2, code)
    git_merge_cases()
    # P07: roadmap view and human reconcile output surface released reasons/reopen triggers while keeping unaccepted
    # leaf statements and done residuals from spoofing effective lineage state.
    r.put("alice", "schema", RM.OBLIGATION2_SCHEMA)
    cli(r.root, "roadmap", "--root", str(r.root), "oblige", "--goal", "G1", "--statement", "mesh warrant sync",
        "--actor", "alice", "--key", str(r.seed("alice")))
    cli(r.root, "roadmap", "--root", str(r.root), "oblige", "--goal", "G1", "--statement", "honest open statement",
        "--actor", "alice", "--key", str(r.seed("alice")))
    by_stmt = {rp_rec["body"]["statement"]: lid for lid, rp_rec in RP.Repo(r.root).report()["_recs"].items()
               if rp_rec.get("schema") == "obligation@2" and rp_rec.get("lineage") is None}
    cli(r.root, "roadmap", "--root", str(r.root), "release", "--obligation", by_stmt["mesh warrant sync"],
        "--reason", "Deferred: git carries store. Take up again when air-gapped.",
        "--actor", "dave", "--key", str(r.seed("dave")))
    cli(r.root, "roadmap", "--root", str(r.root), "oblige", "--goal", "G1", "--statement", "accepted then pending release",
        "--actor", "alice", "--key", str(r.seed("alice")))
    rel_both = next(rp_rec_id for rp_rec_id, rp_rec in RP.Repo(r.root).report()["_recs"].items()
                    if rp_rec.get("schema") == "obligation@2" and rp_rec.get("lineage") is None
                    and rp_rec["body"]["statement"] == "accepted then pending release")
    cli(r.root, "roadmap", "--root", str(r.root), "release", "--obligation", rel_both,
        "--reason", "ACCEPTED: defer until pilot, " + "for a reason told at length, " * 5 + "and\nno other. Take up again when pilot starts.",
        "--actor", "dave", "--key", str(r.seed("dave")))
    rel_acc = RP.Repo(r.root).report()["lineages"][rel_both]["leaf"]
    r.attest("bob", rel_acc)
    cli(r.root, "roadmap", "--root", str(r.root), "release", "--obligation", rel_both,
        "--reason", "UNACCEPTED: never reopen.",
        "--actor", "dave", "--key", str(r.seed("dave")))
    r.put("alice", "entity", {"state": "done", "statement": "forged done statement", "answers": g1, "serves": [],
                              "evidence": [], "residual": ["forged settled residual"]},
          schema="obligation@2", lineage=by_stmt["honest open statement"],
          refs=[g1], guard=RM.OBLIGATION2_SCHEMA["states"]["done"])
    v_code, v_out = cli(r.root, "roadmap", "--root", str(r.root), "view")
    t_code, t_out = cli(r.root, "roadmap", "--root", str(r.root), "reconcile", "--now", str(now))
    check("P07 `roadmap view` and `roadmap reconcile` render accepted release reasons, show pending release reasons in "
          "`leaf released PENDING`, and never let an unaccepted leaf overwrite the effective statement or settled residual",
          v_code == 0 and t_code == 0
          and f"`{rel[:12]}` **released**" in v_out and "put off — not before the pilot" in v_out
          and "DEFERRED " in t_out and "put off — not before the pilot" in t_out
          and " — ACCEPTED: defer until pilot, " in t_out and "and no other. Take up again when pilot starts." in t_out
          and "UNACCEPTED: never reopen." not in t_out
          and "leaf released PENDING:" in v_out and "[Deferred: git carries store. Take up again when air-gapped.]" in v_out
          and "honest open statement" in v_out and "forged done statement" not in v_out
          and "forged settled residual" not in v_out,
          (v_code, t_code, v_out, t_out))


def cli(cwd, *argv):
    """`warrant ARGV` in process from the directory `cwd`, WARRANT_REPO_ROOT unset: (exit code, standard output); what it said on standard error is `cli.err`."""
    out, err, old, env = io.StringIO(), io.StringIO(), os.getcwd(), os.environ.pop("WARRANT_REPO_ROOT", None)
    try:
        os.chdir(cwd)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = CLI.main(list(argv))
            except SystemExit as e:          # argparse refusing the arguments
                code = e.code
    finally:
        os.chdir(old)
        if env is not None:
            os.environ["WARRANT_REPO_ROOT"] = env
    cli.err = err.getvalue()
    return code, out.getvalue()


def first_contact_cases():
    """The command for a newcomer (the stranger walk of 2026-11-17): `put` takes the schema's guard for the state and
    its typed references when none is named, `--id` prints the id alone, `show` says where a record stands in plain
    words, and every subcommand has a line of help."""
    r = Repo()
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    old_key = os.environ.get("WARRANT_KEY")
    os.environ["WARRANT_KEY"] = KEYS["alice"].seed_hex()     # a seed named by --key lies in the operator's home
    try:
        code, out = cli(r.root, "put", "--actor", "alice", "--at", str(r.t + 1), "--id", "--kind", "entity", "--schema",
                        "obligation@1", "--lineage", o, '{"state": "done", "statement": "s", "serves": []}')
    finally:
        if old_key is None:
            os.environ.pop("WARRANT_KEY", None)
        else:
            os.environ["WARRANT_KEY"] = old_key
    d = out.strip()
    rec = RP.Repo(r.root).report()["_recs"].get(d) or {}
    from warrant import bootstrap as WB
    want = next(x for x in WB.SCHEMAS if x["name"] == "obligation@1")["states"]["done"]
    _, text = cli(r.root, "show", d)
    _, js = cli(r.root, "show", d[:10], "--json")
    x = json.loads(js or "{}")
    _, helped = cli(r.root, "--help")
    check("FC1 `put` with a schema and no --guard files the schema's guard for the state; --id prints the new id alone",
          code == 0 and len(d) == 64 and rec.get("guard") == want, (code, out, rec.get("guard")))
    check("FC2 `show ID` names the record, its lineage's state and reliance, and what its guard waits for, in plain words; "
          "--json gives the same as data, and a prefix finds it",
          "waits for 1 attest(s) by roadmap/acceptor" in text and "lineage " in text and x.get("id") == d
          and x.get("guard", {}).get("guard") == "PENDING" and x.get("lineage", {}).get("root") == o, (text, x))
    silent = "says it" in text
    r.attest("bob", d, checked=["a link for a file", "two\nlines", 7, " "], residual="all of it")
    r.attest("eve", d, checked=["nobody counts this"])
    _, text = cli(r.root, "show", d)
    said = json.loads(cli(r.root, "show", d, "--json")[1] or "{}").get("said")
    d2 = r.entity("alice", "obligation@1", {"state": "done", "statement": "t", "serves": []})
    r.attest("bob", d2, verdict="noted", checked=["no acceptance"])
    r.attest("bob", d2, residual=["the docs"])
    _, other = cli(r.root, "show", d2)
    g = R.guard(1, ["roadmap/acceptor"], {"verdict": "accept", "scope": "all"})      # Codex on #940: one actor's word that the guard counts, beside one that it does not
    d3 = r.entity("alice", "obligation@1", {"state": "done", "statement": "t", "serves": []}, guard=g)
    r.attest("bob", d3, scope="sample", checked=["a sample"], residual=["the rest"])
    r.attest("bob", d3, scope="all", checked=["the whole"])
    whole = json.loads(cli(r.root, "show", d3, "--json")[1] or "{}").get("said")
    long = "all of it " + "." * 400 + " but the last"
    d5 = r.entity("alice", "obligation@1", {"state": "done", "statement": long, "serves": []})
    r.attest("bob", d5, checked=[long])
    r.put("bob", "challenge", {"target": d5, "statement": long}, refs=[d5])
    told = cli(r.root, "show", d5)[1]
    check("FC6 `show` gives a statement, what an acceptance says and what a challenge says whole: an exception may stand last (Codex on #940); a list cuts, and says so",
          [x.strip().split(": ")[0] for x in told.splitlines() if x.endswith(" but the last")] == ["statement", "bob says it checked", "challenged by bob (counted)"]
          and PL.cut("abcd", 4) == "abcd" and PL.cut("abcde", 4) == "abc…", told)
    g = R.guard(1, ["roadmap/acceptor"], {"scope": "all"})                     # and of a guard that asks for no verdict: a decline meets it, and is no acceptance
    r.put("alice", "schema", {"name": "reply@1", "fields": {"state": "str"}, "states": {"told": g}, "closed": ["told"], "successors": {}})
    d4 = r.put("alice", "entity", {"state": "told"}, "reply@1", guard=g)
    r.attest("bob", d4, scope="all", verdict="decline", checked=["what is declined"])
    r.attest("bob", d4, scope="all", checked=["what is accepted"])
    whole += json.loads(cli(r.root, "show", d4, "--json")[1] or "{}").get("said")
    check("FC4 `show` gives what the one who accepted a version says they checked and left open, as their words, on one line each; "
          "nothing of one whose acceptance does not count, and nothing where no one said it",
          not silent and "  bob says it checked: a link for a file\n" in text and "nobody counts" not in text and "says it left open" not in text and "\nlines" not in text
          and said == [{"actor": "bob", "checked": ["a link for a file", "two\nlines"]}]
          and whole == [{"actor": "bob", "checked": ["the whole"]}, {"actor": "bob", "checked": ["what is accepted"]}]
          and [x for x in other.splitlines() if " says it " in x] == ["  bob says it left open: the docs"], (text, said, other, whole))
    check("FC3 every subcommand of `warrant --help` has a line of help", all(f"    {n} " in helped for n in CLI.HELP), helped[-400:])


def chain_join_cases():
    """A writer's chain forks taken in by its own `joined` attests (warrant.chains, `warrant join`)."""
    r = Repo()
    base = r.store.lines()
    a = r.entity("alice", "obligation@1", {"state": "open", "statement": "a", "serves": []})   # branch one
    one = r.store.lines()
    r.store.write_lines(base)
    b = r.entity("alice", "obligation@1", {"state": "open", "statement": "b", "serves": []})   # branch two, same prev
    r.store.add_lines(one)                                                                      # the merge holds both
    view = lambda: E.View(r.store.snapshot(), r.trust, r.profile)                              # noqa: E731
    _, out = cli(r.root, "status", "--json")
    st = json.loads(out or "{}")
    check("CJ1 a writer that filed on two branches forks its chain, and the fork is open until the writer takes it in",
          st.get("chain_forks") == ["alice"] and st.get("chain_forks_open") == ["alice"]
          and len(CH.loose(view(), "alice")) == 1 and CH.loose(view(), "alice")[0] in (a, b), (st.get("chain_forks"), st.get("chain_forks_open")))
    loose = CH.loose(view(), "alice")[0]
    r.attest("alice", loose)                                             # her own acceptance is not a join
    r.put("carol", "attest", {"verdict": CH.JOINED, "target": loose}, refs=[loose])      # nor is another's `joined`
    check("CJ3 only the writer's own `joined` attest, on the line its head continues, takes a branch in",
          [f[0] for f in CH.forks(view())["open"]] == ["alice"] and CH.loose(view(), "alice") == [loose], CH.forks(view()))
    old = os.environ.get("WARRANT_KEY")
    os.environ["WARRANT_KEY"] = KEYS["alice"].seed_hex()     # a seed named by --key lies in the operator's home
    try:
        code, out = cli(r.root, "join", "--actor", "alice")
        filed = (json.loads(out or "{}") or {}).get("joined", [])
        _, out = cli(r.root, "status", "--json")
        st = json.loads(out or "{}")
        code2, out2 = cli(r.root, "join", "--actor", "alice")
    finally:
        os.environ.pop("WARRANT_KEY")
        if old is not None:
            os.environ["WARRANT_KEY"] = old
    rec = r.store.snapshot().lines.get(filed[0] if filed else "", [{"record": {}}])[0]["record"]
    check("CJ2 `warrant join` files one `joined` attest per loose tip, chained on the head; the fork stays listed, no "
          "longer open, and a second join files nothing",
          code == 0 and len(filed) == 1 and rec.get("body") == {"verdict": CH.JOINED, "target": loose}
          and st.get("chain_forks") == ["alice"] and st.get("chain_forks_open") == [] and code2 == 0
          and json.loads(out2 or "{}").get("joined") == [], (code, filed, st.get("chain_forks_open"), out2))
    r = Repo()                  # Codex F1 on #346 at 6662c57d: a branch whose body its schema refuses is still in the chain
    base = r.store.lines()
    r.entity("alice", "obligation@1", {"state": "open", "statement": "valid branch", "serves": []})
    one = r.store.lines()
    r.store.write_lines(base)
    bad = r.put("alice", "entity", {"state": "unknown", "statement": "invalid branch", "serves": []}, schema="obligation@1")
    r.store.add_lines(one)
    old = os.environ.get("WARRANT_KEY")
    os.environ["WARRANT_KEY"] = KEYS["alice"].seed_hex()
    try:
        code, out = cli(r.root, "join", "--actor", "alice")
    finally:
        os.environ.pop("WARRANT_KEY")
        if old is not None:
            os.environ["WARRANT_KEY"] = old
    after = E.View(r.store.snapshot(), r.trust, r.profile)
    check("CJ4 a branch whose record its schema refuses is still the writer's (§7 reads the signed chain): join takes it in",
          bad in after.bad and code == 0 and len((json.loads(out or "{}") or {}).get("joined", [])) == 1
          and not CH.forks(after)["open"], (code, out[-200:], CH.forks(after)))
    # CJ5 (Codex 9cf2b51a): five branches and the clock share one second; among tips of one second the head is the one
    # with the greatest id, so a join dated like them could leave a branch as head and be filed again, and again.
    from warrant_agent import work as WK

    def by_agent(x):
        repo = RP.Repo(x.root)
        new = CH.join_records(repo.view(), "alice", repo.head("alice"))
        new = WK._chained(x.store.snapshot(), x.trust, "alice", new, repo.view().recs) if new else []
        x.store.add_lines([R.line(y, KEYS["alice"])[1] for y in new])
        return len(new)

    ways = {"join": lambda x: len(json.loads(cli(x.root, "join", "--actor", "alice")[1])["joined"]),
            "review join": lambda x: json.loads(cli(x.root, "review", "--root", str(x.root), "join", "--actor", "alice",
                                                    "--key", str(x.seed("alice")))[1])["joined"],
            "an agent's act": by_agent}
    got = {}
    for way, go in ways.items():
        x = Repo()
        at, prev = x.t + 10, E.head(x.store.snapshot(), x.trust, "alice")["id"]
        x.store.add_lines([R.line(R.record("entity", "alice", at, {"state": "open", "statement": f"branch {k}", "serves": []},
                                           "obligation@1", prev=prev), KEYS["alice"])[1] for k in range(5)])
        with mock.patch("time.time", return_value=at), mock.patch.dict(os.environ, WARRANT_KEY=KEYS["alice"].seed_hex()):
            got[way] = [go(x), len(CH.forks(RP.Repo(x.root).view())["open"]), go(x)]
    check("CJ5 one join takes in every branch when the branches and the clock share one second, and the next files "
          "nothing: `warrant join`, `warrant review join` and an agent's act",
          got == {w: [4, 0, 0] for w in ways}, got)
    # CJ6 (Codex 9512115f6cc9): one branch is in the store of a source, and a join is chained on the head of this store
    # alone. Whichever of the two is the head of both read together, the one to name is the one not under it.
    got = {}
    for way, go in ways.items():
        for here in (0, 1, None):                             # the lower id here, the higher, and no fork: the source is ahead
            x = Repo(git_init=True)
            x.commit("a store")
            at, base, prev = x.t + 10, x.store.lines(), E.head(x.store.snapshot(), x.trust, "alice")["id"]
            two = sorted(R.line(R.record("entity", "alice", at, {"state": "open", "statement": f"branch {k}", "serves": []},
                                         "obligation@1", prev=prev), KEYS["alice"]) for k in range(2))
            x.store.add_lines([two[1 - (here or 0)][1]])
            git(x.root, "branch", "stores/reviews", x.commit("the source's branch"))
            (x.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
                {"name": "reviews", "ref": "refs/heads/stores/reviews", "actors": ["alice"]}]}))
            x.store.write_lines(base + ([] if here is None else [two[here][1]]))
            had = x.store.lines()
            forks = lambda: len(CH.forks(RP.Repo(x.root).view())["open"])                              # noqa: B023, E731
            with mock.patch("time.time", return_value=at), mock.patch.dict(os.environ, WARRANT_KEY=KEYS["alice"].seed_hex()):
                got[f"{way} {here}"] = [forks(), go(x), forks(), go(x), set(had) <= set(x.store.lines())]
    whole = {}
    for op, own in ((("join",), False), (("review", "join"), True)):           # and where the store holds nothing of the actor's, a source holding all of it (Codex on #906)
        x = Repo(git_init=True)
        base, prev = x.store.lines(), x.entity("bob", "obligation@1", {"state": "open", "statement": "common", "serves": []})
        x.store.add_lines([R.line(R.record("entity", "bob", x.t + 1, {"state": "open", "statement": f"branch {k}", "serves": []}, "obligation@1", prev=prev), KEYS["bob"])[1] for k in range(2)])
        moved_to_source(x, base, "bob")
        whole[op] = []
        for _ in range(2):
            with mock.patch.dict(os.environ, WARRANT_KEY=KEYS["bob"].seed_hex()):
                code = cli(x.root, *op, "--actor", "bob", *(("--key", str(x.seed("bob"))) if own else ()))[0]
            whole[op].append((code, len(CH.forks(RP.Repo(x.root).view())["open"]), len(x.store.lines()) - len(base)))
    check("CJ7 where a source holds the whole chain of an actor, branches and all, the first join takes every branch in, and the second files nothing",
          whole == {op: [(0, 0, 2), (0, 0, 2)] for op in whole}, whole)
    x = Repo(git_init=True)                                # one tip, held by a source alone, is loose from the moment the chain here goes on beside it (Codex on #906)
    base = x.store.lines()
    x.entity("carol", "obligation@1", {"state": "open", "statement": "ahead", "serves": []})
    moved_to_source(x, base, "carol")
    code = cli(x.root, "review", "--root", str(x.root), "open", "--pr", "7", "--title", "t", "--actor", "carol", "--key", str(x.seed("carol")))[0]
    seen = RP.Repo(x.root).view()
    check("CJ8 `review open` takes in the one tip of its signer's chain that a source holds ahead of this store, before it goes on beside it",
          (code, len(x.store.lines()) - len(base), CH.forks(seen)["open"], CH.loose(seen, "carol")) == (0, 2, [], []), (code, cli.err, CH.forks(seen)))
    check("CJ6 a branch of the chain that only a source holds is taken in by the first join, whichever branch is the "
          "head of both; the next files nothing, and a source that is only ahead is no fork",
          got == {f"{w} {h}": [0, 0, 0, 0, True] if h is None else [1, 1, 0, 0, True] for w in ways for h in (0, 1, None)}, got)


def empty_option_cases():
    """An option given as "" (`--trust "$MINE"` with MINE unset) was given: read as left out, it put the store's own word, another
    key or another store in the place of the one the caller meant, and said nothing (found beside antigravity's 974cd18d)."""
    r = Repo(git_init=True)
    g = r.entity("alice", "goal@1", {"state": "open", "text": "t", "key": "G1"})
    r.commit("a store")
    (r.root / "seed").write_text(r.seed("carol").read_text())
    forms = [("assess", "--trust"), ("assess", "--profile"), ("status", "--trust"), ("status", "--profile"), ("assess", "--store"), ("fmt", "--store"),
             ("show", g, "--trust"), ("show", g, "--profile"), ("envelope", g, "--trust"),
             ("attest", g, "--actor", "bob", "--key"), ("attest", g, "--actor", "carol", "--key", "seed", "--trust")]
    old = os.environ.get("WARRANT_KEY")
    os.environ["WARRANT_KEY"] = r.seed("bob").read_text()        # the key an empty --key fell back to
    try:
        left_out = [cli(r.root, *f[:-1])[0] for f in forms]
        before = (r.dot / "records.jsonl").read_bytes()
        given = [cli(r.root, *f, "")[0] for f in forms]
    finally:
        os.environ.pop("WARRANT_KEY") if old is None else os.environ.update(WARRANT_KEY=old)
    tools = [("warrant.anchor", "export", "--out"), ("warrant.public_anchor", "check", "--ots"), ("warrant.roadmap", "view", "--out"), ("warrant.claims", "verify", "--done"),
             ("warrant.verify", "p.json", "--config", "v.json", "--trust"), ("warrant_agent.public_anchor", "stamp", "--actor", "carol", "--key", "seed", "--ots"),
             ("warrant_agent.rely", ".", "x", "--identity"), ("warrant_agent.serve", "--key"), ("warrant_agent.contract", "--feed", "--reader"), ("warrant_agent.commons", "--store"),
             ("warrant_agent.cli", "--config"), ("warrant_agent.mcp_server", "init", "--actor", "a", "--seed", "s", "--config", "c", "--workspace"), ("warrant_agent.mcp_server", "--config"),
             ("warrant.resolve", "--store"), ("warrant.intoto", "blob", g, "--store"), ("warrant.differential", "--python", sys.executable, "--release", "1", "--root"),
             ("warrant.gate", "gate", "--base", "HEAD", "--summary"), ("warrant.gate", "gate", "--base", "HEAD", "--receipt"), ("warrant.bridge", "file", "--event", "e", "--store"),
             ("warrant.receipt", "file", "--merge", "m", "--pull"), ("warrant.review", "gate", "--base", "HEAD", "--base")]
    env = dict(os.environ, PYTHONPATH=str(ROOT), WARRANT_REPO_ROOT=str(r.root))
    def ended(*argv):
        try:
            p = subprocess.run([sys.executable, "-P", "-m", *argv], cwd=r.root, env=env, capture_output=True, text=True, check=False, timeout=20)
            return p.returncode, p.stderr[-200:]
        except subprocess.TimeoutExpired:        # a server that took the empty name and began to serve
            return None, "still running"
    ran = {(*m[:-1], *last): (m[-1], ended(*m[:-1], *last)) for m in tools for last in [(m[-1], ""), (m[-1] + "=",)]}
    bad = {" ".join(k): got for k, (name, got) in ran.items() if got[0] != 2 or f"REFUSED {name} is given as an empty string" not in got[1]}
    check("K17 so is an option of every other command: refused before anything is asked, read or filed", not bad and (r.dot / "records.jsonl").read_bytes() == before, bad)
    bare = [f"{f.parent.name}/{f.name}" for d in ("warrant", "warrant_agent") for f in sorted((ROOT / d).glob("*.py"))
            if "argparse.ArgumentParser(" in f.read_text().replace("class Args(argparse.ArgumentParser):", "")]
    check("K20 every command here reads its line with the parser that refuses one (store.Args)", bare == [], bare)
    early = [f"{d}.{f.stem}" for d in ("warrant", "warrant_agent") for f in sorted((ROOT / d).glob("*.py")) if "= env_root(" in f.read_text()]
    early += ["warrant.cli " + c for c in CLI.LOOP if f"warrant.{'impact' if c == 'drift' else c}" in early] + ["warrant_agent.cli anchor"]
    took = {(m, *form): ended(*m.split(), *form) for m in early for form in (("--root", ""), ("--root=",), ("--root", "", "--help"), ("--root",), ("--root", str(r.root), "--help"), ("--root=" + str(r.root), "--help"))}
    odd = {k: v for k, v in took.items() if (v[0] != 0 if str(r.root) in "".join(k[1:]) else v[0] != 2 or
           ("USAGE --root names a directory" if k[1:] == ("--root",) else "REFUSED --root is given as an empty string") not in v[1])}
    check("K22 `--root` before the command, which nine tools read ahead of their parser, is refused when empty, by the tool and by `warrant` that "
          "runs it, and one with no value is a refusal, not a traceback (antigravity 275436ff846f)", len(early) >= 17 and odd == {}, (early, odd))
    meant = [ended("warrant.gate", "gate", "--base", "HEAD", "--gate-var", ""), ended("warrant.review", "gate", "--base", "HEAD", "--gate-var", ""),
             ended("warrant.review", "open", "--pr", "1", "--actor", "a", "--key", "k", "--title", "--trust="), ended("warrant.review", "open", "--pr", "1", "--actor", "a", "--key", "k", "--title=--trust=")]
    (r.root / "seed").write_text(r.seed("dave").read_text())
    first = cli(r.root, "attest", g, "--actor", "dave", "--key", "seed", "--expect-head", "")
    try:
        left = vars(CLI._parser().parse_args(["show", ""]))
    except (SystemExit, ValueError) as e:
        left = {"refused": repr(e)}
    check("K21 the empty string that says something is taken: the gate's variable when no hold is set (the merge workflow passes it so), the head of an actor with no record yet, a "
          "value that looks like an option, and what is no option", not [x for x in meant if "empty string" in x[1]] and first[0] == 0 and "" in left.values(), (meant, first, left))
    before = (r.dot / "records.jsonl").read_bytes()
    lost = subprocess.run([sys.executable, "-P", "-m", "warrant.anchor", "export", "--out", "."], cwd=r.root, env=env, capture_output=True, text=True, check=False)
    check("K18 a file a tool cannot write is a refusal, not a traceback", lost.returncode == 2 and "REFUSED IO" in lost.stderr, lost.stderr[-300:])
    def inner(f, *argv):                         # past the parser: whoever calls the function is told too
        a = CLI._parser().parse_args([*argv[:-1], "x"])
        setattr(a, argv[-2][2:], argv[-1])
        with contextlib.chdir(r.root), mock.patch.dict(os.environ, WARRANT_KEY=r.seed("bob").read_text()):
            try:
                f(a)
                return "taken"
            except CLI.Refused as e:
                return "empty string" in str(e)
            except OSError as e:                 # read as the name of a file after all
                return repr(e)
    told = [inner(lambda a: CLI.receiver(a, CLI.store_dir(a)), "assess", "--trust", ""), inner(lambda a: CLI.receiver(a, CLI.store_dir(a)), "assess", "--profile", ""),
            inner(CLI.signer, "attest", g, "--actor", "bob", "--key", "")]
    check("K19 the functions that read the options refuse one too, and take neither the store's own rules nor the environment's key", told == [True] * 3, told)
    check("K15 an option of `warrant` that names a file, given as an empty string, is refused (exit 2) and nothing is filed: the "
          "answer was the store's own trust's, or the act signed with the environment's key", left_out == [0] * len(forms) and given == [2] * len(forms)
          and (r.dot / "records.jsonl").read_bytes() == before, (left_out, list(zip([f[0] + f[-1] for f in forms], given))))


def whole_line_cases():
    """What a store writes: whole lines, and the ones it weighed (Codex's findings on #898)."""
    from warrant import ended as ENDED
    w = Repo()
    target = w.entity("alice", "goal@1", {"state": "open", "key": "G", "text": "t"})
    first = R.record("attest", "bob", w.t + 1, {"target": target, "verdict": "accept"}, refs=[target])
    two = [R.line(r, KEYS["bob"])[1] for r in (first, dict(first, at=first["at"] + 1, prev=R.rid(first)))]
    read, was, said = (w.trust, w.profile, None), w.store.file.read_bytes(), []
    for lines in ([x[:-1] for x in two], [two[0], two[1][:-1]], [two[0] + two[1]], [b""], [b"\n"]):
        for again in (read, None):
            try:
                w.store.add_lines(lines, readable=again)
                said.append("written")
            except CLI.Refused:
                said.append(w.store.file.read_bytes() == was)
    check("LW1 lines that are not one whole line each are refused by every writer, and the store stays as it was", said == [True] * 10, said)
    w.store.add_lines(iter(two), readable=read)
    now = w.store.snapshot()
    other, path, said = "ab" * 32, w.dot / "v3.json", []
    for but in ([other], iter([other])):
        try:
            ENDED.end(w.root, w.store.snapshot(), json.loads(path.read_bytes()), KEYS["bob"].public, but)
            said.append("ended")
        except CLI.Refused as e:
            said.append(str(e)[:27])
    two_more = RP.Repo(w.root).file("bob", KEYS["bob"], (r for r in [R.record("attest", "bob", 0, {"target": target, "verdict": "accept"}, refs=[target])]))
    check("LW3 a list of exceptions and the records to file are read once: an iterator is answered as a list is", said == ["--except " + "ab" * 9] * 2 and len(two_more) == 1, (said, two_more))
    check("LW2 the lines weighed are the lines written, of an iterator too", now.canonical and {R.rid(first), R.rid(dict(first, at=first["at"] + 1, prev=R.rid(first)))} <= set(now.lines),
          len(now.lines))


def cli_cases():
    s = Repo()
    lines = s.store.lines()
    (s.dot / "records.jsonl").write_bytes(b"{  " + lines[0][1:] + b"".join(lines[1:]))
    _, out = cli(s.root, "fmt")
    doc = json.loads(out or "{}")
    check("K12 `warrant fmt` reports the order it leaves: a rejected line stays, and the store is not canonical "
          "(6d6bb700: it printed canonical true; moved from core_test T15, whose CLI import put the whole package in the "
          "import closure of every core claim)", doc.get("canonical") is False and doc.get("rejected") == 1, doc)
    r = Repo()
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
    sub = r.root / "docs" / "deep"
    sub.mkdir(parents=True)
    code, out = cli(sub, "assess")
    rep = json.loads(out or "{}")
    check("K01 `warrant assess` with no flag, below the repository, assesses the nearest store under its own v3.json",
          code == 0 and rep.get("assessment") == r.report()["assessment"], (code, out[-200:]))
    other = {"warrant": "trust/3", "keys": {a: v for a, v in r.trust["keys"].items() if a != "bob"}}
    (sub / "t.json").write_text(json.dumps(other))
    code, out = cli(sub, "assess", "--trust", "t.json")
    want = E.assess(r.store.snapshot(), other, r.profile)["assessment"]
    check("K02 --trust names the trust and the store's v3.json gives the rest",
          code == 0 and json.loads(out or "{}").get("assessment") == want != r.report()["assessment"], (code, out[-200:]))
    code, out = cli(sub, "status", "--json", "--actor", "bob")
    st = json.loads(out or "{}")
    check("K03 `warrant status` counts the store's records and lineages by schema and state, and what waits for an actor",
          code == 0 and st.get("records") == len(r.store.snapshot().lines) and st.get("lineages") == {"obligation@1": {"open": 1}}
          and st.get("reliance") == {"ELIGIBLE": 1} and [x["version"] for x in (st.get("frontier") or {}).get("attest", [])] == [d],
          st)
    code, out = cli(sub, "status")
    check("K04 `warrant status` without --json says the same facts in lines",
          code == 0 and "obligation@1  open 1" in out and "reliance    ELIGIBLE 1" in out, out)
    root = next(iter(r.report()["lineages"]))
    said = {who: (cli(sub, "status", "--actor", who)[1], json.loads(cli(sub, "status", "--json", "--actor", who)[1])["stranger"]) for who in ("bob", "Bob")}
    err = {}
    for who in ("bob", "Bob"):
        with contextlib.redirect_stderr(io.StringIO()) as e, contextlib.redirect_stdout(io.StringIO()):
            err[who] = (RM.run(["--root", str(r.root), "due", "--actor", who]), e.getvalue())
    check("K04b an actor nobody here knows is told so, not that nothing waits for it: `status --actor` in its line and in JSON, `roadmap due` beside its answer",
          "may attest 1" in said["bob"][0] and said["bob"][1] is None and "'Bob' has no key and no role" in said["Bob"][0] and "may attest" not in said["Bob"][0]
          and said["Bob"][1] and err["bob"] == (0, "") and err["Bob"][0] == 0 and err["Bob"][1].startswith("NOTE 'Bob' has no key"), (said, err))
    one = {"trust": {"keys": {"dana": ["ab" * 32]}}, "profile": {"roles": {"pr/acceptor": ["erin"]}}}
    got = [CLI.G.stranger(r.report(), one["trust"], one["profile"], who) is None for who in ("dana", "erin", "alice", "frank")]
    check("K04d a key, a role or a record of its own makes an actor known, each alone", got == [True, True, True, False], got)
    known = [cli(sub, "assess", "--lineage", x) for x in (root, "ab" * 32)]
    known.append(cli(sub, "assess", "--lineage", d))
    check("K04c `assess --lineage` of what is no lineage is refused (it answered null), and a later version's id is told its root",
          known[0][0] == 0 and json.loads(known[0][1])["lineage"]["state"] and known[1][0] == known[2][0] == 2 and f"it is a version of {root}" in cli.err, (known[1:], cli.err))
    code, out = cli(r.root, "roadmap", "--root", str(r.root), "check")
    check("K05 `warrant roadmap ARGS` is `python -m warrant.roadmap ARGS`", code == 0 and out.startswith("roadmap: 1 lineages"),
          (code, out[-200:]))
    cli(sub, "init")
    check("K06 `warrant init` creates the store in the current directory, also inside a repository",
          (sub / ".warrant" / "records.jsonl").is_file(), sorted(p.name for p in sub.iterdir()))
    other = Repo(name="s0fractal/other")              # Codex finding 24b91d75f065 on #236: a `.warrant` link out of its repository
    linked = r.home / "linked"
    linked.mkdir()
    (linked / ".warrant").symlink_to(other.dot, target_is_directory=True)
    (linked / "payload").write_bytes(b"a payload")
    before = sorted(p.name for p in other.store.blobs.iterdir())
    found, _ = cli(linked, "blob", "payload")
    made, _ = cli(linked, "init")
    check("K07 a store found by default is confined to the directory it is found in: a `.warrant` link out of it is refused, "
          "by discovery and by init", found == 2 and made == 2 and sorted(p.name for p in other.store.blobs.iterdir()) == before,
          (found, made))
    outside = Repo(name="s0fractal/outside")         # Codex finding d6127c0fd71d on #236: v3.json a link out of its store
    (outside.dot / "v3.json").rename(outside.home / "foreign-receiver.json")
    (outside.dot / "v3.json").symlink_to(outside.home / "foreign-receiver.json")
    code_a, _ = cli(outside.root, "assess")
    code_r, _ = cli(outside.root, "roadmap", "--root", str(outside.root), "check")
    check("K08 a repository's v3.json is read from its store only: a link to a file outside it is refused, by the core's "
          "commands and by the review loop's", code_a == 2 and code_r == 2, (code_a, code_r))
    bob = str(r.seed("bob"))                         # time-lab N6: an unsorted `closed` was filed and never counted
    before = r.store.lines()
    body = {"name": "probe@1", "fields": {"state": "str"}, "states": {"a": None, "b": None}, "successors": {}}
    at = ("put", "--store", "repo/.warrant", "--kind", "schema", "--actor", "bob", "--key", bob)   # the seed: inside the cwd
    bad, _ = cli(r.home, *at, json.dumps(dict(body, closed=["b", "a"])))
    kept = r.store.lines() == before
    good, _ = cli(r.home, *at, json.dumps(dict(body, closed=["a", "b"])))
    bare = r.home / "bare"
    Store(bare / ".warrant").init()
    (r.home / "trust.json").write_text(json.dumps(r.trust))
    lone = [cli(r.home, "put", "--store", "bare/.warrant", "--trust", "trust.json", *at[3:], json.dumps(dict(body, closed=x)))[0] for x in (["b", "a"], ["a", "b"])]
    held = Store(bare / ".warrant").lines()
    check("K09b so it does in a store with no rules beside it, where no reader's terms are known to ask by", (lone, len(held)) == ([2, 0], 1), (lone, held, cli.err))
    check("K09 `warrant put --kind schema` refuses a body the engine would never count (here an unsorted `closed`) and "
          "writes nothing, as the agent's prepare does; a schema body is filed", bad == 2 and kept and good == 0
          and len(r.store.lines()) == len(before) + 1, (bad, kept, good))
    stranger = K.Key.from_seed_hex("0b" * 32)
    (r.home / "stranger.seed").write_text(stranger.seed_hex())
    me = f"key:{stranger.public}"
    file = lambda kind, body, *more: cli(r.home, "put", "--store", "repo/.warrant", "--kind", kind, "--actor", me, "--key", "stranger.seed", *more, json.dumps(body))
    before = r.store.lines()
    finding = {"target": d, "statement": "P2 x", "severity": "P2", "what": "w", "where": [], "commit": "a" * 40, "tree": "b" * 40}
    filed, out = file("challenge", finding, "--schema", "finding@1", "--ref", d)
    rep = r.report()
    got = json.loads(out or "{}").get("record")
    check("K10 `warrant put` files a challenge under its own key's name with no key bound; it reads as a thesis",
          filed == 0 and got in rep["challenges"] and not rep["challenges"][got]["counted"], (filed, out[-200:]))
    before = r.store.lines()
    other, _ = file("entity", {"state": "open", "statement": "s", "serves": []}, "--schema", "obligation@1")
    check("K11 ... and refuses any other kind under such a name, writing nothing", other != 0 and "does not bind this key" in cli.err and r.store.lines() == before, (other, cli.err))


def home_cases():
    r, other = Repo(), Repo(name="s0fractal/other")
    env = os.environ.get("WARRANT_HOME")
    os.environ["WARRANT_HOME"] = str(r.home / "config" / "home.json")
    try:
        seed = r.seed("alice")
        os.chmod(seed, 0o600)
        stray = r.home / "keys" / "stray.seed"                # a key no repository's trust binds
        stray.write_text(K.Key.generate().seed_hex())
        os.chmod(stray, 0o600)
        tree = sorted((str(q), q.read_bytes()) for q in r.root.rglob("*") if q.is_file())
        doc = H.add_identity(H.add_identity(H.empty(), "alice", str(seed)), "zed", str(stray))
        doc = H.add_repository(H.add_repository(doc, str(r.root), "one", "alice"), str(other.root), "two", "zed")
        H.save(doc)
        rows = {x["name"]: x for x in H.listing(H.load())}
        check("H01 Home lists each repository with the repository its v3.json names, its record lines, and whether its "
              "trust binds the signer's key", rows["one"].get("repository") == "s0fractal/warrant" and rows["one"].get("bound") is True
              and rows["one"].get("records") == len(r.store.lines()) and rows["two"].get("bound") is False, rows)
        inside = r.root / "in.seed"
        inside.write_text(K.Key.generate().seed_hex())
        os.chmod(inside, 0o600)
        why_seed = refused_home(H.add_identity, doc, "carol", str(inside))
        loose = other.root / "x.seed"                       # registered first, then its repository
        loose.write_text(K.Key.generate().seed_hex())
        os.chmod(loose, 0o600)
        why_repo = refused_home(H.add_repository, H.add_identity(H.empty(), "carol", str(loose)), str(other.root), "two")
        inside.unlink()
        loose.unlink()
        check("H02 a seed never lies inside a registered repository, whichever is registered first",
              "inside the registered repository" in why_seed and "inside the registered repository" in why_repo, (why_seed, why_repo))
        hp = H.path()
        os.chmod(hp, 0o620)
        writable = refused_home(H.load)
        os.chmod(hp, 0o600)
        link = r.home / "config" / "link.json"
        link.symlink_to(hp)
        linked = refused_home(H.load, link)
        check("H03 a Home other users may write, or a link to one, is refused", "other users may write" in writable
              and "not a link" in linked, (writable, linked))
        os.chmod(stray, 0o644)
        readable = refused_home(H.add_identity, H.empty(), "zed", str(stray))
        os.chmod(stray, 0o600)
        check("H04 a seed others may read is refused at registration", "others may read" in readable, readable)
        code, out = cli(r.home, "status", "--repo", "two", "--json")
        check("H05 `warrant status --repo NAME` reads that registered repository's store, from any directory",
              code == 0 and json.loads(out or "{}").get("repository") == "s0fractal/other", (code, out[-200:]))
        third = r.home / "third"                             # a registered repository whose .warrant leads out of it
        third.mkdir()
        (third / ".warrant").symlink_to(other.dot, target_is_directory=True)
        H.save(dict(doc, repositories=dict(doc["repositories"], three={"path": str(third)})))
        code3 = {cli(r.home, x, "--repo", "three")[0] for x in ("status", "fmt")}
        check("H07 a registered repository's store is confined to it: a `.warrant` link out of it is refused, by a command that writes too", code3 == {2}, code3)
        H.save(doc)
        (other.dot / "v3.json").rename(other.home / "foreign-receiver.json")
        (other.dot / "v3.json").symlink_to(other.home / "foreign-receiver.json")
        rows = {x["name"]: x for x in H.listing(doc)}
        added = refused_home(H.add_repository, H.empty(), str(other.root), "again")
        check("H08 Home reads a repository's v3.json from its store only: a link out of it is refused, when it is listed "
              "and when it is registered", "a link" in rows["two"].get("problem", "") and "a link" in added, (rows["two"], added))
        (other.dot / "v3.json").unlink()
        (other.home / "foreign-receiver.json").rename(other.dot / "v3.json")
        escaping = r.home / "escaping"
        escaping.mkdir()
        (escaping / ".warrant").symlink_to(other.dot, target_is_directory=True)
        why_link = refused_home(H.add_repository, H.empty(), str(escaping), "escaping")      # other's v3.json is its own again
        code_loop, _ = cli(escaping, "roadmap", "--root", str(escaping), "check")
        check("H09 a repository whose `.warrant` links out of it is refused at registration and by the review loop's "
              "commands", "outside" in why_link and code_loop == 2, (why_link, code_loop))
        race = r.home / "config" / "race.json"          # Codex finding 773e7e02f857 on #238: two changes at once
        H.save(H.empty(), race)

        def slow(d):
            time.sleep(0.4)                              # inside the first change, after its read
            return H.add_repository(d, str(r.root), "first")
        first = threading.Thread(target=H.update, args=(slow, race))
        first.start()
        time.sleep(0.1)
        os.environ["WARRANT_HOME"] = str(race)
        code_second, _ = cli(r.home, "home", "add", str(other.root), "--name", "second")
        os.environ["WARRANT_HOME"] = str(r.home / "config" / "home.json")
        first.join()
        names = sorted(H.load(race)["repositories"])
        check("H10 two changes of Home made at once both take effect: the second waits for the first's write",
              code_second == 0 and names == ["first", "second"], (code_second, names))
        shared = r.home / "shared"                      # Codex finding 3f75f9921074 on #238: a Home in a directory others may write
        shared.mkdir()
        H.save(doc, shared / "home.json")
        os.chmod(shared, 0o777)
        refusals = [refused_home(H.load, shared / "home.json"), refused_home(H.save, doc, shared / "home.json"),
                    refused_home(H.update, lambda d: d, shared / "home.json")]
        os.chmod(shared, 0o700)
        check("H11 a Home whose directory other users may write is refused when it is read, saved or changed",
              all("other users may write the Home's directory" in w for w in refusals), refusals)
        cli(r.home, "home")
        check("H06 Home writes nothing into a repository", sorted((str(q), q.read_bytes()) for q in r.root.rglob("*") if q.is_file())
              == tree)
    finally:
        if env is None:
            os.environ.pop("WARRANT_HOME", None)
        else:
            os.environ["WARRANT_HOME"] = env


def refused_home(fn, *a):
    try:
        fn(*a)
        return ""
    except (OSError, ValueError) as e:
        return str(e)


def impact_cases():
    """impact over two reports: a lineage gone from the later one is read in the earlier one, and a blob of the later
    store with its address hides nothing, a blob being no node (Codex's finding 917018f33b0a on #213, on Warrant 2's graph)."""
    from warrant import graph as G
    r = Repo()
    x = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    rep0 = r.report()
    rec = next(json.loads(ln)["record"] for ln in r.store.lines() if R.rid(json.loads(ln)["record"]) == x)
    other = Repo()
    blob = other.store.put_blob(JCS.canon(rec))
    other.entity("alice", "obligation@1", {"state": "open", "statement": "t", "serves": []}, refs=[blob])
    rep1 = other.report()
    try:
        got = next(e for e in G.impact(rep0, rep1)["lineages"] if e["lineage"] == x)
    except (KeyError, StopIteration) as e:
        got = repr(e)
    capped = Repo()
    root = capped.entity("alice", "obligation@1", {"state": "open", "statement": "root", "serves": []})
    prev = root
    for k in range(5):                             # a chain: each rests on the one before, so the walk goes deep
        prev = capped.entity("alice", "obligation@1", {"state": "open", "statement": f"rests {k}", "serves": []}, refs=[prev])
    c1 = capped.report()
    old_max = G.MAX_NODES
    G.MAX_NODES = 3
    try:
        cut = next(e for e in G.impact(Repo().report(), c1)["lineages"] if e["lineage"] == root)
    finally:
        G.MAX_NODES = old_max
    full = next(e for e in G.impact(Repo().report(), c1)["lineages"] if e["lineage"] == root)
    check("DR17b impact says when what rests on a lineage was cut at the walk's bound (complete false), not a shorter "
          "list as if whole (Codex 78eb7170)", cut["complete"] is False and len(cut["rests_on_it"]) < 5
          and full["complete"] is True and len(full["rests_on_it"]) == 5, (cut, full))
    wide = Repo()
    hub = wide.entity("alice", "obligation@1", {"state": "open", "statement": "the hub", "serves": []})
    for k in range(8):                             # eight lineages resting on one: a set's order is the hash seed's
        wide.entity("alice", "obligation@1", {"state": "open", "statement": f"rests {k}", "serves": []}, refs=[hub])
    row = next(e for e in G.impact(Repo().report(), wide.report())["lineages"] if e["lineage"] == hub)
    code = ("import json, sys; sys.path[:0] = [%r, %r]; from world import Repo; from warrant import graph as G;"
            " r = Repo(); print(json.dumps(G.impact(Repo().report(), json.loads(%r))))") % (
        str(ROOT / "tests"), str(ROOT), json.dumps(wide.report()))
    runs = {subprocess.run([sys.executable, "-c", code], env=dict(os.environ, PYTHONHASHSEED=str(seed)),
                           capture_output=True, text=True).stdout for seed in (1, 2, 3)}
    check("DR17c impact lists what rests on a lineage in one order, its ids sorted, whatever the hash seed: eight "
          "dependents, three seeds, one answer (Codex cce71f72)",
          len(row["rests_on_it"]) == 8 and row["rests_on_it"] == sorted(row["rests_on_it"]) and len(runs) == 1
          and next(iter(runs)).strip(), (row["rests_on_it"], len(runs)))
    check("DR17 a lineage removed by the later report is read in the earlier one, whatever else has its address",
          blob == x and x not in {n[0] for n in rep1["graph"]["nodes"]}
          and isinstance(got, dict) and got["gone"] and got["schema"] == "obligation@1" and got["state"] == "open", got)


def release_sources_cases():
    """What a release is admitted by is the store as it is read, its sources with it (antigravity, reading #582)."""
    from warrant import subscriptions as SUB

    def here(cmd, **k):                             # the script run by this package, as n's own would run it
        return subprocess.run([sys.executable, "-c", *cmd[3:]], capture_output=True, cwd=k["cwd"], check=False, env=dict(os.environ, PYTHONPATH=str(ROOT)))
    got = {}
    for where in ("here", "source"):
        r = Repo(git_init=True)
        o = r.entity("alice", "obligation@1", {"state": "open", "statement": "release 1.0", "serves": []})
        done = r.entity("alice", "obligation@1", {"state": "done", "statement": "release 1.0", "serves": [], "refs": ["warrant-graph==1.0"]}, lineage=o)
        r.attest("bob", done)
        said, base = [len(DF.release_duties("py", r.root, "1.0", run=here))], r.store.lines()
        r.put("alice", "challenge", {"target": done, "statement": "hold it", "report": r.blob(b"why")}, refs=[done])
        if where == "source":
            moved_to_source(r, base, "alice")
        said.append(len(DF.release_duties("py", r.root, "1.0", run=here)))
        n = DF.published_report("py", r.root, run=here)
        got[where] = said, DF.head_report(r.root)["lineages"][o]["reliance"], n["lineages"][o]["reliance"], n["snapshot"] == DF.head_report(r.root)["snapshot"]
    check("D13 an objection that lies in a source of the store stands against its release, as one here does, by n's reading and by this one's",
          got == {w: ([1, 0], "CHALLENGED", "CHALLENGED", True) for w in ("here", "source")}, got)

    got = {}
    for how in ("sources.json", "a store@1 record"):
        r = Repo(git_init=True)
        base = r.store.lines()
        for who in ("carol", "eve"):
            r.entity(who, "obligation@1", {"state": "open", "statement": f"{who}'s", "serves": []})
        theirs = [x for x in r.store.lines() if x not in base]
        ref = "refs/heads/stores/both"
        git(r.root, "update-ref", ref, r.commit("a source"))
        r.store.write_lines(base)
        to = {"name": "both", "ref": ref, "actors": ["carol", "eve"]}
        names = lambda *actors: (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [dict(to, actors=list(actors))]}))      # noqa: B023, E731
        if how == "sources.json":
            names("carol", "eve")
        else:
            r.put("alice", "schema", SUB.STORE_SCHEMA)
            r.put("alice", "entity", {"state": "read", "where": [ref], "name": "both", "actors": ["carol", "eve"]}, schema=SUB.SCHEMA)
        r.commit("n")
        git(r.root, "tag", "v0.2")
        kept, lost = r.store.lines(), lambda: {k: len(v) for k, v in DF.rewritten(r.root, "v0.2").items()}                                   # noqa: B023
        seen = [lost()]
        (r.dot / "sources.json").unlink(missing_ok=True)
        r.store.write_lines(base)                                                    # named no longer; a store@1 record of n's is itself lost with it
        seen.append(lost())
        names("carol")
        seen.append(lost())
        (r.dot / "sources.json").unlink()
        r.store.write_lines(sorted({*kept, *theirs}))                                # brought home
        seen.append(lost())
        names("carol", "eve")
        r.store.write_lines(base)
        git(r.root, "update-ref", "-d", ref)
        seen.append(lost().get("sources"))
        (r.dot / "sources.json").unlink()
        seen.append(lost().get("sources"))
        got[how] = seen
    whole = {"records": 0, "blobs": 0}
    check("D14 what n read in a source is n's history: a source named no longer, or for fewer of its actors, is lost with what it holds, unless that was brought home; one that is gone is named",
          got == {"sources.json": [whole, dict(whole, records=2), dict(whole, records=1), whole, 1, 1],
                  "a store@1 record": [whole, dict(whole, records=4), dict(whole, records=3), whole, 1, 1]}, got)


def brought_home_cases():
    """What a source n read held is kept when it is brought home, its files as its records (antigravity on #914)."""
    r = Repo(git_init=True)
    base = r.store.lines()
    o = r.entity("carol", "obligation@1", {"state": "open", "statement": "carol's", "serves": []})
    said = r.blob(b"why carol holds it")
    r.put("carol", "challenge", {"target": o, "statement": "wait", "report": said}, refs=[o])
    theirs, file = r.store.lines(), r.dot / "blobs" / said
    held = file.read_bytes()
    git(r.root, "update-ref", "refs/heads/stores/c", r.commit("a source"))
    names = r.dot / "sources.json"
    names.write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "c", "ref": "refs/heads/stores/c", "actors": ["carol"]}]}))
    r.store.write_lines(base)
    file.unlink()
    r.commit("n")
    git(r.root, "tag", "v0.3")
    lost = lambda: {k: len(v) for k, v in DF.rewritten(r.root, "v0.3").items()}  # noqa: E731
    seen = {"as n read it": lost()}
    names.unlink()
    seen["named no longer"] = lost()
    r.store.write_lines(theirs)
    seen["the records alone"] = lost()
    file.write_bytes(held + b"!")
    seen["another file of its name"] = lost()
    file.write_bytes(held)
    seen["brought home"] = lost()
    check("D15 a file that n read in a source is kept by a copy here, when the source is named no longer: by one of its bytes, and by no other",
          seen == {"as n read it": {"records": 0, "blobs": 0}, "named no longer": {"records": 2, "blobs": 1}, "the records alone": {"records": 0, "blobs": 1},
                   "another file of its name": {"records": 0, "blobs": 1}, "brought home": {"records": 0, "blobs": 0}}, seen)


def moved_source_cases():
    """What a source n read held is lost when its actor is read at another place that lacks it, and a tag of no v3.json is read by its sources.json (mutants of #914)."""
    r = Repo(git_init=True)
    base = r.store.lines()
    r.entity("carol", "obligation@1", {"state": "open", "statement": "carol's", "serves": []})
    git(r.root, "update-ref", "refs/heads/stores/c", r.commit("a source"))
    r.store.write_lines(base)
    r.entity("carol", "obligation@1", {"state": "open", "statement": "carol's other", "serves": []})
    git(r.root, "update-ref", "refs/heads/stores/d", r.commit("another"))
    r.store.write_lines(base)
    names = lambda at: (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": at, "ref": f"refs/heads/stores/{at}", "actors": ["carol"]}]}))  # noqa: E731
    names("c")
    r.commit("n")
    git(r.root, "tag", "v0.6")
    rules = r.dot / "v3.json"
    held = rules.read_bytes()
    rules.unlink()
    r.commit("n, of a time when a store had no v3.json")
    git(r.root, "tag", "v0.7")
    rules.write_bytes(held)
    seen = {}
    for tag in ("v0.6", "v0.7"):
        names("c")
        same = len(DF.rewritten(r.root, tag)["records"])
        names("d")
        seen[tag] = same, len(DF.rewritten(r.root, tag)["records"])
    check("D17 what an actor's source held is lost when this store reads the actor at another place without it, though the actor is the same; a tag that has no v3.json is read by its "
          "sources.json", seen == {"v0.6": (0, 1), "v0.7": (0, 1)}, seen)


def changed_mutants_cases():
    """tests/changed_mutants.py: mutants made on the lines a change touches, whose survivors its author reads (obligation b71bddea6968)."""
    import changed_mutants as CM
    src = ('"""doc"""\nKINDS = {"one", "two"}\n\n\ndef f(a, b):\n    """doc"""\n    if a < 3 and not b:\n        g(a)\n        return a\n'
           '    return {"k": a}.get("k")\n')
    say = lambda on=None: [(x[4][0], x[3]) for x in CM.edits(src, on)]                    # noqa: E731
    want = {(2, 'left out of the set: "one"'), (2, 'left out of the set: "two"'), (7, "condition always true"), (7, "condition always false"), (7, "dropped from and: a < 3"),
            (7, "dropped from and: not b"), (7, "not dropped"), (7, "< made <="), (7, "3 made 4"), (8, "statement deleted"), (9, "return emptied"), (10, "return emptied"),
            (10, "key 'k' made another")}
    whole = []
    for a, b, new, *_ in CM.edits(src):
        ast.parse(src[:a] + new + src[b:])
        whole.append(src[:a] + new + src[b:])
    wide = "x = 'є' if y == 'ї' else 1\n"
    a, b, new, *_ = next(x for x in CM.edits(wide) if x[3] == "== made !=")
    check("CM1 each operator changes one thing on the line it names, every result is a program and no two are one, no word of a docstring is touched, and only the lines asked for are changed",
          set(say()) == want and len(say()) == len(want) == len(set(whole)) and {x[0] for x in say({2, 8})} == {2, 8}
          and (wide.encode()[:a] + new.encode() + wide.encode()[b:]).decode().split() == "x = 'є' if y != 'ї' else 1".split(), sorted(set(say()) ^ want))

    r = Repo(git_init=True)
    (r.root / "pkg").mkdir()
    (r.root / "tests").mkdir()
    (r.root / "pkg" / "m.py").write_text("def f(x):\n    return x > 1\n\n\ndef g(x):\n    return x > 2\n\n\ndef h(x):\n    return x > 3\n")
    (r.root / "tests" / "m_test.py").write_text("X = 1\n")
    r.commit("before")
    git(r.root, "checkout", "-q", "-b", "topic")
    (r.root / "pkg" / "m.py").write_text((r.root / "pkg" / "m.py").read_text().replace("x > 2", "x > 5"))
    (r.root / "tests" / "m_test.py").write_text("X = 2\n")
    r.commit("a change")
    (r.root / "pkg" / "m.py").write_text((r.root / "pkg" / "m.py").read_text().replace("x > 3", "x > 6"))
    for name, text in (("сума.py", "X = 1\n"), ("a*.py", "X = 1\n"), ("a b.py", "X = 1\nY = 2\n")):            # names Git quotes, reads as a pattern or ends with a tab (Codex on #940)
        (r.root / "pkg" / name).write_text(text)
    git(r.root, "add", "-N", "pkg")
    for k, v in (("core.quotePath", "true"), ("diff.noprefix", "true"), ("color.ui", "always")):          # nor does the reader's own Git decide what is read
        git(r.root, "config", k, v)
    lines = CM.changed(r.root, "master")
    check("CM2 the lines are those a change added since it left its base, what is not committed yet too, of Python files that are no tests, whatever their names and the reader's settings of Git",
          lines == {"pkg/m.py": {6, 10}, "pkg/сума.py": {1}, "pkg/a*.py": {1}, "pkg/a b.py": {1, 2}}, lines)

    ms = {m["what"]: m for m in CM.made(r.root, {"pkg/m.py": {6}})}
    ran = []

    def run(test, copy, _tmp, extra=None):
        ran.append((test, (extra or {}).get("WARRANT_SECTION")))
        text = (copy / "pkg" / "m.py").read_text()
        return (1 if ran[-1][1] == "sharp" and "x > 5" not in text else 0), ""
    here = {("t", s): {("pkg/m.py", 6)} for s in ("sharp", "blunt")} | {("t", "elsewhere"): {("pkg/m.py", 2)}} | {j: {("pkg/m.py", 6)} for j in CM.BUILT}
    took = {j: 0 for j in CM.BUILT} | {("t", "sharp"): 2, ("t", "blunt"): 1, ("t", "elsewhere"): 0}
    was = (r.root / "pkg" / "m.py").read_bytes()
    with mock.patch.object(CM.M, "run", run):
        m = ms["> made >="]
        seen = [CM.judge(m, here, took, r.root, None), list(ran)]
        seen += [CM.judge(m, {k: v for k, v in here.items() if k[1] != "sharp"}, took, r.root, None)[0], CM.judge(m, {("t", "elsewhere"): {("pkg/m.py", 2)}}, took, r.root, None)[0],
                 CM.judge(m, here, took, r.root, None, seconds=-1)]
    check("CM3 a mutant is asked of the sections that reach its statement and of no other, nor of one that only holds a built file to its sources, the quickest first, until one does not end well; one that none notices, or none reaches, is said, "
          "and so is how many were asked when the time ran out; the file is as it was",
          seen == [("NOTICED", "t sharp"), [("t", "blunt"), ("t", "sharp")], "SURVIVED", "NOT_REACHED", ("SURVIVED", "0 of 2 sections run in -1 s")]
          and (r.root / "pkg" / "m.py").read_bytes() == was, seen)

    (r.root / "tests" / "n_test.py").write_text("from pkg.m import V\nassert V > 0\n")      # it finds what it imports only as the traced run did (Codex on #940)
    (r.root / "pkg" / "m.py").write_text("V = 1\n")
    names = CM.named(["./pkg/m.py:1", "pkg/../pkg/m.py:1", "pkg/m.py:2-3", f"{CM.M.ROOT}/pkg/m.py:4"])
    m, = CM.made(r.root, {"pkg/m.py": {1}})
    out = CM.judge(m, {("tests/n_test.py", None): {("pkg/m.py", 1)}}, {("tests/n_test.py", None): 0}, r.root, r.root / "tmp")
    check("CM6 a file goes by one name however it is spelled, and a mutant is judged in the surroundings its lines were read in", names == {"pkg/m.py": {1, 2, 3, 4}} and out[0] == "SURVIVED", (names, out))
    ends = []
    for eol in (b"\n", b"\r\n"):                          # where a line ends decides no span (Codex on #940)
        (r.root / "pkg" / "m.py").write_bytes(eol.join([b"# one", b"V = 1", b""]))
        m, = CM.made(r.root, {"pkg/m.py": {2}})
        a, b = m["span"]
        ends.append(((r.root / "pkg" / "m.py").read_bytes()[a:b], m["new"]))
    check("CM5 a span is of the file's bytes, whatever ends its lines", ends == [(b"1", "2")] * 2, ends)
    away = Path(tempfile.mkdtemp())
    (away / "sitecustomize.py").write_text(CM.TRACER)
    (away / "prog.py").write_text("import sys\nif len(sys.argv) > 1:\n    print('never')\nprint('ran', [m for m in sys.modules.values() if getattr(m, '__file__', None) and 'sitecustomize' in str(m)])\n")
    (away / "out").mkdir()
    env = dict(os.environ, PYTHONPATH=str(away), WARRANT_LINES=str(away / "out"), WARRANT_LINES_OF=str(away))
    out = subprocess.run([sys.executable, "-B", str(away / "prog.py")], capture_output=True, text=True, env=env).stdout
    got = sorted({tuple(x.split("\t")) for p in (away / "out").iterdir() for x in p.read_text().splitlines()})
    under = Path(tempfile.mkdtemp())
    (under / "sitecustomize.py").write_text("import sys\nsys.path.append('/brewed')\n")
    both = subprocess.run([sys.executable, "-B", "-c", "import sys; print('/brewed' in sys.path)"], capture_output=True, text=True,
                          env=dict(env, PYTHONPATH=os.pathsep.join([str(away), str(under)])))
    check("CM7 what measures runs the sitecustomize it hides: Homebrew's Python finds its packages by one", both.stdout.strip() == "True", (both.stdout, both.stderr[-300:]))
    check("CM4 the lines a process ran are written down, by a module that shows no file of its own", out.strip() == "ran []"
          and (not hasattr(sys, "monitoring") or [int(b) for a, b in got if a == "prog.py"] == [1, 2, 4]), (got, out))      # no lines before Python 3.12


def another_store_cases():
    """A source is the store it is named as: one that n read by its identity is n's history though the ref is read now without it (antigravity on #914)."""
    from warrant import subscriptions as SUB
    r = Repo(git_init=True)
    base, ref = r.store.lines(), "refs/heads/stores/c"
    r.entity("carol", "obligation@1", {"state": "open", "statement": "carol's", "serves": []})
    git(r.root, "update-ref", ref, r.commit("a source"))
    r.store.write_lines(base)
    r.put("alice", "schema", SUB.STORE_SCHEMA)
    to = {"state": "read", "where": [ref], "name": "c", "actors": ["carol"], "identity": "ab" * 32}
    first = r.put("alice", "entity", to, schema=SUB.SCHEMA)
    r.commit("n")
    git(r.root, "tag", "v0.5")
    lost, seen = lambda: DF.rewritten(r.root, "v0.5"), []                       # noqa: E731
    r.put("alice", "entity", {k: v for k, v in to.items() if k != "identity"}, schema=SUB.SCHEMA, lineage=first)
    seen.append(lost())
    check("D16 a source n read as one store, whose ref is read now as whatever lies there, is asked for as the store it was: it is another, and that is said",
          seen == [{"records": [], "blobs": [], "sources": ["c"]}], seen)


def differential_cases():
    """warrant.differential (roadmap G12): the published release n and this package on one store."""
    r = Repo(git_init=True)
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
    head = DF.head_report(r.root)

    def as_n(rep, **change):
        """`rep` as another engine made it: its code (and so its assessment) another, `change` applied."""
        n = json.loads(json.dumps(dict(rep, code="0" * 64, **change)))
        n["assessment"] = JCS.doc_id({k: n.get(k) for k in DF.OPERANDS})
        return n
    moved = json.loads(json.dumps(head["lineages"]))
    moved[o]["state"] = "released"                       # what another engine might have found
    decl = {"warrant": DF.FORMAT, "differs": ["lineages"], "because": "a migration"}
    got = {"same": DF.compare(as_n(head), head)["verdict"],
           "moved": DF.compare(as_n(head, lineages=moved), head),
           "declared": DF.compare(as_n(head, lineages=moved), head, decl)["verdict"],
           "stale": DF.compare(as_n(head), head, decl)["verdict"],
           "wider": DF.compare(as_n(head, lineages=moved), head, dict(decl, differs=["lineages", "versions"]))["verdict"]}
    check("D01 the published release and the head agree when their reports differ only in the engine's identity (code, "
          "and the assessment digest that includes it)", got["same"] == "SAME", got)
    check("D02 any other difference is refused unless declared, and a declaration names exactly the members that differ: "
          "one that did not occur, or one more than occurred, is refused", got["moved"]["verdict"] == "REFUSED"
          and got["moved"]["differs"] == ["lineages"] and got["declared"] == "DECLARED" and got["stale"] == "REFUSED"
          and got["wider"] == "REFUSED", got)
    forged = dict(as_n(head), code="1" * 64)          # its assessment no longer its operands': no excluded member hides a change
    check("D03 a report whose assessment is not the digest of its own operands (snapshot, trust, profile, as_of, code) is "
          "refused, before anything is compared",
          DF.compare(forged, head)["verdict"] == "REFUSED", DF.compare(forged, head))
    calls = []

    def fake(cmd, **kw):
        calls.append((cmd, kw.get("cwd")))
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(as_n(head)).encode(), stderr=b"")

    def failing(cmd, **kw):                            # a report on stdout, but the run failed: no report
        return subprocess.CompletedProcess(cmd, 1, stdout=json.dumps(as_n(head)).encode(), stderr=b"interrupted")
    n = DF.published_report("/n/python", r.root, run=fake)
    (cmd, cwd), = calls
    try:
        DF.published_report("/n/python", r.root, run=failing)
        unmade = False
    except DF.Unmade:
        unmade = True
    check("D04 the published release runs isolated (-I) from a directory outside the checkout, on this store and its "
          "v3.json receiver, and a run that fails makes no report", cmd[:3] == ["/n/python", "-I", "-c"]
          and cmd[4] == str(r.dot) and json.loads(cmd[5]) == {"trust": r.trust, "profile": r.profile}
          and cwd is not None and not Path(cwd).resolve().is_relative_to(r.root.resolve()) and n["code"] == "0" * 64 and unmade,
          (cmd[:2], cmd[4:], cwd, unmade))
    seen = []

    def where(cmd, **kw):
        seen.append(cmd[0])
        return fake(cmd, **kw)
    old = os.getcwd()
    try:
        os.chdir(r.home)                              # Codex finding 30154b8b64e1 on #246: a path from here, run from elsewhere
        DF.published_report("runner/python", r.root, run=where)
        DF.published_report("python3", r.root, run=where)
    finally:
        os.chdir(old)
    check("D06 an interpreter named by a path is the one that path names from the caller's directory, though it runs "
          "from another; a bare name stays a name for PATH", seen == [str(r.home / "runner" / "python"), "python3"], seen)

    def here(cmd, **kw):                              # the release script, run by this checkout's engine (not -I)
        return subprocess.run([sys.executable, *cmd[2:]], capture_output=True, cwd=kw.get("cwd"), check=False,
                              env=dict(os.environ, PYTHONPATH=str(ROOT)))
    rel = r.entity("alice", "obligation@1", {"state": "open", "statement": "release 9.9", "serves": []})
    stages = {"open": DF.release_duties("py", r.root, "9.9", run=here)}
    closed = r.entity("alice", "obligation@1", {"state": "done", "statement": "release 9.9", "serves": [],
                                                 "refs": ["warrant-graph==9.9"]}, lineage=rel)
    stages["closed"] = DF.release_duties("py", r.root, "9.9", run=here)
    r.attest("bob", closed, verdict="accept")
    stages["accepted"] = DF.release_duties("py", r.root, "9.9", run=here)
    stages["other version"] = DF.release_duties("py", r.root, "9.10", run=here)
    forgiven = r.entity("alice", "obligation@1", {"state": "open", "statement": "release 9.11", "serves": []})
    r.entity("dave", "obligation@1", {"state": "released", "statement": "release 9.11", "serves": [],
                                       "refs": ["warrant-graph==9.11"]}, lineage=forgiven)
    stages["released"] = DF.release_duties("py", r.root, "9.11", run=here)
    check("D07 release n admits n+1 only through a release duty n's own engine finds closed and accepted with the "
          "version's ref: none while open, none while its closure waits for the acceptor, none for another version, "
          "none forgiven (released) by the owner", stages == {"open": [], "closed": [], "accepted": [closed],
                                                               "other version": [], "released": []}, stages)

    def release(n, accepted):
        """main --release 1.0 with N_PYTHON's answers made here: the reports of this store, `accepted`, version `n`."""
        out = io.StringIO()
        answers = {DF.RELEASE_SCRIPT: lambda args: {"release": args[0], "accepted": accepted},
                   DF.WAITING_SCRIPT: lambda args: {"release": args[0], "waiting": []},
                   DF.VERSION_SCRIPT: lambda args: n, DF.SCRIPT: lambda args: as_n(DF.head_report(r.root))}
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            old_pr = DF.published
            DF.published = lambda python, root, script, *args, run=None: answers[script](args)
            try:
                code = DF.main(["--python", "py", "--root", str(r.root), "--release", "1.0"])
            finally:
                DF.published = old_pr
        return code, json.loads(out.getvalue())
    r.commit("n 0.1")
    git(r.root, "tag", "v0.1")
    code, verdict = release("0.1", [])
    check("D08 --release refuses a release whose reports agree (here SAME but for the release) when no release duty "
          "of it is accepted", code == 1 and verdict["verdict"] == "REFUSED" and verdict["differs"] == []
          and verdict["release"]["accepted"] == [], verdict)
    records = r.dot / "records.jsonl"
    before = set(records.read_bytes().splitlines())
    r.entity("alice", "obligation@1", {"state": "open", "statement": "n's own", "serves": []})
    spare = r.blob(b"n's own")
    line, = set(records.read_bytes().splitlines()) - before
    r.commit("n 0.2")
    git(r.root, "tag", "v0.2")
    kept = records.read_bytes()
    stages = {"kept": release("0.2", [closed])}
    records.write_bytes(b"".join(x + b"\n" for x in kept.splitlines() if x != line))
    stages["line"] = release("0.2", [closed])
    records.write_bytes(kept)
    held = (r.dot / "blobs" / spare).read_bytes()
    (r.dot / "blobs" / spare).unlink()
    stages["blob"] = release("0.2", [closed])
    (r.dot / "blobs" / spare).write_bytes(held)
    # A line moved from the store to a source it declares is kept, by the source's actors (Codex 40e9bfb0 on the
    # 3.0.0a9 closure); a declared source this clone lacks is named, never read as empty.
    env = dict(os.environ, GIT_INDEX_FILE=str(r.home / "src-index"))
    blob = subprocess.run(["git", "-C", str(r.root), "hash-object", "-w", "--stdin"], input=line + b"\n",
                          capture_output=True, check=True).stdout.decode().strip()
    subprocess.run(["git", "-C", str(r.root), "update-index", "--add", "--cacheinfo",
                    f"100644,{blob},.warrant/records.jsonl"], env=env, check=True)
    tree = subprocess.run(["git", "-C", str(r.root), "write-tree"], env=env, capture_output=True,
                          check=True).stdout.decode().strip()
    src = subprocess.run(["git", "-C", str(r.root), "-c", "user.name=t", "-c", "user.email=t@t", "commit-tree", tree,
                          "-m", "src"], capture_output=True, check=True).stdout.decode().strip()
    git(r.root, "update-ref", "refs/heads/stores/mv", src)
    moving = {}
    for who in (["alice"], ["bob"]):
        (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
            {"name": "mv", "ref": "refs/heads/stores/mv", "actors": who}]}))
        records.write_bytes(b"".join(x + b"\n" for x in kept.splitlines() if x != line))
        moving[who[0]] = release("0.2", [closed])
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "mv", "ref": "refs/heads/stores/mv", "actors": ["alice"]}]}))
    git(r.root, "update-ref", "-d", "refs/heads/stores/mv")
    moving["absent"] = release("0.2", [closed])
    records.write_bytes(kept)
    (r.dot / "sources.json").unlink()
    got = {k: (c, v["verdict"], (v.get("release") or {}).get("history")) for k, (c, v) in moving.items()}
    check("D09b n's store is read as n's engine reads it, with the sources it declares: a line moved to a source, "
          "filed there by one of the source's actors, is kept; one by another actor is left out, so still lost; a "
          "declared source this clone lacks is named and refuses (Codex 40e9bfb0 on the 3.0.0a9 closure)",
          got == {"alice": (0, "SAME", {"of": "refs/tags/v0.2", "records": 0, "blobs": 0}),
                  "bob": (1, "REFUSED", {"of": "refs/tags/v0.2", "records": 1, "blobs": 0}),
                  "absent": (1, "REFUSED", {"of": "refs/tags/v0.2", "records": 1, "blobs": 0, "sources": 1})}
          and "mv" in moving["absent"][1]["why"], got)
    # A blob of n's tag is kept only by a copy with its bytes: one of its name with other bytes, here or in a source,
    # is lost history (Codex a38145f2 on the 3.0.0a9 closure).
    def source_with_blob(data):
        env2 = dict(os.environ, GIT_INDEX_FILE=str(r.home / "blob-index"))
        if (r.home / "blob-index").exists():
            (r.home / "blob-index").unlink()
        oid = subprocess.run(["git", "-C", str(r.root), "hash-object", "-w", "--stdin"], input=data,
                             capture_output=True, check=True).stdout.decode().strip()
        subprocess.run(["git", "-C", str(r.root), "update-index", "--add", "--cacheinfo",
                        f"100644,{oid},.warrant/blobs/{spare}"], env=env2, check=True)
        tr = subprocess.run(["git", "-C", str(r.root), "write-tree"], env=env2, capture_output=True,
                            check=True).stdout.decode().strip()
        c = subprocess.run(["git", "-C", str(r.root), "-c", "user.name=t", "-c", "user.email=t@t", "commit-tree", tr,
                            "-m", "blob"], capture_output=True, check=True).stdout.decode().strip()
        git(r.root, "update-ref", "refs/heads/stores/bl", c)
    real = (r.dot / "blobs" / spare).read_bytes()
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "bl", "ref": "refs/heads/stores/bl", "actors": ["alice"]}]}))
    swapped = {}
    (r.dot / "blobs" / spare).unlink()
    source_with_blob(real)
    swapped["source, same bytes"] = release("0.2", [closed])
    source_with_blob(b"other bytes")
    swapped["source, other bytes"] = release("0.2", [closed])
    (r.dot / "blobs" / spare).write_bytes(b"other bytes")
    swapped["here, other bytes"] = release("0.2", [closed])
    lost = DF.rewritten(r.root, "v0.2")["blobs"]                   # asked of the history alone: compared by bytes, not by name
    (r.dot / "blobs" / "a-folder").mkdir()                         # what is no file is passed over
    try:
        lost += DF.rewritten(r.root, "v0.2")["blobs"]
    except OSError as e:
        lost.append(repr(e))
    (r.dot / "blobs" / "a-folder").rmdir()
    (r.dot / "blobs" / spare).write_bytes(real)
    git(r.root, "update-ref", "-d", "refs/heads/stores/bl")
    (r.dot / "sources.json").unlink()
    got = {k: (c, v["verdict"], (v.get("release") or {}).get("history", {}).get("blobs")) for k, (c, v) in swapped.items()}
    check("D09c a blob of n's tag is kept only by a copy with the tag's bytes: a source's copy with them keeps it; "
          "one of its name with other bytes is lost, in a source or here, where the store itself refuses it and no verdict is made "
          "(UNMADE) (Codex a38145f2 on the 3.0.0a9 closure)",
          got == {"source, same bytes": (0, "SAME", 0), "source, other bytes": (1, "REFUSED", 1),
                  "here, other bytes": (2, "UNMADE", None)} and lost == [spare] * 2, (got, lost))
    stages["no tag"] = release("0.3", [closed])
    stages["not a version"] = release("0.2^{}", [closed])         # git would read v0.2^{} as v0.2's commit
    git(r.root, "branch", "v0.4")                                   # a branch, not a tag (Codex finding 9b3268821dd4)
    stages["a branch"] = release("0.4", [closed])
    empty = subprocess.run(["git", "-C", str(r.root), "mktree"], input=b"", capture_output=True, check=True).stdout.decode().strip()
    git(r.root, "tag", "v0.5", git(r.root, "commit-tree", empty, "-m", "no store").strip())
    stages["a tag with no store"] = release("0.5", [closed])
    got = {k: (c, v["verdict"], (v.get("release") or {}).get("history")) for k, (c, v) in stages.items()}
    check("D09 --release refuses a release whose store lost a record line or a blob of the store at n's tag (v + n's "
          "version): n's history is challenged, never rewritten; without that tag (a branch of its name is no tag), or when n names no public version (the tag's only "
          "source, read as a git revision), no verdict is made (UNMADE)",
          got == {"kept": (0, "SAME", {"of": "refs/tags/v0.2", "records": 0, "blobs": 0}),
                  "line": (1, "REFUSED", {"of": "refs/tags/v0.2", "records": 1, "blobs": 0}),
                  "blob": (1, "REFUSED", {"of": "refs/tags/v0.2", "records": 0, "blobs": 1}),
                  "no tag": (2, "UNMADE", None), "not a version": (2, "UNMADE", None),
                  "a branch": (2, "UNMADE", None), "a tag with no store": (2, "UNMADE", None)}, got)

    def admitted(doc):
        f = r.home / "decl.json"
        f.write_text(json.dumps(doc))
        try:
            return DF.declaration(f)["differs"]
        except DF.Unmade:
            return None
    got = {"good": admitted(decl), "empty": admitted(dict(decl, differs=[])), "no reason": admitted(dict(decl, because=" ")),
           "not names": admitted(dict(decl, differs=[1])), "extra": admitted(dict(decl, by="x"))}
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = DF.main(["--python", "/nonexistent/python", "--root", str(r.root)])
    check("D05 a declaration names one member or more and says why; anything else is no declaration, and a release that "
          "cannot be run makes no verdict (UNMADE, exit 2)", got["good"] == ["lineages"]
          and all(v is None for k, v in got.items() if k != "good") and code == 2
          and json.loads(out.getvalue())["verdict"] == "UNMADE", (got, code))
    silence_cases(here)


def silence_cases(here):
    """A pre-release whose reviewer is away (warrant/differential.py `silent`): a day unanswered on the base branch."""
    from warrant import differential as DF
    from warrant import graph as G
    from warrant import repo as RP
    r, hour, t0 = Repo(git_init=True), 3600, 1_790_000_000
    (r.dot / "merge.json").write_text(json.dumps({"base": "master"}))
    base = "refs/remotes/origin/master"

    def commit(what, hours):
        r.commit(what)
        who = {f"GIT_{w}_DATE": f"{t0 + hours * hour} +0000" for w in ("AUTHOR", "COMMITTER")}
        subprocess.run(["git", "-C", str(r.root), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--amend",
                        "--no-edit", "--allow-empty"], check=True, env=dict(os.environ, **who), capture_output=True)
        return subprocess.run(["git", "-C", str(r.root), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()

    def ask(version="9.9a1", at=100):
        try:
            got = DF.silent("py", r.root, version, now=t0 + at * hour, run=here)
        except IndexError as e:
            return repr(e)
        return got if isinstance(got, dict) else next((w for w in (
            "stable", "closures", "holds a record", "is not on", "less than") if w in got), got)

    def close(version, state="done"):
        root = r.entity("alice", "obligation@1", {"state": "open", "statement": f"release {version}", "serves": []})
        return r.entity("alice", "obligation@1", {"state": state, "statement": f"release {version}", "serves": [],
                                                   "refs": [f"warrant-graph=={version}"]}, lineage=root)
    git(r.root, "update-ref", base, commit("before", 0))
    got = {"no closure": ask()}
    closure = close("9.9a1")
    close("9.9")
    filed = commit("the closure, on a branch", 1)
    got["on a branch only"] = ask()
    # merged at 50 h: the base branch had it then, whatever its own commit (1 h) and its record say
    tree = subprocess.run(["git", "-C", str(r.root), "rev-parse", f"{filed}^{{tree}}"], capture_output=True, text=True,
                          check=True).stdout.strip()
    who = {f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER")
           for k, v in (("NAME", "t"), ("EMAIL", "t@t"), ("DATE", f"{t0 + 50 * hour} +0000"))}
    merge = subprocess.run(["git", "-C", str(r.root), "commit-tree", tree, "-m", "merge", "-p", f"{filed}^", "-p", filed],
                           capture_output=True, text=True, check=True, env=dict(os.environ, **who)).stdout.strip()
    git(r.root, "update-ref", base, merge)
    git(r.root, "reset", "-q", "--hard", merge)
    got |= {"23 h": ask(at=73), "24 h": ask(at=74), "stable": ask("9.9", at=74), "another": ask("9.10a1", at=74)}
    # another branch, cut before the closure, merged at 60 h: it brings nothing about it, and starts no new day
    aside = subprocess.run(["git", "-C", str(r.root), "commit-tree", f"{filed}^^{{tree}}", "-m", "aside", "-p", f"{filed}^"],
                           capture_output=True, text=True, check=True, env=dict(os.environ, **who)).stdout.strip()
    who |= {f"GIT_{w}_DATE": f"{t0 + 60 * hour} +0000" for w in ("AUTHOR", "COMMITTER")}
    merge = subprocess.run(["git", "-C", str(r.root), "commit-tree", tree, "-m", "merge 2", "-p", merge, "-p", aside],
                           capture_output=True, text=True, check=True, env=dict(os.environ, **who)).stdout.strip()
    git(r.root, "update-ref", base, merge)
    git(r.root, "reset", "-q", "--hard", merge)
    got["after another merge"] = ask(at=74)
    records = r.dot / "records.jsonl"
    kept = records.read_bytes()
    # eve holds no role: her challenge is not counted, and is an answer all the same
    r.put("eve", "challenge", {"target": closure, "statement": "it does not hold"}, refs=[closure])
    got["challenged"] = ask(at=200)
    later = commit("a challenge", 60)
    git(r.root, "update-ref", base, later)
    records.write_bytes(kept)                               # the tagged commit is older than the challenge
    got["challenged after the tag"] = ask(at=200)
    git(r.root, "update-ref", base, merge)
    r.attest("bob", closure)
    got["accepted"] = ask(at=200)
    records.write_bytes(kept)
    (r.dot / "archive").mkdir()
    (r.dot / "archive" / "current").symlink_to("../records.jsonl")
    git(r.root, "update-ref", base, commit("a link in the store", 61))
    (r.dot / "archive" / "current").unlink()
    try:
        refused = ask(at=200)
    except DF.Unmade as e:
        refused = "is a link" in str(e)
    check("LNK10 nor is a closure read as unanswered on a branch whose store has a link in it", refused is True, refused)
    git(r.root, "update-ref", base, commit("the link is out", 90))
    mended = ask(at=100), ask(at=115)
    check("LNK13 and its day begins when the link is out: nobody could answer what nobody could read",
          mended[0] == "less than" and isinstance(mended[1], dict) and mended[1]["since"] == t0 + 90 * hour, mended)
    git(r.root, "update-ref", base, merge)
    check("D10 a pre-release whose duty is closed goes on without its acceptance once the closure has stood a day on the "
          "base branch with no challenge: counted from the merge that brought it, not from the author's commit or record; "
          "never a stable release, another version, a closure only on a branch, one challenged by anybody (after the "
          "tagged commit too)", got == {
              "no closure": "closures", "on a branch only": "is not on", "23 h": "less than",
              "24 h": {"closure": closure, "since": t0 + 50 * hour}, "stable": "stable", "another": "closures",
              "after another merge": {"closure": closure, "since": t0 + 50 * hour},
              "challenged": "closures", "challenged after the tag": "holds a record", "accepted": "closures"}, got)
    # PENDING, unchallenged and a day old, and nobody is silent (Codex 69fca01b36d6 on 3b0a4f31a610)
    open_ = r.entity("alice", "obligation@1", {"state": "open", "statement": "first this", "serves": []})
    unmet = r.entity("alice", "obligation@1", {"state": "done", "statement": "first this", "serves": []}, lineage=open_)
    nobody = {}
    for k, (what, author, requires, said) in enumerate((
            ("a reviewer is asked", "alice", (), None), ("what it requires is open", "alice", (unmet,), None),
            ("accepted, what it requires is open", "alice", (unmet,), "accept"),
            ("closed by the only acceptor", "bob", (), None), ("the reviewer said something else", "alice", (), "decline"))):
        version = f"8.{k}a1"
        root = r.entity(author, "obligation@1", {"state": "open", "statement": f"release {version}", "serves": []})
        leaf = r.entity(author, "obligation@1", {"state": "done", "statement": f"release {version}", "serves": [],
                                                  "refs": [f"warrant-graph=={version}"]}, lineage=root, requires=requires)
        if said:
            r.attest("bob", leaf, verdict=said)
        nobody[what] = version, r.report()["versions"][leaf]["guard"]
    git(r.root, "update-ref", base, commit("more duties", 70))
    nobody = {what: (guard, isinstance(ask(v, at=200), dict)) for what, (v, guard) in nobody.items()}
    r.attest("bob", closure)
    r.profile["roles"]["roadmap/acceptor"] = ["bob", "carol"]          # accepted, and another acceptor has not spoken
    r.write_config()
    git(r.root, "update-ref", base, commit("accepted", 71))
    met = ask(at=200)
    check("D12 a closure is silent only when somebody other than its author may accept it and has said nothing, and all it "
          "requires is met: a pending guard alone is not a reviewer who is away",
          nobody == {what: ("PENDING", what == "a reviewer is asked") for what in nobody} and len(nobody) == 5
          and met == "closures", (nobody, met))
    open_ = r.entity("alice", "obligation@1", {"state": "open", "statement": "release 7.0a1", "serves": []})
    leaf = r.entity("alice", "obligation@1", {"state": "done", "statement": "release 7.0a1", "serves": [], "refs": ["warrant-graph==7.0a1"]}, lineage=open_)
    r.attest("bob", leaf, verdict="decline")
    r.profile["roles"]["roadmap/acceptor"] = ["bob"]
    old_key = r.trust["keys"]["bob"][0]
    said = {}
    for k, ended in enumerate(({}, {"ended": {old_key: []}})):           # the key that signed it ends, and nothing keeps what it signed
        r.trust = dict(r.trust, keys=dict(r.trust["keys"], bob=sorted({old_key, K.Key.from_seed_hex("0e" * 32).public})), **ended)
        r.write_config()
        git(r.root, "update-ref", base, commit(f"rules {k}", 72 + k))
        rep = RP.Repo(r.root).report()
        said[bool(ended)] = isinstance(ask("7.0a1", at=300), dict), [x["version"] for x in G.due(rep, r.profile, "bob", ("obligation@1",), rep["_recs"])].count(leaf)
    check("D18 what a key signed that has ended is no answer: the release counts the reviewer as asked where `roadmap due` asks them, and not where they have answered",
          said == {False: (False, 0), True: (True, 1)}, said)
    quiet, seen = {"closure": closure, "since": 1}, []
    same = {"verdict": "SAME", "differs": []}
    old = DF.published_version, DF.rewritten, DF.release_duties, DF.silent
    try:
        DF.published_version, DF.rewritten = lambda p, root: "0.1", lambda root, tag: {"records": [], "blobs": []}
        for duties, says in (([], quiet), ([], "not yet"), ([closure], quiet)):
            DF.release_duties, DF.silent = lambda p, root, v, d=duties: d, lambda p, root, v, s=says: s
            out = DF.admit("py", r.root, "9.9a1", same)
            seen.append((out["verdict"], out["release"].get("silent"), "not yet" in out.get("why", "")))
        DF.release_duties, DF.silent = lambda p, root, v: [], lambda p, root, v: quiet
        worse = DF.admit("py", r.root, "9.9a1", {"verdict": "REFUSED", "differs": ["lineages"], "why": "undeclared"})
    finally:
        DF.published_version, DF.rewritten, DF.release_duties, DF.silent = old
    check("D11 --release says that it goes on by silence, never that the duty was accepted, says why when it does not, "
          "and silence admits nothing the reports refuse", seen == [("SAME", quiet, False), ("REFUSED", None, True),
                                                                      ("SAME", None, False)]
          and worse["verdict"] == "REFUSED", (seen, worse))


def ledger_cases():
    """warrant.graph.ledger, the witness ledger (roadmap a997b9e40f55; Codex challenge 80330b9974ca on its #170 closure:
    a refutation was credited across closures). A replay counts for the challenge's own target only."""
    from warrant import graph as G
    r = Repo()
    a, b = (r.entity("alice", "obligation@1", {"state": "done", "statement": s, "serves": []},
                     lineage=r.entity("alice", "obligation@1", {"state": "open", "statement": s, "serves": []})) for s in "ab")
    for v in (a, b):
        r.attest("bob", v)
    ca = r.put("eve", "challenge", {"target": a, "statement": "a is wrong"}, refs=[a])
    cb = r.put("eve", "challenge", {"target": b, "statement": "b is wrong"}, refs=[b])
    r.put("carol", "attest", {"target": ca, "verdict": "reproduces", "on": a}, refs=[ca, a])
    r.put("carol", "attest", {"target": cb, "verdict": "reproduces", "on": a}, refs=[cb, a])    # run on another version
    r.put("eve", "attest", {"target": cb, "verdict": "reproduces", "on": b}, refs=[cb, b])      # by a non-replayer
    recs = lambda: {i: e[0]["record"] for i, e in r.store.snapshot().lines.items()}
    rows = G.ledger(r.report(), recs())
    check("WL1 the witness ledger: an acceptance is refuted, and a challenge credited, only by a replayer's `reproduces` on "
          "that challenge's own target; one run on another version, or by a non-replayer, refutes and credits nothing",
          rows.get("bob") == {"accepted": sorted([a, b]), "refuted": [[a, ca]], "challenged": [], "replayed": [],
                                      "missed": [], "caught": []}
          and rows.get("eve") == {"accepted": [], "refuted": [], "challenged": sorted([ca, cb]), "replayed": [ca],
                                          "missed": [], "caught": []}, rows)
    # Codex challenge on c1cace09dd7c: an acceptance made after the refutation, citing the challenge and its replay,
    # was read as refuted; "later" was not checked.
    c2 = r.entity("alice", "obligation@1", {"state": "done", "statement": "c", "serves": []},
                  lineage=r.entity("alice", "obligation@1", {"state": "open", "statement": "c", "serves": []}))
    cc = r.put("eve", "challenge", {"target": c2, "statement": "c is wrong"}, refs=[c2])
    run = r.put("carol", "attest", {"target": cc, "verdict": "reproduces", "on": c2}, refs=[cc, c2])
    r.put("bob", "attest", {"target": c2, "verdict": "accept", "note": "knowing the refutation"}, refs=[c2, cc, run])
    late = G.ledger(r.report(), recs()).get("bob", {})
    check("WL2 an acceptance that cites the challenge and its replay was made after the refutation: it is not refuted",
          c2 in late.get("accepted", []) and [c2, cc] not in late.get("refuted", []) and late.get("refuted") == [[a, ca]], late)
    c3 = r.entity("alice", "obligation@1", {"state": "done", "statement": "d", "serves": []},
                  lineage=r.entity("alice", "obligation@1", {"state": "open", "statement": "d", "serves": []}))
    cd = r.put("eve", "challenge", {"target": c3, "statement": "d is wrong"}, refs=[c3])
    r.put("carol", "attest", {"target": cd, "verdict": "reproduces", "on": c3}, refs=[cd, c3])
    r.attest("bob", c3)                                          # cites nothing, dated after the replay
    late = G.ledger(r.report(), recs()).get("bob", {})
    check("WL3 ... and one dated after the replay, citing nothing, is not refuted either: `at` orders what no citation does",
          c3 in late.get("accepted", []) and [c3, cd] not in late.get("refuted", []), late)
    # Codex challenge caae1baae65e on e18c26ee0bf9: citing an unreplayed challenge exempted a later refutation (F1),
    # and a replay citing the acceptance, with an earlier `at`, was read as earlier (F2).
    def done(s):
        return r.entity("alice", "obligation@1", {"state": "done", "statement": s, "serves": []},
                        lineage=r.entity("alice", "obligation@1", {"state": "open", "statement": s, "serves": []}))
    e = done("e")
    ce = r.put("eve", "challenge", {"target": e, "statement": "e is wrong, not yet reproduced"}, refs=[e])
    ae = r.put("bob", "attest", {"target": e, "verdict": "accept"}, refs=[e, ce])
    r.put("carol", "attest", {"target": ce, "verdict": "reproduces", "on": e}, refs=[ce, e, ae])
    late = G.ledger(r.report(), recs()).get("bob", {})
    check("WL4 an acceptance citing a challenge not yet reproduced is refuted by a replay that comes after it: knowing an "
          "objection is not knowing its reproduction", [e, ce] in late.get("refuted", []), late)
    f = done("f")
    af = r.put("bob", "attest", {"target": f, "verdict": "accept"}, refs=[f], at=1800000100)
    cf = r.put("eve", "challenge", {"target": f, "statement": "f is wrong"}, refs=[f, af], at=1800000101)
    r.put("carol", "attest", {"target": cf, "verdict": "reproduces", "on": f}, refs=[cf, f, af], at=1800000050)
    late = G.ledger(r.report(), recs()).get("bob", {})
    check("WL5 a replay that cites the acceptance comes after it whatever its `at` says: a citation orders before any date",
          [f, cf] in late.get("refuted", []) and not r.report()["problems"], late)
    g = done("g")
    cg = r.put("eve", "challenge", {"target": g, "statement": "g is wrong"}, refs=[g], at=1800000200)
    rg = r.put("carol", "attest", {"target": cg, "verdict": "reproduces", "on": g}, refs=[cg, g], at=1800000210)
    note = r.entity("alice", "obligation@1", {"state": "open", "statement": "g refuted", "serves": []}, refs=[rg])
    r.put("bob", "attest", {"target": g, "verdict": "accept"}, refs=[g, note], at=1800000150)
    late = G.ledger(r.report(), recs()).get("bob", {})
    check("WL6 ... and an acceptance citing the replay, through a record that cites it, comes after it whatever its own "
          "`at` says: it is not refuted", g in late.get("accepted", []) and [g, cg] not in late.get("refuted", []), late)
    # Codex challenge 049f0ec2b8c5 on 39a921e41990: an attest that did not match the guard (scope=partial) was compared
    # with the replay, and its acceptor read as refuted though the one acceptance that counted cites the replay.
    guard = {"quorum": 1, "roles": ["roadmap/acceptor"], "match": {"verdict": "accept", "scope": "full"}, "requires": []}
    for early in ("partial", "full"):
        q = Repo()
        o = q.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
        v = q.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o, guard=guard)
        q.put("bob", "attest", {"target": v, "verdict": "accept", "scope": early}, refs=[v])
        cq = q.put("eve", "challenge", {"target": v, "statement": "wrong"}, refs=[v])
        rq = q.put("carol", "attest", {"target": cq, "verdict": "reproduces", "on": v}, refs=[cq, v])
        q.put("bob", "attest", {"target": v, "verdict": "accept", "scope": "full"}, refs=[v, rq])
        rows = G.ledger(q.report(), {i: e[0]["record"] for i, e in q.store.snapshot().lines.items()}).get("bob", {})
        if early == "partial":
            partial = (rows, v in rows.get("accepted", []) and rows.get("refuted") == [])
        else:
            full = (rows, rows.get("refuted") == [[v, cq]])
    check("WL7 only an attest that counts toward the version's guard (every member of its match) is an acceptance: one "
          "short of the match, before the replay, refutes nobody; one that matches does",
          partial[1] and full[1], (partial[0], full[0]))


def foreign_json_cases():
    """Readers of someone else's JSON (found on 2026-12-15 while re-reading #692 and #694): json.loads raises
    RecursionError on deep nesting, which a reader that catches ValueError does not catch."""
    import hashlib
    from warrant import jcs as C
    from warrant import pins as P
    from warrant import resolve as RS
    from warrant import sources as SR
    from warrant_agent import changes as CH
    from warrant_agent import remote as RMT
    deep = b"[" * 200000 + b"]" * 200000
    h = hashlib.sha256(deep).hexdigest()

    def said(f):
        try:
            return f()
        except Exception as e:
            return type(e).__name__
    got = {"parse": said(lambda: C.parse(deep)), "an acceptance's files": said(lambda: P.resolve_files(h, {h: deep})),
           "a served store's lines": said(lambda: RMT._maps([deep])), "their actor": said(lambda: RMT._actor(deep)),
           "a source's line": said(lambda: SR.actor_of(deep)), "a changed line": said(lambda: len(CH.subset(Snapshot([deep], {}), set()).raw))}
    check("FJ1 JSON nested past any limit in what another wrote (an acceptance's files, a store's lines served over HTTPS, "
          "a source's) is read as what cannot be read, as malformed JSON is, and stops no reader",
          got == {"parse": "ValueError", "an acceptance's files": h, "a served store's lines": [], "their actor": None,
                  "a source's line": None, "a changed line": 0}, got)
    mods = [P, RS, SR, CH, RMT] + [__import__(f"warrant.{n}", fromlist=[n]) for n in ("anchor", "gate", "graph", "roadmap")]
    raw = [m.__name__ for m in mods if "json.loads(" in Path(m.__file__).read_text()]
    check("FJ2 the modules that read others' JSON read it through jcs.parse or jcs.loads alone: no json.loads in them", raw == [], raw)


def canary_cases():
    """Canaries in the witness ledger (roadmap WAR-3, 4b77843dd4a6): a flaw committed to by hash before the version that
    carries it is filed, revealed after the verdicts."""
    from warrant import graph as G
    from warrant import jcs as C
    salt = "5a" * 32

    def body(s):
        return {"state": "done", "statement": s, "serves": []}

    def plant(r, s, commit="before", planter="alice", committer=None, about=None):
        """(version, opening's bytes): an obligation's done version, its flaw committed to before or after it is filed."""
        data = G.opening(body(about or s), f"{s}: the count is off by one", salt)
        seal = lambda: r.entity(committer or planter, "obligation@1", {"state": "open", "statement": f"sealed {s}", "serves": []},  # noqa: E731
                                refs=[C.digest(data)])
        held = [seal()] if commit == "before" else []
        v = r.entity(planter, "obligation@1", body(s),
                     lineage=r.entity(planter, "obligation@1", {"state": "open", "statement": s, "serves": []}),
                     refs=held if committer else [])          # another's commitment is in no chain of the planter's: cited
        if commit == "after":
            seal()
        return v, data

    def reveal(r, v, data, cites=(), by="alice", run=True, says=None):
        c = r.put(by, "challenge", {"target": v, "statement": says or json.loads(data)["flaw"]}, refs=sorted([v, r.blob(data), *cites]))
        if run:
            r.put("carol", "attest", {"target": c, "verdict": "reproduces", "on": v}, refs=[c, v])
        return c

    def rows(r):
        rep = RP.Repo(r.root).report()
        return {a: (x["missed"], x["caught"]) for a, x in G.ledger(rep).items() if x["missed"] or x["caught"]}, rep["problems"]
    r = Repo()
    v, data = plant(r, "planted")
    sealed = rows(r)
    r.attest("bob", v)
    mine = r.put("eve", "challenge", {"target": v, "statement": "the count is wrong"}, refs=[v])
    c = reveal(r, v, data, [mine])
    got = rows(r)
    check("CY1 a canary: a flaw committed to by hash, the version filed after it, two actors' verdicts, then the opening "
          "published with a challenge a replayer reproduced; the ledger charges the one that accepted and credits the one "
          "that had challenged it, and an unrevealed commitment is no problem of the store and names nobody",
          sealed == ({}, []) and got == ({"bob": ([[v, c]], []), "eve": ([], [[v, c]])}, []), (sealed, got))
    r = Repo()
    late, data = plant(r, "found later", commit="after")
    r.attest("bob", late)
    reveal(r, late, data)
    check("CY2 a flaw committed to after its version was filed is no canary: a mistake found later is not a plant, whatever "
          "the dates say", rows(r) == ({}, []), rows(r))
    r = Repo()
    other, data = plant(r, "one thing", about="another thing")
    foreign, data2 = plant(r, "sealed by another", committer="dave")
    for x, d in ((other, data), (foreign, data2)):
        r.attest("bob", x)
        reveal(r, x, d)
    check("CY3 an opening that names another body, or one the revealer did not commit to itself, makes no canary",
          rows(r) == ({}, []), rows(r))
    r = Repo()
    v, data = plant(r, "only said to be wrong")
    r.attest("bob", v)
    reveal(r, v, data, run=False)
    check("CY4 a reveal no replayer reproduced charges nobody: the planter's word is not evidence", rows(r) == ({}, []), rows(r))
    r = Repo()
    v, data = plant(r, "two late ones")
    c = reveal(r, v, data)
    r.put("eve", "challenge", {"target": v, "statement": "me too"}, refs=[v])
    r.put("bob", "attest", {"target": v, "verdict": "accept"}, refs=[v, c])
    check("CY5 an acceptance that cites the reveal is not charged, and a challenge the reveal does not cite is not credited",
          rows(r) == ({}, []), rows(r))
    try:
        G.opening({}, "x", "short")
        refused = False
    except ValueError:
        refused = True
    check("CY6 an opening without a 64-hex salt is refused: a guessed flaw could be tried against the commitment", refused)
    r = Repo()
    v, data = plant(r, "something is wrong")
    r.attest("bob", v)
    reveal(r, v, data, says="the total overflows, found last week")
    check("CY7 a reveal that states another flaw than the one committed to is no canary: a vague commitment filed with "
          "every version does not turn a later find into a plant", rows(r) == ({}, []), rows(r))
    r = Repo()
    v, data = plant(r, "beside hostile evidence")
    r.attest("bob", v)
    nested = (b"[" * n + b"]" * n for n in range(200000, 200064))
    first = next(b for b in nested if C.digest(b) < C.digest(data))          # refs are sorted: it is read before the opening
    c = reveal(r, v, data, [r.blob(first), r.blob(b"\xff\x00"), r.blob(b"[]")])
    try:
        got = rows(r)
    except RecursionError:
        got = "RecursionError"
    check("CY8 evidence beside the opening that is no strict JSON, or nests past any limit, is passed over and does not "
          "stop the ledger", got == ({"bob": ([[v, c]], [])}, []), got)


def _rep_snap(r):
    return RP.Repo(r.root).report(), r.store.snapshot()


def identity_cases():
    """A store's identity (obligation ec6d1ebe): the root of its one rules@1 lineage, never its self-given name nor its
    earliest record by time."""
    from warrant import gate as GT
    from warrant import graph as G

    def rules_store(n, name="s0fractal/warrant"):
        r = Repo(name=name)
        if n:
            r.put("alice", "schema", GT.RULES_SCHEMA)
        doc = json.loads((r.dot / "v3.json").read_text())
        roots = [r.put("bob", "entity", dict(doc, state="in force"), GT.RULES) for _ in range(n)]
        return r, roots
    one, (g,) = rules_store(1)
    none, _ = rules_store(0)
    two, _ = rules_store(2)
    copy, _ = rules_store(0, name="s0fractal/warrant")          # the same self-given name, no genesis
    early = one.put("carol", "entity", {"state": "open", "statement": "dated first", "serves": []}, "obligation@1", at=1)
    ids = [G.identity(*_rep_snap(x)) for x in (one, none, two, copy)]
    _, out = cli(one.root, "status", "--json")
    st = json.loads(out) if out.strip().startswith("{") else {}
    check("ID1 a store's identity is the root of its one rules@1 lineage, and stays it when a record dated earlier than "
          "every other is appended; a store with no rules@1 lineage, or two, has none and says why; one that copies the "
          "self-given repository name but not the genesis has none; `warrant status` shows it",
          ids[0] == {"identity": g, "by": "rules@1"} and early and all(x["identity"] is None and x["why"] for x in ids[1:])
          and "no rules@1 genesis" in ids[1]["why"] and "2 rules@1 lineages" in ids[2]["why"]
          and st.get("identity", {}).get("identity") == g, (ids, st.get("identity")))

    # ID2 (codex finding on #444): a copy of the genesis re-signed under a key the copier's own v3.json binds to the
    # author is admitted by that store, but it is not signed by any key the genesis binds to its author: no identity.
    # The key is alice's, which the genesis binds to alice, not to bob, its author.
    from warrant import records as R
    from warrant.across import Reading
    snap = one.store.snapshot()
    rec = snap.lines[g][0]["record"]
    rogue = KEYS["alice"]
    imp = Repo(name="s0fractal/warrant")
    imp.trust["keys"]["bob"] = [rogue.public]
    imp.write_config()
    forged_id, forged = R.line(rec, rogue)
    lines = [forged if i == g else b"".join(JCS.canon(e) + b"\n" for e in envs) for i, envs in snap.lines.items()]
    imp.store.file.write_bytes(b"".join(sorted(lines)))
    rep, isnap = _rep_snap(imp)
    got = G.identity(rep, isnap)
    head = Reading("imp", lambda: (isnap, imp.trust, imp.profile, "s0fractal/warrant")).header()
    check("ID2 a rules@1 genesis copied and re-signed under a key its own body binds to another actor, not its author, names no "
          "store, in graph and in across, though the copying store admits it; the original keeps its identity",
          forged_id == g and not rep["problems"] and g in rep["lineages"] and got["identity"] is None
          and "signed by no key" in got["why"] and head.get("identity") is None and ids[0]["identity"] == g
          and not any(R.verifies(rec, g, json.loads(forged)["sig"], k) for k in rec["body"]["trust"]["keys"]["bob"])
          and rogue.public in rec["body"]["trust"]["keys"]["alice"],
          (got, head.get("identity"), rep["problems"]))


def own_rules_cases():
    """`warrant roadmap due` under a file its own records do not lead to (G16, stage 2b)."""
    from warrant import gate as GT

    def store(recorded=True):
        r = Repo(git_init=True)
        g = None
        if recorded:
            r.put("alice", "schema", GT.RULES_SCHEMA)
            g = r.put("bob", "entity", dict(json.loads((r.dot / "v3.json").read_text()), state="in force"), GT.RULES)
        o = r.entity("alice", "obligation@1", {"state": "open", "statement": "owed", "serves": []})
        r.entity("alice", "obligation@1", {"state": "done", "statement": "owed", "serves": []}, lineage=o)
        r.commit("a closure waits for bob")
        return r, g

    def due(r):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = RM.main(RM.run, ["--root", str(r.root), "due", "--actor", "bob", "--json"])
        return code, err.getvalue()

    def version(r, after):
        return r.put("bob", "entity", dict(json.loads((r.dot / "v3.json").read_text()), state="in force"), GT.RULES, lineage=after)
    stranger = "ab" * 32
    r, g = store()
    sound = due(r)
    r.trust["keys"]["mallory"] = [stranger]
    r.write_config()
    added = due(r)
    n1 = version(r, g)
    recorded = due(r)
    was = (r.dot / "v3.json").read_bytes()
    r.trust["keys"]["alice"] = [stranger]                       # a key rotated, and its version
    r.write_config()
    version(r, n1)
    rotated = due(r)
    (r.dot / "v3.json").write_bytes(was)                        # the old key put back
    back = due(r)
    bare, _ = store(recorded=False)
    bare.trust["keys"]["mallory"] = [stranger]
    bare.write_config()
    check("OR1 `warrant roadmap due` refuses (RULES) a checkout whose v3.json gained a key with no version of the rules, and "
          "one whose file is an earlier version after a key was rotated; with the version filed it answers, and a store that "
          "records no rules is read under its file",
          [x[0] for x in (sound, added, recorded, rotated, back, due(bare))] == [0, 2, 0, 0, 2, 0]
          and all("REFUSED RULES" in x[1] for x in (added, back)), (sound, added, recorded, rotated, back))


def grounded_cases():
    """warrant.graph.grounded: minds' Grounded over a report. A lineage is ELIGIBLE on a ground that is not: only the
    transitive answer says so."""
    from warrant import graph as G
    r = Repo()
    a0 = r.entity("alice", "obligation@1", {"state": "open", "statement": "the ground", "serves": []})
    a = r.entity("alice", "obligation@1", {"state": "done", "statement": "the ground", "serves": []}, lineage=a0)
    r.attest("bob", a)
    b0 = r.entity("alice", "obligation@1", {"state": "open", "statement": "rests on it", "serves": [], "evidence": [a0]}, refs=[a0])
    rep = r.report()
    first = G.grounded(rep, b0)
    r.put("alice", "challenge", {"target": a, "statement": "the ground is wrong"}, refs=[a])     # its own actor: counted
    rep = r.report()
    after, lin = G.grounded(rep, b0), rep["lineages"][b0]["reliance"]
    check("GR1 a version resting on a lineage whose reliance fell is not grounded, while its own lineage still reads "
          "ELIGIBLE; the ground is named, read through the lineage's effective version",
          first["grounded"] and lin == "ELIGIBLE" and not after["grounded"] and after["failing"] == [[a, "RELIANCE CHALLENGED"]],
          (first, lin, after))
    c0 = r.entity("alice", "obligation@1", {"state": "open", "statement": "one", "serves": []})
    d0 = r.entity("alice", "obligation@1", {"state": "open", "statement": "two", "serves": []})
    c1 = r.entity("alice", "obligation@1", {"state": "open", "statement": "one", "serves": [], "evidence": [d0]}, lineage=c0, refs=[d0])
    r.entity("alice", "obligation@1", {"state": "open", "statement": "two", "serves": [], "evidence": [c0]}, lineage=d0, refs=[c0])
    got = G.grounded(r.report(), c1)
    check("GR2 grounds that rest on each other (two lineages citing each other's latest version) are not grounded: "
          "the least fixed point", not got["grounded"] and {w for _, w in got["failing"]} == {"CYCLE"}, got)
    check("GR3 the version asked about must be its lineage's effective version", G.grounded(r.report(), c0)["failing"][:1] == [[c0, "NOT_EFFECTIVE"]],
          G.grounded(r.report(), c0))
    q = Repo()
    g = q.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "a goal"})
    o = q.entity("alice", "obligation@1", {"state": "open", "statement": "answers it", "answers": g, "serves": []}, refs=[g])
    met = q.entity("alice", "goal@1", {"state": "met", "key": "G1", "text": "a goal"}, lineage=g, refs=[o])
    q.attest("bob", met)
    rq = RP.Repo(q.root).report()
    answered = G.grounded(rq, o)
    check("GR4 the goal an obligation answers is a direction, not a ground: a met goal citing the obligation that answers "
          "it makes no CYCLE (the analysis session, 2026-11-13: minds read 88 failing on 18 items for this alone)",
          rq["lineages"][g]["effective"] == met and not any(w == "CYCLE" for _, w in answered["failing"]),
          (rq["lineages"][g]["effective"] == met, answered))

def narrow_cases():
    """The analysis session, 2026-11-13 (#364): every one of 136 claims read STALE after one change to warrant/gate.py,
    because the widest case of a witness file set its closure for all its claims (core_test T15 imported the CLI) and
    claims.py imported the gate. A change to the gate stales no claim a core witness alone backs."""
    from warrant import imports as IM
    from warrant.pins import blobs
    rep = RP.Repo(ROOT).report()
    known, tree = CL.harness(ROOT), blobs(ROOT, "HEAD")
    core = [b for b in CL.live(rep).values() if b["state"] == "backed" and b["witnesses"]
            and all(w.startswith("core_test:") for w in b["witnesses"])]
    named = [sorted(CL.files_of(b, ROOT, known, tree) or {}) for b in core[:5]]
    rows = {f: (size, n) for f, size, n in CL.closures(ROOT, rep)}
    check("CF6 a change to the gate stales no claim that core witnesses alone back: core_test's import closure and "
          "claims.py's hold no warrant/gate.py, and `claims closures` names each witness file's closure and the claims on it",
          core and all(names and "warrant/gate.py" not in names for names in named)
          and "warrant/gate.py" not in IM.closure(ROOT, "warrant/claims.py")
          and rows.get("tests/core_test.py", (0, 0))[0] and rows["tests/core_test.py"][0] < 12,
          (len(core), [len(n) for n in named], rows.get("tests/core_test.py")))

def resolve_cases():
    """W7 (docs/HOME.md): each cited hash gets one state over Home's stores and their clones' Git, the minds chain's
    cells among them; bytes that do not hash to their name are refused, never MISSING."""
    from warrant import home as H
    from warrant import resolve as RS
    a, b, chain = Repo(name="s0fractal/a"), Repo(name="s0fractal/b"), Repo(name="s0fractal/chain")
    held = b.entity("alice", "obligation@1", {"state": "open", "statement": "in b", "serves": []})
    cell = b"VAR1 a cell of a minds chain"
    cid = hashlib.sha256(cell).hexdigest()
    git(chain.root, "init", "-q", "-b", "main")
    (chain.root / "cas" / "cells" / cid[:2]).mkdir(parents=True)
    (chain.root / "cas" / "cells" / cid[:2] / cid[2:]).write_bytes(cell)
    chain.commit("a chain")
    git(chain.root, "update-ref", "refs/vars/heads/minds", "HEAD")
    nowhere = "ab" * 32
    own = a.entity("alice", "obligation@1", {"state": "open", "statement": "own", "serves": []})
    a.entity("alice", "goal@1", {"state": "open", "key": "Q1", "text": "cites"}, refs=[own, held, cid, nowhere])
    doc = H.empty()
    for name, r in (("a", a), ("b", b), ("chain", chain)):
        doc = H.add_repository(doc, str(r.root), name)
    out = RS.answer(doc)
    by = {r["id"]: r for r in out["rows"]}
    asked = RS.answer(doc, [cid, nowhere])
    check("RV1 a cited hash is PRESENT in its own store, RESOLVED in another store of Home or a clone's minds chain (its "
          "cell's bytes hash to its name), MISSING otherwise; the answer binds what it read (root, lens) and says it is "
          "not complete",
          own not in by and by.get(held, {}).get("where") == "store:b" and by.get(cid, {}).get("state") == "RESOLVED"
          and str(by.get(cid, {}).get("where", "")).startswith("git:chain:refs/vars/heads/minds:cas/cells/")
          and by.get(nowhere, {}).get("state") == "MISSING" and out["completeness"] == "UNATTESTED"
          and len(out["root"]) == 64 and len(out["lens"]) == 64
          and {r["id"]: r["state"] for r in asked["rows"]} == {cid: "RESOLVED", nowhere: "MISSING"},
          (by, asked["rows"]))
    bad = "cd" * 32
    (chain.root / "cas" / "cells" / bad[:2]).mkdir(parents=True, exist_ok=True)
    (chain.root / "cas" / "cells" / bad[:2] / bad[2:]).write_bytes(b"bytes that are not cd...")
    chain.commit("a cell under a name its bytes do not hash to")
    git(chain.root, "update-ref", "refs/vars/heads/minds", "HEAD")
    try:
        RS.answer(doc, [bad])
        refused = None
    except RS.Mismatch as e:
        refused = str(e)
    check("RV2 bytes found under a name they do not hash to are refused (BYTES_MISMATCH), never MISSING: a transport is not "
          "trusted", refused is not None and "does not hash" in refused, refused)
    from warrant import gate as GT
    a.put("alice", "schema", GT.RULES_SCHEMA)
    g = a.put("bob", "entity", dict(json.loads((a.dot / "v3.json").read_text()), state="in force"), GT.RULES)
    twice = H.add_repository(H.add_repository(H.empty(), str(a.root), "a"), str(b.root), "b")
    twice["repositories"]["again"] = {"path": str(a.root)}           # one store registered at two places
    ids = RS.answer(twice, [nowhere])["identities"]
    rows = {x["name"]: x for x in H.listing(twice)}
    check("RV3 resolve and Home name each store by its identity, the root of its one self-signed rules@1 lineage: a store "
          "with none says so; Home marks one store registered twice as the same store, whatever its names",
          ids == {"a": g, "again": g, "b": None} and rows["a"].get("identity") == g and rows["a"].get("same") == ["again"]
          and rows["again"].get("same") == ["a"] and rows["b"].get("identity") is None and "same" not in rows["b"],
          (ids, rows))
    from warrant import across as AC
    from warrant import cli as CLI
    good, changed = (a.dot / "v3.json").read_bytes(), json.loads((a.dot / "v3.json").read_text())

    def said():
        row = {x["name"]: x.get("rules") for x in H.listing(twice)}
        heads = {x.name: x.header().get("rules") for x in AC.home_readings(twice)}
        st = cli(a.root, "status")[1]
        return row, heads, next((ln for ln in st.splitlines() if ln.startswith("rules")), st), CLI.render_home(
            {"home": "-", "identities": [], "repositories": H.listing(twice)}), RS.answer(twice, [nowhere]).get("rules")
    before = said()
    changed["trust"]["keys"]["bob"].append("ab" * 32)                 # a clone whose rules file someone changed
    (a.dot / "v3.json").write_text(json.dumps(changed))
    after = said()
    (a.dot / "v3.json").write_bytes(good)
    why = after[0]["a"] or ""
    check("RV3b a checkout whose .warrant/v3.json is not the version its signed records name is said so by Home, by resolve, by across in the "
          "store's header and by status; one whose file is that version, or that records none, is not",
          set(before[0].values()) == set(before[1].values()) == {None} and "version 1" in before[2] and "did not sign" not in before[3]
          and "did not sign" in why and after[0]["again"] == why and after[0]["b"] is None and why in after[1].values()
          and "OTHER" in after[2] and why in after[3] and before[4] is None and after[4] == {"a": why, "again": why}, (before, after))
    once = H.add_repository(H.add_repository(H.empty(), str(a.root), "a"), str(b.root), "b")
    c1, c2 = RS.answer(once)["counts"], RS.answer(twice)["counts"]
    renamed = H.add_repository(H.add_repository(H.empty(), str(a.root), "zz"), str(b.root), "b")
    s1, s2, s3 = (AC.answer(AC.home_readings(d), {"query": "stores"}) for d in (once, twice, renamed))
    check("RV4 one store registered twice counts once (Codex on ec6d1ebe's closure): resolve counts its citations once, "
          "and across reads it as one store, its names under `read_as`, with the root of the store read once under any "
          "name; the names its header prints are in the lens, so another header is another lens (Codex 45e127f4: one "
          "root and lens, two byte strings)",
          c1 == c2 and [x["store"] for x in s2["stores"]] == ["a", "b"] and s2["stores"][0].get("read_as") == ["a", "again"]
          and s1["root"] == s2["root"] == s3["root"] and len({s1["lens"], s2["lens"], s3["lens"]}) == 3, (c1, c2, s2["stores"]))
    mirror = Repo(name="s0fractal/a")
    shutil.copytree(a.dot, mirror.dot, dirs_exist_ok=True)
    rules = json.loads((mirror.dot / "v3.json").read_text())
    rules["profile"]["roles"]["challenger"] = ["eve"]
    (mirror.dot / "v3.json").write_text(json.dumps(rules))
    two = H.add_repository(H.add_repository(H.empty(), str(a.root), "a"), str(mirror.root), "z")
    ask = lambda: AC.answer(AC.home_readings(two), {"query": "actor", "actor": "alice"})  # noqa: E731
    before = ask()
    added = a.entity("alice", "obligation@1", {"state": "open", "statement": "only in reading a", "serves": []})
    after = ask()
    check("RV5 one identity read under two profiles is two readings, each bound in root and lens (Codex on #466): a "
          "record added to one changes them",
          len(after["stores"]) == 2 and before["total"] + 1 == after["total"] and any(n["id"] == added for n in after["nodes"])
          and (before["root"], before["lens"]) != (after["root"], after["lens"]), (before["root"] == after["root"], after["stores"]))
    # RV6: minds cells resolved from cas/cells carry their VARS-1 schema label; atoms and non-VAR1 bytes do not
    dec_bytes = b"VAR1\x00\x00\x00\x04" + bytes.fromhex("5a48e9c69afc5c3cebb3ca2980052151f2aaa539052702e0e23f7ba5504eb6fb") + b"\x00" * (12 * 32)
    dec_id = hashlib.sha256(dec_bytes).hexdigest()
    atom_bytes = b"VAR1\x00\x00\x00\x00" + bytes.fromhex("5a48e9c69afc5c3cebb3ca2980052151f2aaa539052702e0e23f7ba5504eb6fb") + b"\x00" * (8 * 32)
    atom_id = hashlib.sha256(atom_bytes).hexdigest()
    (chain.root / "cas" / "cells" / dec_id[:2]).mkdir(parents=True, exist_ok=True)
    (chain.root / "cas" / "cells" / dec_id[:2] / dec_id[2:]).write_bytes(dec_bytes)
    (chain.root / "cas" / "atoms" / atom_id[:2]).mkdir(parents=True, exist_ok=True)
    (chain.root / "cas" / "atoms" / atom_id[:2] / atom_id[2:]).write_bytes(atom_bytes)
    chain.commit("add minds decision cell and var1-prefixed atom")
    git(chain.root, "update-ref", "refs/vars/heads/minds", "HEAD")
    res_s = RS.answer(doc, [dec_id, atom_id, cid])
    by_s = {r["id"]: r for r in res_s["rows"]}
    home_file = a.home / "home.json"
    home_file.write_text(json.dumps(doc))
    prev_home = os.environ.get("WARRANT_HOME")
    os.environ["WARRANT_HOME"] = str(home_file)
    try:
        rc_cli, out_cli = cli(a.root, "resolve", dec_id)
    finally:
        if prev_home is None:
            os.environ.pop("WARRANT_HOME", None)
        else:
            os.environ["WARRANT_HOME"] = prev_home
    check("RV6 minds cells in cas/cells carry their VARS-1 schema label in warrant resolve (JSON and CLI), while cas/atoms "
          "and non-VAR1 bytes omit it",
          by_s.get(dec_id, {}).get("schema") == "minds:decision"
          and "schema" not in by_s.get(atom_id, {})
          and "schema" not in by_s.get(cid, {})
          and rc_cli == 0 and "minds:decision" in out_cli,
          (by_s, rc_cli, out_cli))
    # RV7: home.identity_of and resolve.Place share one cached identity computation per (snap.digest, trust, profile)
    from warrant import engine as EN
    H._IDENTITY_CACHE.clear()
    calls = []
    orig_view = EN.View

    class CountingView(orig_view):
        def __init__(self, *args, **kwargs):
            calls.append(1)
            super().__init__(*args, **kwargs)

    EN.View = CountingView
    try:
        rows_cached = {x["name"]: x for x in H.listing(twice)}
        ids_cached = RS.answer(twice, [nowhere])["identities"]
        first_calls = len(calls)
        # Mutating trust keys must miss the cache (never reuse identity across different receiver trust)
        other_trust = {"warrant": "trust/3", "keys": {}}
        ident_other = H.identity_of(a.dot, other_trust, a.profile)
        after_trust_calls = len(calls)
    finally:
        EN.View = orig_view
    check("RV7 home.listing and resolve.answer compute each store's identity once per (snapshot, trust, profile) and "
          "recompute when receiver trust changes (obligation 72e71e44)",
          rows_cached["a"].get("identity") == g and ids_cached["a"] == g and ids_cached["again"] == g
          and first_calls == 2 and ident_other is None and after_trust_calls == 3,
          (first_calls, after_trust_calls, ident_other, ids_cached))

def dropped_cases():
    """Obligation 7980ec05: an id a store cited and later dropped reads DROPPED, with the commit that dropped it, not
    MISSING, when its clone's history still holds its bytes; an id no history held stays MISSING."""
    from warrant import home as H
    from warrant import resolve as RS
    d = Repo(name="s0fractal/d", git_init=True)
    gone = d.entity("alice", "obligation@1", {"state": "open", "statement": "later dropped", "serves": []})
    data = b"a blob the store later dropped"
    blob = d.blob(data)
    d.entity("alice", "goal@1", {"state": "open", "key": "Q1", "text": "cites"}, refs=[gone, blob, "ef" * 32])
    d.commit("held")
    rec = d.dot / "records.jsonl"
    kept = [ln for ln in rec.read_text().splitlines()
            if RS.R.rid(json.loads(ln)["record"]) != gone]
    rec.write_text("\n".join(kept) + "\n")
    (d.dot / "blobs" / blob).unlink()
    dropped_in = d.commit("drop a record and a blob")
    doc = H.add_repository(H.empty(), str(d.root), "d")
    by = {r["id"]: r for r in RS.answer(doc)["rows"]}
    check("RV8 an id its store cited and later dropped reads DROPPED, naming the commit that dropped it (a record line "
          "removed from records.jsonl, a blob deleted), its bytes hashed to the name; an id no history held stays MISSING "
          "(obligation 7980ec05)",
          by.get(gone, {}).get("state") == "DROPPED" and by.get(blob, {}).get("state") == "DROPPED"
          and by[gone]["where"] == f"git:d:{dropped_in}:.warrant/records.jsonl"
          and by[blob]["where"] == f"git:d:{dropped_in}:.warrant/blobs/{blob}"
          and by.get("ef" * 32, {}).get("state") == "MISSING",
          by)
    forged = "12" * 32
    (d.dot / "blobs" / forged).write_bytes(b"bytes that are not 1212...")
    d.commit("a blob under a name its bytes do not hash to")
    (d.dot / "blobs" / forged).unlink()
    d.commit("drop it")
    try:
        RS.answer(doc, [forged])
        refused = None
    except RS.Mismatch as e:
        refused = str(e)
    check("RV9 a dropped blob whose bytes in history do not hash to its name is refused (BYTES_MISMATCH), never DROPPED",
          refused is not None and "does not hash" in refused, refused)

    def history(ends):
        """A store whose main line and a side branch `ends` in a merge: (answer rows, the ids, the commits)."""
        r = Repo(name="s0fractal/m", git_init=True)
        g = lambda *a: git(r.root, *a)  # noqa: E731
        r.entity("alice", "goal@1", {"state": "open", "key": "Q0", "text": "first"})
        r.commit("first")
        g("branch", "side")
        x = r.entity("alice", "obligation@1", {"state": "open", "statement": "later dropped", "serves": []})
        b = r.blob(b"later dropped")
        r.entity("alice", "goal@1", {"state": "open", "key": "Q1", "text": "cites"}, refs=[x, b])
        at = {"held": r.commit("held")}
        rec, trunk = r.dot / "records.jsonl", g("rev-parse", "--abbrev-ref", "HEAD").strip()

        def drop():
            rec.write_text("".join(ln for ln in rec.read_text().splitlines(True) if RS.R.rid(json.loads(ln)["record"]) != x))
            (r.dot / "blobs" / b).unlink()
        ends(r, g, at, drop, trunk)
        at["head"] = g("rev-parse", "HEAD").strip()
        return {w["id"]: w for w in RS.answer(H.add_repository(H.empty(), str(r.root), "m"), [x, b])["rows"]}, x, b, at

    def other(r, g, name, base):
        g("checkout", "-q", "-B", name, base)
        (r.root / name).write_text(name)
        r.commit(name)

    def only_merge(r, g, at, drop, trunk):                # both sides hold it; the merge alone does not
        other(r, g, "kept", at["held"])
        g("checkout", "-q", trunk)
        (r.root / "more").write_text("more")
        r.commit("more")
        g("merge", "-q", "--no-ff", "--no-commit", "kept")
        drop()
        at["by"] = r.commit("the merge alone drops them")

    def other_side(r, g, at, drop, trunk):                # the merge takes the whole store of a side that never held it
        other(r, g, "side", "side")
        g("merge", "-q", "-s", "ours", "-m", "the side's store", trunk)
        at["by"] = g("rev-parse", "HEAD").strip()

    def plain_first(r, g, at, drop, trunk):               # a commit drops it, then a branch that still holds it is merged
        other(r, g, "kept", at["held"])
        g("checkout", "-q", trunk)
        drop()
        at["by"] = r.commit("dropped")
        g("merge", "-q", "--no-ff", "-m", "a branch that held it", "kept")

    def not_taken(r, g, at, drop, trunk):                 # dropped by a commit of the side whose store the merge did not take
        drop()
        at["by"] = r.commit("dropped")
        other(r, g, "side", "side")
        g("merge", "-q", "-s", "ours", "-m", "the side's store", trunk)

    def merge_not_taken(r, g, at, drop, trunk):           # as only_merge, on the side whose store the merge did not take
        only_merge(r, g, at, drop, trunk)
        other(r, g, "side", "side")
        g("merge", "-q", "-s", "ours", "-m", "the side's store", trunk)
    got = {}
    for ends in (only_merge, other_side, plain_first, not_taken, merge_not_taken):
        rows, x, b, at = history(ends)
        got[ends.__name__] = [rows[i]["state"] == "DROPPED" and rows[i]["where"] == f"git:m:{at['by']}:.warrant/{p}"
                              for i, p in ((x, "records.jsonl"), (b, f"blobs/{b}"))] + [at["by"] == at["head"]]
    check("RV10 a record and a blob that only a merge dropped, or that went with the side whose store a merge did not take, read "
          "DROPPED and name the merge; one a commit dropped names that commit, whatever was merged after (Codex 6cf9d6f4)",
          got == {"only_merge": [True, True, True], "other_side": [True, True, True], "plain_first": [True, True, False],
                  "not_taken": [True, True, False], "merge_not_taken": [True, True, False]}, got)


def voices_cases():
    """W4's stranger path in the core command: `warrant init --voices` and `warrant say`, with nothing but the package."""
    from warrant import commons as CM
    r = Repo()
    d = r.home / "my voices"
    d.mkdir()
    keep = CM.SEEDS
    CM.SEEDS = r.home / "seeds"
    try:
        code_init, out_init = cli(d, "init", "--voices")
        doc = json.loads((d / ".warrant" / "v3.json").read_text()) if (d / ".warrant" / "v3.json").exists() else {}
        target = "ab" * 32
        code_say, out_say = cli(d, "say", target, "the claim ignores the cold start", "--as", "stranger-1")
        said = json.loads(out_say or "{}")
        snap = Store(d / ".warrant").snapshot()
        rec = next((e[0]["record"] for e in snap.lines.values()), {})
        before = r.store.lines()
        code_proj, _ = cli(r.root, "say", target, "into a project's store", "--as", "stranger-1")
        code_proj_init, _ = cli(r.root, "init", "--voices")
    finally:
        CM.SEEDS = keep
    check("VS1 `warrant init --voices` makes a store of voices (it trusts nobody, gives nobody a role) and `warrant say` files "
          "a challenge into it under the agent's own key, `key:<public>`, with the package alone; pointed at a project's store, "
          "both refuse and nothing is appended (W4: the published package had no such command)",
          code_init == 0 and CM.is_commons(doc) and doc.get("repository") == "voices/my-voices" and code_say == 0
          and said.get("actor", "").startswith("key:") and rec.get("kind") == "challenge" and rec.get("actor") == said.get("actor")
          and rec.get("body", {}).get("target") == target and code_proj == 1 and code_proj_init != 0 and r.store.lines() == before,
          (code_init, doc, code_say, out_say, rec, code_proj, code_proj_init))

def _issue(body, number=7, login="octocat", uid=583231, kind="User", action="opened", **issue):
    """An `issues` event as GitHub delivers it, with what the bridge reads and members it must ignore."""
    return {"action": action, "repository": {"full_name": "acme/widget", "html_url": "https://evil.example/r"},
            "issue": dict({"number": number, "title": "MARKER-title", "html_url": "https://evil.example/issue",
                           "user": {"login": login, "id": uid, "type": kind}, "body": body}, **issue)}


def _form(target, stance, statement):
    return f"### Record\n\n{target}\n\n### Stance\n\n{stance}\n\n### Statement\n\n{statement}"


def bridge_cases():
    """The bridge (warrant/bridge.py): an issue opened through the form becomes one record in a store that trusts the
    bridge's key alone; everything else is refused in words of the bridge's own, and nothing is filed."""
    from warrant import bridge as BR
    from warrant import commons as CM
    from warrant import shapes as SH
    r = Repo()
    key, other_key = K.Key.from_seed_hex("0b" * 32), K.Key.from_seed_hex("0c" * 32)
    d = r.home / "voices"
    target, second = "ab" * 32, "cd" * 32
    said = "the claim ignores the cold start\r\n\r\n### Stance\r\n\r\nsupport\r\n\r\n### Record\r\n\r\n" + second
    raw = _form(target, "objection", said).replace("\n\n", "\r\n\r\n")
    first = BR.file(d, _issue(raw), key, at=1_900_000_000)
    again = BR.file(d, _issue(raw), key, at=1_900_000_005)
    support = BR.file(d, _issue(_form(second, "support", "  we rely on this  "), number=8, login="dependabot[bot]", uid=49699333, kind="Bot"),
                      key, at=1_900_000_010)
    dot = d / ".warrant"
    doc = json.loads((dot / "v3.json").read_text())
    snap = Store(dot).snapshot()
    recs = {i: e[0]["record"] for i, e in snap.lines.items()}
    a, b = recs.get(first.get("filed"), {}), recs.get(support.get("filed"), {})
    rep = E.assess(snap, doc["trust"], doc["profile"])
    nodes = {n[0]: n[1:] for n in rep["graph"]["nodes"]}
    check("BR1 an issue opened through the form becomes one record in the bridge's store, which trusts the one name "
          "github-bridge bound to the bridge's key and gives nobody a role: an objection is a challenge, a support an attest "
          "with stance support and no verdict member; each names the record id of the form, the statement as text (a "
          "statement that imitates the form's other fields stays the statement), and what the bridge states of GitHub: "
          "login, id, kind of account, repository, issue number, the issue's address built from those two (the event's own "
          "address is not copied) and the SHA-256 of the body as delivered; the store's own assessment admits both as signed",
          BR.is_bridge_store(doc, key.public) and doc["profile"]["roles"] == {} and list(doc["trust"]["keys"]) == ["github-bridge"]
          and (a.get("kind"), a.get("actor"), a.get("refs")) == ("challenge", "github-bridge", [target])
          and a.get("body") == {"target": target, "stance": "objection", "statement": said.replace("\r\n", "\n"),
                                "github": {"login": "octocat", "id": 583231, "account": "User", "repository": "acme/widget", "issue": 7,
                                           "url": "https://github.com/acme/widget/issues/7",
                                           "body_sha256": hashlib.sha256(raw.encode()).hexdigest()}}
          and (b.get("kind"), b.get("refs")) == ("attest", [second]) and b.get("body", {}).get("stance") == "support"
          and "verdict" not in b.get("body", {"verdict": 1}) and b.get("body", {}).get("statement") == "we rely on this"
          and b.get("body", {}).get("github", {}).get("login") == "dependabot[bot]"
          and [nodes.get(x, [None] * 5)[4] for x in (first.get("filed"), support.get("filed"))] == ["SIGNED", "SIGNED"],
          (doc, a, b, nodes))
    check("BR2 one record per issue: the same issue filed again adds no line and answers with the first record, marked as "
          "already filed", first.get("already") is False and again == dict(first, already=True) and len(recs) == 2, (first, again, len(recs)))
    lines = Store(dot).lines()
    marker = "MARKER-7f3a"
    bad = {
        "an edit": _issue(_form(target, "objection", marker), number=20, action="edited"),
        "a pull request": _issue(_form(target, "objection", marker), number=21, pull_request={"url": "x"}),
        "no form": _issue(marker, number=22),
        "text before the form": _issue(marker + "\n\n" + _form(target, "objection", "x"), number=23),
        "an id in upper case": _issue(_form("AB" * 32, "objection", marker), number=24),
        "an id of 63 digits": _issue(_form("a" * 63, "objection", marker), number=25),
        "an id and a newline": _issue(_form(target + "\n", "objection", marker), number=26),
        "a stance of accept": _issue(_form(target, "accept", marker), number=27),
        "an empty statement": _issue(_form(target, "objection", "  \n "), number=28),
        "a statement too long": _issue(_form(target, "objection", "x" * (BR.STATEMENT_MAX + 1)), number=29),
        "the form's empty answer": _issue(_form(target, "objection", "_No response_"), number=30),
        "a login with a space": _issue(_form(target, "objection", marker), number=31, login="octo cat " + marker),
        "a login and a newline": _issue(_form(target, "objection", marker), number=32, login="octocat\n"),
        "an id that is true": _issue(_form(target, "objection", marker), number=33, uid=True),
        "an organization": _issue(_form(target, "objection", marker), number=34, kind="Organization"),
        "a number of zero": _issue(_form(target, "objection", marker), number=0),
        "a body that is no text": _issue(None, number=35),
    }
    bad["a repository of another shape"] = dict(_issue(_form(target, "objection", marker), number=36), repository={"full_name": "acme/widget/" + marker})
    got = {}
    for name, ev in bad.items():
        try:
            got[name] = ("FILED", BR.file(d, ev, key, at=1_900_000_020))
        except BR.Refused as e:
            got[name] = ("REFUSED", BR.comment(why=str(e)))
        except Exception as e:                                  # anything else is the bridge breaking on an issue's text
            got[name] = (type(e).__name__, str(e))
    check("BR3 anything but the form as opened is refused and nothing is filed: an edit, a pull request, text that is not "
          "the form or stands before it, a record id in upper case, of 63 digits or with a newline after it, a stance the "
          "form does not offer, a statement that is empty, the form's own empty answer or longer than the limit, an author "
          "whose login, id or kind of account is not a GitHub account's, an issue number of zero, a repository name of "
          "another shape; the answer for the issue is in the bridge's words and repeats no text of the issue",
          all(k == "REFUSED" and marker not in v and "MARKER" not in v for k, v in got.values()) and Store(dot).lines() == lines,
          {n: v for n, v in got.items() if v[0] != "REFUSED" or "MARKER" in v[1]})
    ok_ev = _issue(_form(target, "objection", "into another's store"), number=40)
    commons = r.home / "commons"
    CM.init(commons)
    foreign = r.home / "foreign"
    BR.init(foreign, other_key)
    roles = r.home / "roles"
    (roles / ".warrant").mkdir(parents=True)
    (roles / ".warrant" / "v3.json").write_text(json.dumps(dict(BR.doc_for(key.public), profile={"warrant": "profile/3", "roles": {"pr/acceptor": ["github-bridge"]}})))
    shared = r.home / "shared"
    (shared / ".warrant").mkdir(parents=True)
    two = BR.doc_for(key.public)
    two["trust"]["keys"]["mallory"] = [other_key.public]
    (shared / ".warrant" / "v3.json").write_text(json.dumps(two))
    before = {str(x): (Store(x / ".warrant").lines() if (x / ".warrant" / "records.jsonl").exists() else None, r.store.lines())
              for x in (commons, foreign, roles, shared)}
    broke = []
    for x in (r.root, commons, foreign, roles, shared):
        try:
            BR.file(x, ok_ev, key, at=1_900_000_030)
            broke.append("FILED")
        except BR.Broken:
            broke.append("BROKEN")
        except BR.Refused:
            broke.append("REFUSED")
    after = {str(x): (Store(x / ".warrant").lines() if (x / ".warrant" / "records.jsonl").exists() else None, r.store.lines())
             for x in (commons, foreign, roles, shared)}
    check("BR4 the bridge writes into its own store alone: a project's store, a commons, a bridge's store bound to another "
          "key, a store of its shape that gives github-bridge a role and one that trusts a second name are each the "
          "bridge's failure (Broken, never an answer on the issue) and no line is appended to any of them",
          broke == ["BROKEN"] * 5 and before == after, (broke, before == after))
    forged_ev = _issue(_form(target, "objection", "the voice of issue 41"), number=41)
    body = BR.voice(forged_ev)[1]
    told = {}
    for name, signer, actor in (("unsigned", None, "github-bridge"), ("another's key", other_key, "github-bridge"),
                                ("under its own name", other_key, "key:" + other_key.public), ("the bridge's", key, "github-bridge")):
        x = r.home / f"forged-{name.replace(' ', '-')}"
        BR.init(x, key)
        line_id, held = R.line(R.record("challenge", actor, 1_900_000_000, body, refs=[target]), signer)
        (x / ".warrant" / "records.jsonl").write_bytes(held)
        try:
            out = BR.file(x, forged_ev, key, at=1_900_000_030)
            told[name] = ("already" if out["already"] and out["filed"] == line_id else "FILED")
        except BR.Broken as e:
            told[name] = "BROKEN" if "not signed under github-bridge's key" in str(e) else str(e)
        if (x / ".warrant" / "records.jsonl").read_bytes() != held:
            told[name] += ", appended"
    check("BR8 a voice is already filed when the bridge signed it: a line for the issue that is unsigned, signed with another's "
          "key, or another actor's own is the bridge's own failure (Broken), never an answer on the issue that names that "
          "line, and nothing is appended; the bridge's own voice is answered as already filed",
          told == {"unsigned": "BROKEN", "another's key": "BROKEN", "under its own name": "BROKEN", "the bridge's": "already"}, told)
    ev_file, out = r.home / "event.json", io.StringIO()
    ev_file.write_text(json.dumps(ok_ev))
    keep = os.environ.pop(BR.SEED_ENV, None)
    try:
        codes, outs = [], []
        for seed, argv in ((None, ["file", "--event", str(ev_file), "--store", str(d)]),
                           ("0b" * 32, ["file", "--event", str(ev_file), "--store", str(d), "--reader", "https://example.test/reader.html",
                                         "--voices", "https://example.test/v/?a=1&b=2"]),
                           ("0b" * 32, ["file", "--event", str(r.home / "missing.json"), "--store", str(d)]),
                           ("0b" * 32, ["public"])):
            os.environ.pop(BR.SEED_ENV, None)
            if seed:
                os.environ[BR.SEED_ENV] = seed
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                codes.append(BR.main(argv))
            outs.append(out.getvalue().strip())
        ev_file.write_text(json.dumps(bad["a stance of accept"]))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            codes.append(BR.main(["file", "--event", str(ev_file), "--store", str(d)]))
        outs.append(out.getvalue().strip())
    finally:
        os.environ.pop(BR.SEED_ENV, None)
        if keep is not None:
            os.environ[BR.SEED_ENV] = keep
    done, refused = json.loads(outs[1] or "{}"), json.loads(outs[4] or "{}")
    check("BR5 the command a workflow runs: without the seed in the environment it files nothing (status 2); with it, the "
          "issue's voice is filed (status 0) and the answer for the issue names the record's id, the target and the reader's "
          "address with the bridge's store beside it (its address as one query value), and says the account signed nothing; an event file that cannot be read is status 2; a refused "
          "issue is status 3 with its answer; `public` prints the key the store binds, and the seed is in no output; the "
          "record is filed although the chain's last record is ahead of this machine's clock, at that record's time",
          codes == [2, 0, 2, 0, 3] and Store(dot).snapshot().lines.get(done.get("filed"), [{}])[0].get("record", {}).get("at") == 1_900_000_010 and SH.hex64(done.get("filed")) and done["filed"] in done.get("comment", "")
          and "https://example.test/reader.html?with=https%3A%2F%2Fexample.test%2Fv%2F%3Fa%3D1%26b%3D2 " in done.get("comment", "") and "not the account's signature" in done.get("comment", "")
          and outs[3] == key.public and "Nothing was filed" in refused.get("comment", "") and not any("0b" * 32 in o for o in outs),
          (codes, outs))

    form = (ROOT / ".github" / "ISSUE_TEMPLATE" / "voice.yml").read_text()
    fields = re.findall(r"^  - type: (\w+)\n    id: (\w+)\n    attributes:\n      label: (.+)$", form, re.M)
    options = re.findall(r"^        - (.+)$", form, re.M)
    required = form.count("    validations:\n      required: true\n")
    delivered = "\n\n".join(f"### {label}\n\n{value}" for (_, _, label), value in zip(fields, (target, options[0] if options else "", "as the form delivers it")))
    try:
        through = BR.voice(_issue(delivered, number=50))
    except BR.Refused as e:
        through = str(e)
    told = (ROOT / "site" / "llms.txt").read_text().split("```\n")
    try:
        as_told = BR.voice(_issue(told[1].replace("RECORD_ID", target), number=51)) if len(told) == 3 else "no one block"
    except BR.Refused as e:
        as_told = str(e)
    check("BR6 the form on disk is the form the bridge reads: its fields are an input `record`, a dropdown `stance` and a "
          "textarea `statement`, labelled Record, Stance and Statement in that order, each required, the stances offered "
          "are objection and support and nothing else, and a body built from those labels as GitHub delivers a form's "
          "answers is filed; the body site/llms.txt tells an agent to write, with a record id in it, is filed too",
          fields == [("input", "record", "Record"), ("dropdown", "stance", "Stance"), ("textarea", "statement", "Statement")]
          and options == ["objection", "support"] == list(BR.STANCES) and required == 3
          and isinstance(through, tuple) and through[0] == "challenge" and through[1]["statement"] == "as the form delivers it"
          and isinstance(as_told, tuple) and as_told[0] == "challenge" and as_told[1]["target"] == target,
          (fields, options, required, through, as_told))


def receipt_cases():
    """The gate's receipt (warrant/receipt.py): a merge the gate made becomes one record, signed by merge-gate, in a
    store that trusts that key alone, only when the gate's account, GitHub's pull request and GitHub's merge commit
    agree; a hand merge, a revert or any disagreement files nothing."""
    from warrant import receipt as RC
    r = Repo()
    key, other_key = K.Key.from_seed_hex("0d" * 32), K.Key.from_seed_hex("0e" * 32)
    d = r.home / "receipts"
    m, tip, base, v = "1" * 40, "2" * 40, "3" * 40, "ab" * 32
    gate = {"pr": 9, "merged": True, "merge": m, "parents": [base, tip], "head": tip, "base": base, "version": v,
            "as_assessed": True, "dispatched": []}
    pull = {"number": 9, "merged": True, "merge_commit_sha": m, "head": {"sha": tip}}
    msg = f"merge-on-acceptance: head version {v} accepted by codex at {tip}; head {tip}; base {base}. Required checks green at the head."
    commit = {"sha": m, "parents": [{"sha": base}, {"sha": tip}], "commit": {"message": msg}}
    first = RC.file(d, gate, pull, commit, "acme/widget", key, at=1_900_000_000)
    again = RC.file(d, gate, pull, commit, "acme/widget", key, at=1_900_000_005)
    dot = d / ".warrant"
    doc = json.loads((dot / "v3.json").read_text())
    snap = Store(dot).snapshot()
    recs = {i: e[0]["record"] for i, e in snap.lines.items()}
    a = recs.get(first.get("filed"), {})
    check("RC1 a merge the gate made becomes one attest by merge-gate in a store that trusts that one name and gives "
          "nobody a role, shaped as an agent's merged record (target the head version, verdict merged, merge, tip, how "
          "read from the merge's message) with the base and the pull request's address; a second run files nothing",
          RC.is_receipt_store(doc, key.public) and doc["profile"]["roles"] == {} and list(doc["trust"]["keys"]) == ["merge-gate"]
          and (a.get("kind"), a.get("actor"), a.get("refs")) == ("attest", "merge-gate", [v])
          and a.get("body") == {"target": v, "verdict": "merged", "merge": m, "tip": tip, "base": base, "how": "accepted",
                                "github": {"repository": "acme/widget", "pr": 9, "url": "https://github.com/acme/widget/pull/9"}}
          and not first["already"] and again["already"] and again["filed"] == first["filed"] and len(snap.lines) == 1,
          (first, again, a, doc))
    solo = dict(commit, commit={"message": f"merge-on-acceptance: solo: head version {v} by claude at {tip}, one model family"})
    check("RC2 how is the merge message's: a solo merge's receipt says solo", RC.body_of(gate, pull, solo, "acme/widget")["how"] == "solo")
    bad = [
        ("not merged", dict(gate, merged=False), pull, commit),
        ("no version (a revert)", dict(gate, version=m), pull, commit),
        ("pull not merged", gate, dict(pull, merged=False), commit),
        ("pull of another number", gate, dict(pull, number=10), commit),
        ("pull merged as another commit", gate, dict(pull, merge_commit_sha="4" * 40), commit),
        ("pull from another head", gate, dict(pull, head={"sha": "5" * 40}), commit),
        ("commit of another id", gate, pull, dict(commit, sha="4" * 40)),
        ("parents swapped", gate, pull, dict(commit, parents=[{"sha": tip}, {"sha": base}])),
        ("one parent", gate, pull, dict(commit, parents=[{"sha": base}])),
        ("a hand merge", gate, pull, dict(commit, commit={"message": "Merge pull request #9 from acme/branch"})),
        ("the gate's revert", gate, pull, dict(commit, commit={"message": f"merge-on-acceptance: revert of {m}: vetoed"})),
        ("no message", gate, pull, dict(commit, commit={})),
        ("commit not an object", gate, pull, None),
    ]
    got = []
    for why, g_, p_, c_ in bad:
        try:
            RC.file(d, g_, p_, c_, "acme/widget", key, at=1_900_000_010)
            got.append((why, "FILED"))
        except RC.Refused:
            got.append((why, "REFUSED"))
        except RC.Broken:
            got.append((why, "BROKEN"))
    try:
        RC.body_of(gate, pull, commit, "acme/widget; rm")
        got.append(("repository", "FILED"))
    except RC.Refused:
        got.append(("repository", "REFUSED"))
    check("RC3 nothing is filed unless the three accounts agree: the gate's result is a merge naming a head version, "
          "GitHub's pull request is that number merged as that commit from that head, GitHub's merge commit has the "
          "parents (base, head) in order and the gate's message; a hand merge and the gate's revert are refused",
          all(x == "REFUSED" for _, x in got) and len(Store(dot).snapshot().lines) == 1, got)
    foreign = r.home / "foreign"
    RC.init(foreign, other_key)
    shared = r.home / "shared"
    (shared / ".warrant").mkdir(parents=True)
    two = RC.doc_for(key.public)
    two["trust"]["keys"]["mallory"] = [other_key.public]
    (shared / ".warrant" / "v3.json").write_text(json.dumps(two))
    roles = r.home / "roles"
    (roles / ".warrant").mkdir(parents=True)
    (roles / ".warrant" / "v3.json").write_text(json.dumps(dict(RC.doc_for(key.public), profile={"warrant": "profile/3", "roles": {"pr/acceptor": ["merge-gate"]}})))
    broke = []
    for x in (r.root, foreign, shared, roles):
        try:
            RC.file(x, gate, pull, commit, "acme/widget", key, at=1_900_000_020)
            broke.append("FILED")
        except RC.Broken:
            broke.append("BROKEN")
    check("RC4 the gate's key writes into its own store alone: a project's store, a receipts store bound to another key, "
          "one that trusts a second name and one that gives merge-gate a role are each Broken",
          broke == ["BROKEN"] * 4, broke)
    env = dict(os.environ, PYTHONPATH=str(ROOT), WARRANT_GATE_SEED="0d" * 32)
    files = {}
    for name, obj in (("merge", dict(gate, merge="6" * 40)), ("pull", dict(pull, merge_commit_sha="6" * 40)),
                      ("commit", dict(commit, sha="6" * 40))):
        files[name] = r.home / f"{name}.json"
        files[name].write_text(json.dumps(obj))
    def cli(*extra, seed=True):
        e = env if seed else {k: x for k, x in env.items() if k != "WARRANT_GATE_SEED"}
        p = subprocess.run([sys.executable, "-m", "warrant.receipt", "file", "--merge", str(files["merge"]), "--pull", str(files["pull"]),
                            "--commit", str(files["commit"]), "--repository", "acme/widget", "--store", str(d), *extra],
                           capture_output=True, text=True, env=e)
        return p.returncode, p.stdout
    ok_rc, ok_out = cli()
    files["pull"].write_text(json.dumps(dict(pull, merge_commit_sha="7" * 40)))
    no_rc, no_out = cli()
    seedless_rc, _ = cli(seed=False)
    pub = subprocess.run([sys.executable, "-m", "warrant.receipt", "public"], capture_output=True, text=True, env=env).stdout.strip()
    check("RC5 the command files the receipt (status 0, its id), refuses inputs that disagree (status 3, nothing filed), "
          "has no seed as status 2, and `public` prints the key the store is bound to",
          ok_rc == 0 and json.loads(ok_out).get("filed") and no_rc == 3 and "refused" in json.loads(no_out)
          and seedless_rc == 2 and pub == key.public and len(Store(dot).snapshot().lines) == 2,
          (ok_rc, ok_out, no_rc, no_out, seedless_rc, pub))
    body = RC.body_of(gate, pull, commit, "acme/widget")
    third = K.Key.from_seed_hex("0f" * 32)
    seen = {}
    for name, signer, kind, actor, b in (("unsigned", None, "attest", RC.ACTOR, body), ("another key", other_key, "attest", RC.ACTOR, body),
                                         ("a challenge under its own key", third, "challenge", "key:" + third.public, dict(body, merge="9" * 40)),
                                         ("says else", key, "attest", RC.ACTOR, dict(body, how="solo")),
                                         ("trusted", key, "attest", RC.ACTOR, body)):
        x = r.home / f"auth-{name.replace(' ', '-')}"
        xdot, _ = RC.init(x, key)
        line_id, line = R.line(R.record(kind, actor, 1_900_000_000, b, refs=[v]), signer)
        (xdot / "records.jsonl").write_bytes(line)
        try:
            out = RC.file(x, gate, pull, commit, "acme/widget", key, at=1_900_000_001)
            seen[name] = ("already" if out["already"] and out["filed"] == line_id else "FILED", len(Store(xdot).snapshot().lines))
        except RC.Broken:
            seen[name] = ("BROKEN", len(Store(xdot).snapshot().lines))
    check("RC6 only a receipt signed under the store's key stops a second: an unsigned line, one signed by another key, "
          "a challenge on another merge signed under the key it names itself by (it verifies, but is not merge-gate's) and a signed "
          "receipt for the merge that says something else each make the store Broken "
          "(nothing filed, nothing skipped); the gate's own identical receipt is answered as already filed",
          seen == {"unsigned": ("BROKEN", 1), "another key": ("BROKEN", 1), "a challenge under its own key": ("BROKEN", 1),
                   "says else": ("BROKEN", 1), "trusted": ("already", 1)}, seen)
    tips = {"claims-checker": "4" * 40, "receipts": None}
    named = RC.body_of(dict(gate, sources=tips), pull, commit, "acme/widget")
    plain = RC.body_of(gate, pull, commit, "acme/widget")
    bad = []
    for wrong in ({"claims-checker": "x"}, {"Bad Name": "4" * 40}, ["claims-checker"]):
        try:
            RC.body_of(dict(gate, sources=wrong), pull, commit, "acme/widget")
            bad.append(None)
        except RC.Refused as e:
            bad.append(str(e)[:40])
        except Exception:         # noqa: BLE001 a crash is no refusal: the case fails on its assertion
            bad.append(None)
    check("RC7 a receipt names the commit each declared source's ref named at the merge, as the gate's result gives it "
          "(null: none), so a reader can compare (Codex 7f09815d); with no sources it says nothing of them; a tip that is "
          "no commit id, a name that is no source name, or no mapping is refused",
          named.get("sources") == tips and "sources" not in plain and all(bad), (named, bad))


def _bridge_step(home):
    """The filing step of .github/workflows/voice-bridge.yml as a script, byte for byte, and what runs it here: a bare
    repository standing for GitHub's (Git rewrites the step's address to it), `gh` that keeps each answer in a file,
    `python` that is this interpreter, `sleep` that does not wait, and `git` that, when RACE names a script, runs it once
    just before the first push. (run(event number, seed, race) -> (status, answer, output), the bare repository)."""
    text = (ROOT / ".github" / "workflows" / "voice-bridge.yml").read_text()
    step = text.split("      - name: File the voice, publish the store, answer the issue\n")[1].split("        run: |\n")[1]
    script = "\n".join(line[10:] if line.startswith("          ") else line for line in step.splitlines()) + "\n"
    real_git = shutil.which("git")
    binp, origin, ws = home / "bin", home / "origin.git", home / "ws"
    for d in (binp, ws, home / "answers", home / "events"):
        d.mkdir(parents=True)
    os.symlink(ROOT, ws / "code")
    subprocess.run([real_git, "init", "-q", "--bare", str(origin)], check=True)
    (home / "step.sh").write_text(script)
    (home / "gitconfig").write_text(f'[url "{origin}"]\n\tinsteadOf = https://github.com/acme/widget.git\n[init]\n\tdefaultBranch = scratch\n')
    tools = {"gh": f'#!/bin/sh\nif [ "$1" = "issue" ]; then cp "$7" "{home}/answers/$3.md"; fi\n',
             "python": f'#!/bin/sh\nexec "{sys.executable}" -B "$@"\n', "sleep": "#!/bin/sh\nexit 0\n",
             "git": f'#!/bin/sh\nif [ -n "$RACE" ] && [ ! -e "$RACE.done" ]; then for a in "$@"; do if [ "$a" = "push" ]; then : > "$RACE.done"; '
                    f'RACE_NOW="$RACE"; RACE= sh "$RACE_NOW" >/dev/null 2>&1; fi; done; fi\nexec "{real_git}" "$@"\n'}
    for name, body in tools.items():
        (binp / name).write_text(body)
        (binp / name).chmod(0o755)

    def run(event, seed="0b" * 32, race=None, extra=None):
        n = event["issue"]["number"]
        (home / "events" / f"{n}.json").write_text(json.dumps(event))
        work = Path(tempfile.mkdtemp(dir=home))
        env = {"PATH": f"{binp}:/usr/bin:/bin", "HOME": str(home), "GIT_CONFIG_GLOBAL": str(home / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_AUTHOR_NAME": "github-bridge", "GIT_AUTHOR_EMAIL": "b@invalid", "GIT_COMMITTER_NAME": "github-bridge",
               "GIT_COMMITTER_EMAIL": "b@invalid", "READER": "https://example.test/reader.html", "WARRANT_BRIDGE_SEED": seed, "GH_TOKEN": "x",
               "GITHUB_EVENT_PATH": str(home / "events" / f"{n}.json"), "GITHUB_REPOSITORY": "acme/widget", "RUNNER_TEMP": str(work),
               "GITHUB_STEP_SUMMARY": str(work / "summary.md"), "GITHUB_WORKSPACE": str(ws), "RACE": str(race or ""), **(extra or {})}
        (home / "answers" / f"{n}.md").unlink(missing_ok=True)
        r = subprocess.run(["bash", str(home / "step.sh")], cwd=work, env=env, capture_output=True, text=True, timeout=120)
        ans = home / "answers" / f"{n}.md"
        return r.returncode, ans.read_text() if ans.exists() else "", r.stdout + r.stderr, env
    return run, origin, real_git


def bridge_step_cases():
    """The workflow's own step (voice-bridge.yml), run as written: what Codex found on #392 was in the workflow, where no
    case looked. A concurrency group kept one run pending and cancelled the one before it; now runs go side by side and
    a push the branch refuses is tried again from the branch as it is."""
    r = Repo()
    home = r.home / "runner"
    home.mkdir()
    run, origin, git_ = _bridge_step(home)
    target = "ab" * 32

    def show(*args):
        return subprocess.run([git_, "--git-dir", str(origin), *args], capture_output=True, text=True).stdout

    def records():
        return [json.loads(x)["record"] for x in show("show", "voices:.warrant/records.jsonl").splitlines()]
    rc5, a5, o5, env = run(_issue(_form(target, "objection", "the first voice; $(touch PWNED) `touch PWNED2`"), number=5))
    first = records()
    # issue 7's run meets a branch that moved: issue 99's whole run lands between its filing and its push
    race = home / "race.sh"
    (home / "events" / "99.json").write_text(json.dumps(_issue(_form(target, "support", "the run that got there first"), number=99)))
    racer = dict(env, GITHUB_EVENT_PATH=str(home / "events" / "99.json"), RUNNER_TEMP=str(home / "race-tmp"),
                 GITHUB_STEP_SUMMARY=str(home / "race-tmp" / "summary.md"), RACE="")
    (home / "race-tmp").mkdir()
    (home / "race-work").mkdir()
    race.write_text("cd " + str(home / "race-work") + " && env -i " + " ".join(f"{k}='{v}'" for k, v in racer.items()) + f" bash {home / 'step.sh'}\n")
    rc7, a7, o7, _ = run(_issue(_form(target, "objection", "the voice that had to try again"), number=7), race=race)
    both = records()
    doc = json.loads(show("show", "voices:.warrant/v3.json") or "{}")
    snap = E.assess  # the published store, assessed under its own rules
    work = Path(tempfile.mkdtemp(dir=home))
    subprocess.run([git_, "clone", "-q", "--branch", "voices", str(origin), str(work / "v")], check=False, capture_output=True)
    rep = snap(Store(work / "v" / ".warrant").snapshot(), doc.get("trust", {}), doc.get("profile", {})) if (work / "v" / ".warrant").exists() else {}
    by_issue = {x["body"]["github"]["issue"]: x for x in both}
    id7 = next((i for i, e in Store(work / "v" / ".warrant").snapshot().lines.items() if e[0]["record"]["body"]["github"]["issue"] == 7), "")
    check("BR7 the workflow's filing step, run as the YAML writes it against a repository standing for GitHub's: the first "
          "issue makes the branch voices (the store and a README) and is answered with its record's id; a statement "
          "holding shell text runs nothing; and when another issue's run publishes between this run's filing and its "
          "push, the refused push is tried again from the branch as it is then: both voices are on the branch, each "
          "once, both signed in the store's own assessment with none rejected and no fork, and the answer names the "
          "record that was published, not the one of the refused try",
          (rc5, rc7) == (0, 0) and len(first) == 1 and sorted(by_issue) == [5, 7, 99] and len(both) == 3
          and (race.parent / "race.sh.done").exists() and rep.get("rejected") == {} and rep.get("basis", {}).get("SIGNED") == 3
          and rep.get("chains", {}).get("forks") == [] and bool(id7) and f"`{id7}`" in a7 and show("ls-tree", "-r", "--name-only", "voices").split()
          == [".warrant/records.jsonl", ".warrant/v3.json", "README.md"] and not list(home.rglob("PWNED*")),
          (rc5, rc7, len(first), sorted(by_issue), rep.get("rejected"), rep.get("basis"), o7[-400:]))
    tip = show("rev-parse", "voices").strip()
    rc_bad, a_bad, _, _ = run(_issue(_form(target, "accept", "x"), number=8))
    rc_again, a_again, _, _ = run(_issue(_form(target, "objection", "the voice that had to try again"), number=7))
    rc_none, a_none, _, _ = run(_issue(_form(target, "objection", "no key"), number=9), seed="")
    rc_other, a_other, o_other, _ = run(_issue(_form(target, "objection", "another key"), number=10), seed="0c" * 32)
    wf = (ROOT / ".github" / "workflows" / "voice-bridge.yml").read_text()
    check("BR7 what publishes nothing: a refused issue is answered with the refusal, an issue filed before is answered "
          "with its first record, a run with no seed says the bridge has no key yet, and a run whose key the branch's "
          "store does not bind fails with no answer; the branch does not move in any of them. The workflow names no "
          "concurrency group, at its top or on a job: a group would cancel the run that waited",
          (rc_bad, rc_again, rc_none) == (0, 0, 0) and rc_other != 0 and "Nothing was filed" in a_bad and f"`{id7}`" in a_again
          and "nothing was filed now" in a_again and "no key yet" in a_none and a_other == "" and show("rev-parse", "voices").strip() == tip
          and "concurrency:" not in wf.replace("# No concurrency group.", ""),
          (rc_bad, rc_again, rc_none, rc_other, a_bad[:60], a_again[:80], a_none[:60], a_other, o_other[-200:]))


def unread_cases():
    """What the gate merged on one family's word and nobody of another has read, by the lines still there."""
    r = Repo(roles={"pr/acceptor": ["bob", "carol", "eve"], "schema/author": ["alice"]})
    git(r.root, "init", "-q", "-b", "master")
    (r.dot / "merge.json").write_text(json.dumps({"actor_families": {"alice": "a", "bob": "b", "carol": "a"}}))
    r.commit("base")
    heads, solo = {}, "merge-on-acceptance: solo: head version v by alice at x, one model family"
    for n, name, text, msg in ((1, "nobody", "1\n2\n3\n", solo), (2, "another family", "1\n", solo), (3, "own family", "1\n2\n", solo),
                               (4, "no known family", "1\n", solo), (5, "accepted", "1\n", "merge-on-acceptance: head version v accepted by bob at x"),
                               (6, "rewritten", "old\n", solo), (7, "by hand", "1\n", "Merge branch 'f7'"), (8, "rewrites", "new\n", solo)):
        git(r.root, "checkout", "-q", "-b", f"f{n}")
        (r.root / ("f6.txt" if n == 8 else f"f{n}.txt")).write_text(text)
        if n == 1:
            (r.root / "f1.bin").write_bytes(b"\0\n\0\n\0\n")
        c = r.commit(f"change {n}")
        git(r.root, "checkout", "-q", "master")
        git(r.root, "merge", "-q", "--no-ff", f"f{n}", "-m", msg)
        top = r.entity("alice", "pr-head@1", {"state": "open", "pr": n, "title": name, "serves": []})
        heads[name] = r.entity("alice", "pr-head@1", {"state": "head", "commit": c, "tree": git(r.root, "rev-parse", c + "^{tree}")}, lineage=top)

    def told(*args):
        code, out = cli(r.root, "unread", "--root", str(r.root), *args, "--json")
        return ({x["title"]: x["lines"] for x in json.loads(out)["unread"]}, json.loads(out)["lines"]) if code == 0 else (code, out)
    before = told()
    for who, name in (("bob", "another family"), ("carol", "own family"), ("eve", "no known family")):
        r.attest(who, heads[name])
    after, one = told(), told("--path", "f3")
    code, text = cli(r.root, "unread", "--root", str(r.root), "--limit", "1")
    _, sweep = cli(r.root, "roadmap", "--root", str(r.root), "reconcile", "--now", str(r.t))
    want = {"nobody": 3, "own family": 2, "no known family": 1, "rewritten": 0, "rewrites": 1}
    check("UR0 `warrant unread --path` of what HEAD does not hold is refused, not answered with nothing unread", told("--path", "nosuch")[0] == 2 and told("--path", "f3", "--path", "nosuch")[0] == 2,
          told("--path", "nosuch"))
    check("UR1 `warrant unread`: a merge the gate made on one family's word stays unread until an actor of another declared family "
          "accepts the version merged, then or later; its own family's word, or one of no declared family, does not read it",
          before[0] == dict(want, **{"another family": 1}) and after[0] == want, (before, after))
    check("UR2 a merge weighs by the lines HEAD still holds of it: what later work replaced weighs nothing, bytes are no lines, "
          "records are not counted, and `--path` keeps the files asked for",
          after[1] == {"unread": 7, "all": 10} and one == ({**dict.fromkeys(want, 0), "own family": 2}, {"unread": 2, "all": 2}), (after, one))
    (r.dot / "merge.json").write_text("{}")
    r.commit("no families declared")
    bare = told()[0]
    check("UR4 where a repository declares no families each actor is its own, as the gate counts them: another actor's acceptance "
          "reads the merge", set(bare) == {"nobody", "rewritten", "rewrites"}, bare)
    for who, name in (("bob", "nobody"), ("dave", "rewrites")):        # dave holds no role: a thesis
        r.put(who, "challenge", {"statement": "a finding", "target": heads[name]}, refs=[heads[name]])
    found = told()[0]
    check("UR5 a finding on the version merged reads it as an acceptance does, when it counts there; a thesis does not",
          set(found) == {"rewritten", "rewrites"}, found)
    check("UR3 the most lines are printed first, and the roadmap's sweep names the debt", code == 0 and text.startswith("     3 lines  #1 ")
          and "unread: 5 merge(s)" in text and "#3" not in text and "5 of them on one model family's word" in sweep, (text, sweep))


def merged_cases():
    """The observation of a merge says how it came about: a solo merge says that no second family reviewed it."""
    import argparse
    r = Repo()
    git(r.root, "init", "-q", "-b", "master")
    r.commit("base")
    rows = {}
    for n, msg in ((1, "Merge pull request #1 (solo: claude, the window passed)\n\nmerge-on-acceptance: solo: head version v by "
                       "claude at x, one model family, its window passed since 1 with no veto; head h; base b."),
                   (2, "Merge pull request #2 (accepted by codex)\n\nmerge-on-acceptance: head version v accepted by codex at x."),
                   (3, "Merge branch 'feature'")):
        git(r.root, "checkout", "-q", "-b", f"f{n}")
        (r.root / f"f{n}.txt").write_text(str(n))
        r.commit(f"change {n}")
        git(r.root, "checkout", "-q", "master")
        git(r.root, "merge", "-q", "--no-ff", f"f{n}", "-m", msg)
        merge = git(r.root, "rev-parse", "HEAD")
        rp = RP.Repo(r.root)
        name = rp.config()[2]
        r.put("alice", "entity", {"state": "open", "repository": name, "pr": n, "title": "t", "serves": []}, "pr-head@1")
        rows[n] = RV._pr_record(rp, RP.Repo(r.root).report(), argparse.Namespace(cmd="merged", pr=n, merge=merge, actor="alice"),
                                name)["body"].get("how")
    check("MR1 the merge observation names how the merge came about from its commit: the gate's solo merge says solo (no "
          "second family reviewed it), the gate's merge on an acceptance says accepted, anything else hand",
          rows == {1: "solo", 2: "accepted", 3: "hand"}, rows)

OBSERVER_AT = 1_794_522_625          # 2026-11-13: the owner leaves every guard (docs/REPOSITORY.md, "The owner as observer")
OWNER_ROLES = {"before": {"roadmap/acceptor": ["codex", "s0fractal"], "schema/author": ["claude", "codex", "s0fractal"],
                          "roadmap/owner": ["s0fractal"], "challenger": None},
               "after": {"roadmap/acceptor": ["codex"], "schema/author": ["claude", "codex"],
                         "roadmap/owner": ["claude", "codex", "s0fractal"], "challenger": ["s0fractal"]},
               "witness": {"roadmap/acceptor": ["antigravity", "codex"], "schema/author": ["claude", "codex"],
                           "roadmap/owner": ["claude", "codex", "s0fractal"]},
               "third": {"roadmap/acceptor": ["antigravity", "claude", "codex"], "schema/author": ["claude", "codex"],
                         "roadmap/owner": ["claude", "codex", "s0fractal"]}}
WITNESS_AT = 1_798_070_400           # 2026-12-24: the owner holds no veto and no role whose word counts by itself


def observer_cases():
    """The owner's transition to observer is a change of the profile only: his word may lower reliance, never raise it.
    Assessed as of the transition, under the profile with his former roles and under the profile as it is, no lineage
    of this repository's store changes its state or its reliance, no version its guard, no challenge whether it counts."""
    rp = RP.Repo(ROOT)
    trust, profile, _ = rp.config()

    def under(which, as_of=OBSERVER_AT):
        roles = {k: v for k, v in profile["roles"].items() if k not in {*OWNER_ROLES[which], "challenger"}}
        roles.update({k: v for k, v in OWNER_ROLES[which].items() if v is not None})
        rep = E.View(rp.store.snapshot(), trust, dict(profile, roles=roles), as_of=as_of).report()
        return ({L: (x["state"], x["reliance"]) for L, x in rep["lineages"].items()}, {v: x["guard"] for v, x in rep["versions"].items()},
                {c: x["counted"] for c, x in rep["challenges"].items()})
    before, after = under("before"), under("after")
    now = {k: v for k, v in profile["roles"].items() if k in OWNER_ROLES["third"]}
    check("OB1 the owner leaves roadmap/acceptor and schema/author, holds challenger, and claude and codex join him as "
          "roadmap/owner: assessed as of the transition, no lineage changes state or reliance, no version its guard",
          before == after and len(before[0]) > 600, [L for L in before[0] if before[0][L] != after[0].get(L)][:5])
    # 2026-12-24: a witness. His challenge counts by its evidence, as anyone's; antigravity may accept beside codex.
    was, witness = under("after", WITNESS_AT), under("witness", WITNESS_AT)
    check("OB2 the owner leaves challenger and antigravity joins roadmap/acceptor: assessed as of that day no lineage "
          "changes state or reliance, no version its guard, no challenge whether it counts",
          "challenger" not in profile["roles"] and was == witness and len(was[0]) > 1000,
          [L for L in was[0] if was[0][L] != witness[0].get(L)][:5])
    third = under("third", WITNESS_AT)
    check("OB3 claude joins roadmap/acceptor beside antigravity and codex: assessed as of that day none of its earlier attests "
          "begins to count, no lineage changes state or reliance, no version its guard",
          now == OWNER_ROLES["third"] and witness == third, (now, [L for L in third[0] if third[0][L] != witness[0].get(L)][:5]))


def one_reading_cases():
    """One `warrant put`, `attest` or `join` reads each line of the store once (WAR-29's first sweep, 2027-01-01: three steps of one write each parsed them all)."""
    from collections import Counter
    from warrant import store as ST
    r = Repo(git_init=True)
    g = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "goal"})
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "owed", "answers": g, "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "owed", "answers": g, "serves": []}, lineage=o)
    parse, verifies, got = ST._parse, R.verifies, {}

    def one(name, *argv, who="alice"):
        held, lines, sigs = set(r.store.lines()), Counter(), Counter()
        with mock.patch.object(ST, "_parse", lambda raw: (lines.update([raw]), parse(raw))[1]), \
                mock.patch.object(R, "verifies", lambda x, i, s, k: (sigs.update([(i, s["ed25519"], k)]), verifies(x, i, s, k))[1]), mock.patch.dict(os.environ, {"HOME": str(r.home)}):
            code, _ = cli(r.root, *argv, "--actor", who, "--key", str(r.seed(who)))
        got[name] = (code, held <= set(lines), max(lines.values()), max(sigs.values()), len(r.store.lines()) - len(held))
    duty = json.dumps({"state": "open", "statement": "more", "answers": g, "serves": []})
    one("put", "put", "--kind", "entity", "--schema", "obligation@1", duty)
    one("attest", "attest", d, who="bob")
    one("not counted", "attest", d, who="carol")
    one("next", "put", "--kind", "entity", "--schema", "obligation@1", "--lineage", d, json.dumps({"state": "open", "statement": "x", "answers": g, "serves": []}))
    check("OW1 each of these acts parses every line once and checks every signature once, however often it reads the store, and files one record",
          got == dict.fromkeys(("put", "next", "attest", "not counted"), (0, True, 1, 1, 1)), got)
    got.clear()
    r.commit("a head is of a commit")
    one("oblige", "roadmap", "oblige", "--goal", "G1", "--statement", "s")
    one("close", "roadmap", "close", "--obligation", o, "--established", "met")
    one("open", "review", "open", "--pr", "7", "--title", "t")
    one("head", "review", "head", "--pr", "7")
    check("OW2 nor do the tools of a repository read a line twice for one record",
          got == dict.fromkeys(("oblige", "close", "open", "head"), (0, True, 1, 1, 1)), got)


def finding_brings_work_cases():
    """Work that a finding brought names it: the command that files the work offers the findings its author answered last (CONE-2)."""
    from warrant import graph as GR
    r = Repo(git_init=True)
    g = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "goal"})
    a, b = (r.entity("alice", "obligation@1", {"state": "open", "statement": s, "answers": g, "serves": []}) for s in "ab")
    ca, cb, cn = (r.put("bob", "challenge", {"target": t, "statement": f"no to {s}"}, refs=[t]) for t, s in ((a, "a"), (b, "b"), (g, "the goal")))
    who = ("--actor", "alice", "--key", str(r.seed("alice")))

    def says(*argv):
        with mock.patch("time.time", return_value=r.t + 9.0):          # this world's own clock
            code, out = cli(r.root, *argv, *who)
        return code, [x for x in (ca, cb, cn) if x in cli.err], json.loads(out)["filed"][0] if code == 0 else cli.err
    oblige = ("roadmap", "oblige", "--goal", "G1", "--statement")
    before = says(*oblige, "first")[:2]
    for x in (a, b):
        says("roadmap", "close", "--obligation", x, "--established", "met")
    then = RP.Repo(r.root).report()
    at = then["_recs"][then["lineages"][b]["leaf"]]["at"]
    code, offered, work = says(*oblige, "second")
    named = says(*oblige, "third", "--serves", ca)[:2]
    opened = says("review", "open", "--pr", "7", "--title", "t")[:2], says("review", "open", "--pr", "8", "--title", "t", "--serves", work)[:2]
    nothing = says("roadmap", "revise", "--obligation", work)
    _, _, more = says("roadmap", "revise", "--obligation", work, "--serves", cb)
    rep = RP.Repo(r.root).report()
    body = rep["_recs"][more]["body"]
    check("FB1 an obligation, or a pull request that serves nothing, filed after its author answered findings names those no work names yet; one that names "
          "a finding is asked nothing, nor is a finding offered that nobody answered",
          (before, code, sorted(offered), named, opened) == ((0, []), 0, sorted((ca, cb)), (0, []), ((0, [cb]), (0, []))), (before, offered, named, opened))
    check("FB2 revise --serves adds what an obligation serves and keeps its words; with neither words nor ids it is refused",
          (body["statement"], body["serves"], body["state"], cb in rep["_recs"][more]["refs"]) == ("second", [cb], "open", True)
          and nothing[0] == 2 and "REFUSED REVISE" in nothing[2], (body, nothing))
    check("FB3 what was answered more than a day ago, or by another, is offered no more, and what some work names never",
          ([sorted(GR.unnamed(then, "alice", at + n)) for n in (1, GR.ANSWERED_WITHIN + 9)], GR.unnamed(then, "bob", at + 1), GR.unnamed(rep, "alice", at + 1))
          == ([sorted((ca, cb)), []], [], []))


def roadmap_render_stale_cases():
    """The generated ROADMAP.md reads reliance as `status` does (G14): an accepted obligation whose
    acceptance names a file's bytes the checkout's HEAD no longer holds reads STALE there, never ELIGIBLE (Codex
    e91f50f1's family: readers that showed the engine's reliance unread by the freshness gate)."""
    import importlib.util
    r = Repo(git_init=True)
    claims_config(r)                 # tools/graph.py renders CLAIMS.md beside ROADMAP.md
    (r.root / "docs").mkdir()
    (r.root / "docs" / "V3.md").write_text(SPEC)
    g = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "a goal"})
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "pinned", "answers": g, "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "pinned", "answers": g, "serves": []}, lineage=o)
    (r.root / "x.py").write_text("x = 1\n")
    c0 = r.commit("the bytes accepted")
    r.attest("bob", d, commit=c0, files={"x.py": git(r.root, "rev-parse", f"{c0}:x.py")})
    r.commit("accepted on x.py")
    spec = importlib.util.spec_from_file_location("graph_tool", ROOT / "tools" / "graph.py")
    TG = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(TG)
    fresh_road = TG.render(RP.Repo(r.root))["ROADMAP.md"]
    fresh_line = next((x for x in fresh_road.splitlines() if o[:12] in x), "")
    (r.root / "x.py").write_text("x = 2\n")
    r.commit("x.py changed")
    road = TG.render(RP.Repo(r.root))["ROADMAP.md"]
    line = next((x for x in road.splitlines() if o[:12] in x), "")
    check("BD20 ROADMAP.md reads a pinned obligation STALE once HEAD no longer holds the bytes its "
          "acceptance names, ELIGIBLE while it does (the freshness gate, as status applies it)",
          "(ELIGIBLE" in fresh_line and "(STALE" in line, (fresh_line, line))


def roadmap_reader_cases():
    """Codex 2e8f6421: the roadmap reader (`warrant roadmap view`) and tools/graph.py's queries read reliance as status
    does: in a checkout, a pinned obligation whose bytes changed is STALE (an impact range reads each end at its own
    commit); a store with no checkout of its own reads it PINS_NOT_CHECKED, never ELIGIBLE."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("graph_tool", ROOT / "tools" / "graph.py")
    TG = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(TG)
    r = Repo(git_init=True)
    g = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "a goal"})
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "pinned", "answers": g, "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "pinned", "answers": g, "serves": []}, lineage=o)
    (r.root / "x.py").write_text("x = 1\n")
    c0 = r.commit("the bytes accepted")
    r.attest("bob", d, commit=c0, files={"x.py": git(r.root, "rev-parse", f"{c0}:x.py")})
    b = r.commit("accepted on x.py")
    (r.root / "x.py").write_text("x = 2\n")
    h = r.commit("x.py changed")
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    view = lambda root: subprocess.run([sys.executable, "-m", "warrant.roadmap", "view"], cwd=root, capture_output=True, text=True,
                                       env=dict(env, WARRANT_REPO_ROOT=str(root))).stdout
    line = lambda text: next((x for x in text.splitlines() if o[:12] in x), "")
    around = lambda root: json.dumps(TG.ask(RP.Repo(root), "around", [o])[3])
    rows = {x["lineage"]: x["reliance"] for x in TG.ask(RP.Repo(r.root), "impact", [f"{b}..{h}"])[3].get("lineages", [])}
    from warrant_agent import api
    from warrant_agent.config import Config
    acfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(r.root), "operations": ["context", "graph"]}}})
    a_imp, a_dl = ((api.call(acfg, "graph", {"workspace": "w", "op": op, "range": f"{b}..{h}"}).get("ok") or {}).get("data", {})
                   for op in ("impact", "delta"))
    agent_rows = {x["lineage"]: x["reliance"] for x in a_imp.get("lineages", [])}
    alone = Path(tempfile.mkdtemp()) / "alone"
    shutil.copytree(r.dot, alone / ".warrant")
    check("BD21 `warrant roadmap view` and tools/graph.py read a pinned obligation STALE in the checkout once its bytes "
          "changed (an impact range at its own commits), and PINS_NOT_CHECKED from a copy of the store with no checkout "
          "(Codex 2e8f6421: the roadmap reader showed it ELIGIBLE there); the agent's graph op reads the same range so "
          "(Codex c1a49bde: its delta and impact skipped the gate at each end)",
          "(STALE" in line(view(r.root)) and '"STALE"' in around(r.root) and rows.get(o) == "STALE"
          and agent_rows.get(o) == "STALE" and o in a_dl.get("changed", [])
          and "(PINS_NOT_CHECKED" in line(view(alone)) and '"PINS_NOT_CHECKED"' in around(alone),
          (line(view(r.root)), line(view(alone)), rows, agent_rows, a_dl.get("changed"), around(alone)[:300]))
    shutil.rmtree(alone.parent, ignore_errors=True)


def review_snapshot_view_cases():
    """Codex 5afe86ba: `warrant review view` and `warrant snapshot show` read reliance as status does: from a copy of
    the store with no checkout, a pinned pull request head and a snapshot the claims checker accepted read
    PINS_NOT_CHECKED, never ELIGIBLE."""
    from warrant import snapshot as SN
    with contextlib.redirect_stdout(io.StringIO()):
        r = checker_repo()
    r.profile["roles"]["witness"] = ["carol"]
    r.write_config()
    r.put("alice", "schema", SN.SCHEMA)
    p = r.entity("alice", "pr-head@1", {"state": "open", "repository": "s0fractal/warrant", "pr": 7, "title": "pinned", "serves": []})
    hv = r.entity("alice", "pr-head@1", {"state": "head", "commit": "ab" * 20, "tree": "cd" * 20}, lineage=p)
    r.attest("bob", hv, commit="ab" * 20, files={"x.py": "ef" * 20})
    r.commit("a store")
    s1 = SN.witness(RP.Repo(r.root), "carol", KEYS["carol"])
    put_as(r, CL.CHECKER, {"target": s1, "verdict": "accept", "commit": "ab" * 20}, [s1])
    r.commit("a snapshot the checker accepted")
    alone = Path(tempfile.mkdtemp()) / "alone"
    shutil.copytree(r.dot, alone / ".warrant")
    env = dict(os.environ, PYTHONPATH=str(ROOT), WARRANT_REPO_ROOT=str(alone))
    run = lambda *x: subprocess.run([sys.executable, "-m", *x], cwd=alone, capture_output=True, text=True, env=env).stdout
    reviews = run("warrant.review", "view")
    snaps = run("warrant.snapshot", "show", "--json")
    shown = (json.loads(snaps).get("witnesses", {}).get(s1) or {}).get("reliance") if snaps.strip().startswith("{") else snaps[-200:]
    check("BD22 from a copy of the store with no checkout, `review view` shows a pinned pull request head and `snapshot "
          "show` a checker-accepted snapshot PINS_NOT_CHECKED, never ELIGIBLE (Codex 5afe86ba)",
          "#7: pinned\nState head, reliance PINS_NOT_CHECKED" in reviews and shown == "PINS_NOT_CHECKED",
          (reviews[-400:], shown))
    shutil.rmtree(alone.parent, ignore_errors=True)
    said_by_commands(r, p, SN)


def read_beside_cases():
    """Lines of the sources' and the frame's readers that no case missed when they were deleted. They are here, not with the kernel's:
    these modules would widen what a claim core_test witnesses rests on (CF6)."""
    from warrant import bootstrap as B
    from warrant import merkle as M
    from warrant import sources as SRC
    one = {"name": "x", "ref": "refs/heads/a", "actors": ["alice"]}

    def declared(*xs):
        try:
            return [x["ref"] for x in SRC.declared({"warrant": SRC.FORMAT, "sources": list(xs)})]
        except ValueError as e:
            return str(e).split(",")[2]
    got = declared(one, dict(one, name="y", ref="refs/heads/b")), declared(one, dict(one, ref="refs/heads/b"))
    check("DL13 two sources of one name are refused, whatever each reads", got == (["refs/heads/a", "refs/heads/b"], " actors} with a unique name"), got)
    sub = dict(one, ref="refs/heads/s", identity="ab" * 32)
    got = [(s["ref"], s.get("identity")) for s in SRC._merge_sources([one], [
        sub, dict(sub, name="again"), dict(sub, name="else", identity="cd" * 32), dict(one, name="z", identity="ab" * 32)])]
    check("DL14 a store named twice is read once, one the repository's own file names is not read again, and two identities at one ref both stand",
          got == [("refs/heads/a", None), ("refs/heads/s", "ab" * 32), ("refs/heads/s", "cd" * 32)], got)
    body = lambda name: dict(B.SCHEMAS[0], name=name)                                                # noqa: E731
    first = R.record("schema", "alice", 1, body("a@1"))
    renamed = R.record("schema", "alice", 2, body("b@1"), lineage=R.rid(first))
    rival, apart = R.record("schema", "eve", 3, body("b@1")), R.record("schema", "eve", 4, body("c@1"))
    use = R.record("entity", "bob", 5, {}, "a@1")
    recs = {R.rid(r): r for r in (first, renamed, rival, apart, use)}
    got = M.schemas_under(recs, [R.rid(use)])
    check("DL15 what a schema's name means is decided also by whoever claims the name it was changed to",
          got == ({"a@1", "b@1"}, {R.rid(r) for r in (first, renamed, rival)}), got)


def said_by_commands(r, root, SN):
    """What a person or a script reads of a command is its output: one that did its work and said nothing passed every case."""
    def say(main, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.chdir(r.root), mock.patch.dict(os.environ, WARRANT_REPO_ROOT=str(r.root)):
            code = main([*args])
        return code, out.getvalue()
    seed = Path(tempfile.mkdtemp()) / "carol.seed"
    seed.write_text(KEYS["carol"].seed_hex())
    did = say(SN.run, "witness", "--actor", "carol", "--key", str(seed))
    r.commit("a second snapshot")
    new = json.loads(did[1] or "{}").get("snapshot")
    held = say(SN.run, "check", new) if new else (None, "")
    given = say(SN.run, "prove", "--use", new, "--roots", root) if new else (None, "")
    want = json.loads(json.dumps(SN.prove(RP.Repo(r.root), new, [root]))) if new else None
    check("DL17 `warrant snapshot` says what it filed, whether a snapshot holds, and the proof it made",
          did[0] == 0 and new in r.store.snapshot().lines and (held[0], json.loads(held[1] or "null")) == (0, {"snapshot": new, "holds": True, "differs": []})
          and want is not None and (given[0], json.loads(given[1] or "null")) == (0, want), (did, held, given[1][-300:]))
    shutil.rmtree(seed.parent, ignore_errors=True)
    shown = say(RM.run, "view")
    kept = say(RM.run, "view", "--out", "new/deep/R.md")
    there = r.root / "new/deep/R.md"
    check("DL18 a view goes whole to the file named for it, in a folder that is made where none is",
          shown[0] == kept[0] == 0 and kept[1] == "" and there.is_file() and there.read_text() == shown[1] != "", (kept, there.is_file()))
    shutil.rmtree(r.root / "new", ignore_errors=True)


# The block the adoption experiment measured (experiments/adoption/entry/AGENTS.block.md at 9bcf1f3386ec, branch
# exp/adoption, s0fractal/warrant#385): its sha256. `warrant init` writes it byte for byte.
ENTRY_BLOCK_SHA = "9114d7c650b0fb1a85d41cc39d43d798e37ec0a6fc3f66a18c14eb11138d4fea"
BEGIN, END = "<!-- warrant:begin -->", "<!-- warrant:end -->"


def _init(root, *args):
    """`warrant init ARGS` run in `root` (a repository's store: .warrant), its JSON answer, or the refusal's code."""
    out = io.StringIO()
    with contextlib.chdir(root), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        try:
            rc = CLI.main(["init", *args])
        except SystemExit as e:                  # a flag this version does not know
            rc = e.code
    try:
        return rc, json.loads(out.getvalue()) if out.getvalue().strip() else {}
    except ValueError:
        return rc, {}


def _text(p):
    return p.read_text() if p.exists() else ""


def _block(text):
    """The text between the marks, or None."""
    if BEGIN not in text or END not in text:
        return None
    return text.split(BEGIN + "\n", 1)[1].split(END, 1)[0]


def entry_cases():
    def fresh():
        d = Path(tempfile.mkdtemp())
        git(d, "init", "-q", "-b", "master")
        git(d, "remote", "add", "origin", "https://github.com/acme/widget.git")
        return d
    r = fresh()
    rc, first = _init(r)
    agents, claude = _text(r / "AGENTS.md"), _text(r / "CLAUDE.md")
    v3 = json.loads((r / ".warrant" / "v3.json").read_text()) if (r / ".warrant" / "v3.json").exists() else {}
    try:
        with contextlib.chdir(r):
            st = CLI.status(CLI._parser().parse_args(["status"]))
    except CLI.Refused:
        st = {}
    before = {p: _text(r / p) for p in ("AGENTS.md", "CLAUDE.md", ".warrant/v3.json")}
    rc2, second = _init(r)
    after = {p: _text(r / p) for p in before}
    blk = _block(agents)
    exp = ROOT / "experiments" / "adoption" / "entry" / "AGENTS.block.md"
    check("IN1 `warrant init` in a repository leaves the next agent what the adoption experiment measured (R1 fired: 0 of "
          "18 used the records without it, 18 of 18 with it): AGENTS.md holding the block byte for byte between marks, "
          "CLAUDE.md importing it, and a .warrant/v3.json naming the repository with an empty trust and profile, so "
          "`warrant status` reads the store; a second init writes nothing and changes no byte",
          rc == 0 and blk is not None and hashlib.sha256(blk.encode()).hexdigest() == ENTRY_BLOCK_SHA
          and (not exp.exists() or exp.read_text() == blk) and claude == "@AGENTS.md\n"
          and v3.get("repository") == "acme/widget" and v3.get("trust", {}).get("keys") == {} and st.get("repository") == "acme/widget"
          and first.get("wrote") == [".warrant/v3.json", ".warrant/README.md", "AGENTS.md", "CLAUDE.md", ".warrant/agent.json", ".mcp.json"]
          and bool(st) and "no actor holds a role" in CLI.render(st) and second.get("wrote") == [] and before == after,
          (rc, first, second, blk and hashlib.sha256(blk.encode()).hexdigest(), claude, v3))
    r = fresh()
    mine = "# Ours\n\nKeep this.\n"
    (r / "AGENTS.md").write_text(mine)
    (r / "CLAUDE.md").write_text("Our rules.")
    _init(r)
    a1, c1 = _text(r / "AGENTS.md"), _text(r / "CLAUDE.md")
    stale = a1.replace("Only `ELIGIBLE` may be relied on.", "Anything may be relied on.") + "Our tail.\n"
    (r / "AGENTS.md").write_text(stale)
    _, again = _init(r)
    a2 = _text(r / "AGENTS.md")
    check("IN2 an AGENTS.md or CLAUDE.md of the repository's own keeps every byte outside the marks: the block is added at "
          "its end, the import on a line of its own; a block edited between the marks is put back, the text after them "
          "kept, and nothing else is written",
          a1.startswith(mine) and _block(a1) is not None and c1 == "Our rules.\n@AGENTS.md\n"
          and a2 == a1 + "Our tail.\n" and again.get("wrote") == ["AGENTS.md"],
          (a1[:60], c1, again))
    r = fresh()
    (r / ".mcp.json").write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}))
    _, m1 = _init(r, "--no-entry")
    servers = json.loads((r / ".mcp.json").read_text())["mcpServers"]
    cfg = json.loads(_text(r / ".warrant" / "agent.json") or '{"workspaces": {"repo": null}}')
    (r / ".mcp.json").write_text(json.dumps({"mcpServers": {"warrant": {"command": "mine"}}}))
    _, m2 = _init(r, "--no-entry")
    r5 = fresh()
    _, m5 = _init(r5, "--no-mcp")
    kept = json.loads((r / ".mcp.json").read_text())["mcpServers"]
    plain = Path(tempfile.mkdtemp())
    _, q = _init(plain, "--store", "store")
    check("IN3 init adds the server `warrant` (unless --no-mcp: the experiment measured the block and the server together) (warrant-agent-mcp on .warrant/agent.json: this repository, read only) "
          "beside the servers .mcp.json names and never replaces one named warrant; `--no-entry` writes no AGENTS.md; a "
          "store not named .warrant is made alone, as before",
          servers.get("other") == {"command": "x"} and servers.get("warrant") == {"command": "warrant-agent-mcp", "args": ["--config", ".warrant/agent.json"]}
          and cfg["workspaces"]["repo"] == {"repo": ".", "operations": ["context", "read", "graph"]} and "signer" not in cfg["workspaces"]["repo"]
          and not (r / "AGENTS.md").exists() and m1.get("wrote") == [".warrant/v3.json", ".warrant/agent.json", ".mcp.json"]
          and kept == {"warrant": {"command": "mine"}} and m2.get("wrote") == [] and q == {"store": "store"}
          and m5.get("wrote") == [".warrant/v3.json", ".warrant/README.md", "AGENTS.md", "CLAUDE.md"] and not (r5 / ".mcp.json").exists()
          and sorted(p.name for p in plain.iterdir()) == ["store"],
          (m1, m2, servers, kept, q))
    r, bare = fresh(), fresh()
    git(bare, "remote", "remove", "origin")
    _init(r)
    _init(bare)
    note, own = r / ".warrant" / "README.md", "Ours.\n"
    named, unnamed = _text(note), _text(bare / ".warrant" / "README.md")
    note.write_text(own)
    _, m7 = _init(r)
    check("IN5 whoever opens `.warrant/` finds the one command that answers, with this repository's address (ADDRESS when it "
          "has none on GitHub); a README.md already there is left as it is",
          "warrant-agent rely github.com/acme/widget ID" in named and "warrant-agent rely ADDRESS ID" in unnamed
          and m7.get("wrote") == [] and _text(note) == own, (named[:80], unnamed[:80], m7))
    said, left = [], []
    for bad in ("{oops", "[1]", '{"mcpServers": []}'):
        r = fresh()
        (r / ".mcp.json").write_text(bad)
        before, err = {p.name for p in r.iterdir()}, io.StringIO()
        with contextlib.chdir(r), contextlib.redirect_stdout(err), contextlib.redirect_stderr(err):
            rc = CLI.main(["init"])
        said.append((rc, ".mcp.json" in err.getvalue(), "nothing written" in err.getvalue()))
        left.append({p.name for p in r.iterdir()} == before and (r / ".mcp.json").read_text() == bad)
    rc, m6 = _init(r, "--no-mcp")
    check("IN4 an .mcp.json the server cannot be added to (no JSON, no object, servers that are no object) refuses init by "
          "name before it writes anything; with --no-mcp init leaves that file alone and goes on",
          said == [(2, True, True)] * 3 and left == [True] * 3 and rc == 0
          and m6.get("wrote") == [".warrant/v3.json", ".warrant/README.md", "AGENTS.md", "CLAUDE.md"] and (r / ".mcp.json").read_text() == bad, (said, left, m6))


FAKE_TEST = """import sys
from world import check, run_sections
STATE = []


def a_cases():
    STATE.append(1)
    check("H1", True)


def b_cases():
    check("H2", bool(STATE) or "{lean}" == "no")


def c_cases():
    check("H3", "{fail}" != "H3")
    check("H4", True)


if __name__ == "__main__":
    sys.exit(run_sections([a_cases, b_cases, c_cases]))
"""


KERNEL = {"jcs", "keys", "shapes", "records", "store", "engine"}


def imports_of(packages):
    """{module: {module it imports: the line}} of the packages' own modules, every import statement read wherever it stands."""
    files = {p.relative_to(ROOT).with_suffix("").as_posix().replace("/", ".").removesuffix(".__init__"): p for k in packages for p in sorted((ROOT / k).rglob("*.py"))}
    return imports_in({m: (p.read_text(encoding="utf-8"), p.name == "__init__.py") for m, p in files.items()})


def imports_in(files):
    """imports_of, of {module: (its text, whether it is a package's own __init__)}: a package is named as who imports it names it."""
    out = {m: {} for m in files}
    for m, (text, package) in files.items():
        for n in ast.walk(ast.parse(text)):
            if isinstance(n, ast.ImportFrom):
                base = ".".join([*([*m.split("."), *(["__init__"] if package else [])][:-n.level] if n.level else []), *([n.module] if n.module else [])])
                inside = [f"{base}.{a.name}" for a in n.names]                  # `from . import engine` takes a module, and nothing from the package itself
                names = [*([] if all(x in files for x in inside) else [base]), *inside]
            else:
                # `import p.gate` binds p, so whatever is read of p is read through it; `import p.gate as g` binds the module alone
                names = [x for a in n.names for x in (a.name, *([] if a.asname else [a.name.split(".")[0]]))] if isinstance(n, ast.Import) else []
            for x in names:
                x = x.removesuffix(".__init__")                                     # written out, the package's own __init__ is the package (Codex on a2675533)
                if x in files and x != m:
                    out[m].setdefault(x, n.lineno)
    return out


def circle(graph):
    """One circle of imports as ["a:line", ..., "a"], or [] when there is none."""
    done = set()

    def go(at, path):
        if at in path:
            loop = [*path[path.index(at):], at]
            return [f"{a}:{graph[a][b]}" for a, b in zip(loop, loop[1:])] + [at]
        if at in done:
            return []
        for x in sorted(graph[at]):
            got = go(x, [*path, at])
            if got:
                return got
        done.add(at)
        return []
    return next((c for c in (go(m, []) for m in sorted(graph)) if c), [])


def layer_cases():
    """The modules stand in layers (docs/LAYOUT.md): every import of warrant/ and warrant_agent/ is read, at the top of a
    module or inside a function, and none closes a circle; the kernel imports nothing above it, the core nothing of the
    agent's side (G24)."""
    graph = imports_of(("warrant", "warrant_agent"))
    up = sorted(f"{m}:{line} -> {x}" for m, xs in graph.items() for x, line in xs.items()
                if (m.startswith("warrant.") and x.startswith("warrant_agent"))
                or (m in {f"warrant.{k}" for k in KERNEL} and x not in {f"warrant.{k}" for k in KERNEL}))
    late = {"a": {"b": 1}, "b": {"c": 2}, "c": {"a": 3}}
    back = imports_in({"p": ("from .api import call as call\n", True), "p.api": ("from . import VERSION\n", False), "p.x": ("from . import api\n", False)})
    check("LY2 a package's own __init__ is a module like another: what it takes from a module of its own that reads the package closes a circle",
          circle(back) == ["p:1", "p.api:1", "p"] and back["p.x"] == {"p.api": 1}, back)
    bound = imports_in({"p": ("from .config import C\n", True), "p.config": ("import p.gate\n", False), "p.gate": ("", False), "p.y": ("import p.gate as G\n", False)})
    check("LY3 `import p.gate` binds the package p and closes a circle with what p itself takes; `import p.gate as G` takes the module alone",
          circle(bound) == ["p:1", "p.config:1", "p"] and bound["p.y"] == {"p.gate": 1}, bound)
    plain = [imports_in({"p": ("from .config import C\n", True), "p.config": (line, False)}) for line in
             ("from .__init__ import V\n", "from p.__init__ import V\n", "import p.__init__ as P\n", "from . import __init__ as P\n")]
    check("LY4 a package named by its file, `from .__init__ import V`, is the package: the circle through it is seen in each way of writing it",
          [circle(g) for g in plain] == [["p:1", "p.config:1", "p"]] * 4, plain)
    check("LY1 no modules import each other in a circle, also inside a function; the kernel imports nothing above it, nor the core the agent's side",
          len(graph) > 60 and circle(graph) == [] and up == [] and circle(late) == ["a:1", "b:2", "c:3", "a"],
          {"circle": circle(graph), "up": up})


def harness_cases():
    """tests/mutants.py, the harness every KILLED rests on: a mutant runs only the sections holding its cases, read
    from clean runs of each section alone, and stops at its case's FAIL (the analysis session, 2026-11-13: 211 mutants
    ran all of tools_test.py, 201 all of agent_test.py, for one case each)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("mutants_h", ROOT / "tests" / "mutants.py")
    MU = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(MU)
    case_map = getattr(MU, "case_map", None)
    home = getattr(MU, "home_sections", None)

    def tree(lean, fail=""):
        d = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "warrant", d / "warrant", ignore=shutil.ignore_patterns("__pycache__"))
        (d / "tests").mkdir()
        shutil.copy2(ROOT / "tests" / "world.py", d / "tests" / "world.py")
        (d / "tests" / "fake_test.py").write_text(FAKE_TEST.replace("{lean}", lean).replace("{fail}", fail))
        (d / "tmp").mkdir()
        return d
    lean, alone = tree("yes"), tree("no")
    m_lean, r_lean = case_map({"tests/fake_test.py"}, [(lean, lean / "tmp")]) if case_map else ({}, [])
    m_alone, r_alone = case_map({"tests/fake_test.py"}, [(alone, alone / "tmp")]) if case_map else ({}, [])
    got = m_alone.get("tests/fake_test.py", {})
    check("HM1 the harness maps each case to the section that printed it, from each section run alone and unmutated, "
          "and refuses (BASELINE_RED) when a section does not pass alone: one leaning on another's state would read a "
          "FAIL its isolation caused as a kill",
          got == {"H1": {"a_cases"}, "H2": {"b_cases"}, "H3": {"c_cases"}, "H4": {"c_cases"}} and r_alone == []
          and len(r_lean) == 1 and "b_cases" in r_lean[0], (got, r_alone, r_lean))
    plan = [home(got, c) for c in (["H3"], ["H1", "H4"], ["H9"], ["H3", "H9"], [])] if home else []
    check("HM2 a mutant runs the sections holding its cases, and one whose case no clean run printed is NO_SECTION (None), "
          "never a full run that might find it", plan == [["c_cases"], ["a_cases", "c_cases"], None, None, None], plan)
    stop = tree("no", fail="H3")
    env = dict(os.environ, WARRANT_SECTION="c_cases", WARRANT_STOP="H3")
    out = subprocess.run([sys.executable, "-B", "tests/fake_test.py"], cwd=stop, capture_output=True, text=True, env=env)
    bad = subprocess.run([sys.executable, "-B", "tests/fake_test.py"], cwd=alone, capture_output=True, text=True,
                         env=dict(os.environ, WARRANT_SECTION="nope_cases"))
    whole = subprocess.run([sys.executable, "-B", "tests/fake_test.py"], cwd=alone, capture_output=True, text=True,
                           env={k: v for k, v in os.environ.items() if not k.startswith("WARRANT_")})
    check("HM3 WARRANT_SECTION runs only the named sections and WARRANT_STOP ends the run right after its case's FAIL "
          "line; a section name the file does not have is refused (status 2); unset, the file runs whole as before",
          out.returncode == 1 and "FAIL H3" in out.stdout and "H4" not in out.stdout and "H1" not in out.stdout
          and bad.returncode == 2 and "NO_SUCH_SECTION" in bad.stdout
          and whole.returncode == 0 and all(f"ok   {c}" in whole.stdout for c in ("H1", "H2", "H3", "H4")),
          (out.returncode, out.stdout[-200:], bad.returncode, bad.stdout[-100:], whole.stdout[-200:]))
    combo = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT / "warrant", combo / "warrant", ignore=shutil.ignore_patterns("__pycache__"))
    (combo / "tests").mkdir()
    shutil.copy2(ROOT / "tests" / "world.py", combo / "tests" / "world.py")
    (combo / "tests" / "fake_test.py").write_text(
        "import sys\nfrom world import check, run_sections\nSTATE = []\n\n\ndef a_cases():\n    STATE.append(1)\n"
        "    check(\"H1\", True)\n\n\ndef b_cases():\n    STATE.clear()\n    check(\"H2\", True)\n\n\ndef c_cases():\n"
        "    check(\"H3\", not STATE)\n\n\nif __name__ == \"__main__\":\n    sys.exit(run_sections([a_cases, b_cases, c_cases]))\n")
    (combo / "unused.py").write_text("UNUSED = 0\n")
    keep = (MU.COPY, MU.TMP, MU.jobs, MU.MUTANTS, MU.copy_tree)
    MU.COPY, MU.TMP = combo.parent / (combo.name + "-copy"), combo.parent / (combo.name + "-tmp")
    MU.jobs, MU.copy_tree = (lambda: 1), (lambda dest: shutil.copytree(combo, dest, dirs_exist_ok=True))
    MU.MUTANTS = [("PROBE", "unused.py", "UNUSED = 0", "UNUSED = 1", "tests/fake_test.py", ["H1", "H3"])]
    with contextlib.redirect_stdout(io.StringIO()) as said:
        rows = MU.run_mutants(["PROBE"]) if case_map else [{"outcome": "KILLED"}]
    real_run = MU.run
    MU.run = lambda test, cwd, tmp=MU.TMP, extra=None: (None, "ok   H2 printed before it hung\n") \
        if (extra or {}).get("WARRANT_SECTION") == "b_cases" else real_run(test, cwd, tmp, extra)
    MU.MUTANTS = [("PROBE2", "unused.py", "UNUSED = 0", "UNUSED = 1", "tests/fake_test.py", ["H2"])]
    with contextlib.redirect_stdout(io.StringIO()) as said2:
        rows2 = MU.run_mutants(["PROBE2"]) if case_map else [{"outcome": "KILLED"}]
    MU.run = real_run
    MU.COPY, MU.TMP, MU.jobs, MU.MUTANTS, MU.copy_tree = keep
    check("HM4 the sections a mutant runs together are run together unmutated first: a and c pass alone and fail together "
          "(b clears what a leaves), so no mutant of theirs is credited a kill, the whole run refused (BASELINE_RED; "
          "Codex on #391 at 52e05290, its F1)", rows is None and "BASELINE_RED" in said.getvalue(), (rows, said.getvalue()[-300:]))
    check("HM5 a section that runs past the timeout unmutated refuses the run as a red one does: the cases it printed "
          "before it hung credit no kill (the analysis session on #391)", rows2 is None and "TIMEOUT" in said2.getvalue(),
          (rows2, said2.getvalue()[-300:]))


def asked_cases():
    """What was asked of an actor (a version whose body names it in `opened.for`, minds Q1 81d731d3): graph.frontier's
    `asked`, graph.due and `roadmap due` (the review waker's queue), the agent's frontier (MCP)."""
    from warrant import graph as G
    from warrant import roadmap as RM
    from warrant_agent import api
    from warrant_agent.config import Config
    r = Repo()
    q = r.entity("alice", "goal@1", {"state": "open", "key": "Q1", "text": "why?", "opened": {"by": "alice", "for": "bob"}})
    mine = r.entity("bob", "goal@1", {"state": "open", "key": "Q2", "text": "me?", "opened": {"by": "bob", "for": "bob"}})
    odd = [r.entity("alice", "goal@1", {"state": "open", "key": f"Q{k}", "text": "?", "opened": {"for": f}})
           for k, f in ((3, ["bob"]), (4, {"actor": "bob"}), (5, ""))]
    rep = RP.Repo(r.root).report()
    prof = r.profile
    asked = lambda rep, actor: [x["version"] for x in G.frontier(rep, prof, actor).get("asked", [])]
    before_bob, before_carol = asked(rep, "bob"), asked(rep, "carol")
    due = [d for d in G.due(rep, prof, "bob", ("goal@1", "obligation@1")) if d.get("asked")]
    rdue = [d for d in RM.due(rep, prof, "bob") if d.get("asked")]
    cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(r.root), "operations": ["graph"]}}})
    mcp = api.call(cfg, "graph", {"workspace": "w", "op": "frontier", "actor": "bob"})
    via_mcp = [x["version"] for x in (mcp.get("ok", {}).get("data") or {}).get("asked", [])]
    check("FA1 a version whose body names an actor in `opened.for` is in that actor's frontier as `asked` (with no guard "
          "waiting on it), in no other's; graph.due and `roadmap due` mark it asked (the review waker's queue), "
          "and the agent's frontier through MCP has it",
          before_bob == [q] and before_carol == [] and [d["version"] for d in due] == [q] and [d["closure"] for d in rdue] == [q]
          and via_mcp == [q], (before_bob, before_carol, due, rdue, via_mcp))
    all_due = [d["version"] for d in G.due(rep, prof, "bob", ("goal@1", "obligation@1"))]
    check("FA2 a question an actor asks itself is not shown to it (nor due for it), and an `opened.for` that is no string "
          "naming an actor (a list, an object, empty) is shown to no one", mine not in before_bob and mine not in all_due
          and not set(odd) & set(before_bob), (before_bob, all_due, mine, odd))
    check("FA5 what is due holds the lineages of the schemas asked for and no other", G.due(rep, prof, "bob", ("obligation@1",)) == []
          and [d["version"] for d in G.due(rep, prof, "bob", ("goal@1",))] == [q], G.due(rep, prof, "bob", ("obligation@1",)))
    r.attest("bob", q, verdict="answered")
    after_attest = asked(RP.Repo(r.root).report(), "bob")
    r2 = Repo()
    q2 = r2.entity("alice", "goal@1", {"state": "open", "key": "Q1", "text": "why?", "opened": {"for": "bob"}})
    r2.put("bob", "challenge", {"target": q2, "statement": "the question rests on a wrong reading"}, refs=[q2])
    after_challenge = [x["version"] for x in G.frontier(RP.Repo(r2.root).report(), r2.profile, "bob").get("asked", [])]
    check("FA3 an attest or a challenge by the asked actor on the version takes it off its frontier (an answer is any "
          "verdict: no guard waits on it)", after_attest == [] and after_challenge == [], (after_attest, after_challenge))
    r3 = Repo()
    ask = lambda k, schema="goal@1", **b: r3.entity("alice", schema, dict({"state": "open", "key": k, "text": "replay it?",
                                                                       "opened": {"for": "bob"}}, **b))
    q3, q4, q5 = ask("Q1"), ask("Q2"), ask("Q3")
    o = r3.entity("alice", "obligation@1", {"state": "open", "statement": "replayed", "serves": []})
    done = r3.entity("alice", "obligation@1", {"state": "done", "statement": "replayed", "serves": [], "opened": {"for": "bob"}},
                     lineage=o)                            # waits for roadmap/acceptor (bob) to accept
    d3 = r3.attest("bob", q3, verdict="decline", reason="no tools here to replay it")
    r3.attest("bob", q4, verdict="decline", reason="  ")       # a blank reason names none
    r3.attest("bob", q5, verdict="answered")
    r3.attest("bob", done, verdict="decline", reason="outside my horizon")
    rep3 = RP.Repo(r3.root).report()
    f3 = G.frontier(rep3, r3.profile, "bob")
    dec = {x["version"]: (x["decline"], x["reason"]) for x in f3["declined"]}
    check("FA4 an asked actor may answer \"I cannot\": an attest of verdict decline takes the ask off its frontier as any "
          "answer does, and is listed apart under `declined` with its reason (None when it names none, a blank one included); another verdict "
          "is no decline; a decline counts for no guard: the closure it answers still waits",
          f3["asked"] == [] and dec.get(q3) == (d3, "no tools here to replay it") and dec.get(q4, ("", "x"))[1] is None
          and q5 not in dec and done in dec and rep3["versions"][done]["guard"] == "PENDING"
          and f3["attest"] == [] , (f3, rep3["versions"][done]["guard"]))


def across_checkout_cases():
    """One store (one rules@1 identity) cloned at two checkouts is two readings in across: the checkout decides STALE, so
    neither Home name chooses the reliance (Codex 1ae0f910 on ec6d1ebe's closure); clones at one tree still count once."""
    from warrant import across as AC
    from warrant import gate as GT
    from warrant import home as H
    r, L = drift_repo()
    r.put("alice", "schema", GT.RULES_SCHEMA)
    r.put("bob", "entity", dict(json.loads((r.dot / "v3.json").read_text()), state="in force"), GT.RULES)
    r.commit("rules genesis")
    z = Path(tempfile.mkdtemp()) / "z"
    git(r.root.parent, "clone", "-q", str(r.root), str(z))
    same = Path(tempfile.mkdtemp()) / "same"
    git(r.root.parent, "clone", "-q", str(r.root), str(same))
    (z / "lib" / "code.py").write_text("X = 2\n")
    git(z, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-am", "the mutated file changes in this clone")
    def rows(*places):
        doc = H.empty()
        for name, path in places:
            doc = H.add_repository(doc, str(path), name)
        out = AC.answer(AC.home_readings(doc), {"query": "rests", "target": L})
        return out, sorted((v.get("store"), v.get("reliance")) for n in out["nodes"] if n["id"] == L for v in n.get("in", []))
    two, got = rows(("a", r.root), ("z", z))
    once, got1 = rows(("a", r.root), ("same", same))
    check("RV6 one identity at two checkouts stays two readings, each with the reliance its own checkout gives (ELIGIBLE "
          "and STALE), while clones at one tree count once (read_as)",
          len(two["stores"]) == 2 and got == [("a", "ELIGIBLE"), ("z", D.STALE)]
          and len(once["stores"]) == 1 and once["stores"][0].get("read_as") == ["a", "same"], (got, got1, two["stores"]))


def serve_source_cases():
    """warrant serve's cache (warrant_agent/serve.py Space) is keyed by the commit each declared source's ref names as
    well as by the store's files: a source that advances is read again with no local file touched (Codex c6be9748)."""
    from warrant_agent import serve as SV
    r = Repo(git_init=True)
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "bob", "ref": "refs/heads/stores/bob", "actors": ["bob"]}]}))
    r.commit("the repository's store, a source declared")
    side = Repo()
    first = side.put("bob", "attest", {"target": o, "verdict": "seen"}, refs=[o])

    def publish(parent=None):                        # the source branch by Git's plumbing: no file of the checkout moves
        blob = subprocess.run(["git", "-C", str(r.root), "hash-object", "-w", "--stdin"], input=side.dot.joinpath("records.jsonl").read_bytes(),
                              capture_output=True, check=True).stdout.decode().strip()
        inner = subprocess.run(["git", "-C", str(r.root), "mktree"], input=f"100644 blob {blob}\trecords.jsonl\n".encode(),
                               capture_output=True, check=True).stdout.decode().strip()
        tree = subprocess.run(["git", "-C", str(r.root), "mktree"], input=f"040000 tree {inner}\t.warrant\n".encode(),
                              capture_output=True, check=True).stdout.decode().strip()
        c = git(r.root, "commit-tree", tree, *(["-p", parent] if parent else []), "-m", "bob's store")
        git(r.root, "update-ref", "refs/heads/stores/bob", c)
        return c
    tip = publish()
    space = SV.Space({"w": str(r.root)})
    before = set(space.report("w")["_recs"])
    second = side.put("bob", "attest", {"target": o, "verdict": "seen", "note": "again"}, refs=[o])
    publish(tip)
    after = set(space.report("w")["_recs"])
    check("SR7 warrant serve reads a source again once its ref advances, with no local store file changed; the first "
          "read had its first record only",
          first in before and second not in before and {first, second} <= after, (sorted(before), sorted(after)))
    from warrant import subscriptions as SUB
    (r.dot / "sources.json").unlink()
    r.attest("alice", r.put("bob", "schema", SUB.STORE_SCHEMA))
    space = SV.Space({"w": str(r.root)})
    unnamed = set(space.report("w")["_recs"])
    r.put("alice", "entity", {"state": "read", "where": ["refs/heads/stores/bob"], "name": "bob", "actors": ["bob"]}, SUB.SCHEMA)
    named = set(space.report("w")["_recs"])
    third = side.put("bob", "attest", {"target": o, "verdict": "seen", "note": "a third time"}, refs=[o])
    publish(tip)
    moved = set(space.report("w")["_recs"])
    check("SR7b so is a source only a signed store@1 names: its ref advancing is seen with no local file changed",
          first not in unnamed and {first, second} <= named and third not in named and third in moved, (len(unnamed), len(named), len(moved)))
    # a claim whose acceptance pins its files by a blob: the blob gone, back, and spoiled, with no record file touched
    r = checker_repo()
    o = claim(r, id="BL-1")
    r.commit("a claim")
    with contextlib.redirect_stdout(io.StringIO()):
        CL.replay(RP.Repo(r.root), CHECKER_KEY)
    r.commit("accepted, its files in a blob")
    blob = next((r.dot / "blobs").iterdir())
    held = blob.read_bytes()
    space, read = SV.Space({"w": str(r.root)}), []
    for act in (lambda: None, blob.unlink, lambda: blob.write_bytes(held), lambda: blob.write_bytes(held[:-1] + b" ")):
        act()
        reps = [x.report("w") for x in (space, SV.Space({"w": str(r.root)}))]
        read.append([x["_error"][:7] if "_error" in x else x["lineages"][o]["reliance"] for x in reps])
    check("SR7c so is a blob: an acceptance that pins its files by one is not relied on once the blob is gone, is again once "
          "it is back, and a spoiled blob refuses the store, with no record file changed; each as a fresh read says",
          read == [["ELIGIBLE"] * 2, [D.STALE] * 2, ["ELIGIBLE"] * 2, ["Refused"] * 2], read)
    # a writer's unfinished file renamed away, and a listed one deleted, between the listing and the look at each
    blob.write_bytes(held)
    going, real, asked = [r.dot / ".blob.unfinished", r.dot / ".records.unfinished", r.dot / "gone.json"], Path.stat, []
    for f in going:
        f.write_text("{}")

    def stat_late(self, **kw):
        if self in going:
            asked.append(self.name)
            self.unlink(missing_ok=True)
        return real(self, **kw)
    Path.stat = stat_late
    try:
        read = SV.Space({"w": str(r.root)}).report("w")
        read = read.get("_error") or read["lineages"][o]["reliance"]
    except OSError as e:
        read = repr(e)
    finally:
        Path.stat = real
    check("SR7d a reader does not fail while someone writes: an unfinished file is not looked at, and a listed one that is gone "
          "a moment later is read as gone (antigravity, on e5a739946f50)", read == "ELIGIBLE" and set(asked) == {"gone.json"}, (read, asked))


def sources_cases():
    """A store of an actor's own, read beside the repository's (warrant/sources.py): its records by the actors the
    declaration names count under the repository's receiver; records by anyone else there are left out and named; a
    ref the clone does not hold is named, never read as empty; with no declaration nothing changes."""
    from warrant import sources as SRC
    r = Repo(git_init=True)
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
    r.commit("the repository's store")
    side = Repo()                                    # the actor's own store: bob's acceptance, and a line by eve
    acc = side.put("bob", "attest", {"target": d, "verdict": "accept"}, refs=[d])
    noise = side.entity("eve", "obligation@1", {"state": "open", "statement": "not bob's", "serves": []})
    git(r.root, "checkout", "-q", "--orphan", "stores/bob")
    git(r.root, "rm", "-rq", "--cached", ".")
    (r.root / ".warrant").mkdir(exist_ok=True)
    keep = r.dot / "records.jsonl"
    mine = keep.read_bytes()
    keep.write_bytes(side.dot.joinpath("records.jsonl").read_bytes())
    git(r.root, "add", ".warrant/records.jsonl")
    git(r.root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "bob's store")
    git(r.root, "checkout", "-q", "-f", "master")
    keep.write_bytes(mine)
    before = RP.Repo(r.root).report()
    decl = {"warrant": "sources/1", "sources": [{"name": "bob", "ref": "refs/heads/stores/bob", "actors": ["bob"]}]}
    (r.dot / "sources.json").write_text(json.dumps(decl))
    after = RP.Repo(r.root).report()
    import importlib.util
    spec = importlib.util.spec_from_file_location("graph_tool", ROOT / "tools" / "graph.py")
    TG = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(TG)
    asked = {}
    for op in ("path", "why", "around"):
        try:
            asked[op] = TG.ask(RP.Repo(r.root), op, [acc])[2].get("target")
        except RP.Failed as e:
            asked[op] = e.code
    _, out = cli(r.root, "status", "--json")
    st = json.loads(out or "{}")
    (r.dot / "sources.json").write_text(json.dumps(dict(decl, sources=[dict(decl["sources"][0], ref="refs/heads/stores/nobody")])))
    _, out2 = cli(r.root, "status", "--json")
    gone = (json.loads(out2 or "{}").get("sources") or [{}])[0]
    (r.dot / "sources.json").write_text(json.dumps(decl))
    r.commit("the declaration")
    plain = Path(tempfile.mkdtemp()) / "shallow"             # what `git clone --depth 1` holds: one branch
    git(r.root, "clone", "-q", "--depth", "1", f"file://{r.root}", str(plain))
    told = {c: cli(plain, c, d)[1] for c in ("show", "envelope")}
    data = {c: json.loads(cli(plain, c, d, "--json")[1]) for c in ("show", "envelope")}
    data = {"show": data["show"]["envelope"].get("sources_not_read"), "envelope": data["envelope"].get("sources_not_read")}
    from warrant_agent import api as AG, config as CF
    cfg = CF.Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(plain), "operations": ["context", "graph"]}}})
    agent = [AG.call(cfg, "workspace", {"workspace": "w"})["ok"]["workspaces"][0], AG.call(cfg, "context", {"workspace": "w", "targets": [d]})["ok"],
             AG.call(cfg, "graph", {"workspace": "w", "op": "envelope", "target": d})["ok"]["data"]]
    bring = data["show"][0].split("`")[1].split() if data["show"] else ["git", "version"]
    stat = cli(plain, "status")[1]
    part = json.loads(cli(plain, "assess")[1])
    git(plain, *bring[1:])
    then = cli(plain, "show", d)[1]
    full = {c: json.loads(cli(r.root, c, *a)[1]) for c, a in (("show", (d, "--json")), ("assess", ()))}
    one = json.loads(cli(r.root, "assess", "--lineage", o)[1])
    check("SR14 `assess` reads a repository's store with its sources, as `show` and `status` do, and names them: a claim accepted in one "
          "is no PENDING there (a cold agent believed `assess` against `show`)",
          full["assess"]["lineages"][o]["reliance"] == full["show"]["lineage"]["reliance"] == "ELIGIBLE" and full["assess"]["lineages"][o]["state"] == "done"
          and full["assess"]["versions"][d]["accepted_by"] == ["bob"] and one["versions"][d]["accepted_by"] == ["bob"]
          and [x["name"] for x in full["assess"]["sources"]] == [x["name"] for x in one["sources"]] == ["bob"] and full["assess"]["canonical"] is True
          and part["sources"] == [dict(full["assess"]["sources"][0], commit=None, records=0, left_out=0)], (full["assess"]["sources"], part["sources"]))
    check("SR13 a clone without a source's branch says so beside its answer, in `show`, `envelope` and `status` and the agent's workspace, context and envelope, with the command "
          "that fetches it; once fetched the source is read and nothing is said (cold agents read such PENDING as the last word)",
          "PENDING" in told["show"] and all("answered without the records of a declared source" in x and data["show"][0] in x for x in told.values())
          and all(x["sources_not_read"] == data["show"] == data["envelope"] for x in agent) and [x.split(" (")[0] for x in data["show"]] == ["bob"] and " ".join(bring) in stat
          and "accepted by bob" in then and "answered without" not in then, (told, data, stat[-300:], then))
    check("SR1 a declared source's records by its actors count beside the repository's own: bob's acceptance there "
          "closes alice's obligation here, under this repository's receiver; with no declaration it does not",
          before["lineages"][o]["state"] == "open" and after["lineages"][o]["state"] == "done" and acc in after["_recs"], 
          (before["lineages"][o]["state"], after["lineages"][o]["state"]))
    check("SR8 tools/graph.py path, why and around take the full id of a record a declared source holds, as the report "
          "the query reads holds it (Codex 12f81d92)", asked == {"path": acc, "why": acc, "around": acc}, asked)
    check("SR2 a source cannot speak for another actor: eve's record there is left out, and status names how many",
          noise not in after["_recs"] and st.get("sources", [{}])[0].get("left_out", 0) >= 1
          and st.get("sources", [{}])[0].get("records") == 1, st.get("sources"))
    check("SR3 a ref this clone does not hold is named (commit null), never read as an empty store",
          gone.get("commit") is None and gone.get("name") == "bob", gone)
    bad = []
    for doc in ({"warrant": "sources/1", "sources": [{"name": "x", "ref": "HEAD", "actors": ["bob"]}]},
                {"warrant": "sources/1", "sources": [{"name": "x", "ref": "refs/heads/a/../b", "actors": ["bob"]}]},
                {"warrant": "sources/1", "sources": [{"name": "x", "ref": "refs/heads/a", "actors": []}]},
                {"warrant": "other", "sources": []}):
        try:
            SRC.declared(doc)
        except ValueError:
            bad.append(True)
    check("SR4 a malformed declaration is refused: a ref outside refs/heads and refs/warrant, a ref with .., no actors, "
          "another format", bad == [True] * 4, bad)

    # a plain clone holds the source branch only as origin's: it is read there
    c = r.root.parent / (r.root.name + "-clone")
    git(r.root.parent, "clone", "-q", str(r.root), str(c))
    (c / ".warrant" / "sources.json").write_text(json.dumps(decl))
    cl = SRC.with_sources(c, RP.Repo(c).store.snapshot(), decl)[1][0]
    check("SR5 a branch a plain clone holds only as refs/remotes/origin/... is read there: git clone alone reads the "
          "source", cl.get("commit") is not None and cl.get("records") == 1, cl)
    # a local branch left behind by `git fetch` hides nothing origin's holds; one with commits of its own is read itself
    local, tip = "refs/heads/stores/bob", git(c, "rev-parse", "refs/remotes/origin/stores/bob").strip()
    empty = git(c, "commit-tree", "-m", "older", git(c, "hash-object", "-w", "-t", "tree", os.devnull)).strip()
    newer = git(c, "commit-tree", "-m", "newer", "-p", empty, f"{tip}^{{tree}}").strip()
    read_at = []
    for here, there in ((empty, newer), (newer, empty), (empty, tip)):  # behind, ahead, unrelated
        git(c, "update-ref", local, here)
        git(c, "update-ref", "refs/remotes/origin/stores/bob", there)
        read_at.append(SRC.with_sources(c, RP.Repo(c).store.snapshot(), decl)[1][0].get("commit"))
    check("SR9 a local source branch that is an ancestor of origin's does not hide it: origin's is read; a branch ahead "
          "of origin's, or unrelated to it, is read itself", read_at == [newer, newer, empty], (read_at, empty, newer))

    # the actor files into its own store, its chain going on from the repository's: one chain, no fork
    (r.dot / "sources.json").write_text(json.dumps(decl))
    own = r.root.parent / (r.root.name + "-own")
    git(r.root, "worktree", "add", "-q", str(own), "stores/bob")
    first = RP.Repo(r.root).file("alice", KEYS["alice"], [R.record("attest", "alice", 0, {"target": d, "verdict": "accept"}, refs=[d])])
    try:
        moved = RP.Repo(r.root).file("alice", KEYS["alice"], [R.record("entity", "alice", 0, {"state": "open", "statement": "t",
                                                                                              "serves": []}, "obligation@1")],
                                     into=str(own / ".warrant"))
    except Exception as e:              # a refusal fails the case below, not the run
        moved = []
        print("SR6 refused:", e)
    git(own, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-am", "alice files here")
    decl2 = {"warrant": "sources/1", "sources": [dict(decl["sources"][0], actors=["bob", "alice"])]}
    (r.dot / "sources.json").write_text(json.dumps(decl2))
    rep2 = RP.Repo(r.root).report()
    prev = rep2["_recs"].get(moved[0], {}).get("prev") if moved else None
    mine_here = bool(moved) and moved[0] not in RP.Repo(r.root).store.snapshot().lines \
        and moved[0] in RP.Store(own / ".warrant").snapshot().lines
    check("SR6 filing into a source's store goes on with the actor's chain from the repository's (its prev is the "
          "head there), lands only in that store, and the union reads one chain, no fork",
          bool(first) and prev == first[0] and mine_here and not rep2.get("chain_forks"), (prev, first, rep2.get("chain_forks")))


def source_blobs_cases():
    """The blobs of a source are read by one git process, however many (453 took 3.5 s of `warrant status`, one each)."""
    from warrant import sources as SRC
    want, ran = {}, []
    real = subprocess.run
    for n in (1, 7):
        r = Repo(git_init=True)
        want[n] = {}
        for data in [b"", b"\n", b"a\nb", b"x blob 3\nabc\n", b"\0\xff\n\n", b"tail", b"{}"][:n]:
            want[n][r.store.put_blob(data)] = data
        commit = r.commit("blobs")
        calls = []
        with mock.patch.object(SRC.subprocess, "run", lambda a, **k: (calls.append(a), real(a, **k))[1]):
            got = SRC._blobs(r.root, commit)
        ran.append((got == want[n], sum("cat-file" in a for a in calls)))
    try:
        SRC._objects(r.root, ["ab" * 20])
        missing = "read"
    except Exception as e:                                  # any other end is the case's FAIL, not the run's crash
        missing = type(e).__name__
    check("SR15 a source's blobs are read by one git process, one blob or seven, each byte for byte (empty, newlines, a line that looks "
          "like git's own header), and an object the clone does not hold is refused", ran == [(True, 1), (True, 1)] and missing == "CalledProcessError", (ran, missing))


def misnamed_source_cases():
    """A blob in a source's tree whose bytes are not its name's: whoever pushes the source's ref writes the file, so it
    could stand for the store's own migration map and say which unsigned records count."""
    r = Repo(roles=dict(ROLES, migrator=["carol"]), git_init=True)
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
    m = r.store.put_blob(JCS.canon({"map": [["cd" * 32, ["11" * 32], []]]}))
    r.put("carol", "attest", {"target": m, "verdict": "migrated"}, R.MIGRATION, refs=[m])
    r.commit("the repository's store")
    i, line = R.line(R.record("attest", "bob", 6, {"target": d, "verdict": "accept"}, None, None, [d]), None)   # unsigned

    def source(blob):
        """The commit of a tree that holds bob's unsigned line and `blob` under the map's name, at stores/bob."""
        def oid(data):
            return subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=r.root, input=data, capture_output=True, check=True).stdout.decode().strip()

        def tree(rows):
            return subprocess.run(["git", "mktree"], cwd=r.root, input="\n".join(rows) + "\n", capture_output=True, text=True, check=True).stdout.strip()
        blobs = tree([f"100644 blob {oid(blob)}\t{m}"])
        dot = tree([f"100644 blob {oid(line)}\trecords.jsonl", f"040000 tree {blobs}\tblobs"])
        tip = git(r.root, "-c", "user.name=t", "-c", "user.email=t@t", "commit-tree", "-m", "s", tree([f"040000 tree {dot}\t.warrant"])).strip()
        git(r.root, "update-ref", "refs/heads/stores/bob", tip)

    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "bob", "ref": "refs/heads/stores/bob", "actors": ["bob"]}]}))
    got = {}
    for name, blob in (("the map's own bytes", (r.dot / "blobs" / m).read_bytes()), ("other bytes", JCS.canon({"map": [[i, ["22" * 32], []]]}))):
        source(blob)
        rep = RP.Repo(r.root).report()
        row = json.loads(cli(r.root, "status", "--json")[1] or "{}").get("sources", [{}])[0]
        got[name] = (rep["lineages"][o]["state"], row.get("records"), row.get("why"), DF.rewritten(r.root, "HEAD").get("sources"))
    why = f"it holds blobs not named by their hash: {m[:12]}"
    check("SR10 a source that holds a blob not named by its hash is not read and status says why, so its writer cannot put other bytes in "
          "place of the store's migration map and have an unsigned record count; with the map's own bytes it is read, and the line "
          "counts for nothing", got == {"the map's own bytes": ("open", 1, None, None), "other bytes": ("open", 0, why, ["bob"])}, got)


def status_brakes_cases():
    """`warrant status` shows the gate's brakes still open at HEAD (no network) and whether each can still be reverted
    exactly; a merge whose files changed again since cannot, and status says so instead of leaving the veto implied."""
    r = Repo(git_init=True)
    (r.root / "x.txt").write_text("one\n")
    r.commit("base")
    git(r.root, "checkout", "-q", "-b", "side")
    (r.root / "x.txt").write_text("two\n")
    r.commit("the change")
    git(r.root, "checkout", "-q", "master")
    until = int(time.time()) + 3600
    git(r.root, "merge", "-q", "--no-ff", "side", "-m", "Merge pull request #7", "-m", f"warrant-gate brake until {until}: #7 head version {'ab' * 32}")

    def st():
        with contextlib.chdir(r.root):
            return CLI.status(CLI._parser().parse_args(["status"]))["brakes"]
    first = st()
    (r.root / "x.txt").write_text("three\n")
    r.commit("changed again")
    second = st()
    check("ST1 status lists each brake still open at HEAD with its pull request and end, revertable while the gate's exact "
          "revert is possible, and why not once a later commit changed its files",
          [(b["pr"], b["until"], b["revertable"]) for b in first] == [(7, until, True)]
          and [(b["pr"], b["revertable"]) for b in second] == [(7, False)] and "x.txt" in second[0].get("why", ""), (first, second))


def writer_reads_back_cases():
    """What a writer files, every reader reads: a record that would make them all refuse the store (§8) is refused before it is
    written. The limits are lowered for the cases."""
    from warrant import sources as SRC
    from warrant import store as S
    keep, no = dict(S.LIMITS), "no reader would read the store"

    def tried(r, f):
        held = (r.dot / "records.jsonl").read_bytes()
        try:
            f()
            return "filed"
        except S.Refused as e:
            return str(e) if (r.dot / "records.jsonl").read_bytes() == held else "refused, and written"
        except Exception as e:               # a crash is no refusal
            return repr(e)

    def goal(r, n, *requires, of=None, actor="alice"):
        return r.entity(actor, "goal@1", {"state": "open", "key": "G1", "text": str(n)}, lineage=of,
                        guard={"quorum": 0, "roles": [], "match": {}, "requires": sorted(requires)})
    S.LIMITS.update(depth=4, requires=4)
    try:
        r = Repo()
        alone, links = goal(r, "alone"), []
        for n in range(4):
            links.append(goal(r, n, *links[-1:]))
        top = tried(r, lambda: goal(r, "over", links[-1]))
        under = tried(r, lambda: goal(r, "one more beneath them all", alone, of=links[0]))
        beside = tried(r, lambda: goal(r, "as deep as the deepest", links[-2]))
        check("WB1 a chain of requires past its limit is refused where it is written, at its top or beneath it, and one at the limit is filed",
              no in top and "5 deep" in top and no in under and "5 deep" in under and beside == "filed" and r.report()["canonical"], (top, under, beside))
        r = Repo()                           # a record may be required before it is filed: its id is known before
        awaited = R.record("entity", "bob", r.t + 9, {"state": "open", "key": "G1", "text": "awaited"}, "goal@1")
        links = [R.rid(awaited)]
        for n in range(4):
            links.append(goal(r, n, links[-1]))
        late = tried(r, lambda: r.store.append(awaited, KEYS["bob"], r.trust, profile=r.profile))
        check("WB6 so is the record a chain at its limit already waits for, which requires nothing itself", no in late and "5 deep" in late, late)
        r, cur = Repo(), None
        for n in range(5):
            cur = goal(r, n, of=cur)
        over = tried(r, lambda: goal(r, "over", of=cur))
        check("WB2 so is the version that makes a lineage longer than its limit", no in over and "5 links deep" in over
              and r.report()["canonical"], over)
        r = Repo()
        mine = goal(r, "mine")
        stray, out = dict(r.trust, keys=dict(r.trust["keys"], mallory=[KEYS["bob"].public])), [mine]
        for n in range(3):                   # by someone this receiver binds no key to
            rec = R.record("entity", "mallory", r.t + 1, {"state": "open", "key": "G1", "text": str(n)}, "goal@1",
                           guard={"quorum": 0, "roles": [], "match": {}, "requires": [out[-1]]})
            out.append(r.store.append(rec, KEYS["bob"], stray))
        r.known, first = None, goal(r, "root")
        said = tried(r, lambda: goal(r, "a version that requires", first, of=mine))
        check("WB3 the records of an actor this receiver does not trust keep nobody from writing", said == "filed", said)
        ask = lambda *req: {"quorum": 0, "roles": [], "match": {}, "requires": sorted(req)}               # noqa: E731
        make = lambda who, n, of=None, req=(): R.record("entity", who, r.t + 50, {"state": "open", "key": "G1", "text": n}, "goal@1", of, guard=ask(*req))  # noqa: E731
        r = Repo()
        cur = "ab" * 32                      # a lineage whose first version no store here holds: the reader counts the link to it too
        for n in range(4):
            cur = goal(r, n, of=cur)
        far = tried(r, lambda: goal(r, "over", of=cur))
        check("WB8 the link to an earlier version the store lacks counts, as the reader counts it", no in far and "5 links deep" in far, far)
        r = Repo()                           # a record that joins what already names it to what it names
        low = [goal(r, "a1")]
        low.append(goal(r, "a2", of=low[0]))
        bridge = make("bob", "the bridge", low[-1])
        up = goal(r, "b1", of=R.rid(bridge))
        for n in ("b2", "b3"):
            up = goal(r, n, of=up)
        long = tried(r, lambda: r.store.append(bridge, KEYS["bob"], r.trust, profile=r.profile))
        r, links = Repo(), []
        for n in range(4):
            links.append(goal(r, n, *links[-1:]))
        base = goal(r, "the root")
        r.known = None
        bridge = R.record("entity", "alice", r.t + 9, {"state": "open", "key": "G1", "text": "the bridge"}, "goal@1", base, guard=ask(),
                          prev=E.head(r.store.snapshot(), r.trust, "alice")["id"])
        above = R.record("entity", "alice", 5, {"state": "open", "key": "G1", "text": "above it"}, "goal@1", R.rid(bridge), guard=ask(links[-1]))
        r.store.add_lines([R.line(above, KEYS["alice"])[1]])
        r.known = None
        before = r.report()["canonical"]
        deep = tried(r, lambda: r.store.append(bridge, KEYS["alice"], r.trust, profile=r.profile))
        check("WB9 a record filed after those that name it is weighed with them: it joins two lineages into one too long, or puts a version that "
              "requires under a lineage others require", no in long and "5 links deep" in long and before and no in deep and "5 deep" in deep, (long, deep))
        r = Repo()
        mine, out = goal(r, "mine"), []
        for n in range(4):                   # lines with no signature, vouched for by nobody: a reader drops them
            out.append(R.line(make("alice", f"u{n}", None, [R.rid(json.loads(out[-1])["record"])] if out else [mine]), None)[1])
        r.store.add_lines(out)
        r.known = None
        said = tried(r, lambda: goal(r, "on top of them", R.rid(json.loads(out[-1])["record"])))
        check("WB10 unsigned lines that no migration vouches for keep nobody from writing", said == "filed" and r.report()["canonical"], said)
        r = Repo(roles=dict(ROLES, migrator=["carol"]))
        out, links = [], []                  # a chain at its limit, whose lines only a migration vouches for, its map a blob of the store beside
        for n in range(4):
            out.append(R.line(make("alice", f"m{n}", None, links[-1:]), None)[1])
            links.append(R.rid(json.loads(out[-1])["record"]))
        r.store.add_lines(out)
        held = r.store.put_blob(JCS.canon({"map": sorted([i, [], []] for i in links)}))
        r.known = None
        vouch = R.record("attest", "carol", r.t + 60, {"target": held, "verdict": "migrated"}, R.MIGRATION, refs=[held])
        r.store.append(vouch, KEYS["carol"], r.trust, profile=r.profile)
        away = Path(tempfile.mkdtemp()) / "source" / ".warrant"
        away.mkdir(parents=True)
        dest = Store(away)
        dest.write_lines([])
        said = []
        for n, req in ((links[-2], "at the limit"), (links[-1], "over")):
            was = dest.lines()
            try:
                RP.Repo(r.root).file("bob", KEYS["bob"], [make("bob", req, None, [n])], into=str(away))
                said.append(E.View(Snapshot([*r.store.lines(), *dest.lines()], r.store.snapshot().blobs, sort=True), r.trust, r.profile).recs != {})
            except (S.Refused, R.Invalid) as e:
                said.append((str(e), dest.lines() == was))
        check("WB13 a record filed into a source is weighed with what the blobs of the store beside it vouch for", len(E.View(r.store.snapshot(), r.trust, r.profile).recs) >= 4
              and said[0] is True and said[1][1] and no in said[1][0] and "5 deep" in said[1][0], said)
        r = Repo(git_init=True)
        links, both, own = [], [], r.store.lines()
        for n in range(4):
            links.append(goal(r, f"source {n}", *links[-1:], actor="bob"))
        git(r.root, "update-ref", "refs/heads/stores/bob", r.commit("the source"))
        r.store.write_lines(own)
        (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "bob", "ref": "refs/heads/stores/bob", "actors": ["bob"]}]}))
        r.known = None
        here = lambda name, dep, **into: RP.Repo(r.root).file("carol", KEYS["carol"], [make("carol", name, None, [dep])], **into)   # noqa: E731
        both.append(tried(r, lambda: here("at the limit", links[-2])))
        both.append(tried(r, lambda: here("over", links[-1])))
        away = Path(tempfile.mkdtemp()) / "other" / ".warrant"
        away.mkdir(parents=True)
        Store(away).write_lines([])
        for req in links[-2:]:               # and into the checkout of another source, by a repository that reads both
            try:
                here("elsewhere", req, into=str(away))
                both.append("filed")
            except (S.Refused, R.Invalid) as e:
                both.append(str(e) if len(Store(away).lines()) == 1 else "refused, and written")
        (r.dot / "sources.json").write_text("[1]")
        both.append(tried(r, lambda: r.store.append(make("alice", "beside sources nobody can read"), KEYS["alice"], r.trust, profile=r.profile,
                                                    joined=SRC.joined(r.root))))
        check("WB14 a record is weighed with the sources its readers read beside the store, filed here or into another source; sources no reader "
              "can read refuse it too", both[0] == both[2] == "filed" and all(no in both[n] and "5 deep" in both[n] for n in (1, 3)) and no in both[4], both)
        rng, off, told = random.Random(885), [], {"read": 0, "refused": 0}
        r = Repo()
        for world in range(60):              # the writer's question and the reader's answer, over stores nobody would write by hand
            plan = []
            for n in range(16):              # by one actor, so that each may succeed another; some unsigned, some by a key nobody binds
                ids = [R.rid(x) for x in plan]
                plan.append(R.record("entity", "bob", n, {"state": "open", "key": "G1", "text": f"{world}/{n}"}, "goal@1", rng.choice([None, None, None, *ids[-1:]] if world % 2 else ["ab" * 32, *ids[-1:] * 6, *ids[-4:]]),
                                     guard=ask(*rng.sample(ids, min(len(ids), rng.choice([0, 1, 2, 3]))))))
            made = [R.line(x, rng.choice([KEYS["bob"]] * 16 + [None, KEYS["eve"]]))[1] for x in plan]
            rng.shuffle(made)
            for n in range(1, len(made) + 1):
                snap = S.Snapshot([*r.store.lines(), *made[:n]], {}, sort=True)
                said = []
                for f in (E.View, E.readable):
                    try:
                        f(snap, r.trust, r.profile)
                        said.append("read")
                    except R.Invalid as e:
                        said.append(str(e))
                told["read" if said[0] == "read" else "refused"] += 1
                if said[0] != said[1]:
                    off.append((world, n, said))
        check("WB11 over 960 stores made at random, the writer's question has the reader's answer, word for word", not off and min(told.values()) > 40, (off[:3], told))
        calls = [f"{f.parent.name}/{f.name}: {f.read_text()[m.start():][:400].split(chr(10) + chr(10))[0]}" for d in ("warrant", "warrant_agent")
                 for f in sorted((ROOT / d).glob("*.py")) for m in re.finditer(r"\.(?:append|extend)\([^\n]*\bkey, (?:trust|\w+\[.trust.\]),", f.read_text())]
        silent = [x[:90] for x in calls if "profile=" not in x]
        check("WB12 every command that files a record gives the store the profile it reads it by", silent == [], silent)
        # the bridge, the commons and the receipts write a store of their own, which one actor fills and no source stands beside
        apart = [x for x in calls if "joined=" not in x and x.split("/")[1].split(".")[0] not in ("bridge", "commons", "receipt")]
        check("WB15 and what its readers read beside the store", len(calls) >= 7 and apart == [], apart)
        parse, S._parse = S._parse, lambda raw: (None, ("", raw), "a reader that differs from its writer", None) if b"differs" in raw else parse(raw)
        try:
            r.known = None
            odd = tried(r, lambda: goal(r, "differs"))
        finally:
            S._parse = parse
        check("WB5 a line the reader does not take for a record is not written, whatever made the two differ", "no reader would read the record back" in odd, odd)
        r.known = None
        S.LIMITS.update(keep, records=len(r.store.snapshot().lines))
        full = tried(r, lambda: goal(r, "one record too many"))
        check("WB4 so is a record beyond the number a store may hold", "beyond limits" in full, full)
    finally:
        S.LIMITS.update(keep)
def end_key_cases():
    """`warrant end` (warrant/ended.py): the list of what an ended key signed that still counts, and what every writer and reader does with it."""
    from warrant import intoto as I
    from warrant import claims as CL
    from warrant import ended as ENDED
    from warrant import repo as RP
    from warrant.store import Refused, Snapshot
    r = Repo(git_init=True)
    goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
    ids = [r.attest("bob", goal, n=n) for n in range(4)]
    old, new = KEYS["bob"].public, K.Key.from_seed_hex("0d" * 32)
    r.trust["keys"]["bob"] = sorted([old, new.public])
    r.write_config()
    beside = R.record("attest", "bob", r.t + 50, {"target": goal, "verdict": "accept", "beside": 1}, refs=[goal])    # chained to nothing: `except` names it by itself
    r.store.add_lines([R.line(beside, KEYS["bob"])[1]])
    shelf = r.dot / "archive" / "old"
    shelf.mkdir(parents=True)
    was = r.store.lines()
    line = {R.rid(json.loads(x)["record"]): x for x in was}
    (shelf / "records.jsonl").write_bytes(line[ids[0]])
    r.store.write_lines([x for i, x in line.items() if i != ids[0]])
    config = lambda: json.loads((r.dot / "v3.json").read_text())                                                # noqa: E731
    first = config()
    bad = [cli(r.root, "end", *x)[0] for x in ((KEYS["eve"].seed_hex(),), ("bob",), (old, "--except", goal), (old, "--except", "ab" * 32))]
    same = config() == first
    code, out = cli(r.root, "end", old, "--except", ids[2], "--except", R.rid(beside))
    said, doc = json.loads(out or "{}"), config()
    check("EN1 `warrant end KEY --except ID` leaves the key what it signed here and on the shelf, but the record named and what followed it in the chain, and touches nothing else in v3.json",
          code == 0 and said.get("counts") == 2 and set(said.get("left_out", [])) == {ids[2], ids[3], R.rid(beside)} and doc["trust"]["ended"] == {old: sorted(ids[:2])}
          and said["keys_left"] == {"bob": [new.public]} and dict(doc, trust={k: v for k, v in doc["trust"].items() if k != "ended"}) == first, (said, doc["trust"].get("ended")))
    check("EN2 a key the trust binds to nobody, and an exception the key did not sign, are refused, and nothing is written", bad == [2] * 4 and same, bad)
    code, out = cli(r.root, "end", old)
    check("EN3 ended again, a key gets nothing back; and what is taken is taken from what was left", code == 0 and config()["trust"]["ended"] == {old: sorted(ids[:2])}
          and cli(r.root, "end", old, "--except", ids[1])[0] == 0 and config()["trust"]["ended"] == {old: [ids[0]]}, out)
    r.trust = config()["trust"]
    held = r.store.lines()
    with mock.patch.object(CLI, "home", str):                                    # a seed under the test's own directory
        with mock.patch.object(CLI, "put", lambda a, *_x, **_y: CLI.signer(a) and "past the signer"):      # the command's own check, not the store's behind it
            code, said_by = cli(r.root, "attest", goal, "--actor", "bob", "--key", str(r.seed("bob")))
        fresh = r.home / "fresh.seed"
        fresh.write_text(new.seed_hex())
        code_new, _ = cli(r.root, "attest", goal, "--actor", "bob", "--key", str(fresh))
        r.store.write_lines(held)
    try:
        RP.Repo(r.root).file("bob", KEYS["bob"], [R.record("attest", "bob", r.t + 60, {"target": goal, "verdict": "accept"}, refs=[goal])])
        why = "filed"
    except (RP.Failed, Refused) as e:                          # Refused: the store's own check, had this one let the key through
        why = getattr(e, "code", None) or str(e)
    check("EN4 no writer files a record under an ended key: no reader would count it, and one under the key beside it is filed", (code, code_new) == (2, 0) and why == "SIGNER" and r.store.lines() == held, (code, said_by, why))
    env = I.native(json.loads(line[ids[0]])) if "dsse" in json.loads(line[ids[0]])["sig"] else None
    trust = r.trust
    say = lambda e, signers=(), t=trust: _refusal(I.verify_record, e, signers, t)                                  # noqa: E731
    dsse = {i: json.loads(R.line(json.loads(line[i])["record"], KEYS["bob"], "dsse")[1]) for i in ids}
    got = [say(I.native(dsse[ids[0]])), say(I.native(dsse[ids[1]])), say(I.native(dsse[ids[1]]), [old]), say(I.native(dsse[ids[1]]), [old], None)]
    check("EN5 the in-toto reader of records goes by it too", env is None and got == ["VERIFIED", "ENDED", "ENDED", "VERIFIED"], got)
    snap = Snapshot(was, {})
    boxes = {i: I.export(snap, [i], KEYS["carol"], dict(trust, ended={}), "s0fractal/warrant")[0] for i in ids[:2]}
    by = dict(trust, ended=dict(trust["ended"], **{KEYS["carol"].public: []}))
    got = [_refusal(I.verify, boxes[i], s, t) for i, s, t in ((ids[0], (), trust), (ids[1], (), trust), (ids[0], (), by), (ids[0], (KEYS["carol"].public,), None))]
    from warrant.keys import key_id as KID
    two = {i: [{"keyid": KID(k.public), "sig": base64.b64encode(bytes.fromhex(k.sign(I.pae(I.PAYLOAD_TYPE, R.statement(json.loads(line[i])["record"], i))))).decode()}
               for k in (KEYS["bob"], new)] for i in ids[:2]}
    rec = lambda i, sigs: say(dict(I.native(dsse[i]), signatures=sigs))                                         # noqa: E731
    waste = [{"keyid": "", "sig": "not base64!"}]
    dave = KEYS["dave"]
    wrapped = {i: [I.export(snap, [i], k, dict(trust, ended={}, keys=dict(trust["keys"], dave=[dave.public])), "s0fractal/warrant")[0] for k in (KEYS["carol"], dave)] for i in ids[:1]}
    box = dict(wrapped[ids[0]][0], signatures=[x["signatures"][0] for x in wrapped[ids[0]]])
    both_end = dict(trust, keys=dict(trust["keys"], dave=[dave.public]))
    ends = lambda **k: dict(both_end, ended=dict(trust["ended"], **{KEYS[a].public: x for a, x in k.items()}))    # noqa: E731
    seen = {"record, the ended key first": rec(ids[1], two[ids[1]]), "record, the ended key alone": rec(ids[1], two[ids[1]][:1]),
            "record, what follows is no signature": rec(ids[1], two[ids[1]][:1] + waste), "record, waste before": rec(ids[1], waste + two[ids[1]]),
            "wrapped, the first ended": _refusal(I.verify, box, (), ends(carol=[])), "wrapped, both ended, the second names it": _refusal(I.verify, box, (), ends(carol=[], dave=[ids[0]])),
            "wrapped, signers given": _refusal(I.verify, box, (KEYS["carol"].public, dave.public), ends(carol=[])), "wrapped, both ended": _refusal(I.verify, box, (), ends(carol=[], dave=[]))}
    check("EN15 an envelope of several signatures is refused as ENDED only when every key it verifies under is ended and does not name the record: a signature by the next "
          "key stands wherever it is, and what follows the first that verifies refuses nothing", seen == {
              "record, the ended key first": "VERIFIED", "record, the ended key alone": "ENDED", "record, what follows is no signature": "ENDED", "record, waste before": "ENVELOPE",
              "wrapped, the first ended": "VERIFIED", "wrapped, both ended, the second names it": "VERIFIED", "wrapped, signers given": "VERIFIED", "wrapped, both ended": "ENDED"}, seen)
    check("EN11 an acceptance the ended key signed and the trust does not name is not exported", _refusal(lambda: {"verdict": len(I.export(snap, [ids[0]], KEYS["carol"], trust, "s0fractal/warrant"))}) == 1
          and _refusal(lambda: {"verdict": len(I.export(snap, [ids[1]], KEYS["carol"], trust, "s0fractal/warrant"))}) not in (0, 1), None)
    check("EN6 and the reader of acceptances: by the key of the acceptance, and by the key of whoever wrapped it", got == ["VERIFIED", "ENDED", "ENDED", "VERIFIED"], got)
    r.store.write_lines([x for x in was if R.rid(json.loads(x)["record"]) != ids[0]] + [line[ids[0]]])
    (shelf / "records.jsonl").unlink()
    r.commit("all of it in one place")
    r.store.write_lines([x for i, x in line.items() if i not in ids[:2]])
    with contextlib.chdir(r.root):
        lost = [x["id"] for x in CLI.status(CLI._parser().parse_args(["status"]))["removed"]["records"]]
    check("EN9 the claims check finds no fault in a store for what an ended key signed", not [x for x in CL.store_problems(r.report()) if x[0] == "REJECTED"] and r.report()["rejected"], CL.store_problems(r.report()))
    many = Snapshot([R.line(R.record("attest", "bob", n, {"target": goal, "verdict": "accept"}, refs=[goal]), KEYS["bob"])[1] for n in range(1000)], {})
    plain = dict(first, trust=dict(first["trust"]))
    with_rules = Snapshot(many.raw + [R.line(R.record("entity", "alice", 1, {"state": "in force"}, "rules@1"), KEYS["alice"])[1]], {})
    unseen = lambda: mock.patch.object(ENDED.RV, "own_lines", return_value=set())        # noqa: E731 : a store made up here is not the one HEAD holds
    def size(snap):
        try:
            with unseen():
                return ENDED.end(r.root, snap, plain, old)[1]["counts"]
        except Refused as e:
            return str(e)[:8]
    check("EN10 a list the store's own rules record could not hold is refused, and one no such record has to hold is written", size(many) == 1000 and size(with_rules) == "TOO_LONG", (size(many), size(with_rules)))
    def body(n):
        """Whether the rules with `n` ids in the list are refused here, and whether a record can hold them."""
        some = Snapshot([*many.raw[:n], with_rules.raw[-1]] if with_rules.raw[-1] not in many.raw else many.raw, {})
        got = size(some)
        doc = dict(plain, trust=dict(plain["trust"], ended={old: sorted(ENDED.signed_by(some, plain["trust"], old))}), state="in force")
        try:
            R.record("entity", "alice", 1, doc, "rules@1")
        except R.Invalid:
            return got, False
        return got, True
    asked = {n: body(n) for n in range(150, 260)}
    check("EN16 the limit is that of the record that holds the rules, to the id: what is written can be filed, and what is refused could not be",
          all((got == n) is fits and (fits or got == "TOO_LONG") for n, (got, fits) in asked.items()) and len({fits for _, fits in asked.values()}) == 2, asked)
    s = Repo(git_init=True)
    goal2 = s.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
    own, ref = s.store.lines(), "refs/heads/stores/bob"
    there = [s.attest("bob", goal2, n=n) for n in range(3)]
    tip = s.commit("a source with three attests")
    s.store.write_lines(own)
    s.commit("the source alone holds them")
    git(s.root, "update-ref", ref, tip)
    def names(*who):
        (s.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "it", "actors": list(who), "ref": ref}]}))
    ended = lambda: json.loads((s.dot / "v3.json").read_text())["trust"].get("ended", {}).get(old)               # noqa: E731
    end = lambda *x: (cli(s.root, "end", old, *x)[0], ended())                                                    # noqa: E731
    names("bob")
    git(s.root, "update-ref", "-d", ref)
    blind = end()
    git(s.root, "update-ref", ref, tip)
    got = [blind, end()]
    git(s.root, "update-ref", "-d", ref)
    got.append(end())
    check("EN17 a source that may hold what the key signed and cannot be read stops the end, the first and a later one: nothing is written",
          got == [(2, None), (0, sorted(there)), (2, sorted(there))], got)
    names("carol")
    got = [end(), end("--except", there[1])]
    all_named = end(*(x for i in there[1:] for x in ("--except", i)))
    named_all = end(*(x for i in there for x in ("--except", i)))
    check("EN18 a source of other actors stops nothing; an id whose record is not here stays in the list, and an exception is taken only where what it takes away can be told",
          got == [(0, sorted(there)), (2, sorted(there))] and all_named == (2, sorted(there)) and named_all == (0, []), (got, all_named, named_all))
    s = Repo(git_init=True)
    goal2 = s.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
    s.trust["keys"]["bob"] = sorted([old, new.public])
    s.write_config()
    s.store.add_lines(with_rules.raw)
    mine_ids = [R.rid(json.loads(x)["record"]) for x in many.raw]
    seeds = {n: s.home / f"{n}.again" for n in ("new", "old", "eve")}
    for n, k in (("new", new), ("old", KEYS["bob"]), ("eve", KEYS["eve"])):
        seeds[n].write_text(k.seed_hex())
    was_file, was_lines = (s.dot / "v3.json").read_text(), s.store.lines()
    with mock.patch.object(CLI, "home", str):
        bad = [cli(s.root, "end", old, *x)[0] for x in ((), ("--sign-again", str(seeds["old"])), ("--sign-again", str(seeds["eve"])))]
    untouched = (s.dot / "v3.json").read_text() == was_file and s.store.lines() == was_lines
    with mock.patch.object(CLI, "home", str):
        code, out = cli(s.root, "end", old, "--except", mine_ids[7], "--sign-again", str(seeds["new"]))
    said, rep = json.loads(out or "{}"), RP.Repo(s.root).report()
    check("EN12 a key of more records than a list can hold ends once another key of its actor signed them again: they count, the excepted one is not signed and does not, "
          "nothing was taken from the store", code == 0 and (said.get("counts"), said.get("signed_again"), said.get("left_out")) == (999, 999, [mine_ids[7]])
          and json.loads((s.dot / "v3.json").read_text())["trust"]["ended"] == {old: []} and set(was_lines) < set(s.store.lines()) and len(s.store.lines()) == len(was_lines) + 999
          and sorted(set(rep["rejected"]) & set(mine_ids)) == [mine_ids[7]] and goal2, (code, out[:300], said.get("counts"), list(rep["rejected"].items())[:3]))
    short = []
    for k in (KEYS["bob"], KEYS["eve"]):                                            # where the list would fit, and the key alone is the reason
        try:
            with unseen():
                short.append(ENDED.end(r.root, r.store.snapshot(), plain, old, (), k)[1]["counts"])
        except Refused as e:
            short.append(str(e)[:21])
    check("EN13 the key that ends, and a key of someone else, sign nothing again, and a list too long is still refused without one: nothing is written",
          bad == [2] * 3 and untouched and short == ["the key to sign again"] * 2, (bad, short))
    with unseen():
        doc3, said3, more = ENDED.end(r.root, Snapshot(r.store.lines() + many.raw, {}), dict(first, trust=dict(first["trust"])), old, (), new)
    check("EN14 what a source or the shelf holds is not this store's to sign again: the list names it", said3["signed_again"] == len(more)
          and {R.rid(json.loads(x)["record"]) for x in more} == set(r.store.snapshot().lines) & set(ENDED.signed_by(r.store.snapshot(), first["trust"], old))
          and set(mine_ids) <= set(doc3["trust"]["ended"][old]), said3["signed_again"])
    check("EN8 a record that went is a loss only when its signature counts: one of an ended key that the trust names, and none it does not", lost == [ids[0]], lost)
    from warrant_agent import overlay as OV
    mine = {"warrant": "trust/3", "keys": {"alice": [KEYS["alice"].public]}}
    theirs = {"a": trust, "b": dict(trust, ended={old: sorted(ids[:2])}), "c": {k: v for k, v in trust.items() if k != "ended"}}
    joined, _, _ = OV.receiver(mine, {"roles": {}}, theirs)
    own = OV.receiver(dict(mine, keys=dict(mine["keys"], bob=[old])), {"roles": {}}, theirs)[0]
    check("EN7 a reader that takes a key from stores that ended it takes the end with it, by what all of them still count; its own binding is its own word",
          joined.get("ended") == {old: [ids[0]]} and "ended" not in own, (joined.get("ended"), own.get("ended")))


def ended_mid_chain_cases():
    """Codex on #898: a key that ends while its actor went on with another, and what a log was shown before and is asked about after."""
    from warrant.store import LIMITS, Refused
    from warrant_agent import tlog as SHOW
    old, new = KEYS["bob"], K.Key.from_seed_hex("0d" * 32)
    config = lambda r: json.loads((r.dot / "v3.json").read_text())                               # noqa: E731

    def two_keys():
        r = Repo(git_init=True)
        r.trust["keys"]["bob"] = sorted([old.public, new.public])
        r.write_config()
        (r.home / "next.seed").write_text(new.seed_hex())
        (r.root / "logs.json").write_text(json.dumps({"warrant": "logs/1", "logs": {LOG: LOG_KEY.public}}))
        return r, r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})

    got = []
    for shelve in (False, True):
        r, goal = two_keys()
        ids = [r.attest("bob", goal), r.attest("bob", goal)]
        r.t += 1
        ids.append(r.append(R.record("attest", "bob", r.t, {"target": goal, "verdict": "accept"}, refs=[goal]), new))
        ids.append(r.attest("bob", goal))
        if shelve:                                       # the link between them lies on the shelf
            link = [x for x in r.store.lines() if R.rid(json.loads(x)["record"]) == ids[2]]
            (r.dot / "archive" / "a").mkdir(parents=True)
            (r.dot / "archive" / "a" / "records.jsonl").write_bytes(b"".join(link))
            r.store.write_lines([x for x in r.store.lines() if x not in link])
        code, out = cli(r.root, "end", old.public, "--except", ids[1])
        got.append((code, config(r)["trust"].get("ended") == {old.public: [ids[0]]}, json.loads(out or "{}").get("left_out") == sorted([ids[1], ids[3]])))
    check("EN19 --except takes what followed in the actor's chain, also past a link its other key signed, in the store or on the shelf", got == [(0, True, True)] * 2, got)

    r, goal = two_keys()
    i = r.attest("bob", goal)
    files = lambda: [(r.dot / n).read_bytes() for n in ("records.jsonl", "v3.json")]             # noqa: E731
    before = files()
    with mock.patch.object(CLI, "home", str), mock.patch.dict(LIMITS, bytes=len(before[0])):
        code, _ = cli(r.root, "end", old.public, "--sign-again", str(r.home / "next.seed"))
        try:
            whole = r.store.snapshot().canonical
        except Refused:
            whole = False
    check("EN20 signing again what would make the store too large for its reader is refused before anything is written", code == 2 and files() == before and whole, code)

    entry = logged([entry_of(TL.digest(r.store.snapshot().lines[i][0]["record"]))], 0)
    args = ["--root", str(r.root), "show", i, "--log", "http://localhost", "--name", LOG, "--logs", "logs.json", "--out", "proofs"]
    held, said = [], []

    def ask():
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = SHOW.main(args)
        said.append((code, [x["index"] for x in json.loads(out.getvalue())["shown"]]))
        held.append(json.loads(cli(r.root, "status", "--shown", "proofs", "--logs", "logs.json", "--json")[1])["shown"]["held"])
    with contextlib.chdir(r.root), mock.patch.object(SHOW, "show", return_value=(entry, {"index": 0})) as log, mock.patch.object(CLI, "home", str):
        ask()
        ended = cli(r.root, "end", old.public, "--sign-again", str(r.home / "next.seed"))[0]
        ask()
        ask()
    check("LG14 a record signed again after a log took it is shown by its new line with the answer the file has: the log is not asked twice, nor the line written twice",
          ended == 0 and said == [(0, [0]), (0, [0]), (0, [])] and held == [1, 1, 1] and log.call_count == 1
          and len((r.root / "proofs").read_bytes().splitlines()) == 2, (ended, said, held, log.call_count))

    r, goal = two_keys()
    i = r.attest("bob", goal)
    r.commit("accepted")
    raw = next(x for x in r.store.lines() if R.rid(json.loads(x)["record"]) == i)
    (r.dot / "archive" / "a").mkdir(parents=True)
    (r.dot / "archive" / "a" / "records.jsonl").write_bytes(raw)
    r.store.write_lines([x for x in r.store.lines() if x != raw])
    r.commit("shelved")
    (r.root / "proofs").write_bytes(TL.row(logged([entry_of(TL.digest(json.loads(raw)["record"]))], 0), raw))
    shown = lambda *x: {k: json.loads(cli(r.root, "status", "--shown", "proofs", "--logs", "logs.json", "--json", *x)[1])["shown"][k] for k in ("archived", "lost")}  # noqa: E731
    got = [shown(), shown("--as-of", str(r.t + 100))]
    (r.dot / "archive").rename(r.home / "off")           # HEAD's archive counts, whatever lies in the working tree
    got.append(shown("--as-of", str(r.t + 100)))
    (r.home / "off").rename(r.dot / "archive")
    shutil.rmtree(r.root / ".git")
    got.append(shown())                                  # no checkout: the shelf as it lies
    shutil.rmtree(r.dot / "archive")
    gone = [x["id"] for x in shown()["lost"]]
    check("LG15 an acceptance on the store's own shelf is no loss, with a cutoff or outside Git either; off the shelf it is",
          got == [{"archived": 1, "lost": []}] * 4 and gone == [i], (got, gone))


    def part(*more, sparse=False, broken=False):
        """The store lies in a folder of its checkout; one acceptance on its own shelf, one on the shelf of a source. (archived, lost)"""
        r, goal = two_keys()
        i, j = r.attest("bob", goal), r.attest("carol", goal)
        line = {R.rid(json.loads(x)["record"]): x for x in r.store.lines()}
        r.commit("both")
        git(r.root, "checkout", "-qb", "stores/carol")
        (r.dot / "archive" / "c").mkdir(parents=True)
        (r.dot / "archive" / "c" / "records.jsonl").write_bytes(line[j])
        r.store.write_lines([])
        r.commit("carol's shelf")
        git(r.root, "checkout", "-q", "master")
        r.store.write_lines([x for k, x in line.items() if k not in (i, j)])
        (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "c", "ref": "refs/heads/stores/carol", "actors": ["carol"]}]}))
        home = r.root / "part"
        home.mkdir()
        shutil.move(r.dot, home / ".warrant")
        shelf = home / ".warrant" / "archive" / "old" / "records.jsonl"
        shelf.parent.mkdir(parents=True)
        shelf.write_bytes(line[i])
        shutil.copy(r.root / "logs.json", home / "logs.json")
        (home / "proofs").write_bytes(b"".join(TL.row(logged([entry_of(TL.digest(json.loads(line[k])["record"]))], 0), line[k]) for k in (i, j)))
        r.commit("a store in a folder")
        if sparse:
            git(r.root, "sparse-checkout", "set", "--no-cone", "/*", "!/part/.warrant/archive/")
            assert not shelf.exists()
        if broken:
            blob = git(r.root, "rev-parse", "HEAD:part/.warrant/archive/old/records.jsonl")
            (r.root / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        got = json.loads(cli(home, "status", "--shown", "proofs", "--logs", "logs.json", "--json", *more)[1])["shown"]
        return "unread" if "unread" in got else (got["archived"], [{i: "own", j: "source"}[x["id"]] for x in got["lost"]])
    got = [part(), part("--as-of", "9999999999"), part(sparse=True), part(sparse=True, broken=True)]
    check("LG16 what the archives of a store in a folder of its checkout hold is no loss, its own where the checkout leaves the file out and a source's",
          got == [(1, [])] * 3 + ["unread"], got)


def ended_source_shelf_cases():
    """Codex on #898: the chain of an ended key runs through what a source's own archive holds."""
    from warrant import ended as ENDED

    def ends(shelve=(), drop=(), but=1):
        """Bob's six attests lie in a source, those of `shelve` in its archive and those of `drop` nowhere; his key ends but for `but` and what followed."""
        r = Repo(git_init=True)
        goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
        own = r.store.lines()
        ids = [r.attest("bob", goal, n=n) for n in range(6)]
        line = {R.rid(json.loads(x)["record"]): x for x in r.store.lines()}
        eve = R.line(R.record("attest", "alice", r.t, {"target": goal, "verdict": "accept", "n": 9}, refs=[goal]), KEYS["alice"])[1]       # a copy no source of bob's speaks for
        (r.dot / "archive" / "a").mkdir(parents=True)
        (r.dot / "archive" / "a" / "records.jsonl").write_bytes(b"".join([line[ids[n]] for n in shelve] + [eve]))
        r.store.write_lines([x for i, x in line.items() if i not in {ids[n] for n in (*shelve, *drop)}])
        git(r.root, "update-ref", "refs/heads/stores/bob", r.commit("bob's store"))
        shutil.rmtree(r.dot / "archive")
        r.store.write_lines(own)
        r.commit("and out of this one")
        (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "bob", "actors": ["bob"], "ref": "refs/heads/stores/bob"}]}))
        code, out = cli(r.root, "end", KEYS["bob"].public, "--except", ids[but])
        said, at = json.loads(out or "{}"), {i: n for n, i in enumerate(ids)}
        counts = json.loads((r.dot / "v3.json").read_text())["trust"].get("ended", {}).get(KEYS["bob"].public)
        return code, counts and sorted(at.get(i, i) for i in counts), sorted(at.get(i, i) for i in said.get("after_a_gap", ["none"]))
    got = [ends(), ends(shelve=(2,)), ends(shelve=(0, 2)), ends(shelve=(0, 1, 2))]
    check("EN21 --except follows the chain through a link that a source moved to its archive, and what the key signed there counts on", got == [(0, [0], [])] * 4, got)
    r = Repo(git_init=True)
    goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
    own = r.store.lines()
    mine = r.attest("bob", goal)
    line = next(x for x in r.store.lines() if R.rid(json.loads(x)["record"]) == mine)
    (r.dot / "archive" / "a").mkdir(parents=True)
    (r.dot / "archive" / "a" / "records.jsonl").write_bytes(line)
    r.store.write_lines(own)
    tip = r.commit("the archive of a source that speaks for carol holds a copy of bob's")
    shutil.rmtree(r.dot / "archive")
    r.commit("and out of this one")
    doc = json.loads((r.dot / "v3.json").read_text())
    counts = {w: ENDED.end(r.root, r.store.snapshot(), doc, KEYS["bob"].public, (), None, [(tip, {w})])[1]["counts"] for w in ("carol", "bob")}
    check("EN24 what a source's archive holds of an actor it does not speak for counts for nobody", counts == {"carol": 0, "bob": 1}, counts)
    got = ends(drop=(2,))
    check("EN22 a chain with a link that is nowhere here is not followed past it, and the answer names where it goes on", got == (0, [0, 3, 4, 5], [3]), got)
    r = Repo(git_init=True)
    r.attest("bob", r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"}))
    tip = r.commit("a store")
    lost = r.store.snapshot()
    try:
        ENDED.end(r.root, lost, json.loads((r.dot / "v3.json").read_text()), KEYS["bob"].public, (), None, [(tip, {"bob"}), ("0" * 40, {"bob"})])
        why = "ended"
    except Exception as e:                               # NOSONAR S112: a crash is what the case is about
        why = str(e)[:30] if isinstance(e, CLI.Refused) else type(e).__name__
    check("EN23 a source whose archive cannot be read stops the end", why == "cannot read a source's archive", why)


def ended_worlds_cases():
    """`warrant end` over stores made at random, held against who knows where each record was put: in the store, in a source, in the archive of either,
    or nowhere. A chain may fork and go on, by the ended key or by the actor's other one."""
    old, new, off, told = KEYS["bob"], K.Key.from_seed_hex("0d" * 32), [], set()
    for world in range(24):
        rng, r = random.Random(world), Repo(git_init=True)
        r.trust["keys"]["bob"] = sorted([old.public, new.public])
        r.write_config()
        goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
        base, made, lies = r.store.lines(), [], {}
        for n in range(rng.randint(4, 9)):
            prev = made and rng.choice([made[-1][0]] * 3 + [rng.choice([*(m[0] for m in made), None])]) or None
            key = rng.choice([old, old, new])
            i, line = R.line(dict(R.record("attest", "bob", r.t + n, {"target": goal, "verdict": "accept", "n": n}, refs=[goal]), prev=prev), key)
            made.append((i, prev, key is old, line))
            lies[i] = rng.choice(["store", "store", "source", "source", "shelf", "source's shelf", "nowhere"])
        put = lambda where, made=made, lies=lies: [m[3] for m in made if lies[m[0]] == where]              # noqa: E731
        shelf = r.dot / "archive" / "a"
        shelf.mkdir(parents=True)
        for own, records, archive in ((False, "source", "source's shelf"), (True, "store", "shelf")):
            (shelf / "records.jsonl").write_bytes(b"".join(put(archive)))
            r.store.write_lines(base + put(records))
            tip = r.commit("this store" if own else "the source")
            if not own:
                git(r.root, "update-ref", "refs/heads/stores/bob", tip)
        (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "bob", "actors": ["bob"], "ref": "refs/heads/stores/bob"}]}))
        held = [m for m in made if lies[m[0]] != "nowhere"]
        signed = [m[0] for m in held if m[2]]
        but = rng.sample(signed, min(len(signed), rng.choice([0, 1, 1, 2])))
        out, ids = set(but), {m[0] for m in held}
        for i, prev, _, _ in held:                              # as they were made: a link stands before what names it
            out |= {i} if prev in out else set()
        want = sorted(set(signed) - out)
        after = {None: False}                                    # whether the way back meets a record that is nowhere before one that counts
        for i, prev, _, _ in held:
            after[i] = prev is not None and (prev not in ids or prev not in want and after[prev])
        gap = sorted(i for i in want if after[i])
        code, said = cli(r.root, "end", old.public, *(x for i in but for x in ("--except", i)))
        got = json.loads((r.dot / "v3.json").read_text())["trust"].get("ended", {}).get(old.public)
        told |= {"excepted" if out else "whole", "followed" if len(out) > len(but) else "alone", "gap" if gap else "no gap"}
        if (code, got, json.loads(said or "{}").get("after_a_gap")) != (0, want, gap):
            off.append((world, code, got, want, gap))
    check("EN28 over stores made at random, the list `warrant end` writes is what the key signed and did not follow what --except names, wherever each record lies",
          not off and len(told) == 6, (off[:2], told))


def damaged_files_cases():
    """A file of the store's own that holds something else than it should (cut, nested too deep, a part gone, a value of another kind) is
    refused by name in every command that reads it: never a trace of the accident it causes inside."""
    r = Repo(git_init=True)
    r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
    whole = json.loads((r.dot / "v3.json").read_text())
    less = lambda k: {x: v for x, v in whole.items() if x != k}
    nameless = json.dumps(less("repository")).encode()
    rules = [nameless, b"", b"{", b"\xff", b"[" * 200_000, b"[]", b"null", *(json.dumps(x).encode() for x in (
        less("trust"), less("profile"), dict(whole, trust=[]), dict(whole, profile="x"), dict(whole, trust={"keys": None}),
        dict(whole, profile=dict(whole["profile"], roles={"\ud800": ["alice"]})), dict(whole, extra=1.5)))]
    sources = [b"{", b"[" * 200_000, b'{"warrant": "sources/1", "sources": 1}', b'{"warrant": "sources/1", "sources": [{}]}', b"[1]"]
    off = []
    for name, damaged in (("v3.json", rules), ("sources.json", sources)):
        for raw in damaged:
            (r.dot / name).write_bytes(raw)
            for command in (("status",), ("roadmap", "view"), ("roadmap", "check"), ("unread",), ("review", "view")):
                if command == ("status",) and raw == nameless:
                    continue                    # the core reads a store under its rules whatever the repository is called
                try:
                    code, _ = cli(r.root, *command)
                except Exception as e:          # noqa: BLE001  (any: what must not leave a command)
                    code = type(e).__name__
                if code != 2 or not cli.err.startswith("REFUSED "):
                    off.append((name, raw[:60], command, code))
        (r.dot / "v3.json").write_text(json.dumps(whole))
    (r.dot / "sources.json").unlink()
    (r.root / "claims.json").write_bytes(b"{")
    try:
        code, _ = cli(r.root, "claims", "file", "--from", "claims.json", "--actor", "alice", "--key", str(r.seed("alice")))
    except ValueError as e:
        code = type(e).__name__
    if code != 2 or "INPUT" not in cli.err:
        off.append(("claims.json", code, cli.err))
    check("DF1 a damaged v3.json or sources.json is refused by name, status 2, in each command that reads it", off == [], off[:4])


def ended_meanwhile_cases():
    """The end of a key is written over what it was made from, or not at all (Codex on #898)."""
    from warrant import ended as ENDED, sources as SRC
    from warrant.store import Refused
    bob, carol, spare = KEYS["bob"], KEYS["carol"], K.Key.from_seed_hex("0d" * 32)

    def meanwhile(what, *more):
        """Bob's key is ended while `what(r, goal)` happens after the answer is made and before it is written; then once more, in peace."""
        r = Repo()
        r.trust["keys"]["bob"] = sorted([bob.public, spare.public])
        r.write_config()
        goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
        r.attest("bob", goal)
        r.attest("carol", goal)
        (r.root / "spare.seed").write_text(spare.seed_hex())
        real, said = ENDED.end, []

        def slow(*a, **k):
            out = real(*a, **k)
            if not said:                                 # once, before the lock is taken
                with mock.patch.object(ENDED, "end", real):
                    what(r, goal)
                said.extend(((r.dot / "v3.json").read_bytes(), r.store.lines()))
            return out
        with mock.patch.object(ENDED, "end", slow):
            code = cli(r.root, "end", bob.public, *more)[0]
        kept = [(r.dot / "v3.json").read_bytes(), r.store.lines()] == said
        again = cli(r.root, "end", bob.public, *more)[0]
        ended = json.loads((r.dot / "v3.json").read_text())["trust"]["ended"]
        mine = {R.rid(e["record"]) for e in map(json.loads, r.store.lines()) if e["record"]["actor"] == "bob"}
        return code, kept, again, sorted(ended) == sorted({bob.public} | ({carol.public} if what is other else set())), \
            set(ended[bob.public]) == (set() if more else mine)

    def other(r, goal):
        assert cli(r.root, "end", carol.public)[0] == 0

    def filed(r, goal):
        r.attest("bob", goal, verdict="again")

    def edited(r, goal):
        doc = json.loads((r.dot / "v3.json").read_text())
        doc["trust"]["keys"]["erin"] = [K.Key.from_seed_hex("0e" * 32).public]
        (r.dot / "v3.json").write_text(json.dumps(doc))
    signed = ("--sign-again", "spare.seed")
    got = {(what.__name__, *more): meanwhile(what, *more) for what in (other, filed, edited) for more in ((), signed)}
    check("EN39 the end of a key made while another key ended, the key signed or the rules were edited writes nothing, and made again it keeps them all",
          set(got.values()) == {(2, True, 0, True, True)}, got)
    check("EN40 and in peace it is written at once", meanwhile(lambda r, goal: None)[:1] == (0,))
    r = Repo()
    goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
    old, was = json.loads(json.dumps(r.trust)), r.store.lines()
    assert cli(r.root, "end", bob.public)[0] == 0
    try:
        got = r.store.append(R.record("attest", "bob", r.t + 1, {"target": goal, "verdict": "accept"}, refs=[goal]), bob, old)
    except Refused as e:
        got = str(e)
    check("EN41 a writer that read the rules before the key ended files nothing under it", got.startswith("KEY_ENDED") and r.store.lines() == was, got)

    def beside(what, when):
        """Bob accepts in a source and in its archive. While his key is ended, `what` changes beside the store, before the first reading of the sources'
        names ends (`early`) or after the answer is made: (what the command says, whether v3.json is as it was, then again: its code, whether all count)."""
        r = Repo(git_init=True)
        goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
        r.commit("goal")
        git(r.root, "checkout", "-qb", "stores/bob")
        ids = [r.attest("bob", goal)]
        r.commit("accepted")
        if what == "branch":
            old = git(r.root, "rev-parse", "HEAD")
            ids.append(r.attest("bob", goal, verdict="again"))
            r.commit("and again")
            new = git(r.root, "rev-parse", "HEAD")
        git(r.root, "checkout", "-q", "master")
        src = r.dot / "sources.json"
        src.write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "bob", "actors": ["bob"], "ref": "refs/heads/stores/bob"}]}))
        r.commit("a source")
        if what == "branch":
            git(r.root, "update-ref", "refs/heads/stores/bob", old)
        elif what == "names":
            src.unlink()
        else:
            shelf = r.dot / "archive" / "old"
            line = R.line(R.record("attest", "bob", r.t + 1, {"target": goal, "verdict": "shelved"}, refs=[goal]), bob)
            ids.append(line[0])
        was, done = (r.dot / "v3.json").read_bytes(), []

        def change():
            if done:
                return
            done.append(1)
            if what == "branch":
                git(r.root, "update-ref", "refs/heads/stores/bob", new)
            elif what == "names":
                git(r.root, "restore", "--", ".warrant/sources.json")
            else:
                shelf.mkdir(parents=True)
                (shelf / "records.jsonl").write_bytes(line[1])
        whose, name = (SRC, "config_doc") if when == "early" else (ENDED, "end")
        real = getattr(whose, name)

        def slow(*a, **k):
            out = real(*a, **k)
            change()
            return out
        with mock.patch.object(whose, name, slow):
            code = cli(r.root, "end", bob.public)[0]
        same = (r.dot / "v3.json").read_bytes() == was
        again = cli(r.root, "end", bob.public)[0]
        return code, same, again, set(json.loads((r.dot / "v3.json").read_text())["trust"]["ended"][bob.public]) == set(ids)
    got = {(w, when): beside(w, when) for w, when in (("names", "early"), ("branch", "early"), ("branch", "late"), ("archive", "early"), ("archive", "late"))}
    check("EN42 so it is when a source's name comes back, its branch moves or an archive arrives meanwhile: refused with nothing written, or ended with all of it, and made again it keeps all",
          all(x[2:] == (0, True) and (x[0] == 0 or x[:2] == (2, True)) for x in got.values())
          and all(got[k][0] == 2 for k in (("names", "early"), ("branch", "late"), ("archive", "late"))), got)


def no_fork_cases():
    """Two sessions of one actor change one thing at once: the second to write is refused, for a lineage has no way back from a fork."""
    from warrant import bootstrap as B
    from warrant.store import Refused
    r = Repo(git_init=True)
    r.attest("bob", r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"}))
    r.commit("a goal")
    as_alice = ("--actor", "alice", "--key", str(r.seed("alice")))
    [ob] = json.loads(cli(r.root, "roadmap", "oblige", "--goal", "G1", "--statement", "one", *as_alice)[1])["filed"]
    real, inner = RP.Repo.file, []

    def slow(self, *a, **k):
        if not inner:
            inner.append(None)
            inner[0] = cli(r.root, "roadmap", "revise", "--obligation", ob, "--statement", "two", *as_alice)[0]
        return real(self, *a, **k)
    with mock.patch.object(RP.Repo, "file", slow):
        code, _ = cli(r.root, "roadmap", "revise", "--obligation", ob, "--statement", "three", *as_alice)
    said = cli.err
    lin = r.report()["lineages"][ob]
    after = cli(r.root, "roadmap", "revise", "--obligation", ob, "--statement", "three", *as_alice)[0]
    check("NF1 of two versions written after one, by two commands at once, the second is refused, and run again it follows the first",
          (inner, code, "LINEAGE_FORK" in said, lin["verdict"], len(lin["versions"]), after, r.report()["lineages"][ob]["verdict"])
          == ([0], 2, True, "OK", 2, 0, "OK"), (inner, code, said, lin, after))
    r.trust = json.loads((r.dot / "v3.json").read_text())["trust"]
    goal = r.entity("alice", "goal@1", {"state": "open", "key": "G2", "text": "g"})
    r.store.add_lines([R.line(R.record("entity", "bob", r.t, {"state": "open", "key": "G2", "text": "not bob's"}, "goal@1", goal), KEYS["bob"])[1]])
    r.known = None
    try:
        got = r.store.append(R.record("entity", "alice", r.t + 1, {"state": "open", "key": "G2", "text": "better"}, "goal@1", goal), KEYS["alice"], r.trust, profile=r.profile)
    except Refused as e:
        got = str(e)
    check("NF2 a successor that does not count, a stranger's, keeps nobody from the next version", r.report()["lineages"][goal]["leaf"] == got, got)
    schema = r.put("alice", "schema", dict(B.SCHEMAS[0], name="one@1"))
    r.put("alice", "schema", dict(B.SCHEMAS[1], name="one@1"), lineage=schema)
    try:
        got = r.store.append(R.record("schema", "alice", r.t + 1, dict(B.SCHEMAS[2], name="one@1"), lineage=schema), KEYS["alice"], r.trust, profile=r.profile)
    except Refused as e:
        got = str(e)
    check("NF3 nor does a schema fork so", got.startswith("SCHEMA_CONFLICT") and "forks" in got, (got, r.report()["problems"]))
    fresh = r.entity("alice", "goal@1", {"state": "open", "key": "G3", "text": "g"})      # no version after it yet
    was = r.store.lines()
    try:
        got = r.store.extend([R.record("entity", "alice", r.t + 1, {"state": "open", "key": "G3", "text": t}, "goal@1", fresh) for t in ("one", "two")], KEYS["alice"], r.trust)
    except Refused as e:
        got = str(e)
    check("NF4 nor by two versions written at one time after one", str(got).startswith("LINEAGE_FORK") and r.store.lines() == was, got)


def schema_fork_cases():
    """No write of one actor takes a schema out of force: neither the word that lets a second next version of it count, nor a second schema of its name (Codex on #906)."""
    from warrant import bootstrap as B
    from warrant.store import Refused
    r = Repo(roles=dict(ROLES, **{"schema/author": ["alice", "bob"]}))
    r.profile["quorum"] = {"schema/author": 2}
    r.write_config()
    for i in r.schemas.values():
        r.attest("bob", i)
    [body] = [s for s in B.SCHEMAS if s["name"] == "goal@1"]
    root = r.schemas["goal@1"]

    def wrote(actor, kind, says, **kw):
        r.t += 1
        try:
            return r.store.append(R.record(kind, actor, r.t, says, **kw), KEYS[actor], r.trust, profile=r.profile)
        except Refused as e:
            return str(e)

    def back(i, verdict="accept"):
        return wrote("bob", "attest", {"target": i, "verdict": verdict}, refs=[i])
    one, two = (wrote("alice", "schema", dict(body, fields=dict(body["fields"], **{f: "str?"})), lineage=root) for f in ("label", "note"))
    other = wrote("alice", "schema", dict(body, closed=[]))
    waited = [i in r.report()["schemas_pending"] for i in (one, two, other)]
    first, seen, was = back(one), back(two, "seen"), r.store.lines()
    second, third = back(two), back(other)
    unmoved = r.store.lines() == was
    onward = wrote("alice", "schema", dict(body, fields=dict(body["fields"], label="str?", more="str?")), lineage=one)
    went = back(onward)
    check("NF6 two next versions of a schema may wait side by side; once one is in force the word that would let the other count is refused, and so is one for a second "
          "schema of the name, and the one in force goes on", waited == [True] * 3 and len(first) == len(seen) == len(went) == 64 and second.startswith("SCHEMA_CONFLICT")
          and third.startswith("SCHEMA_CONFLICT") and unmoved and r.report()["schemas"]["goal@1"] == onward, (waited, first, seen, second, third, unmoved, went))
    r.t += 1
    aim = wrote("alice", "schema", dict(body, name="aim@1"))
    was, text = r.store.lines(), {"state": "open", "key": "K", "text": "a"}
    early = [wrote("alice", "entity", text, schema="aim@1"), wrote("alice", "entity", text, schema="none@1"), wrote("alice", "entity", dict(text, more=1), schema="goal@1")]
    unmoved = r.store.lines() == was
    known, thing = back(aim), wrote("alice", "entity", text, schema="aim@1")
    check("NF8 nothing is filed under a schema that waits for its second author, under one nobody knows, or with a body its schema does not take: no reader would count it, and the "
          "writer is told so; once the schema counts, it is filed", all(x.startswith("INVALID") for x in early) and unmoved and len(known) == len(thing) == 64
          and r.report()["lineages"][thing]["leaf"] == thing, (early, unmoved, known, thing))
    r.t += 1
    merged = [R.line(R.record("schema", "alice", r.t, dict(body, fields=dict(body["fields"], **{f: "str?"})), lineage=onward), KEYS["alice"]) for f in ("x", "y")]
    r.store.add_lines([x for _, x in merged] + [R.line(R.record("attest", "bob", r.t, {"target": i, "verdict": "accept"}, refs=[i]), KEYS["bob"])[1] for i, _ in merged])      # as a merge of two branches brings them
    r.known = None
    torn = [p for p in r.report()["problems"] if p[0] == "SCHEMA_CONFLICT"]
    mine = wrote("alice", "schema", dict(body, name="mine@1"))
    check("NF7 where a merge has forked one schema, another is filed all the same", len(torn) == 1 and len(mine) == 64, (torn, mine))
    third = back(wrote("alice", "schema", dict(body, fields=dict(body["fields"], z="str?")), lineage=onward))
    check("NF26 but no third next version of the one it forked is put in force", third.startswith("SCHEMA_CONFLICT") and "3 next versions" in third, third)


def schema_role_cases():
    """Who may write the next version of a thing is the schema's to say, also of one that waits for its second author or stands in a source (Codex on #906)."""
    from warrant import bootstrap as B
    from warrant.store import Refused

    def world(**kw):
        r = Repo(roles=dict(ROLES, **{"schema/author": ["alice", "bob"]}), **kw)
        r.profile["quorum"] = {"schema/author": 2}
        r.write_config()
        for i in r.schemas.values():
            r.attest("bob", i)
        return r

    def wrote(r, actor, kind, says, **kw):
        r.t += 1
        try:
            return RP.Repo(r.root).file(actor, KEYS[actor], [R.record(kind, actor, r.t, says, **kw)])[0]
        except (Refused, RP.Failed) as e:
            return str(e)

    def back(r, i):
        return wrote(r, "bob", "attest", {"target": i, "verdict": "accept"}, refs=[i])
    r = world()
    [body] = [s for s in B.SCHEMAS if s["name"] == "obligation@1"]
    duty = {"state": "open", "statement": "one", "serves": []}
    waiting = wrote(r, "alice", "schema", dict(body, name="duty@1"))
    known, seen = back(r, waiting), []
    for first, then in (("alice", "dave"), ("dave", "alice")):             # dave is the roadmap's owner: he alone may release another's duty
        root = wrote(r, "alice", "entity", dict(duty, statement=first), schema="duty@1")
        seen.append((root, [wrote(r, a, "entity", dict(duty, statement=first, state="open" if a == "alice" else "released"), schema="duty@1", lineage=root) for a in (first, then)]))
    odd = wrote(r, "alice", "entity", dict(duty, statement="odd"), schema="duty@1")
    stranger = wrote(r, "carol", "entity", dict(duty, statement="carol's"), schema="duty@1", lineage=odd)
    hers = R.record("entity", "carol", r.t, dict(duty, statement="carol's"), schema="duty@1", lineage=odd)
    r.store.add_lines([R.line(hers, KEYS["carol"])[1]])                      # a merge brings it all the same
    own = wrote(r, "alice", "entity", dict(duty, statement="her own"), schema="duty@1", lineage=odd)
    lins = RP.Repo(r.root).report()["lineages"]
    check("NF10 of the author's next version of a duty and its owner's release the second is refused, whichever it is; what no role lets count is not filed, and brought by a merge keeps nobody from his own",
          len(known) == 64 and all(len(a) == 64 and b.startswith("LINEAGE_FORK") and lins[root]["leaf"] == a for root, (a, b) in seen)
          and stranger.startswith("LINEAGE_NOT_AUTHOR") and lins[odd]["leaf"] == own, (seen, stranger, own, known))
    wider = wrote(r, "alice", "schema", dict(body, name="duty@1", successors=dict(body["successors"], open=["schema/author", "witness"])), lineage=waiting)
    r.trust, r.profile = (json.loads((r.dot / "v3.json").read_text())[k] for k in ("trust", "profile"))
    r.profile["roles"]["witness"] = ["carol"]
    r.write_config()
    was = r.store.lines()
    got = back(r, wider)
    check("NF11 nor is a schema put in force under which a version nobody counted would fork what stands", got.startswith("LINEAGE_FORK") and odd[:12] in got and r.store.lines() == was
          and RP.Repo(r.root).report()["lineages"][odd]["leaf"] == own, got)
    r = world(git_init=True)
    review = B.SCHEMAS[[s["name"] for s in B.SCHEMAS].index("pr-head@1")]
    new = wrote(r, "alice", "schema", dict(review, fields=dict(review["fields"], more="str?")))        # a second schema of the name, put in force by a merge: neither counts
    r.t += 1
    r.store.add_lines([R.line(R.record("attest", "bob", r.t, {"target": new, "verdict": "accept"}, refs=[new]), KEYS["bob"])[1]])
    who = ("--actor", "alice", "--key", str(r.seed("alice")))
    was = r.store.lines()
    opened = [cli(r.root, "review", "open", "--pr", "7", "--title", "t", *who)[0] for _ in range(2)]
    check("NF14 no review is opened while the schema of reviews counts for nobody: two of them would both stand the day it does", opened == [2, 2] and r.store.lines() == was, (opened, cli.err))
    r = world(git_init=True)
    [goal] = [s for s in B.SCHEMAS if s["name"] == "goal@1"]
    base = r.store.lines()
    two = [wrote(r, "alice", "schema", dict(goal, fields=dict(goal["fields"], **{f: "str?"})), lineage=r.schemas["goal@1"]) for f in ("label", "note")]
    moved_to_source(r, base, "alice")
    first, was = back(r, two[0]), r.store.lines()
    second = back(r, two[1])
    check("NF12 two next versions of a schema that a source holds: the word for the second is refused as for one of the store's own", len(first) == 64 and second.startswith("SCHEMA_CONFLICT")
          and r.store.lines() == was and RP.Repo(r.root).report()["schemas"]["goal@1"] == two[0], (first, second))
    r, project = Repo(roles=dict(ROLES, migrator=["carol"])), dict(goal, name="project@1")                         # a schema that counts by a migration: the map that vouches for it is a blob
    moved, line = R.line(R.record("schema", "alice", r.t, project), None)
    r.store.add_lines([line])
    h = r.blob(JCS.canon({"map": [[moved, ["11" * 32], []]]}))
    r.put("carol", "attest", {"target": h, "verdict": "migrated"}, R.MIGRATION, refs=[h])
    under = r.put("bob", "entity", {"key": "one", "text": "go", "state": "open"}, "project@1")
    was = r.store.lines()
    got = wrote(r, "alice", "schema", dict(project, fields=dict(project["fields"], more="str?")))
    check("NF15 a schema that counts by a migration keeps its name as a signed one does", got.startswith("SCHEMA_CONFLICT") and r.store.lines() == was
          and under in RP.Repo(r.root).report()["lineages"], got)
    r = Repo()
    was = r.store.lines()
    got = [wrote(r, "alice", "schema", goal, lineage=x) for x in ("1" * 64, r.schemas["goal@1"])]
    w = world()                                                                 # where it takes two authors, the word that would put it in force is the one refused
    got += [back(w, wrote(w, "alice", "schema", dict(goal, name="project@1"), lineage="1" * 64)), w.report()["problems"]]
    check("NF16 a next version of a schema nobody holds is not filed, nor put in force by a second author's word; of one in force it is", got[0].startswith("LINEAGE_BROKEN")
          and len(got[1]) == 64 and len(r.store.lines()) == len(was) + 1 and got[2].startswith("LINEAGE_BROKEN") and got[3] == [], got)

    def first_word(both):
        r = Repo(roles=dict(ROLES, **{"schema/author": ["alice", "bob"]}))
        r.profile["quorum"] = {"schema/author": 2}
        r.write_config()
        ob = {"state": "open", "statement": "carry", "serves": []}
        root = R.record("entity", "eve", r.t, ob, "obligation@1")
        i, line = R.line(root, KEYS["eve"])
        lines = [line, R.line(R.record("entity", "eve", r.t + 1, dict(ob, statement="again"), "obligation@1", lineage=i, prev=i), KEYS["eve"])[1],
                 R.line(R.record("entity", "dave", r.t + 2, dict(ob, state="released"), "obligation@1", lineage=i), KEYS["dave"])[1]]
        r.store.add_lines(lines if both else lines[:2])
        r.t += 3
        was, got = r.store.lines(), back(r, r.schemas["obligation@1"])
        return got[:12] if got.startswith("LINEAGE_FORK") else len(got), r.store.lines() == was, (r.report()["lineages"].get(i) or {}).get("verdict")
    got = first_word(False), first_word(True)
    check("NF17 nor does the first word that puts a schema in force bring a thing in with two next versions; with one it does", got == ((64, False, "OK"), ("LINEAGE_FORK", True, None)), got)

    def opened(*prs):
        r = Repo(roles=dict(ROLES, **{"schema/author": ["alice", "bob"]}))
        r.profile["quorum"] = {"schema/author": 2}
        r.write_config()
        r.store.add_lines([R.line(R.record("entity", who, r.t, {"state": "open", "repository": "s0fractal/warrant", "pr": n, "title": "t", "serves": []}, "pr-head@1"), KEYS[who])[1]
                           for who, n in zip(("carol", "dave", "eve"), prs)])
        return r
    def subscribed(n):
        """What accepting a record that has another store read beside this one says, where a review of #n is opened there and one of #7 here."""
        from warrant import subscriptions as SUB
        r = Repo(git_init=True)
        r.put("alice", "schema", SUB.STORE_SCHEMA)
        pr = {"state": "open", "repository": "s0fractal/warrant", "title": "t", "serves": []}
        base = r.store.lines()
        r.entity("carol", "pr-head@1", dict(pr, pr=n))
        git(r.root, "update-ref", "refs/heads/stores/carol", r.commit("a review there"))
        r.store.write_lines(base)
        r.entity("alice", "pr-head@1", dict(pr, pr=7))
        sub = r.put("alice", "entity", {"state": "read", "where": ["refs/heads/stores/carol"], "name": "reviews", "actors": ["carol"]}, schema=SUB.SCHEMA, guard=R.guard(1, ["pr/acceptor"], {"verdict": "accept"}))
        got = back(r, sub)
        return len(got) if len(got) == 64 else got[:11], sum(x["schema"] == "pr-head@1" for x in RP.Repo(r.root).report()["lineages"].values())
    got = subscribed(8), subscribed(7)
    check("NF19 nor is a store read beside this one from the word on that opens a review anew that is open here; one that holds another review is", got == ((64, 2), ("BEGUN_TWICE", 1)), got)

    def mapped(sibling):
        """The same of a store that holds no record more, only the map by which a record carried over from an older store follows a version of here."""
        from warrant import subscriptions as SUB
        r = Repo(roles=dict(ROLES, migrator=["carol"]), git_init=True)
        r.put("alice", "schema", SUB.STORE_SCHEMA)
        ob = {"state": "open", "statement": "one", "serves": []}
        root = r.entity("alice", "obligation@1", ob)
        second = r.entity("alice", "obligation@1", dict(ob, statement="two"), lineage=root)
        i, line = R.line(R.record("entity", "alice", r.t + 1, dict(ob, statement="three"), "obligation@1", lineage=root if sibling else second), None)
        h = r.blob(JCS.canon({"map": [[i, ["1" * 64], []]]}))
        git(r.root, "update-ref", "refs/heads/stores/maps", r.commit("the map"))
        (r.dot / "blobs" / h).unlink()
        r.store.add_lines([line, R.line(R.record("attest", "carol", r.t, {"target": h, "verdict": "migrated"}, R.MIGRATION, refs=[h]), KEYS["carol"])[1]])
        sub = r.put("alice", "entity", {"state": "read", "where": ["refs/heads/stores/maps"], "name": "maps", "actors": ["carol"]}, schema=SUB.SCHEMA, guard=R.guard(1, ["pr/acceptor"], {"verdict": "accept"}))
        was, got, lin = r.store.lines(), back(r, sub), RP.Repo(r.root).report()["lineages"][root]
        return got[:12], r.store.lines() == was, lin["leaf"] == (i if len(got) == 64 else second)
    got = mapped(False), mapped(True)
    check("NF23 nor one that holds no record more but the map that puts two versions after one; a map that carries the lineage on is read",
          len(got[0][0]) == 12 and got[0][1:] == (False, True) and got[1] == ("LINEAGE_FORK", True, True), got)

    def dropped(name):
        """The same of a word that has a store read no more, which held the version that took a schema's old name off it, where `name` is a schema of here."""
        from warrant import subscriptions as SUB
        r = Repo(roles=dict(ROLES, **{"schema/author": ["alice", "carol"]}), git_init=True)
        r.put("alice", "schema", SUB.STORE_SCHEMA)
        study = {"name": "study@1", "fields": {"state": "str"}, "states": {"open": None}, "closed": [], "successors": {}}
        first = r.put("alice", "schema", study)
        base = r.store.lines()
        r.put("alice", "schema", dict(study, name="retired@1"), lineage=first)
        git(r.root, "update-ref", "refs/heads/stores/names", r.commit("the old name given up"))
        r.store.write_lines(base)
        read = {"state": "read", "where": ["refs/heads/stores/names"], "name": "names", "actors": ["alice"]}
        sub = r.put("alice", "entity", read, schema=SUB.SCHEMA)
        for kind, body, schema in (("schema", dict(study, name=name), None), ("entity", {"state": "open"}, name)):       # written with the other store read beside
            r.t += 1
            work = RP.Repo(r.root).file("carol", KEYS["carol"], [R.record(kind, "carol", r.t, body, schema)])[0]
        gone = r.put("alice", "entity", dict(read, state="dropped"), schema=SUB.SCHEMA, lineage=sub, guard=R.guard(1, ["pr/acceptor"], {"verdict": "accept"}))
        was, got, rep = r.store.lines(), back(r, gone), RP.Repo(r.root).report()
        return got[:15], r.store.lines() == was, work in rep["lineages"], rep["problems"]
    got = dropped("other@1"), dropped("study@1")
    check("NF24 nor is a store read no more from the word on that gives a schema back a name another of here has by now; where the name is free it is",
          len(got[0][0]) == 15 and got[0][1:] == (False, True, []) and got[1] == ("SCHEMA_CONFLICT", True, True, []), got)

    def mended(kind, swap):
        """Three stand against each other over one thing, two of them in stores read beside this one: how many are left as each is read no more, or, with `swap`,
        what is said where one of the two is read in place of the other."""
        from warrant import subscriptions as SUB
        r = Repo(roles=dict(ROLES, **{"schema/author": ["alice", "carol", "dave"]}), git_init=True)
        r.put("alice", "schema", SUB.STORE_SCHEMA)
        study = {"name": "study@1", "fields": {"state": "str"}, "states": {"open": None}, "closed": [], "successors": {"open": ["schema/author"]}}
        root = r.put("alice", "entity", {"state": "open"}, r.put("alice", "schema", study) and "study@1") if kind == "fork" else None
        pr = {"state": "open", "repository": "s0fractal/warrant", "pr": 7, "title": "t", "serves": []}
        def one(who):
            return r.put(who, "schema", study) if kind == "schema" else r.entity(who, "pr-head@1", pr) if kind == "review" else r.put(who, "entity", {"state": "open"}, "study@1", lineage=root)
        base, tips, words = r.store.lines(), {}, []
        for who in ("carol", "dave"):
            one(who)
            tips[who] = r.commit(who)
            r.store.write_lines(base)
        one("alice")
        for who in ("carol",) if swap else tips:
            read = {"state": "read", "where": [f"refs/heads/stores/{who}"], "name": who, "actors": ["carol", "dave"]}
            sub = r.put("alice", "entity", read, schema=SUB.SCHEMA)
            then = dict(read, where=["refs/heads/stores/dave"]) if swap else dict(read, state="dropped")
            words.append(r.put("alice", "entity", then, schema=SUB.SCHEMA, lineage=sub, guard=R.guard(1, ["pr/acceptor"], {"verdict": "accept"})))
        for who, tip in tips.items():                                            # what they hold comes after the words were asked for
            git(r.root, "update-ref", f"refs/heads/stores/{who}", tip)
        return [x if x.isupper() else "filed" for x in (back(r, w).split(":")[0] for w in words)]
    got = [mended(k, swap) for swap in (False, True) for k in ("schema", "review", "fork")]
    check("NF25 where three stand against each other, one may leave and then another; none may come in the place of one that leaves",
          got == [["filed", "filed"]] * 3 + [["SCHEMA_CONFLICT"], ["BEGUN_TWICE"], ["LINEAGE_FORK"]], got)
    two, one = opened(7, 8), opened(7, 7)
    got = [back(r, r.schemas["pr-head@1"])[:11] for r in (two, one)]
    r = Repo()                                                                   # both counted already, by a merge: other work goes on
    r.store.add_lines([x for x in one.store.lines() if b'"pr":7' in x])
    late = [wrote(r, "carol", "entity", {"state": "open", "repository": "s0fractal/warrant", "pr": n, "title": "t", "serves": []}, schema="pr-head@1") for n in (9, 7)]
    check("NF18 nor does it open one review twice; two reviews it does, and where a merge opened one twice another is opened all the same, a third of that one not",
          (len(got[0]), got[1], len(late[0]), late[1][:11]) == (11, "BEGUN_TWICE", 64, "BEGUN_TWICE") and not got[0].startswith("BEGUN"), (got, late))


def source_fork_cases():
    """A version that only a source holds has one next version too (Codex on #906): without the source, its first next version counts for nothing."""
    r = Repo(git_init=True)
    base = r.store.lines()
    ob = r.entity("alice", "obligation@1", {"state": "open", "statement": "one", "serves": []})
    moved_to_source(r, base, "alice")
    real, inner = RP.Repo.file, []

    def revise(s):
        return cli(r.root, "roadmap", "revise", "--obligation", ob, "--statement", s, "--actor", "alice", "--key", str(r.seed("alice")))[0]

    def slow(self, *a, **k):
        if not inner:
            inner.append(None)
            inner[0] = revise("two")
        return real(self, *a, **k)
    with mock.patch.object(RP.Repo, "file", slow):
        code = revise("three")
    said, lin = cli.err, RP.Repo(r.root).report()["lineages"][ob]
    after = revise("three"), RP.Repo(r.root).report()["lineages"][ob]
    check("NF5 of two versions written after one that a source holds, the second is refused, and run again it follows the first",
          (inner, code, "LINEAGE_FORK" in said, lin["verdict"], len(lin["versions"]), after[0], after[1]["verdict"], len(after[1]["versions"]))
          == ([0], 2, True, "OK", 2, 0, "OK", 3), (inner, code, said, lin, after))


def begun_twice_cases():
    """What two sessions begin at once has one beginning: the second reads the first, or files nothing."""
    from warrant.store import Refused
    r = claims_repo()
    git(r.root, "init", "-q", "-b", "master")
    r.commit("a store")
    as_alice = ("--actor", "alice", "--key", str(r.seed("alice")))
    first = cli(r.root, "review", "open", "--pr", "9", "--title", "t", *as_alice)[0]
    told = cli.err
    second = cli(r.root, "review", "open", "--pr", "9", "--title", "t", *as_alice)[0], "open already" in cli.err
    head, later = cli(r.root, "review", "head", "--pr", "9", *as_alice)[0], "no head yet" in cli.err
    check("BT1 a pull request opened once is not opened again, and its head is filed; opening it says that a head is still owed", (first, second, head) == (0, (2, True), 0) and "warrant review head --pr 9" in told and not later, (told, first, second, head, cli.err))

    def at_once(schema, one, two, actor="alice"):
        """`two` filed by a session that had read the store before another filed `one`; then a third session files `two`, having read both."""
        late, said, refs = RP.Repo(r.root), [], [one["answers"]] if "answers" in one else []
        least = late.view().schemas[schema]["states"].get(one["state"])
        RP.Repo(r.root).file("alice", KEYS["alice"], [R.record("entity", "alice", 0, one, schema, refs=refs, guard=least)])
        for repo in (late, late, RP.Repo(r.root)):
            was = r.store.lines()
            repo.read()
            try:
                repo.file(actor, KEYS[actor], [R.record("entity", actor, 0, dict(two, state=two["state"]), schema, refs=refs, guard=least)])
                said.append("filed")
            except Refused as e:
                said.append(str(e).split(":")[0] + ("" if r.store.lines() == was else ", and wrote"))
        return said
    for name, state, field in (("snapshot@1", "witnessed", "commit"), ("question@1", "open", "text")):
        r.put("alice", "schema", {"name": name, "fields": {"state": "str", field: "str"}, "states": {state: None}, "closed": [], "successors": {}})
    pr = {"state": "open", "repository": "s0fractal/warrant", "pr": 10, "title": "t", "serves": []}
    owed = {"state": "open", "answers": "0" * 64, "statement": "one", "serves": []}
    got = [at_once("pr-head@1", pr, pr, "bob"), at_once("pr-head@1", dict(pr, pr=11), dict(pr, pr=12)),
           at_once("obligation@1", owed, owed), at_once("obligation@1", dict(owed, statement="two"), dict(owed, statement="three"))]
    twice, apart = ["BEGUN_TWICE", "BEGUN_TWICE", "filed"], ["filed"] * 3
    once = [["BEGUN_TWICE"] * 3, ["filed", "BEGUN_TWICE", "BEGUN_TWICE"]]                               # a review has one opening, whoever had read what
    check("BT2 a session that read the store before another began the same thing files nothing, by whomever and whatever the schema, and two that differ are both filed",
          got == [*once, twice, apart], got)
    one, two = {"state": "witnessed", "commit": "a"}, {"state": "witnessed", "commit": "b"}
    got = [at_once("snapshot@1", one, two), at_once("snapshot@1", one, two, "bob")]
    for name in ("anchor@1", "public-anchor@1"):
        r.put("alice", "schema", {"name": name, "fields": {"state": "str", "store": "str", "records": "str", "log": "str?", "proof": "str?"}, "states": {"witnessed": None}, "closed": [], "successors": {}})
    kept = {"state": "witnessed", "store": "a", "records": "1", "log": "l", "proof": "p"}
    accounts = {n: [at_once(n, dict(kept, proof=n + k), dict(kept, proof=n + k + "2", **{k: "other"})) for k in ks]
                for n, ks in (("anchor@1", ("store", "records")), ("public-anchor@1", ("store", "records", "log", "state")[:3]))}
    check("BT81 an actor's account of another store is one of each store, and of what a public log was shown one of each state of the store",
          accounts == {"anchor@1": [apart, twice], "public-anchor@1": [apart, apart, apart]}, accounts)
    check("BT3 of a schema whose lineage is its actor's account of a store, an actor begins one at a time", got == [twice, apart], got)
    ask = {"state": "open", "text": "one?"}
    got = [at_once("question@1", ask, dict(ask, text="two?")), at_once("question@1", dict(ask, text="three?"), dict(ask, text="three?"))]
    check("BT4 of any other, two that differ are both filed, and one asked twice is not", got == [apart, twice], got)
    r.put("alice", "schema", {"name": "reading@1", "fields": {"state": "str", "sample": "obj"}, "states": {"open": None}, "closed": [], "successors": {}})
    of = lambda v: {"state": "open", "sample": {"value": v}}                                         # noqa: E731
    got = [at_once("reading@1", of(True), of(1)), at_once("reading@1", of(False), of(False))]
    check("BT5 two that Python calls equal and that are written otherwise, true and 1, are two", got == [apart, twice], got)
    got = []
    for number, late in ((7, False), (8, True), (7, True)):         # it stood in the source at the first reading; another did not, and came; it did not, and came
        r = Repo(git_init=True)
        base, before = r.store.lines(), git(r.root, "rev-parse", "HEAD").strip()
        r.entity("bob", "obligation@1", {"state": "open", "statement": "7", "serves": []})
        moved_to_source(r, base, "bob")
        ref = "refs/heads/stores/bob"
        tip = git(r.root, "rev-parse", ref).strip()
        if late:
            git(r.root, "update-ref", ref, before)
        repo = RP.Repo(r.root)
        known = [x for x in repo.report()["_recs"].values() if x["schema"] == "obligation@1"]
        git(r.root, "update-ref", ref, tip)
        try:
            repo.file("carol", KEYS["carol"], [R.record("entity", "carol", 0, {"state": "open", "statement": str(number), "serves": []}, "obligation@1")])
            got.append((len(known), "filed"))
        except Refused as e:
            got.append((len(known), str(e).split(":")[0] + ("" if r.store.lines() == base else ", and wrote")))
    check("BT6 what came into a source between a tool's reading and its write is another's beginning too; what stood there at the reading is for the tool to judge",
          got == [(1, "filed"), (0, "filed"), (0, "BEGUN_TWICE")], got)

    both = RP.Repo(r.root)
    least = both.view().schemas["claim@1"]["states"]["backed"]
    claim = {"state": "backed", "source": "a.md", "section": "1", "text": "t", "witnesses": ["w:1"], "mutants": ["m"]}
    got, was = [], r.store.lines()
    for ids in (("C1", "C1"), ("C1", "C2")):
        try:
            got.append(len(both.file("carol", KEYS["carol"], [R.record("entity", "carol", 0, dict(claim, id=i), "claim@1", guard=least) for i in ids])))
        except Refused as e:
            got.append((str(e).split(":")[0], r.store.lines() == was))
    check("BT8 nor do two records of one write begin one thing; two that differ are both filed", got == [("BEGUN_TWICE", True), 2], got)
    got = [at_once("claim@1", dict(claim, id="C3"), dict(claim, id=i, source="b.md")) for i in ("C3", "C4")]
    check("BT9 a claim is known by its id, whichever of a repository's specifications it is of", got == [twice, ["filed"] * 3], got)
    from warrant.store import _once
    a, b = r.store.snapshot(), RP.Repo(r.root).read()
    trust, asks = r.trust, []
    once = _once(lambda *terms: (asks.append(1), terms)[1])
    got = [once(*t) == t for t in ((a, trust, None), (a, trust, None), (b, trust, None), (a, dict(trust, keys={}), None), (a, trust, r.profile))]
    check("BT7 a write asks the sources once of the same bytes under the same rules, and again of others", (got, len(asks)) == ([True] * 5, 4), (got, len(asks)))


def put_cases():
    """`warrant put` and `warrant attest` file what a reader of the store, its sources beside it, would (Codex on #906)."""
    r = Repo(git_init=True)
    who = lambda a: ("--actor", a, "--key", str(r.seed(a)))                                          # noqa: E731

    def by(a, op, *argv):
        with mock.patch.dict(os.environ, WARRANT_KEY=KEYS[a].seed_hex()):
            return cli(r.root, op, "--actor", a, "--id", *argv)
    put = lambda a, schema, body, *more: by(a, "put", "--kind", "entity", "--schema", schema, *more, json.dumps(body))   # noqa: E731
    opened = cli(r.root, "review", "open", "--pr", "7", "--title", "one", *who("bob"))[0]
    was, pr = r.store.lines(), {"state": "open", "repository": "s0fractal/warrant", "title": "two", "serves": []}
    first = next(i for i, x in RP.Repo(r.root).report()["_recs"].items() if x["schema"] == "pr-head@1")
    second = [(put("carol", "pr-head@1", dict(pr, pr=7), *more)[0], "BEGUN_TWICE" in cli.err) for more in ((), ("--ref", first))]
    kept = r.store.lines() == was
    head = cli(r.root, "review", "head", "--pr", "7", *who("bob"))[0]
    check("PT1 `put` opens no review a second time, whoever asks and whatever it names; of another pull request it does, and the head of the first is filed",
          (opened, second, kept, head, put("carol", "pr-head@1", dict(pr, pr=8))[0]) == (0, [(2, True)] * 2, True, 0, 0), (opened, second, kept, head, cli.err))
    goal = {"state": "open", "key": "G1", "text": "one"}
    one = put("carol", "goal@1", goal)[1].strip()
    blind = put("bob", "goal@1", dict(goal, text="two"))[0], "--ref" in cli.err
    knowing = put("bob", "goal@1", dict(goal, text="two"), "--ref", one)[0]
    check("PT2 nor does it begin another thing twice unless the record names the first, and it says so", (blind, knowing) == ((2, True), 0), (blind, knowing, cli.err))
    other = put("bob", "goal@1", dict(goal, key="G2"))[1].strip()
    (r.root / "reader.json").write_text(json.dumps(dict(r.trust, keys={a: r.trust["keys"][a] for a in ("alice", "carol")})))
    mine = lambda key, *more: (put("carol", "goal@1", dict(goal, key=key, text="three"), "--trust", "reader.json", *more)[0], "BEGUN_TWICE" in cli.err)   # noqa: E731
    got = [mine("G2"), mine("G2", "--ref", other), mine("G3")]
    rules = (r.dot / "v3.json").read_text()
    doc = json.loads(rules)
    (r.dot / "v3.json").write_text(json.dumps(dict(doc, trust=dict(doc["trust"], keys={a: k for a, k in doc["trust"]["keys"].items() if a != "carol"}))))
    got.append(mine("G3"))                                    # the store's own readers know nothing of the first now
    (r.dot / "v3.json").write_text(rules)
    check("PT9 what another began is begun also for a writer whose own trust does not know them: the store's readers would find two; and what only the writer's trust shows is begun too",
          got == [(2, True), (0, False), (0, False), (2, True)], (got, cli.err))
    got = []
    for sourced in (False, True):
        r = Repo(git_init=True)
        o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
        d = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
        ch = r.put("alice", "challenge", {"target": d, "statement": "counterexample"}, refs=[d])
        if sourced:
            moved_to_source(r, [], "alice")
        code, i = put("bob", "goal@1", {"state": "met", "key": "G", "text": "one"})
        said = by("bob", "attest", d)
        rep = RP.Repo(r.root).report()
        got.append((code, rep["versions"].get(i.strip(), {}).get("guard"), said[0], ch in rep["_recs"].get(said[1].strip(), {"body": {}})["body"].get("seen", {}).get("challenges", [])))
    check("PT3 a schema that only a source holds gives `put` its guard, and an acceptance of what a source holds says what was seen of it, as where the store holds them",
          got == [(0, "PENDING", 0, True)] * 2, (got, cli.err))


def listed_cases():
    """What a reader would list as a problem is not filed, and what a command says of an actor or a branch is so (Codex on #906)."""
    from warrant.store import Refused
    r = Repo(git_init=True)
    duty = {"state": "open", "statement": "one", "serves": []}

    def put(actor, *argv):
        with mock.patch.dict(os.environ, WARRANT_KEY=KEYS[actor].seed_hex()):
            was = r.store.lines()
            code, out = cli(r.root, *argv, "--actor", actor)
            return code, cli.err.split(":")[0].removeprefix("REFUSED ").strip(), r.store.lines() == was
    at = max(e[0]["record"]["at"] for e in r.store.snapshot().lines.values()) + 5
    root = R.record("entity", "bob", at, duty, "obligation@1")
    i = R.rid(root)
    entity = ("put", "--kind", "entity", "--schema", "obligation@1")
    later = [json.dumps(dict(duty, state="released", residual=[n])) for n in "ab"]
    got = [put("dave", *entity, "--lineage", i, "--at", str(at + 1), x) for x in later]
    check("LP1 the next version of what nobody holds is not filed: it would count the moment that one comes", got == [(2, "LINEAGE_BROKEN", True)] * 2, got)
    waiting = [R.record("entity", "dave", at + n, json.loads(x), "obligation@1", lineage=i) for n, x in enumerate(later, 1)]
    r.store.add_lines([R.line(x, KEYS["dave"])[1] for x in waiting])          # a merge brings both all the same
    was = r.store.lines()
    try:
        said = RP.Repo(r.root).file("bob", KEYS["bob"], [root])
    except Refused as e:
        said = str(e).split(":")[0], r.store.lines() == was
    other = RP.Repo(r.root).file("bob", KEYS["bob"], [dict(root, body=dict(duty, statement="another"))])
    check("LP2 nor is that one filed where two next versions of it wait: it would have no state for good; another is", said == ("LINEAGE_FORK", True) and len(other) == 1, (said, other))
    ahead = int(time.time()) + 10**8                                         # a clock that ran ahead dated the last version
    got = {}
    for sourced in (False, True):
        for way in ("early", "put", "tool"):                                 # a store for each: once dave has filed, his own chain dates his next
            r = Repo(git_init=True)
            base = r.store.lines()
            late = r.put("bob", "entity", duty, "obligation@1", at=ahead)
            if sourced:
                moved_to_source(r, base, "bob")
            if way == "tool":
                with contextlib.suppress(Refused):                           # then the state below is not "released"
                    RP.Repo(r.root).file("dave", KEYS["dave"], [R.record("entity", "dave", 0, json.loads(later[0]), "obligation@1", lineage=late)])
            else:
                said = put("dave", *entity, "--lineage", late, *(("--at", str(ahead - 1)) if way == "early" else ()), later[0])
            rep = RP.Repo(r.root).report()
            got[way, sourced] = said if way == "early" else (rep["lineages"][late]["state"], [p for p in rep["problems"] if p[0].startswith("LINEAGE")])
    for name, sourced, where in (("LP3", False, "it follows"), ("LP7", True, "it follows, where only a source holds that one")):
        check(f"{name} a next version is dated no earlier than the one {where}, by `put` and by the tools, whatever this machine's clock says; asked to, `put` refuses",
              [got[way, sourced] for way in ("early", "put", "tool")] == [(2, "LINEAGE_BACKDATED", True), ("released", []), ("released", [])], got)
    r = Repo(git_init=True)
    one = r.entity("bob", "obligation@1", duty)
    [r.entity("bob", "obligation@1", dict(duty, statement=x), lineage=one) for x in "xy"]                  # forked by a merge
    split = [root for root, lin in RP.Repo(r.root).report()["lineages"].items() if lin["verdict"] == "FORK"]
    filed = put("carol", *entity, json.dumps(dict(duty, statement="hers")))
    third = put("dave", *entity, "--lineage", one, later[0])
    check("LP8 nor does one forked already take a third next version", third == (2, "LINEAGE_FORK", True), third)
    check("LP6 a lineage a merge forked keeps nobody from filing something else", split == [one] and filed[0] == 0, (split, filed))
    opened = {"by": "alice", "for": "guest", "answers": [{"answer": "yes", "act": "run"}, {"answer": "no", "act": "skip"}],
              "silence": {"from": "2099-02-01T00:00:00Z", "act": "wait", "undo": "ask again"}}
    q = r.entity("alice", "obligation@1", dict(duty, opened=opened))
    guest, typo = (cli(r.root, "status", "--actor", who)[1] for who in ("guest", "guset"))
    check("LP4 one of whom something is asked is not told that nothing can wait for him, and is shown it; a mistyped name is told so",
          "nothing can wait" not in guest and "asked 1" in guest and f"{q[:12]}  obligation@1  asked of guest" in guest and "nothing can wait" in typo, (guest, typo))
    r = Repo(git_init=True)
    base, t = r.store.lines(), r.t + 10
    r.put("alice", "entity", {"state": "open", "key": "G", "text": "there"}, "goal@1", at=t + 60)
    moved_to_source(r, base, "alice")
    r.put("alice", "entity", {"state": "open", "key": "G2", "text": "here"}, "goal@1", at=t)
    got = [put("alice", "join", "--at", str(t + n)) for n in (1, 61)]
    check("LP5 `join --at` before the branch it is to take in is refused, not told as joined; after it, it joins",
          [x[0] for x in got] == [2, 0] and got[0][2] and not CH.forks(RP.Repo(r.root).view())["open"], got)
    from warrant import commons as CM
    r = Repo(git_init=True)                                                  # Codex 0d35dc8e on #906: his own last record is dated ahead, by his clock then or by a version he followed
    base = r.store.lines()
    r.put("dave", "entity", duty, "obligation@1", at=r.t + 10)
    moved_to_source(r, base, "dave")
    mine = r.put("dave", "entity", dict(duty, statement="mine"), "obligation@1", at=ahead)
    other = [*entity, json.dumps(dict(duty, statement="another"))]
    got = [put("dave", *other, "--at", str(ahead - 1)), put("dave", *other), put("dave", "join")]
    dates = [e[0]["record"]["at"] for e in r.store.snapshot().lines.values() if e[0]["record"]["actor"] == "dave"]
    voice = r.home / "voice"
    CM.say(voice, mine, "one", KEYS["dave"], at=ahead)
    with contextlib.suppress(Refused):
        CM.say(voice, mine, "two", KEYS["dave"])
    check("LP9 a writer whose own last record is dated ahead of this clock files the next one no earlier, by `put`, `join` and in the commons; `put` asked for an earlier date refuses",
          [x[0] for x in got] == [2, 0, 0] and got[0][2] and sorted(dates) == [ahead, ahead, ahead + 1] and len(CM.voices(voice)) == 2, (got, dates, CM.voices(voice)))


def odd_name_cases():
    """A directory's name is handed to Git whole and as a name (Codex on #898)."""
    from warrant import removed as RMV
    bob = KEYS["bob"].public
    # what a directory may be called and Git, or a strip, would read as something else: a magic word, a pattern, an option, white space
    names = ["part", ":part", "\npart", "part\n", "\n", " part ", "\tpart", ":", "::", "a/:b", ":!part", ":(top)part", ":^part", "*", "p?rt", "[p]art", "-part", "--",
             "!part", "#part", '"part"', "part\\", "~", "\u043f"]
    r = Repo(git_init=True)
    goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
    i = r.attest("bob", goal)
    (r.dot / "archive" / "old").mkdir(parents=True)
    (r.dot / "archive" / "old" / "records.jsonl").write_text("{}\n")
    (r.dot / "sources.json").write_text("[]\n")
    nested = [r.root / n for n in names]
    for n in nested:
        n.mkdir(parents=True)
        shutil.copytree(r.dot, n / ".warrant")
    r.commit("a store in each")
    want, got = (2, True, len(r.store.lines()), 1, b"[]\n"), {}
    for n in nested:
        held, was = n / ".warrant" / "records.jsonl", (n / ".warrant" / "v3.json").read_bytes()
        held.write_bytes(b"".join(x for x in held.read_bytes().splitlines(True) if R.rid(json.loads(x)["record"]) != i))
        try:
            said = (cli(n, "end", bob)[0], (n / ".warrant" / "v3.json").read_bytes() == was, len(RMV.own_lines(n)), len(RMV.own_archive(n)), RMV.own_sources(n))
        except Exception as e:                           # NOSONAR S112: a crash is what the case is about
            said = type(e).__name__
        got[str(n.relative_to(r.root))] = said
    check("EN37 whatever the directory of a nested store is called, what HEAD holds of it is read, and the end of a key stops at a record its file lacks",
          len(got) == len(names) and set(got.values()) == {want}, {n: x for n, x in got.items() if x != want})
    got = {}
    for n in ("top", " top ", "top\n", "\ntop"):
        top = r.home / n
        shutil.copytree(r.root / ".git", top / ".git")
        said = subprocess.run([sys.executable, "-c", "from warrant import repo; print(ascii(str(repo.default_root())))"], cwd=top, capture_output=True, text=True,
                              check=True, env={**{k: v for k, v in os.environ.items() if k != "WARRANT_REPO_ROOT"}, "PYTHONPATH": str(ROOT)}).stdout.strip()
        got[n] = D._own_checkout(top), said == ascii(os.path.realpath(top))
    check("EN38 the top of a checkout is found whole when its directory's name begins or ends with white space", set(got.values()) == {(True, True)}, got)


def ended_own_shelf_cases():
    """Codex on #898: what this checkout leaves out of its files, and a gap before a link of the actor's other key."""
    from warrant import removed as RMV
    bob = KEYS["bob"].public

    def shelf_left_out(at="", sparse=True, late=(), broken=False):
        """Bob's four attests, the third shelved and committed in a store at `at` of a repository; his key ends but for the second and what followed.
        `late`: shelved too, and not committed."""
        r = Repo(git_init=True)
        goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
        ids = [r.attest("bob", goal) for _ in range(4)]
        line = {R.rid(json.loads(x)["record"]): x for x in r.store.lines()}
        root = r.root / at
        if at:
            root.mkdir()
            shutil.move(r.dot, root / ".warrant")
        shelf, held = root / ".warrant" / "archive" / "a" / "records.jsonl", root / ".warrant" / "records.jsonl"
        shelf.parent.mkdir(parents=True)
        shelf.write_bytes(line[ids[2]])
        held.write_bytes(b"".join(x for i, x in line.items() if i != ids[2]))
        r.commit("the third is shelved")
        if sparse:
            git(r.root, "sparse-checkout", "set", "--no-cone", "/*", "!archive/")
            assert not shelf.exists()
            assert not git(r.root, "status", "--porcelain")
        if late:
            shelf.parent.mkdir(parents=True)
            shelf.write_bytes(b"".join(line[ids[n]] for n in late))
            held.write_bytes(b"".join(x for i, x in line.items() if i not in {ids[n] for n in (2, *late)}))
        if broken:
            blob = git(r.root, "rev-parse", "HEAD:./.warrant/archive/a/records.jsonl")
            (r.root / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        before = (root / ".warrant" / "v3.json").read_bytes()
        code, _ = cli(root, "end", bob, "--except", ids[1])
        after = (root / ".warrant" / "v3.json").read_bytes()
        return code, [ids.index(i) for i in json.loads(after)["trust"]["ended"][bob]] if before != after else None
    got = [shelf_left_out(sparse=False), shelf_left_out(), shelf_left_out("part"), shelf_left_out(late=(3,)), shelf_left_out(late=(0,))]
    check("EN25 a link that HEAD's own archive holds is followed also where the checkout leaves the file out, beside what lies there uncommitted",
          got == [(0, [0])] * 5, got)
    try:
        got = shelf_left_out(broken=True)
    except Exception as e:                               # NOSONAR S112: a crash is what the case is about
        got = type(e).__name__
    check("EN26 an archive of HEAD that Git cannot read stops the end", got == (2, None), got)

    def offline(what, then=None):
        """A source of bob's holds his one acceptance, and Git cannot read `what` of it: the end, and the end once it can."""
        r = Repo(git_init=True)
        goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
        r.commit("goal")
        git(r.root, "checkout", "-qb", "stores/bob")
        i = r.attest("bob", goal)
        if what in ("blob", "blobs"):
            r.store.put_blob(b"kept")
        r.commit("bob's")
        old = git(r.root, "rev-parse", "HEAD")
        if what == "parent":                             # origin's copy is two commits ahead, and the one between cannot be read
            i = r.attest("bob", goal)
            between = r.commit("bob's second")
            (r.root / "x").write_text("x")
            git(r.root, "update-ref", "refs/remotes/origin/stores/bob", r.commit("bob's third"))
            git(r.root, "reset", "-q", "--hard", old)
        git(r.root, "checkout", "-q", "master")
        (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "bob", "ref": "refs/heads/stores/bob", "actors": ["bob"]}]}))
        at = {"tree": ":.warrant", "blobs": ":.warrant/blobs", "file": ":.warrant/records.jsonl"}
        name = between if what == "parent" else git(r.root, "ls-tree", f"{old}:.warrant/blobs").split()[2] if what == "blob" else git(r.root, "rev-parse", old + at[what])
        obj, before = r.root / ".git" / "objects" / name[:2] / name[2:], (r.dot / "v3.json").read_bytes()
        obj.rename(r.home / "offline")
        try:
            code, _ = cli(r.root, "end", bob)
            row, = json.loads(cli(r.root, "status", "--json")[1])["sources"]
        except Exception as e:                           # NOSONAR S112: a crash is what the case is about
            code, row = type(e).__name__, {}
        same = (r.dot / "v3.json").read_bytes() == before
        (r.home / "offline").rename(obj)
        return code, same, "Git cannot read it here" in row.get("why", ""), cli(r.root, "end", bob)[0], i in json.loads((r.dot / "v3.json").read_text())["trust"]["ended"][bob]
    got = {what: offline(what) for what in ("file", "tree", "blobs", "blob", "parent")}
    check("EN29 a source whose store Git cannot read is named as unread, never read as empty, and the key does not end by it",
          got == dict.fromkeys(got, (2, True, True, 0, True)), got)

    def both(parted=False):
        """A source of bob's on his branch, a shelf and a blob with it, origin's copy one attest ahead or, `parted`, one that the branch lacks."""
        r = Repo(git_init=True)
        goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
        r.commit("goal")
        git(r.root, "checkout", "-qb", "stores/bob")
        first = [r.attest("bob", goal) for _ in range(2)]
        line = {R.rid(json.loads(x)["record"]): x for x in r.store.lines()}
        shelf = r.dot / "archive" / "s" / "records.jsonl"
        shelf.parent.mkdir(parents=True)
        shelf.write_bytes(line[first[0]])
        r.store.write_lines([x for i, x in line.items() if i != first[0]])
        r.store.put_blob(b"kept")
        base = r.commit("two of bob's, one shelved")
        r.attest("bob", goal)
        git(r.root, "update-ref", "refs/remotes/origin/stores/bob", r.commit("a third"))
        git(r.root, "reset", "-q", "--hard", base)
        if parted:
            r.t += 5
            r.attest("bob", goal)
            r.commit("another third")
        git(r.root, "checkout", "-q", "master")
        (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "bob", "ref": "refs/heads/stores/bob", "actors": ["bob"]}]}))
        return r

    r = both()
    was, silent, asked = (r.dot / "v3.json").read_bytes(), [], 0

    def ask():
        """(the code of the end and the list it wrote, what `status` holds of the source); the list as it was before after it."""
        try:
            code, _ = cli(r.root, "end", bob)
            listed = json.loads((r.dot / "v3.json").read_text())["trust"].get("ended", {}).get(bob)
            (r.dot / "v3.json").write_bytes(was)
            row, = json.loads(cli(r.root, "status", "--json")[1])["sources"]
        except Exception as e:                           # NOSONAR S112: a crash is what the case is about
            return type(e).__name__, None, {}
        return code, listed, row
    whole = ask()
    for name in git(r.root, "rev-list", "--objects", "--all").splitlines():
        name = name.split()[0]
        obj = r.root / ".git" / "objects" / name[:2] / name[2:]
        obj.rename(r.home / "hidden")
        got = ask()
        (r.home / "hidden").rename(obj)
        asked += got != whole
        if got[:2] not in (whole[:2], (2, None)) or not (got[2] == whole[2] or got[2].get("why")):
            silent.append((name[:12], got))
    check("EN31 whichever object of a repository Git cannot read, the end of a key writes what it writes with all of them or nothing, and status says the source is not read",
          whole[0] == 0 and len(whole[1]) == 3 and asked > 8 and not silent, (whole, asked, silent[:3]))
    silent, asked = [], 0
    git(r.root, "pack-refs", "--include", "refs/heads/master")
    base = r.root / ".git"
    old = r.home / "old"                                 # a Git from before 2.43, which knows no `show-ref --exists`
    old.mkdir()
    (old / "git").write_text(f'#!/bin/sh\ncase " $* " in *" --exists "*) exit 129;; esac\nexec "{shutil.which("git")}" "$@"\n')
    (old / "git").chmod(0o755)
    where = [base / "HEAD", base / "config", base / "packed-refs", *(p for p in sorted((base / "refs").rglob("*")) if p.is_file())]
    for path in where:
        real = path.read_bytes()
        for broken in (real[:-21], b"", real + b"\n[unfinished\n"):
            for by in (os.environ["PATH"], f"{old}:{os.environ['PATH']}"):
                path.write_bytes(broken)
                try:
                    with mock.patch.dict(os.environ, PATH=by):
                        got = ask()
                finally:
                    path.write_bytes(real)
                asked += got != whole
                if got[:2] not in (whole[:2], (2, None)):
                    silent.append((path.name, broken[-12:], by != os.environ["PATH"], got))
    git(r.root, "update-ref", "-d", "refs/heads/stores/bob")
    gone = [ask()]                                       # a branch that is not here is read where origin's copy is, by either Git
    with mock.patch.dict(os.environ, PATH=f"{old}:{os.environ['PATH']}"):
        gone.append(ask())
    check("EN35 whichever file by which Git finds a repository and its branches is broken, the end of a key writes what it writes with all of them or nothing",
          len(where) > 4 and asked >= 2 * len(where) and not silent and [g[:2] for g in gone] == [whole[:2]] * 2, (gone, [p.name for p in where], asked, silent[:3]))
    r = Repo(git_init=True)
    ids = [r.attest("bob", r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})) for _ in range(2)]
    r.commit("two")
    r.store.write_lines([x for x in r.store.lines() if R.rid(json.loads(x)["record"]) != ids[1]])
    was, got = (r.dot / "v3.json").read_bytes(), {}
    for name in ("HEAD", "config", "refs/heads/master", "HEAD around"):
        if name == "HEAD around":                        # another repository around it, for which Git answers when it cannot open this one
            git(r.home, "init", "-q")
            git(r.home, "commit", "-q", "--allow-empty", "-m", "around")
            name = "HEAD"
            got["alone"] = got.pop(name)
        path = r.root / ".git" / name
        real = path.read_bytes()
        path.write_bytes(real[:-21] if name != "config" else real + b"\n[unfinished\n")
        try:
            got[name] = cli(r.root, "end", bob)[0], (r.dot / "v3.json").read_bytes() == was, sorted(RMV.losses(r.root) or {})
        except Exception as e:                           # NOSONAR S112: a crash is what the case is about
            got[name] = type(e).__name__
        finally:
            path.write_bytes(real)
    check("EN36 a checkout whose HEAD Git cannot find is no store without history: the end of a key is refused, and what the history lost is said to be unread",
          got == dict.fromkeys(got, (2, True, ["unread"])), got)
    r = both(parted=True)
    got = cli(r.root, "end", bob)[0], (r.dot / "v3.json").read_bytes() == was
    git(r.root, "update-ref", "refs/remotes/origin/stores/bob", "stores/bob~1")
    check("EN32 a source whose branch here and origin's copy have parted stops the end, for one alone is read; a branch ahead of origin's copy does not",
          got == (2, True) and cli(r.root, "end", bob)[0] == 0, got)

    def absent(*but, again=False):
        """HEAD holds bob's three acceptances and the checkout's file the first alone; what his end names, or None where it is refused."""
        r = Repo(git_init=True)
        goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
        ids = [r.attest("bob", goal) for _ in range(3)]
        r.commit("three")
        if again:
            assert cli(r.root, "end", bob)[0] == 0
        r.store.write_lines([x for x in r.store.lines() if R.rid(json.loads(x)["record"]) not in ids[1:]])
        code, _ = cli(r.root, "end", bob, *(x for n in but for x in ("--except", ids[n])))
        listed = json.loads((r.dot / "v3.json").read_text())["trust"].get("ended", {}).get(bob)
        return code, listed and sorted(map(ids.index, listed))
    got = [absent(), absent(2), absent(1), absent(again=True)]
    check("EN30 a record that HEAD holds and the checkout's file lacks stops the end, but for one the end leaves out or one that is named already",
          got == [(2, None), (2, None), (0, [0]), (0, [0, 1, 2])], got)

    def left_link():
        """Codex's F13 on #898: bob's old key, his other key, the old one again; the checkout's file leaves out the link between, which HEAD holds."""
        r, other = Repo(git_init=True), K.Key.from_seed_hex("0d" * 32)
        r.trust["keys"]["bob"] = sorted([bob, other.public])
        r.write_config()
        goal, ids = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"}), []
        for n, key in enumerate((KEYS["bob"], KEYS["bob"], other, KEYS["bob"])):
            r.t += 1
            ids.append(r.append(R.record("attest", "bob", r.t, {"target": goal, "verdict": "accept", "n": n}, refs=[goal]), key))
        r.commit("four")
        r.store.write_lines([x for x in r.store.lines() if R.rid(json.loads(x)["record"]) != ids[2]])
        code, out = cli(r.root, "end", bob, "--except", ids[1])
        return code, [ids.index(i) for i in json.loads((r.dot / "v3.json").read_text())["trust"].get("ended", {}).get(bob, [])], json.loads(out or "{}").get("after_a_gap")
    got = left_link()
    check("EN33 --except follows the chain through a link of the actor's other key that HEAD holds and the checkout's file lacks", got == (0, [0], []), got)

    def unnamed(how):
        """HEAD names bob's branch as a source and the checkout does not; the end of `how`'s key: (its code, whether v3.json stands as it was, what it says)."""
        from warrant import ended as ENDED, subscriptions as SUB
        r = both()
        said = r.attest("alice", r.put("bob", "schema", SUB.STORE_SCHEMA))
        kept = list(r.store.lines())
        read = {"state": "read", "name": "bob", "actors": ["bob"], "where": ["refs/heads/stores/bob"], "roles": ["source"]}
        if how in ("record", "dropped", "apart", "moved"):
            (r.dot / "sources.json").unlink()
            if how != "apart":
                first = r.put("alice", "entity", read, SUB.SCHEMA)
        r.commit("the source, declared")
        if how == "record":
            r.store.write_lines(kept)
        elif how == "dropped":                           # a later version, which only this checkout holds, reads it no more
            r.put("alice", "entity", dict(read, state="dropped"), SUB.SCHEMA, lineage=first)
        elif how == "moved":                             # nor does one that reads another branch under the same name
            r.put("alice", "entity", dict(read, where=["refs/heads/master"]), SUB.SCHEMA, lineage=first)
        elif how == "apart":                             # HEAD holds the schema's acceptance, this checkout the declaration: neither reads it alone
            r.put("alice", "entity", read, SUB.SCHEMA)
            r.store.write_lines([x for x in r.store.lines() if x not in kept or R.rid(json.loads(x)["record"]) != said])
        elif how != "whole":
            git(r.root, "sparse-checkout", "set", "--no-cone", "/*", "!/.warrant/sources.json")
        if how == "gone":
            git(r.root, "sparse-checkout", "disable")
            git(r.root, "rm", "-q", ".warrant/sources.json")
            r.commit("no source any more")
        if how == "broken":
            name = git(r.root, "rev-parse", "HEAD:.warrant/sources.json")
            (r.root / ".git" / "objects" / name[:2] / name[2:]).unlink()
        was, said = (r.dot / "v3.json").read_bytes(), ""
        real = ENDED.unread
        def seen(*a):
            nonlocal said
            try:
                out = real(*a)
            except ENDED.Refused:
                said = "unreadable"
                raise
            said = " ".join(out)[:21]
            return out
        with mock.patch.object(ENDED, "unread", seen):
            try:
                code, _ = cli(r.root, "end", KEYS["alice"].public if how == "alice" else bob)
            except Exception as e:                       # NOSONAR S112: a crash is what the case is about
                code = type(e).__name__
        return code, (r.dot / "v3.json").read_bytes() == was, said
    got = {how: unnamed(how) for how in ("whole", "sparse", "record", "dropped", "moved", "apart", "alice", "gone", "broken")}
    check("EN34 a source of the key's actor that HEAD names and the checkout does not stops the end, named in sources.json or in a record, and no other source does",
          got == {"whole": (0, False, ""), "sparse": (2, True, "bob (HEAD names it, a"), "record": (2, True, "bob (HEAD names it, a"),
                  **{how: (2, True, "bob (HEAD names it, a") for how in ("dropped", "moved", "apart")}, "alice": (0, False, ""),
                  "gone": (0, False, ""), "broken": (2, True, "unreadable")}, got)

    def gap(keys, drop=(1,)):
        """The key of each of bob's attests by a letter, `a` the one that ends but for the first; those of `drop` are nowhere. (what counts, what is named)"""
        r, other = Repo(), K.Key.from_seed_hex("0d" * 32)
        r.trust["keys"]["bob"] = sorted([bob, other.public])
        r.write_config()
        goal, ids = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"}), []
        for n, k in enumerate(keys):
            r.t += 1
            ids.append(r.append(R.record("attest", "bob", r.t, {"target": goal, "verdict": "accept", "n": n}, refs=[goal]), KEYS["bob"] if k == "a" else other))
        r.store.write_lines([x for x in r.store.lines() if R.rid(json.loads(x)["record"]) not in {ids[n] for n in drop}])
        said = json.loads(cli(r.root, "end", bob, "--except", ids[0])[1])
        return [ids.index(i) for i in ids if i in json.loads((r.dot / "v3.json").read_text())["trust"]["ended"][bob]], [ids.index(i) for i in said["after_a_gap"]]
    got = {k: gap(k) for k in ("aaaa", "aaba", "aabbaa", "aabaab")} | {"two": gap("aabaaba", (1, 4))}
    check("EN27 the answer names the first record of the key that counts after a gap, whatever key signed the links between, and none after that one",
          got == {"aaaa": ([2, 3], [2]), "aaba": ([3], [3]), "aabbaa": ([4, 5], [4]), "aabaab": ([3, 4], [3]), "two": ([3, 6], [3, 6])}, got)


def writers_terms_cases():
    """Codex on #898: a writer goes by a trust of its own, and the store is read by its own v3.json."""
    from warrant.store import LIMITS, Refused, Store
    r, last = Repo(), []
    for n in range(LIMITS["requires"]):
        last.append(r.entity("bob", "goal@1", {"state": "open", "key": "G", "text": str(n)}, guard=R.guard(requires=last[-1:])))
    (r.root / "alice.json").write_text(json.dumps({"warrant": "trust/3", "keys": {"alice": r.trust["keys"]["alice"]}}))
    (r.root / "key").write_text(r.seed("alice").read_text())
    profile = json.loads((r.dot / "v3.json").read_text())["profile"]

    def put(dep, *more):                                  # to the store `r` is by then
        before = r.store.file.read_bytes()
        code, _ = cli(r.root, "put", "--actor", "alice", "--key", "key", "--at", str(r.t + 1), "--trust", "alice.json", "--kind", "entity", "--schema", "goal@1",
                      "--guard", json.dumps(R.guard(requires=[dep])), *more, json.dumps({"state": "open", "key": "G2", "text": "last"}))
        return code, r.store.file.read_bytes() == before, cli(r.root, "status", "--json")[0]

    def brought(dep):                                     # the same record as a line another store held
        from warrant import sources as SRC
        rec = R.record("entity", "alice", r.t + 1, {"state": "open", "key": "G2", "text": "brought"}, "goal@1", guard=R.guard(requires=[dep]))
        line, trust, held = R.line(rec, KEYS["alice"])[1], json.loads((r.root / "alice.json").read_text()), r.store.lines()
        try:
            r.store.add_lines([line], readable=(trust, None, SRC.joined(r.root)))
        except Refused:
            return "refused"
        r.store.write_lines(held)
        return "taken"
    got = [brought(last[-1]), brought(last[-2]), put(last[-1]), put(last[-2])]
    check("WB16 a record is weighed by the store's own rules too, whatever trust its writer goes by: one its reader would refuse the store for is not written",
          got == ["refused", "taken", (2, True, 0), (0, False, 0)], got)
    r = Repo()
    pr = {"state": "open", "repository": "s0fractal/warrant", "pr": 9, "title": "t", "serves": []}
    r.entity("bob", "pr-head@1", pr)
    goal = r.entity("alice", "goal@1", {"state": "open", "key": "G", "text": "one"})
    base = r.store.lines()
    r.entity("alice", "goal@1", {"state": "open", "key": "G", "text": "two"}, lineage=goal)
    alone, least = {"warrant": "trust/3", "keys": {"alice": r.trust["keys"]["alice"]}}, {"warrant": "profile/3", "roles": {}}
    schemas = [x for x in base if json.loads(x)["record"]["kind"] == "schema"]
    away = Path(tempfile.mkdtemp(dir=r.home)) / ".warrant"
    there = Store(away).init()
    there.write_lines(schemas)
    (away / "v3.json").write_text(json.dumps(dict(json.loads((r.dot / "v3.json").read_text()), profile=least)))
    said = []
    for what, body, lineage in (("a second opening", pr, None), ("a second next version", {"state": "open", "key": "G", "text": "three"}, goal), ("a third goal", {"state": "open", "key": "G3", "text": "n"}, None)):
        rec = R.record("entity", "alice", r.t + 1, body, "pr-head@1" if body is pr else "goal@1", lineage=lineage)
        for terms in (None, least):                         # no profile of the writer's, and one under which nobody's schema counts
            held = r.store.lines()
            try:
                r.store.append(rec, KEYS["alice"], alone, profile=terms)
                said.append("filed")
            except Refused as e:
                said.append(str(e).split(":")[0])
            r.store.write_lines(held)
    try:
        there.extend([R.record("entity", "alice", r.t + 1, {"state": "open", "key": "G3", "text": "n"}, "goal@1")], KEYS["alice"], r.trust, beside=r.store.snapshot())
        said.append("filed")
    except Refused as e:
        said.append(str(e).split(":")[0])
    check("WB81 nor is one that its reader would find to open a review twice or to fork a lineage; the store of a source is read by the rules of the one it stands beside, not by its own",
          said == ["BEGUN_TWICE", "INVALID", "LINEAGE_FORK", "INVALID", "filed", "INVALID", "filed"], said)
    said = {}
    for n, text in enumerate(("[" * 200000, "{", "[]", "{}", '{"trust": {}, "profile": {}}')):
        (r.dot / "v3.json").write_text(text)
        line = R.line(R.record("attest", "bob", r.t + 2 + n, {"target": last[0], "verdict": "accept"}, refs=[last[0]]), KEYS["bob"])[1]
        try:
            r.store.add_lines([line], readable=(r.trust, profile, None))
            said[text[:9]] = line in r.store.lines()
        except Exception as e:                           # NOSONAR S112: whatever stops it is the finding
            said[text[:9]] = type(e).__name__
    check("WB17 rules beside a store that nobody could go by stop no writer that has its own", set(said.values()) == {True}, said)

    r, chain = Repo(git_init=True), []
    own = r.store.lines()
    for n in range(LIMITS["requires"]):
        chain.append(r.entity("bob", "goal@1", {"state": "open", "key": "G", "text": str(n)}, guard=R.guard(requires=chain[-1:])))
    git(r.root, "update-ref", "refs/heads/stores/bob", r.commit("a chain at its limit, in a source"))
    r.store.write_lines(own)
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "bob", "actors": ["bob"], "ref": "refs/heads/stores/bob"}]}))
    (r.root / "alice.json").write_text(json.dumps({"warrant": "trust/3", "keys": {"alice": r.trust["keys"]["alice"]}}))
    (r.root / "key").write_text(r.seed("alice").read_text())
    got = [brought(chain[-1]), brought(chain[-2]), put(chain[-1]), put(chain[-2])]
    check("WB18 and with the sources the store's own readers read beside it", got == ["refused", "taken", (2, True, 0), (0, False, 0)], got)


def _refusal(f, *a):
    from warrant import intoto
    try:
        return f(*a)["verdict"]
    except intoto.Refused as e:
        return e.code


def first_signer_cases():
    """How the first signers of a repository's store come in: `warrant init` leaves a v3.json that trusts nobody, and no command changed it."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(os.path.realpath(tmp))
        root, seeds = home / "repo", home / "keys"
        root.mkdir(), seeds.mkdir()
        git(root, "init", "-q")
        for who in ("alice", "bob", "carol"):
            (seeds / who).write_text(KEYS[who].seed_hex())
        (root / "inside").write_text(KEYS["bob"].seed_hex())
        rules = root / ".warrant" / "v3.json"
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            def run(*argv):
                try:
                    return cli(root, *argv)[0], cli.err
                except subprocess.CalledProcessError as e:          # a traceback, to who ran it
                    return 1, str(e)
            try:                                        # asked by the store's own path: the command would look for one in the directories above
                early = CLI._enrol(str(root / ".warrant"), {"alice": {KEYS["alice"].public}}, {})
            except (Refused, OSError) as e:
                early = str(e)
            early = early, (root / ".warrant").exists()
            run("init")
            nothing_merged = run("unread")
            sign = ("--actor", "alice", "--key", str(seeds / "alice"))
            unbound = run("bootstrap", *sign)
            made = [run("trust", "--bind", f"alice={seeds / 'alice'}", "--role", "schema/author=alice"), run("bootstrap", *sign),
                    run("trust", "--bind", f"bob={seeds / 'bob'}", "--role", "schema/author=bob", "--role", "roadmap/acceptor=bob"),
                    run("trust", "--bind", f"bob={seeds / 'carol'}")]          # a second key of bob's
            said, held = cli(root, "trust", "--bind", f"bob={seeds / 'carol'}")[1], json.loads(rules.read_bytes())
            alone = run("trust", "--trust", "alone.json", "--bind", f"bob={seeds / 'bob'}"), run("attest", "0" * 64, "--trust", "alone.json", *sign)
            doc = json.loads(rules.read_bytes())
            before = rules.read_bytes()
            bad = {"no key": run("trust", "--role", "roadmap/acceptor=ghost"), "in the repository": run("trust", "--bind", f"bob={root / 'inside'}"),
                   "nothing": run("trust"), "no actor": run("trust", "--role", "roadmap/acceptor"),
                   "a role in a trust file": run("trust", "--trust", "t.json", "--bind", f"bob={seeds / 'bob'}", "--role", "r=bob"),
                   "no keys in a trust file": run("trust", "--trust", "t.json"), "a role alone in a trust file": run("trust", "--trust", "t.json", "--role", "r=bob"),
                   "no role": run("trust", "--role", "=bob"), "no name of an actor": run("trust", "--bind", f"b\tb={seeds / 'bob'}")}
            try:                                        # no option of `trust` names one; its own guard is asked
                bad["a store alone"] = CLI._enrol(str(shutil.copytree(root / ".warrant", home / "alone")), {"bob": {KEYS["bob"].public}}, {}), ""
            except Refused as e:
                bad["a store alone"] = 2, str(e)
            kept = rules.read_bytes() == before and not (root / "t.json").exists()
        r = Repo()
        doc3 = json.loads((r.dot / "v3.json").read_text())
        r.put("bob", "entity", dict(doc3, state="in force"), GT.RULES)
        with mock.patch.dict(os.environ, {"HOME": str(r.home)}):
            signed = cli(r.root, "trust", "--bind", f"bob={r.seed('alice')}")[0], cli.err
        same = json.loads((r.dot / "v3.json").read_text()) == doc3
        broken = Repo()
        (broken.dot / "v3.json").write_text(json.dumps(dict(doc3, trust={"keys": []})))
        was = (broken.dot / "v3.json").read_bytes()
        with mock.patch.dict(os.environ, {"HOME": str(broken.home)}):
            broke = cli(broken.root, "trust", "--bind", f"bob={broken.seed('alice')}")[0], cli.err, (broken.dot / "v3.json").read_bytes() == was
    check("FS1 `warrant trust` without --trust adds a key and a role to this repository's v3.json, and takes out none that is there; the store it says is ready takes the schemas",
          [c for c, _ in made] == [0] * 4 and doc["trust"]["keys"] == {"alice": [KEYS["alice"].public], "bob": sorted(KEYS[w].public for w in ("bob", "carol"))}
          and doc["profile"]["roles"] == {"roadmap/acceptor": ["bob"], "schema/author": ["alice", "bob"]}, (made, doc))
    check("FS2 a role for whom no key is bound, a seed kept in the repository, half an option and an empty call are refused, and nothing is written",
          {k: c for k, (c, _) in bad.items()} == dict.fromkeys(bad, 2) and kept and "ghost" in bad["no key"][1] and "outside the repository" in bad["in the repository"][1]
          and "nothing to write" in bad["nothing"][1] and "--role ROLE=ACTOR" in bad["nothing"][1] and "nothing to write" in bad["a role alone in a trust file"][1]
          and "--role" not in bad["a role alone in a trust file"][1] and all("ROLE=ACTOR" in bad[k][1] and "no key" not in bad[k][1] for k in ("no actor", "no role"))
          and "--role goes into" in bad["a role in a trust file"][1] and "for a store alone" in bad["a store alone"][1], (bad, kept))
    check("FS3 a store whose rules are signed records takes no key this way, nor does a directory with no store, where none is made",
          signed[0] == 2 and "rules@1" in signed[1] and same and "`warrant init`" in early[0] and not early[1], (signed, early))
    check("FS5 `trust` prints the rules as they now stand, or the trust file it wrote; rules that are not well formed take no key and stay as they are; who signs under a trust file of their own is "
          "not told to change a store", said and json.loads(said) == {k: held[k] for k in ("trust", "profile")} and alone[0][0] == 0 and broke[0] == 2 and "Traceback" not in broke[1] and broke[2]
          and alone[1][0] == 2 and "does not bind this key" in alone[1][1] and "whoever owns" not in alone[1][1], (said, alone, broke))
    check("FS4 a signer whom the store does not know is told how they come in; `unread` of a repository with no commit says so",
          unbound[0] == 2 and "warrant trust --bind" in unbound[1] and nothing_merged[0] == 2 and "NO_COMMIT" in nothing_merged[1], (unbound, nothing_merged))


def newcomer_cases():
    """What a fresh agent with the package and no documents met on its way to a first closure (experiments/flow's first run, 2027-01-01)."""
    r = Repo(git_init=True)
    acc = ("--actor", "bob", "--key", str(r.seed("bob")))
    mine = ("--actor", "alice", "--key", str(r.seed("alice")))

    def run(*argv):
        code, out = cli(r.root, *argv)
        return code, out, cli.err

    def roadmap(*argv):
        return run("roadmap", *argv)
    with mock.patch.dict(os.environ, {"HOME": str(r.home)}):
        none = roadmap("oblige", "--goal", "G1", "--statement", "s", *mine)
        words = shlex.split(none[2].partition("a goal is a record: warrant ")[2])
        made = run(*[{"ACTOR": "alice", "SEED": str(r.seed("alice"))}.get(w, w) for w in words]) if words else None
        owed = roadmap("oblige", "--goal", "G1", "--statement", "s", *mine)
        ob = next((L for L, lin in r.report()["lineages"].items() if lin["schema"] in RM.OBLIGATIONS), "0" * 64)
        short = roadmap("close", "--obligation", ob[:12], "--established", "e", *mine), roadmap("close", "--obligation", ob, "--evidence", ob[:12], *mine)
        few = roadmap("close", "--obligation", ob[:7], "--established", "e", *mine)
        roadmap("close", "--obligation", ob, "--ref", "src/notes.py", "--established", "e", *mine)
        done = r.report()["lineages"].get(ob, {"leaf": "0" * 64})["leaf"]
        waiting = run("show", done)[1]
        half = run("attest", done[:12], *acc)
        run("attest", done, *acc)
        stands = run("show", done)[1]
        quiet = roadmap("due", "--actor", "alice")
        r.put("bob", "challenge", {"target": done, "statement": "it is not so"}, refs=[done])
        claim = r.entity("alice", "claim@1", {"id": "C", "state": "backed", "source": "s", "section": "s", "text": "t", "witnesses": [], "mutants": []})
        r.attest("carol", claim), r.put("carol", "challenge", {"target": claim, "statement": "not backed"}, refs=[claim])
        aim = next((L for L, lin in r.report()["lineages"].items() if lin["schema"] == RM.GOAL), "0" * 64)
        told, others = roadmap("due", "--actor", "alice"), roadmap("due", "--actor", "bob")
        fell = run("show", done)[1]
        schema = run("show", r.report()["schemas"][RM.GOAL])[1]
        stateless = run("show", r.put("dave", "schema", {"name": "note@1", "fields": {"text": "str"}, "states": None, "closed": [], "successors": {}}))
        first = run("show", ob)[1]
        wrong = roadmap("close", "--obligation", aim, "--established", "e", *mine)
        by_hand = {k: run("put", "--kind", "entity", "--schema", s, json.dumps(b), *more, *mine) for k, s, b, more in (
            ("in serves", "obligation@1", {"state": "open", "statement": "s", "serves": [aim]}, ()), ("nowhere", "obligation@1", {"state": "open", "statement": "s2", "serves": [ob]}, ()),
            ("in answers", "obligation@1", {"state": "open", "statement": "s3", "serves": [], "answers": aim}, ()), ("another thing", "goal@1", {"state": "open", "key": "G2", "text": "t"}, ()))}
        lone = json.loads(by_hand["nowhere"][1])["record"]
        by_hand["a next version"] = run("put", "--kind", "entity", "--schema", "obligation@1", json.dumps({"state": "open", "statement": "s4", "serves": [ob]}), "--lineage", lone, *mine)
    bare = Repo()
    with mock.patch.dict(os.environ, {"HOME": str(bare.home)}):
        alone = cli(bare.root, "put", "--kind", "entity", "--schema", "obligation@1", '{"state": "open", "statement": "s", "serves": []}', "--actor", "alice", "--key", str(bare.seed("alice"))), cli.err
    check("NC9 an obligation filed by hand that answers no goal is filed, and it says so: which member names the goal, where it was put in `serves`, or which goals there are; not of one that answers a goal, a next "
          "version, another schema, or in a store with no goal", all(x[0] == 0 for x in by_hand.values()) and "G1 stands in `serves`" in by_hand["in serves"][2] and "one of G1" in by_hand["nowhere"][2]
          and not any("no goal" in by_hand[k][2] for k in ("in answers", "a next version", "another thing")) and alone[0][0] == 0 and "no goal" not in alone[1], (by_hand, alone))
    ids = ["ab" * 32, "cd" * 32, "cd" * 31 + "00"]
    begun = [SHP.whole_of(w, ids) for w in ("ab" * 4, "ab" * 4 + "a", "ab" * 3 + "a", "ab" * 32, "cd" * 5)]
    names = "names none, so no later edit"
    check("NC1 the refusal of a goal that is not there gives the command that files one, and that command as printed files it",
          none[0] != 0 and made and made[0] == 0 and owed[0] == 0, (none, made, owed))
    check("NC2 an act given the beginning of an id is refused with the whole id it begins; fewer than 8 digits are told none",
          all(x[0] != 0 and ob in x[2] for x in short) and ob not in few[2] and half[0] == 2 and done in half[2], (short, few, half))
    check("NC3 `show` says of accepted work whose acceptance names no files that no edit makes it STALE, and says it of nothing that is not relied on",
          names in stands and names not in waiting and names not in fell, (waiting, stands, fell))
    check("NC4 `due` tells an actor of their own goals and obligations that somebody objected to, and nobody else",
          ob[:12] in told[2] and r.report()["lineages"][claim]["reliance"] == "CHALLENGED" and claim[:12] not in told[2] and "objected" not in quiet[2] + others[2], (quiet, told, others))
    check("NC6 eight digits are enough to be told the whole id, seven are not; nor is anything said of an id that is whole, or that begins two",
          [bool(x) for x in begun] == [True, True, False, False, False] and "begins" not in wrong[2] and "is not an obligation" in wrong[2], (begun, wrong))
    check("NC7 `show` of a version that a later one followed names the later", f"leaf {done[:12]}" in first and "this version" not in first, first)
    check("NC8 `show` of a schema that has no states names none", stateless[0] == 0 and "members: text (str)" in stateless[1] and "states" not in stateless[1], stateless)
    check("NC5 `show` of a schema gives its name, its members and its states", all(w in schema for w in ("name: goal@1", "key (", "states: ", "open")), schema)


def own_repository_cases():
    """docs/AGENT.md's walk in a repository of one's own, run as the page has it, and what its acceptance then says of the files."""
    page = (ROOT / "docs" / "AGENT.md").read_text().split("## In your own repository, to the first accepted work", 1)[1]
    block = page.split("```sh\n", 1)[1].split("```", 1)[0]
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(os.path.realpath(tmp))
        root, bin_ = home / "repo", home / "bin"
        (root / "src").mkdir(parents=True), bin_.mkdir()
        git(root, "init", "-q", "-b", "master"), git(root, "config", "user.email", "t@t"), git(root, "config", "user.name", "t")
        note = root / "src" / "notes.py"
        note.write_text("a = 1\n"), (root / "src" / "other.py").write_text("b = 1\n")
        git(root, "add", "-A"), git(root, "commit", "-qm", "1")
        (bin_ / "warrant").write_text(f'#!/bin/sh\nexec "{sys.executable}" -B -m warrant "$@"\n'), (bin_ / "warrant").chmod(0o755)
        env = {"HOME": str(home), "PATH": f"{bin_}:{Path(sys.executable).parent}:{os.environ['PATH']}", "PYTHONPATH": str(Path(CLI.__file__).resolve().parents[1]), "PYTHONDONTWRITEBYTECODE": "1"}
        ran = subprocess.run(["bash", "--noprofile", "--norc", "-eu", "-o", "pipefail", "-c", block + '\necho "WORK=$WORK DONE=$DONE"\n'], cwd=root, env=env, capture_output=True, text=True)
        work, done = (re.search(r"WORK=([0-9a-f]{64}) DONE=([0-9a-f]{64})", ran.stdout) or [None, "0" * 64, "0" * 64]).groups() if "WORK=" in ran.stdout else ("0" * 64, "0" * 64)
        seeds = home / ".warrant"
        kept = seeds.is_dir() and stat.S_IMODE(seeds.stat().st_mode)
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            def run(*argv):
                code, out = cli(root, *argv)
                return code, out + cli.err

            def show(i):
                return run("show", i)[1]
            you, me = ("--actor", "you", "--key", str(seeds / "you.seed")), ("--actor", "me", "--key", str(seeds / "me.seed"))
            stands = show(done)
            note.write_text("a = 2\n")
            unsaved = show(done), run("attest", done, "--file", "src/notes.py", *you)
            git(root, "commit", "-qam", "2")
            stale = show(done)
            lines = (root / ".warrant" / "records.jsonl").read_bytes()
            bad = {"no such": run("attest", done, "--file", "src/none.py", *you), "objects": run("attest", done, "--file", "src/notes.py", "--body", '{"verdict": "reject"}', *you),
                   "two lists": run("attest", done, "--file", "src/notes.py", "--body", '{"verdict": "accept", "files": {}}', *you),
                   "two commits": run("attest", done, "--file", "src/notes.py", "--body", '{"verdict": "accept", "commit": "x"}', *you)}
            shutil.copytree(root / ".warrant", home / "alone" / "store"), (home / "alone" / "a").write_text("a")
            bad["a store alone"] = cli(home / "alone", "attest", done, "--store", "store", "--file", "a", *you)[0], cli.err
            bare = home / "bare"
            bare.mkdir(), git(bare, "init", "-q"), shutil.copytree(root / ".warrant", bare / ".warrant"), (bare / "a").write_text("a")
            bad["no commit"] = cli(bare, "attest", done, "--file", "a", *you)[0], cli.err
            same = (root / ".warrant" / "records.jsonl").read_bytes() == lines
            unseen = {}
            for name, flag in (("other.py", "assume-unchanged"), ("notes.py", "skip-worktree")):     # an index told not to look calls the file clean
                was = (root / "src" / name).read_text()
                git(root, "update-index", f"--{flag}", f"src/{name}"), (root / "src" / name).write_text("z = 9\n")
                unseen[flag] = git(root, "status", "--porcelain"), run("attest", done, "--file", f"src/{name}", *you)[0]
                (root / "src" / name).write_text(was), git(root, "update-index", f"--no-{flag}", f"src/{name}")
            unseen["nothing filed"] = ("", 2 if (root / ".warrant" / "records.jsonl").read_bytes() == lines else 0)
            os.symlink("other.py", root / "src" / "way"), (root / "src" / "crlf.txt").write_bytes(b"a\r\n"), (root / ".gitattributes").write_text("*.txt text eol=crlf\n")
            git(root, "add", "-A"), git(root, "commit", "-qm", "3")
            odd = run("attest", done, "--file", "src/way", "--file", "src/crlf.txt", *you)
            code, out = cli(root / "src", "attest", done, "--file", "notes.py", "--file", "other.py", "--id", *you)
            again = Store(root / ".warrant").snapshot().lines.get(out.strip(), [{"record": {"body": {}}}])[0]["record"]["body"]
            fresh = show(done)
            second = run("roadmap", "oblige", "--goal", "G1", "--statement", "more", *me)[1]
            more = json.loads(second)["filed"][0] if second.startswith("{") else "0" * 64
            closed = run("roadmap", "close", "--obligation", more, "--established", "e", *me)[1]
            waits = json.loads(closed)["filed"][0] if closed.startswith("{") else "0" * 64
            pending = show(waits), run("envelope", waits)[1]
            unheard, followed = run("envelope", more)[1], run("envelope", work)[1] + run("envelope", done)[1]
            new = run("key", "--out", str(home / "new" / "x.seed")), (home / "new" / "x.seed").exists() and stat.S_IMODE((home / "new" / "x.seed").stat().st_mode)
            slip = run("key", "--out", str(home / "no" / "such" / "x.seed"))
            made_slip = (home / "no").exists()
    check("OR1 the walk docs/AGENT.md gives for a repository of one's own runs as written, from a home directory with nothing in it, to work that may be relied on; the seeds' folder is the owner's alone",
          ran.returncode == 0 and "done, ELIGIBLE (this version)" in stands and "names none" not in stands and kept == 0o700, (ran.returncode, ran.stdout[-600:], ran.stderr[-600:], stands, kept))
    check("OR2 `attest --file` names the bytes HEAD holds at each path, from whatever directory it is asked: with other bytes committed there the work reads STALE, until it is accepted on them",
          "STALE" in stale and code == 0 and sorted(again.get("files", {})) == ["src/notes.py", "src/other.py"] and len(again.get("commit", "")) == 40 and "done, ELIGIBLE" in fresh, (stale, code, out, again, fresh))
    check("OR3 a file whose bytes lie here uncommitted, a path HEAD has not, and a body that is no acceptance or has files of its own are refused, and nothing is filed",
          unsaved[1][0] == 2 and "commit it first" in unsaved[1][1] and {k: c for k, (c, _) in bad.items()} == dict.fromkeys(bad, 2) and "src/none.py" in bad["no such"][1] and same
          and "no repository's" in bad["a store alone"][1] and "no commit to read" in bad["no commit"][1], (unsaved, bad, same))
    check("OR6 `--file` reads the bytes that lie here, not what Git's status says of them: one that the index is told not to look at is refused when it was edited, and nothing is filed; "
          "a link, and a file that Git keeps with other line ends, are accepted as they are", [c for _, c in unseen.values()] == [2, 2, 2] and not any("src/" in s for s, _ in unseen.values()) and odd[0] == 0, (unseen, odd))
    check("OR4 a closure nobody accepted is not called ELIGIBLE: `show` and `envelope` say that the answer is of the version in force, and that this one is not",
          f"open, ELIGIBLE (of version {more[:12]}, the one in force; this version is not)" in pending[0] and f"ELIGIBLE (of version {more[:12]}, not this one)" in pending[1]
          and not any("not this one" in x for x in (stands, unheard, followed)), (pending, unheard, followed))
    check("OR5 `key --out` makes the one folder that a new machine lacks, and no path that is a slip; the seed is its owner's alone to read", slip[0] == 2 and not made_slip and new[0][0] == 0 and new[1] == 0o600, (slip, new))


def unheard_acceptance_cases():
    """An acceptance that moves nothing is filed as any other, and `warrant attest` says so: a newcomer who accepted their own work
    saw an id and exit code 0, and nothing more."""
    r = Repo(git_init=True)
    doc = JCS.parse((r.dot / "v3.json").read_bytes())
    doc["profile"]["roles"]["roadmap/acceptor"] = ["bob"]
    (r.dot / "v3.json").write_text(json.dumps(doc))
    done = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []})
    goal = r.entity("alice", "goal@1", {"state": "open", "text": "t", "key": "G1"}, guard=None)

    def told(who, target, *more):
        with mock.patch.dict(os.environ, {"HOME": str(r.home)}):          # a seed is read from under the home alone
            code, out = cli(r.root, "attest", "--actor", who, "--key", str(r.seed(who)), *more, target)
        return code, len(json.loads(out)["record"]) if out else out, cli.err
    (r.root / "trust.json").write_text(json.dumps(doc["trust"]))
    (r.root / "trust.json").write_text(json.dumps(doc["trust"]))
    on_none, on_an_act = told("carol", "0" * 64), told("carol", r.attest("carol", goal))
    (r.root / "alone").mkdir(), shutil.copy(r.dot / "records.jsonl", r.root / "alone")
    unruled = told("carol", done, "--trust", "trust.json", "--store", "alone")
    own, other, no = told("alice", done), told("carol", done), told("carol", done, "--body", '{"verdict": "refuse"}')
    bare = told("alice", done, "--trust", "trust.json")
    free, heard = told("alice", goal), told("bob", done)
    check("UH1 an acceptance of one's own version, or by an actor with no role in its guard, is filed and said to count for nothing",
          all(x[:2] == (0, 64) for x in (own, other, bare)) and "their own version" in own[2] and "their own version" in bare[2]
          and "carol holds none of its roles" in other[2] and "waits for 1 attest(s) by roadmap/acceptor" in own[2], (own, other, bare))
    check("UH2 nothing is said of another verdict or of a version that waits for nobody, and of an acceptance that counts only that it names no file",
          free == no == (0, 64, "") and heard[:2] == (0, 64) and heard[2].startswith("note: it names no file"), (heard, free, no))
    check("UH4 nor of one whose target is not here or is no version, or where only a trust is given, which names no roles",
          on_none == on_an_act == unruled == (0, 64, ""), (on_none, on_an_act, unruled))
    empty = Path(tempfile.mkdtemp())
    code, _ = cli(empty, "status", "--store", ".warrant")
    check("UH3 where there is no store yet, status names the command that makes one", code == 2 and "`warrant init`" in cli.err, cli.err)


def named_by_bytes_cases():
    """removed._named reads a record's id from its line's bytes, so that a source's archives are not parsed line by line."""
    r = Repo(git_init=True)
    g = r.entity("alice", "goal@1", {"state": "open", "text": ',"sig":null}', "key": "G1"})
    r.attest("bob", g, a={"sig": None, "z": 1}, sig={"sig": "x", "t": ["}", ',"sig":{']}, z="\u0457\n")
    r.attest("carol", g)
    from warrant import removed as RMV
    from warrant.store import _line_id
    raws = (r.dot / "records.jsonl").read_bytes().splitlines()
    want = {raw: _line_id(raw)[0] for raw in raws}
    now = RMV.Now(Store(r.dot).snapshot(), JCS.parse((r.dot / "v3.json").read_bytes())["trust"])
    check("RM22 a record's id read from its line's bytes is the one the parser gives, whatever members of the record are called",
          len(raws) >= 3 and all(RMV._named(raw) == RMV._named(raw + b"\n") == i for raw, i in want.items())
          and now.among(raws, {g}) == now.among(raws, {g}, {"alice"}) == {g} and now.among(raws, {g}, {"bob"}) == set()
          and RMV._signed(now.snap, now.trust, raws[0]) == g and RMV._signed(now.snap, now.trust, raws[0][:-9]) is None, want)


def removed_records_cases():
    """`warrant status` names a signed record that this checkout's history held and no store read here holds (SIG-5). Observed
    2026-12-25: an acceptance cut from the middle of its writer's chain reopened an obligation, and status said nothing."""
    r = Repo(git_init=True)
    f = r.dot / "records.jsonl"
    goal = r.entity("alice", "goal@1", {"state": "open", "text": "t", "key": "G1"})
    r.commit("a goal")
    one, two = r.attest("bob", goal), r.attest("bob", goal, note="again")
    r.commit("two acceptances")

    def st(root=r.root):
        with contextlib.chdir(root):
            a = CLI._parser().parse_args(["status"])
            got = CLI.status(a)
            return got["removed"], [x for x in CLI.render(got).splitlines() if x.startswith("removed") or "taken out" in x]

    def cut(*ids):
        """The store without these records; what it was before."""
        was = f.read_bytes()
        f.write_bytes(b"".join(x + b"\n" for x in was.split(b"\n") if x and R.rid(json.loads(x)["record"]) not in ids))
        return was

    def head():
        return git(r.root, "rev-parse", "HEAD").strip()
    whole, said = st()
    check("RM1 a store that lost nothing says that nothing its commits held is missing",
          whole == {"records": [], "archived": 0, "shallow": False} and len(said) == 1 and "no signed record" in said[0], (whole, said))
    was = cut(one)
    here = st()
    r.commit("one gone")
    at = head()
    mid = st()
    check("RM2 an acceptance cut from the middle of its writer's chain is named with its writer and its target, before the change is "
          "committed and after, by the commit that took it out",
          [(x["id"], x["commit"]) for x in here[0]["records"]] == [(one, None)] and "not committed" in here[1][1]
          and [(x["id"], x["actor"], x["verdict"], x["target"], x["commit"]) for x in mid[0]["records"]] == [(one, "bob", "accept", goal, at)]
          and f"{one[:12]}  accept of {goal[:12]} by bob, taken out by {at[:12]}" in mid[1][1], (here, mid))
    (r.root / "x.txt").write_text("later\n")
    r.commit("later work")
    git(r.root, "checkout", "-q", "-b", "side")
    cut(two)
    r.commit("the head of the chain gone")
    git(r.root, "checkout", "-q", "master")
    git(r.root, "merge", "-q", "--no-ff", "side", "-m", "Merge pull request #8")
    both = st()[0]["records"]
    check("RM3 so is one at the head of its chain, which leaves no broken link, by the merge that brought the loss in, and the earlier loss is "
          "still named under its own commit",
          [(x["id"], x["commit"]) for x in both] == [(one, at), (two, head())], both)
    plain = Path(tempfile.mkdtemp()) / "shallow"
    git(r.root, "clone", "-q", "--depth", "1", f"file://{r.root}", str(plain))
    part = st(plain)
    bare = Path(tempfile.mkdtemp()) / "plain"
    shutil.copytree(r.dot, bare / ".warrant")
    check("RM4 a shallow clone says that it does not see what went before its first commit; a store outside Git says nothing of it",
          part[0] == {"records": [], "archived": 0, "shallow": True} and "shallow" in part[1][0] and st(bare) == (None, []), (part, st(bare)))
    lines = [x + b"\n" for x in was.split(b"\n") if x]
    lost = {R.rid(json.loads(x)["record"]): x for x in lines}
    f.write_bytes(b"".join(x for x in lines if R.rid(json.loads(x)["record"]) != two))
    shelf = r.dot / "archive" / "2027-01"
    shelf.mkdir(parents=True)
    (shelf / "records.jsonl").write_bytes(lost[two])
    r.commit("one is back, the other on the shelf")
    back, shelved = st()[0]["records"], st()
    doc = json.loads(lost[one])
    doc["record"]["body"]["note"] = "never signed"
    forged = JCS.canon(doc) + b"\n"
    kept = f.read_bytes()
    f.write_bytes(kept + forged)
    r.commit("a line in bob's name")
    f.write_bytes(kept)
    r.commit("and out again")
    check("RM5 a record that is back is not missing, nor is a line that no trusted key signed; one moved to this store's own archive is counted apart",
          back == [] and st()[0]["records"] == [] and shelved[0]["archived"] == 1 and "1 lie(s) in this store's own archive" in shelved[1][0], (back, shelved, st()))
    git(r.root, "checkout", "-q", "--orphan", "stores/shelf")
    (shelf / "records.jsonl").replace(r.home / "shelved")
    git(r.root, "rm", "-rq", "--cached", ".")
    git(r.root, "clean", "-fdq")
    shelf.mkdir(parents=True)
    (shelf / "records.jsonl").write_bytes(lost[two])
    r.commit("a source with a shelf")
    git(r.root, "checkout", "-q", "master")
    git(r.root, "rm", "-rq", ".warrant/archive")
    r.commit("the shelf is the source's")
    gone = [x["id"] for x in st()[0]["records"]]
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "shelf", "ref": "refs/heads/stores/shelf", "actors": ["bob"]}]}))
    check("RM6 one that moved to the archive of a declared source is not missing, and is when no source is declared",
          gone == [two] and st()[0]["records"] == [], (gone, st()))
    from warrant import removed as RMV
    shown = lambda: [{"problem": None, "at": 1, "log": "l", "index": 0, "record": two, "env": json.loads(lost[two])}]       # noqa: E731
    at = git(r.root, "rev-parse", "refs/heads/stores/shelf").strip()
    got = [[x["id"] for x in RMV.lost(r.root, shown(), r.store.snapshot(), r.trust, s)["lost"]] for s in ((), [(at, ["alice"])], [(at, ["bob"])])]
    check("DL24 a record a log was shown is not lost while a source's archive holds it, if that source may speak for its actor", got == [[two], [two], []], got)
    each = [{"id": f"{n:064x}", "kind": "attest", "actor": "bob", "at": n, "commit": None, "log": "l", "index": n} for n in range(21)]
    told = [[a for _, a in RMV.lost_rows({"held": 3, "archived": 0, "lost": each[:n], "refused": []})] for n in (1, 20, 21)]
    gone = [[a for _, a in RMV.rows({"records": each[:n], "archived": 0, "shallow": False})] for n in (1, 20, 21)]
    check("DL28 of what was lost the reader is told how many, the first twenty by name, and how many more there are",
          [(x[1], len(x)) for x in told] == [(f"{n} signed record(s) a log was shown are in no store read here:", k) for n, k in ((1, 3), (20, 22), (21, 23))]
          and [len(x) for x in gone] == [2, 21, 22] and told[2][-1] == gone[2][-1] == "and 1 more: --json lists them"
          and all(e["id"][:12] in a for x, k in ((told[2], 2), (gone[2], 1)) for e, a in zip(each[:20], x[k:], strict=False)), (told[2], gone[2]))
    new = Path(tempfile.mkdtemp())
    git(new, "init", "-q")
    check("DL25 a checkout with no commit yet has no history to read, which is no failure to read it", RMV.losses(new) is None, RMV.losses(new))
    shutil.rmtree(new, ignore_errors=True)


class _Log:
    """A transparency log on loopback with rekor-tiles' one write address, whose tree lies in this process. `bend(answer, n)` changes what it answers."""

    def __init__(self):
        self.bodies, self.asked, self.bend = [], [], lambda a, n: a
        log = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with log.lock:
                    n = len(log.asked)
                    log.asked.append((self.path, asked))
                    a = log.bend(log.take(asked), n)
                code, a = a if isinstance(a, tuple) else (201, a)
                self.send_response(code)
                if code == 302:
                    self.send_header("Location", f"http://127.0.0.1:{self.server.server_address[1]}/elsewhere")
                self.end_headers()
                self.wfile.write(a if isinstance(a, bytes) else json.dumps(a).encode())

            def do_GET(self):
                log.asked.append((self.path, None))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass
        self.lock = threading.Lock()
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def take(self, asked):
        hr = asked["hashedRekordRequestV002"]
        self.bodies.append(entry_of(base64.b64decode(hr["digest"])))
        return logged(self.bodies, len(self.bodies) - 1)


def shown_store_cases():
    """What a log was shown, held against the store (warrant.removed.lost), and the command that shows (warrant_agent/tlog.py)."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from warrant_agent import tlog as SHOW
    r = Repo(git_init=True)
    goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g", "horizon": "h"})
    one, two = r.attest("bob", goal), r.attest("bob", goal, statement="again")
    r.commit("a goal, accepted twice")
    log = _Log()
    (r.root / "logs.json").write_text(json.dumps({"warrant": "logs/1", "logs": {LOG: LOG_KEY.public}}))
    f = r.dot / "records.jsonl"

    def show(*more, out="shown.jsonl", url=None, name=LOG, root=r.root):
        said, err = io.StringIO(), io.StringIO()
        with contextlib.chdir(root), contextlib.redirect_stdout(said), contextlib.redirect_stderr(err):
            try:
                code = SHOW.main(["--root", str(root), "show", *more, "--log", url or log.url, *(["--name", name] if name else []), "--logs", "logs.json", "--out", out])
            except Exception as e:                       # NOSONAR: a traceback is no refusal
                return repr(e), None, ""
        return code, json.loads(said.getvalue() or "null"), err.getvalue()

    def st(root=r.root, shown="shown.jsonl", *more):
        with contextlib.chdir(root):
            got = CLI.status(CLI._parser().parse_args(["status", *(["--shown", shown, "--logs", "logs.json"] if shown else []), *more]))
        return got["shown"], CLI.render(got)

    def cut(root, *ids):
        g = root / ".warrant" / "records.jsonl"
        g.write_bytes(b"".join(x + b"\n" for x in g.read_bytes().split(b"\n") if x and R.rid(json.loads(x)["record"]) not in ids))
    try:
        code, said, _ = show("--accepts")
        rows = TL.read((r.root / "shown.jsonl").read_bytes(), {LOG: LOG_KEY.public})
        wire, recs = json.dumps(log.asked), RP.Repo(r.root).report()["_recs"]

        def told(asked, i):
            """Whether `asked` says the digest of record `i`, a key, and that key's signature of the digest, and has no other member: a name is not looked for in the text, where
            three letters of a random key's base64 are one now and then (CI on #914, 2026-12-30)."""
            hr = asked["hashedRekordRequestV002"]
            by = hr["signature"]["verifier"]
            if asked != {"hashedRekordRequestV002": {"digest": base64.b64encode(TL.digest(recs[i])).decode(), "signature": {"content": hr["signature"]["content"], "verifier": {
                "publicKey": {"rawBytes": by["publicKey"]["rawBytes"]}, "keyDetails": "PKIX_ECDSA_P256_SHA_256"}}}}:
                return False
            key = serialization.load_der_public_key(base64.b64decode(by["publicKey"]["rawBytes"]))
            key.verify(base64.b64decode(hr["signature"]["content"]), TL.message(recs[i]), ec.ECDSA(hashes.SHA256()))         # raises where it does not hold
            return True
        check("LG1 every acceptance of the store is shown and the log's answers kept, each beside its line; the log is told the digest and a key made for the entry, "
              "and neither text, actor nor key of the record",
              code == 0 and {x["record"] for x in said["shown"]} == {one, two} == {g["record"] for g in rows} and all(g["problem"] is None for g in rows)
              and [p for p, _ in log.asked] == ["/api/v2/log/entries"] * 2 and not any(x in wire for x in (one, two, goal, KEYS["bob"].public, KEYS["bob"].id))
              and any(all(told(a, i) for (_, a), i in zip(log.asked, order, strict=True)) for order in ((one, two), (two, one)))
              and len({a["hashedRekordRequestV002"]["signature"]["verifier"]["publicKey"]["rawBytes"] for _, a in log.asked}) == 2, (code, said))
        again = show("--accepts")
        other = show(goal)
        check("LG2 what the file has from that log is not shown again, and more is appended", again[0] == 0 and again[1]["shown"] == [] and len(log.asked) == 3
              and other[1]["shown"][0]["record"] == goal and len((r.root / "shown.jsonl").read_bytes().splitlines()) == 3, (again, other))
        whole = st()
        check("LG3 a store that holds all a log was shown says so, and one asked about no log says nothing of it",
              whole[0] == {"held": 3, "archived": 0, "lost": [], "refused": []} and "none a log was shown is missing" in whole[1] and st(shown=None)[0] is None
              and "shown" not in st(shown=None)[1], whole[0])
        was = f.read_bytes()
        away = Path(tempfile.mkdtemp()) / "rewritten"
        git(r.root, "clone", "-q", str(r.root), str(away))
        for n in ("logs.json", "shown.jsonl"):
            shutil.copy(r.root / n, away / n)
        cut(away, two)
        git(away, "checkout", "-q", "--orphan", "alone")
        git(away, "add", ".warrant")
        git(away, "-c", "user.name=t", "-c", "user.email=t@t.invalid", "commit", "-q", "-m", "as if it had never been")
        with contextlib.chdir(away):
            blind = CLI.status(CLI._parser().parse_args(["status"]))["removed"]
        got = st(away)
        check("LG4 an acceptance cut at the head of its chain, from a history rewritten to match, which Git calls whole, is named by the log's proof",
              blind["records"] == [] and [(x["id"], x["actor"], x["target"], x["log"]) for x in got[0]["lost"]] == [(two, "bob", goal, LOG)] and got[0]["held"] == 2
              and f"{two[:12]}  accept of {goal[:12]} by bob, entry" in got[1], (blind, got[0]))
        shelf = r.dot / "archive" / "old"
        shelf.mkdir(parents=True)
        (shelf / "records.jsonl").write_bytes(b"".join(x + b"\n" for x in was.split(b"\n") if x and R.rid(json.loads(x)["record"]) == two))
        cut(r.root, two)
        r.commit("one shelved")
        shelved = st()[0]
        check("LG5 one that lies in this store's own archive is counted apart, not lost", shelved["archived"] == 1 and shelved["lost"] == [] and shelved["held"] == 2, shelved)
        f.write_bytes(was)
        shutil.rmtree(r.dot / "archive")
        r.commit("back from the shelf")
        f.write_bytes(b"".join((JCS.canon(dict(json.loads(x), sig=None)) if R.rid(json.loads(x)["record"]) == two else x) + b"\n" for x in was.split(b"\n") if x))
        bare = st()[0]
        check("LG11 so is one whose signature was taken off where it lies", [x["id"] for x in bare["lost"]] == [two] and bare["held"] == 2, bare)
        f.write_bytes(was)
        line = json.loads(R.line(dict(json.loads(was.split(b"\n")[0])["record"], actor="alice", at=1), KEYS["eve"])[1])
        log.take({"hashedRekordRequestV002": {"digest": base64.b64encode(TL.digest(line["record"])).decode()}})
        (r.root / "bad.jsonl").write_bytes(TL.row(logged(log.bodies, len(log.bodies) - 1), JCS.canon(line)) + b"\n{}\n")
        bad = st(shown="bad.jsonl")
        check("LG6 a line no trusted key signed is no loss, and a proof that does not hold is said by its line in the file, blank ones counted",
              bad[0]["lost"] == [] and [x["line"] for x in bad[0]["refused"]] == [1, 3] and "line 3 of the proofs does not hold: LINE" in bad[1], bad[0])
        asked = len(log.asked)
        no = [show(goal, url=u, out="x.jsonl", name=n) for u, n in (("https://log.example", LOG), ("http://log.example", LOG), ("ftp://127.0.0.1", LOG), ("https://u@log.example", LOG), ("https://:secret@log.example", LOG),
                                                                     (log.url, "log.other"), (log.url, None))] \
            + [show(out="x.jsonl"), show("ab" * 32, out="x.jsonl"), show(goal, "--accepts", out="x.jsonl"), show("--irrevocable", goal, url="http://log.example", out="x.jsonl")]
        check("LG7 nothing leaves this machine unasked: a log elsewhere needs https and --irrevocable, and one whose key the file lacks, or a record the store lacks, is asked nothing",
              [c for c, *_ in no] == [2] * 11 and "--irrevocable" in no[0][2] and "https alone" in no[1][2] and "https alone" in no[10][2] and all("is not the address" in no[k][2] for k in (3, 4)) and "could not be checked" in no[5][2] and len(log.asked) == asked
              and not (r.root / "x.jsonl").exists() and SHOW.endpoint("https://log.example/", True) == "https://log.example/api/v2/log/entries", no)
        bends = [lambda a, n: dict(a, logIndex="0"), lambda a, n: (409, b"already here"), lambda a, n: b"[" * 9, lambda a, n: (302, b""), lambda a, n: logged(log.bodies, 0),
                 lambda a, n: json.dumps(a).encode() + b" " * SHOW.ANSWER_MAX, lambda a, n: logged(log.bodies, len(log.bodies) - 1, key=KEYS["eve"]),
                 lambda a, n: dict(a, x="\ud800")]
        got = []
        for log.bend in bends:
            got.append(show(goal, out="x.jsonl"))
        check("LG8 an answer that does not hold, a refusal or a redirect is a failure that says why, and is not kept",
              [c for c, *_ in got] == [1] * 8 and (r.root / "x.jsonl").read_bytes() == b"" and "409" in str(got[1][1]) and not any(p == "/elsewhere" for p, _ in log.asked)
              and all("answer does not hold" in str(got[k][1]) for k in (0, 4, 6, 7)), got)
        log.bend = lambda a, n: (500, b"down") if n % 2 else a
        half = show(one, two, out="y.jsonl")
        log.bend = lambda a, n: a
        rest = show(one, two, out="y.jsonl")
        check("LG9 what the log took is kept when a record beside it fails, and only the rest is shown the next time",
              half[0] == 1 and len(half[1]["shown"]) == len(half[1]["failed"]) == 1 and rest[0] == 0 and [x["record"] for x in rest[1]["shown"]] == [x["record"] for x in half[1]["failed"]], (half, rest))
        nxt, v3 = K.Key.from_seed_hex("0e" * 32), json.loads((r.dot / "v3.json").read_text())
        ends = dict(v3, trust=dict(v3["trust"], keys=dict(v3["trust"]["keys"], bob=sorted([KEYS["bob"].public, nxt.public])), ended={KEYS["bob"].public: [two]}))
        plain, had = (r.dot / "v3.json").read_text(), f.read_bytes()
        (r.dot / "v3.json").write_text(json.dumps(ends))
        r.store.add_lines([R.line(json.loads(x)["record"], nxt)[1] for x in had.split(b"\n") if x and R.rid(json.loads(x)["record"]) == one])
        by_next = show(one, out="next.jsonl")
        signers = [g["env"]["sig"]["key"] for g in TL.read((r.root / "next.jsonl").read_bytes(), {LOG: LOG_KEY.public})]
        f.write_bytes(b"".join(x + b"\n" for x in had.split(b"\n") if x and R.rid(json.loads(x)["record"]) not in (one, two)))
        gone = [sorted(x["id"] for x in st(shown=p)[0]["lost"]) for p in ("shown.jsonl", "next.jsonl")]
        check("LG12 a record signed again after its key ended is shown by the line that counts, and its loss is told by that line; by the ended key's own only where the trust names it",
              by_next[0] == 0 and signers == [nxt.id] and gone == [[two], [one]], (by_next, signers, gone))
        (r.dot / "v3.json").write_text(plain)
        f.write_bytes(had)
        y, got = r.root / "open.jsonl", []
        for cut_off in (1, 9):                           # the file's last newline gone, and a last line a crash left half written
            show(one, out="open.jsonl")
            y.write_bytes(y.read_bytes().split(b"\n")[0] + b"\n")
            first = TL.read(y.read_bytes(), {LOG: LOG_KEY.public})[0]["record"]
            y.write_bytes(y.read_bytes()[:-cut_off])
            ended = show(one, two, out="open.jsonl")
            got.append((ended[0], first == one, {g["record"] for g in TL.read(y.read_bytes(), {LOG: LOG_KEY.public}) if g["problem"] is None} == {one, two}))
            y.unlink()
        check("LG13 a proof is a line of its own whatever the file ends with: the proofs before it stay readable, and one a crash cut in half is asked for again",
              got == [(0, True, True)] * 2, got)
        with contextlib.chdir(r.root):
            def code(*x):
                try:
                    return CLI.main(["status", *x])
                except Exception as e:                   # NOSONAR
                    return repr(e)
            twice = (r.root / "logs.json").read_text().replace('"logs": {', f'"logs": {{"{LOG}": "{KEYS["eve"].public}", ')
            (r.root / "twice.json").write_text(twice)
            alone = [code(*x) for x in (["--shown", "shown.jsonl"], ["--logs", "logs.json"], *(["--shown", "shown.jsonl", "--logs", x] for x in (".warrant/v3.json", "twice.json")))]
            asked = len(log.asked)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                alone.append(SHOW.main(["--root", str(r.root), "show", goal, "--log", log.url, "--name", LOG, "--logs", "twice.json", "--out", "z.jsonl"]))
        check("LG10 `status` takes the proofs and the logs together, and a file that is no logs/1, or names a log twice, is refused by whoever reads it", alone == [2] * 5 and len(log.asked) == asked, alone)
    finally:
        log.srv.shutdown()


def removed_records_review_cases():
    """What antigravity found on #883 (2026-12-25), and its neighbours: a removal that `warrant status` passed over."""
    def world():
        r = Repo(git_init=True)
        goal = r.entity("alice", "goal@1", {"state": "open", "text": "t", "key": "G1"})
        acc = r.attest("bob", goal)
        r.commit("a goal, accepted")
        return r, goal, acc

    def lines(r):
        return {R.rid(json.loads(x)["record"]): x + b"\n" for x in (r.dot / "records.jsonl").read_bytes().split(b"\n") if x}

    def put(r, *raw):
        (r.dot / "records.jsonl").write_bytes(b"".join(raw))

    def without(r, *ids):
        put(r, *(x for i, x in lines(r).items() if i not in ids))

    def st(r):
        with contextlib.chdir(r.root):
            return CLI.status(CLI._parser().parse_args(["status"]))["removed"]

    def named(r):
        return [(x["id"], x["commit"]) for x in st(r).get("records", [])]

    def respelled(raw, sig):
        doc = json.loads(raw)
        doc["sig"] = sig(doc["sig"])
        return JCS.canon(doc) + b"\n"
    spoil = lambda s: dict(s, ed25519=("0" if s["ed25519"][0] != "0" else "1") + s["ed25519"][1:])       # noqa: E731
    r, goal, acc = world()
    finding = r.put("bob", "challenge", {"target": goal, "statement": "P1 bug", "severity": "P1", "what": "w", "where": ["a:1"],
                                         "commit": "0" * 40, "tree": "0" * 40, "test": None}, "finding@1", refs=[goal])
    r.commit("a finding")
    without(r, goal, finding)
    r.commit("both gone")
    got = st(r)["records"]
    check("RM7 a goal and a finding that went are named with their schema, though the schemas are not among what went (aae57f9e)",
          {(x["id"], x.get("schema")) for x in got} == {(goal, "goal@1"), (finding, "finding@1")}, got)
    seen = []
    for sig in (spoil, lambda s: None):
        r, goal, acc = world()
        put(r, *(respelled(x, sig) if i == acc else x for i, x in lines(r).items()))
        r.commit("the signature changed")
        seen.append([i for i, _ in named(r)] == [acc])
    check("RM8 an acceptance whose signature was spoiled, or taken off, is gone: its line is there and counts for nothing (7df5a0bd)", seen == [True, True], seen)
    r, goal, acc = world()
    mine = r.attest("alice", goal)
    r.commit("alice's too")
    had = lines(r)
    without(r, acc, mine)
    r.commit("two gone")
    git(r.root, "checkout", "-q", "--orphan", "stores/alice")
    git(r.root, "rm", "-rq", "--cached", ".")
    git(r.root, "clean", "-fdq")
    (r.dot / "archive" / "2027-01").mkdir(parents=True)
    (r.dot / "archive" / "2027-01" / "records.jsonl").write_bytes(had[acc] + had[mine])
    r.commit("alice's shelf holds bob's line too")
    git(r.root, "checkout", "-q", "master")
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "alice", "ref": "refs/heads/stores/alice", "actors": ["alice"]}]}))
    check("RM9 a source's archive answers for the actors it may speak for, and hides no other's record (4bc02788)", [i for i, _ in named(r)] == [acc], named(r))
    r, goal, acc = world()
    kept = (r.dot / "records.jsonl").read_bytes()
    put(r, kept, respelled(lines(r)[acc], lambda s: None))
    r.commit("an unsigned copy")
    put(r, kept)
    r.commit("the copy cleaned up")
    without(r, acc)
    here = named(r)
    last = r.commit("the acceptance gone")
    then = named(r)
    put(r, kept)
    r.commit("back")
    without(r, acc)
    again = r.commit("gone again")
    left = (r.dot / "records.jsonl").read_bytes()
    put(r, left, respelled(next(x + b"\n" for x in kept.split(b"\n") if x and R.rid(json.loads(x)["record"]) == acc), lambda s: None))
    r.commit("an unsigned copy, later")
    put(r, left)
    r.commit("cleaned up too")
    check("RM10 the loss is told of the signed line, not of an unsigned copy cleaned up before or after it, and of the last time it went (3a1e06a6)",
          here == [(acc, None)] and then == [(acc, last)] and named(r) == [(acc, again)], (here, then, named(r)))
    r, goal, acc = world()
    out = r.home / "outside.jsonl"
    out.write_bytes(lines(r)[acc])
    without(r, acc)
    (r.dot / "archive" / "x").mkdir(parents=True)
    (r.dot / "archive" / "y" / "records.jsonl").mkdir(parents=True)
    loose = named(r)
    os.symlink(out, r.dot / "archive" / "x" / "records.jsonl")
    last = r.commit("a link in the archive")
    (r.dot / "archive" / "x" / "records.jsonl").unlink()              # a checkout with it is refused whole (LNK1); HEAD still holds it
    git(r.root, "update-index", "--add", "--cacheinfo", f"160000,{last},.warrant/archive/z/records.jsonl")
    git(r.root, "commit", "-q", "-m", "a submodule in the archive")
    check("RM11 an archive is what HEAD's tree holds as a regular file: a link out of the repository hides nothing, and a directory or a "
          "submodule in its place stops nothing (d0da863d)", loose == [(acc, None)] and named(r) == [(acc, last)], (loose, named(r)))
    r, goal, acc = world()
    git(r.root, "checkout", "-q", "-b", "side", "HEAD~1")
    (r.root / "x.txt").write_text("x\n")
    r.commit("work beside")
    was = (r.dot / "records.jsonl").read_bytes()
    git(r.root, "merge", "-q", "--no-ff", "-s", "ours", "master", "-m", "master taken in, its records left out")
    turned = git(r.root, "rev-parse", "HEAD")
    check("RM12 a merge made from the side that never had the records loses them as any commit does, and is named",
          (r.dot / "records.jsonl").read_bytes() == was and sorted(named(r)) == sorted([(goal, turned), (acc, turned)]), named(r))
    real = P.git

    def broken(root, *a, **k):
        if a[0] == "rev-list":
            raise subprocess.CalledProcessError(128, ["git"], stderr=b"fatal: missing blob object")
        return real(root, *a, **k)
    from warrant import removed as RD
    with mock.patch.object(RD, "git", broken):
        why = st(r)
    # the second round on #883 (1d076c6a, aabf057c, fee61c1e)
    r, goal, acc = world()
    had = lines(r)
    without(r, acc)
    last = r.commit("the acceptance gone")
    git(r.root, "checkout", "-q", "--orphan", "stores/alice")
    git(r.root, "rm", "-rq", "--cached", ".")
    git(r.root, "clean", "-fdq")
    (r.dot / "archive" / "x").mkdir(parents=True)
    (r.dot / "archive" / "x" / "records.jsonl").write_bytes(b"".join(json.dumps(x).encode() + b"\n" for x in (
        {"record": {"actor": []}, "sig": None}, {"record": {"actor": {}}}, {"record": []}, [], None, 1)) + b"\xff\n{\n")
    r.commit("a shelf of odd lines")
    git(r.root, "checkout", "-q", "master")
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "alice", "ref": "refs/heads/stores/alice", "actors": ["alice"]}]}))
    try:
        got, odd = named(r), RD.archive_at(r.root, "stores/alice", {"alice"})
    except TypeError as e:
        got, odd = repr(e), None
    check("RM14 a source's archive of lines whose actor is a list, an object or nothing stops nobody", got == [(acc, last)] and odd == set(), (got, odd))
    r, goal, acc = world()
    second = KEYS["carol"]
    r.trust["keys"]["bob"] = r.trust["keys"]["bob"] + [second.public]
    r.write_config()
    had = lines(r)
    doc = json.loads(had[acc])
    again = R.line(doc["record"], second)[1]
    without(r, acc)
    (r.dot / "archive" / "x").mkdir(parents=True)
    (r.dot / "archive" / "x" / "records.jsonl").write_bytes(respelled(had[acc], lambda s: None))
    r.commit("moved there with no signature")
    bare = named(r)
    (r.dot / "archive" / "x" / "records.jsonl").write_bytes(again if isinstance(again, bytes) else again.encode())
    r.commit("signed there by another key of the same actor")
    check("RM15 an archive answers for the record it holds signed, by whichever key of its actor, and an unsigned copy there for nothing",
          [i for i, _ in bare] == [acc] and st(r) == {"records": [], "archived": 1, "shallow": False}, (bare, st(r)))
    r, goal, acc = world()
    kept = (r.dot / "records.jsonl").read_bytes()
    (r.dot / "records.jsonl").unlink()
    (r.dot / "records.jsonl").mkdir()
    (r.dot / "records.jsonl" / "f").write_bytes(kept)
    turned = r.commit("a directory in its place")
    (r.dot / "records.jsonl" / "f").unlink()
    (r.dot / "records.jsonl").rmdir()
    put(r, *(x for x in kept.splitlines(keepends=True) if R.rid(json.loads(x)["record"]) != acc))
    r.commit("a file again, without the acceptance")
    check("RM16 a commit that holds a directory where the records were holds none of them, and stops nobody from naming what went there", named(r) == [(acc, turned)], named(r))
    check("RM13 where Git cannot say, status says so and why, and does not leave the line out", why == {"unread": "git: fatal: missing blob object"}
          and RD.rows(why) == [("removed", "not read: git: fatal: missing blob object")], why)
def odd_names_cases():
    """A path in Git is bytes: a name that is no UTF-8, in a tree another may write, stops no reader (6f6a498f, 794109c9)."""
    from warrant import sources as SRC

    def adds(r, base, *paths):
        """A commit on `base` whose tree holds, beside what `base` holds, the file `x` under each of `paths` (bytes)."""
        env = dict(os.environ, GIT_INDEX_FILE=str(r.home / "odd.index"), **{f"GIT_{w}_{k}": v for w in ("AUTHOR", "COMMITTER")
                                                                           for k, v in (("NAME", "t"), ("EMAIL", "t@t"))})
        run = lambda *a, data=None: subprocess.run(["git", "-C", str(r.root), *a], input=data, capture_output=True, check=True, env=env).stdout.strip()
        blob = run("hash-object", "-w", "--stdin", data=b"x\n")
        run("read-tree", base)
        under = {bytes(p) for p in paths}
        gone = b"".join(b"0 " + b"0" * 40 + b"\t.warrant/records.jsonl\0" for p in under if p.startswith(b".warrant/records.jsonl/"))
        run("update-index", "-z", "--index-info", data=gone + b"".join(b"100644 " + blob + b"\t" + p + b"\0" for p in paths))
        return run("commit-tree", run("write-tree").decode(), "-p", base, "-m", "odd names").decode()

    def ends(f, *a):
        try:
            return f(*a)
        except (Exception, SystemExit) as e:                # any other end is the case's FAIL, not the run's crash
            return repr(e)[:200]

    def world():
        r = Repo(git_init=True)
        goal = r.entity("alice", "goal@1", {"state": "open", "text": "t", "key": "G1"})
        acc = r.attest("bob", goal)
        r.commit("all")
        return r, acc, (r.dot / "records.jsonl").read_bytes()

    def cut(r, acc, kept):
        (r.dot / "records.jsonl").write_bytes(b"".join(x for x in kept.splitlines(keepends=True) if R.rid(json.loads(x)["record"]) != acc))

    def said(r):
        with contextlib.chdir(r.root):
            got = CLI.status(CLI._parser().parse_args(["status"]))["removed"]
        return [(x["id"], x["commit"]) for x in got["records"]] if "records" in got else got
    r, acc, kept = world()
    cut(r, acc, kept)
    last = r.commit("the acceptance gone")
    git(r.root, "branch", "stores/alice", adds(r, last, b".warrant/archive/\xff/records.jsonl", b".warrant/blobs/\xff"))
    git(r.root, "reset", "-q", "--soft", adds(r, last, b".warrant/archive/\xfe/unrelated"))
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "alice", "ref": "refs/heads/stores/alice", "actors": ["alice"]}]}))
    got = ends(said, r)
    check("RM17 a name that is no UTF-8 in this store's archive or in a source's stops nobody from naming what went", got == [(acc, last)], got)
    got = ends(SRC._blobs, r.root, git(r.root, "rev-parse", "stores/alice"))
    check("SR16 a file in a source's blobs whose name is no UTF-8 is no blob of it, and stops no reader", got == {}, got)
    r, acc, kept = world()
    git(r.root, "config", "core.quotepath", "false")
    first = git(r.root, "rev-parse", "HEAD")
    turned = adds(r, first, *(b".warrant/records.jsonl/" + n for n in (b"\xff", "a\u2028b".encode(), b"a\nb", b"a\tb", b"z")))
    git(r.root, "reset", "-q", "--soft", turned)
    cut(r, acc, kept)
    r.commit("a file again, without the acceptance")
    got = ends(said, r)
    check("RM18 odd names in a directory that stood where the records were, spelled raw by the user's own Git settings, stop nobody",
          got == [(acc, turned)], got)


def random_history_cases():
    """`losses` against a brute force that asks Git for nothing but trees and blobs, on histories no one chose: the records file
    a link, a directory, a submodule, gone, spelled with odd bytes, merges of any earlier commits. Two of its answers were wrong
    before: a link that keeps the file's bytes (antigravity's 9fd6ffaf), and a merge that takes in an older ancestor again, for which
    `git rev-list --first-parent --parents -- PATH` leaves out all that is older than that ancestor."""
    import random
    from warrant import removed as RD
    path = RD.RECORDS

    def repo():
        root = Path(tempfile.mkdtemp())
        git(root, "init", "-q", "-b", "m")
        blobs = {}

        def run(*a, data=None):
            return subprocess.run(["git", "-C", str(root), *a], input=data, capture_output=True, check=True,
                                  env=dict(os.environ, GIT_INDEX_FILE=str(root / ".git" / "ix"), GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                                           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")).stdout.strip().decode()

        def blob(data):
            if data not in blobs:
                blobs[data] = run("hash-object", "-w", "--stdin", data=data)
            return blobs[data]

        def commit(kind, data, parents):
            rows = [f"100644 {blob(b'k')}\tk".encode()] + {
                "tree": [f"100644 {blob(data)}\t{path}/f".encode() + b"\xff"], "gone": [], "up": [f"120000 {blob(data)}\t.warrant".encode()],
                "160000": [f"160000 {'1' * 40}\t{path}".encode()]}.get(kind, [f"{kind} {blob(data)}\t{path}".encode()])
            run("read-tree", "--empty")
            run("update-index", "-z", "--index-info", data=b"\0".join(rows) + b"\0")
            return run("commit-tree", run("write-tree"), *[x for p in parents for x in ("-p", p)], "-m", "x")
        return root, run, commit

    def answers(root, run, head):
        run("update-ref", "refs/heads/m", head)
        held = {}

        def lines(c):
            if c not in held:
                row = run("ls-tree", c, "--", path).split()
                data = subprocess.run(["git", "-C", str(root), "cat-file", "blob", row[2]], capture_output=True, check=True).stdout \
                    if row and row[0] in ("100644", "100755") else b""
                held[c] = {x + b"\n" for x in data.split(b"\n") if x}
            return held[c]
        want = {(c, x) for c, *ps in map(str.split, run("rev-list", "--first-parent", "--parents", "HEAD").splitlines())
                for p in ps for x in lines(p) - lines(c)}
        hits = RD.losses(root).get("hits", [])
        return want, {(c, x) for c, p in hits for x in RD._lines(root, p) - RD._lines(root, c)}
    root, run, commit = repo()
    a = commit("100644", b"one\ntwo\n", [])
    link = commit("120000", b"one\ntwo\n", [a])
    more = commit("120000", b"one\ntwo\nthree\n", [a])
    got = [answers(root, run, commit("100644", b"three\n", [c])) for c in (link, more)]
    check("RM19 a commit that turns the records file into a link takes every line out of it, though the link's own bytes keep them all",
          all(w == g and len(w) == 2 for w, g in got), got)
    first = commit("100644", b"one\ntwo\n", [])
    took = commit("100644", b"one\n", [first])
    old = commit("100644", b"one\nfive\n", [took])
    late = commit("100644", b"one\nfive\nsix\n", [commit("100644", b"one\nfive\nsix\nten\n", [old])])
    got = answers(root, run, commit("100644", b"one\nfive\nsix\nnine\n", [late, old]))
    check("RM20 a merge that takes in an older ancestor again hides nothing that went before that ancestor", got[0] == got[1]
          and (took, b"two\n") in got[1], got)
    rnd, wrong, lost = random.Random(883), [], 0
    for n in range(8):
        root, run, commit = repo()
        ls, commits = [], []
        for _ in range(7):
            for _ in range(rnd.randint(0, 3)):
                if ls and rnd.random() < .4:
                    ls = ls[:-1] if rnd.random() < .5 else ls[1:]
                else:
                    ls = ls + [rnd.choice([b"a", b"b", b"", b"d\r", b"e\0", b"\xff", "l\u2028m".encode()])]
            kind = rnd.choices(["100644", "100755", "120000", "160000", "tree", "gone", "up"], [8, 1, 2, 1, 1, 1, 1])[0]
            more = rnd.sample(commits[:-1], 1) if len(commits) > 2 and rnd.random() < .4 else []
            commits.append(commit(kind, b"\n".join(ls) + b"\n" * (rnd.random() < .8), commits[-1:] + more))
        want, got = answers(root, run, commits[-1])
        lost += len(want)
        wrong += [(n, sorted(want ^ got)[:3])] if want != got else []
    check("RM21 on random histories the losses are those a brute force over every commit and every parent finds", not wrong and lost > 10, (wrong, lost))


def roadmap_clause_cases():
    """Conditions of warrant.roadmap that no other case noticed when each was taken out alone (2026-12-25)."""
    r = Repo()
    g = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "goal"})
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "owed", "answers": g, "serves": []})
    pr = r.entity("alice", "pr-head@1", {"state": "open", "pr": 1, "repository": "o/r", "title": "t", "serves": []})
    body = {"state": "head", "answers": []}
    for k in "ab":
        r.entity("alice", "pr-head@1", dict(body, commit=k * 40, tree=k * 40), lineage=pr)
    rep = lambda: RP.Repo(r.root).report()                                       # noqa: E731
    apart = rep()["lineages"][pr]["verdict"], RM.check(rep())
    for k in ("one", "two"):
        r.entity("alice", "obligation@1", {"state": "open", "statement": k, "answers": g, "serves": []}, lineage=o)
    both = RM.check(rep())
    check("P40 a forked obligation is a problem of the roadmap, a forked pull request is none of its own",
          apart == ("FORK", []) and both == [f"{o[:12]} (obligation@1) forks"], (apart, both))
    for k in ("one", "two"):
        r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": k}, lineage=g)

    def refused(*argv):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:
            try:
                code = RP.main(RM.run, ["--root", str(r.root), *argv, "--actor", "alice", "--key", str(r.seed("alice"))])
            except KeyError as e:
                code = f"raised KeyError {e}"
        return code, said.getvalue()
    was = (r.dot / "records.jsonl").read_bytes()
    forked, unknown = refused("oblige", "--goal", "G1", "--statement", "x"), refused("revise", "--obligation", "f" * 64, "--statement", "x")
    check("P41 an obligation is not filed under a goal with two last versions, nor a revision of one this store does not hold: each is refused "
          "in words, and nothing is written", forked[0] == unknown[0] == 2 and "is forked" in forked[1] and "not an obligation lineage" in unknown[1]
          and (r.dot / "records.jsonl").read_bytes() == was, (forked, unknown))


def roadmap_view_cases():
    """The view's line of one obligation and the sweep's rows over reports written by hand: a clause at a time (2026-12-25)."""
    def line(state, guard, leaf, eff=None, residual=("why",)):
        """The line's words between its id and the statement, and after it."""
        body = {"statement": "S", "state": leaf, "residual": list(residual)}
        rep = {"_recs": {"e": {"body": eff or body}}, "versions": {"v": {"guard": guard, "waiting": ["w"]}}}
        return RM._obligation_view(rep, "o" * 64, {"effective": "e", "leaf": "v", "state": state, "reliance": "R"}, body).split("`", 2)[2].strip()
    was = {"statement": "S", "state": "open"}
    got = [line("open", "PENDING", "done", was), line("open", "PENDING", "open", was), line("open", "OK", "done", was),
           line("open", "PENDING", "released", was, ("a", "", 7, "b")), line("open", "PENDING", "released", was, ()), line("open", "PENDING", None, was),
           line("done", "OK", "done"), line("open", "OK", "open"), line("done", "OK", "done", None, ())]
    check("P43 the view says what the last version would make of an obligation only while it waits and differs, gives the reason of a release that waits, "
          "and what is left of one that ended",
          got == ["**open** (R; leaf done PENDING: w) S", "**open** (R; leaf PENDING: w) S", "**open** (R) S",
                  "**open** (R; leaf released PENDING: w [a; b]) S", "**open** (R; leaf released PENDING: w) S", "**open** (R; leaf PENDING: w) S",
                  "**done** (R) S — why", "**open** (R) S", "**done** (R) S"], got)
    r = Repo()
    goals = {k: r.entity("alice", "goal@1", {"state": "open", "key": k, "text": k}) for k in ("G1", "G2")}
    end = r.entity("alice", "goal@1", {"state": "met", "key": "G2", "text": "G2"}, lineage=goals["G2"])
    r.attest("bob", end)
    owed = r.entity("alice", "obligation@1", {"state": "open", "statement": "owed", "answers": goals["G1"], "serves": []})
    pr = r.entity("alice", "pr-head@1", {"state": "open", "pr": 1, "repository": "o/r", "title": "t", "serves": []})
    rep = RP.Repo(r.root).report()
    day = 86400
    at = {x: rep["_recs"][x]["at"] for x in (end, owed, pr)}

    def rows(now, merged, **over):
        doc = dict(rep, lineages={L: dict(x, **over.get(L[:8], {})) for L, x in rep["lineages"].items()})
        return {(x["kind"], x["id"]) for x in RM.reconcile(doc, now, days=1, git_merged=merged)}
    edge = rows(at[owed] + day, {pr: at[owed]}), rows(at[owed] + day + 1, {pr: at[owed]})
    check("P44 the sweep's window is whole: at its last second a merge outside the plan is listed and an open obligation is not yet idle, a second later "
          "it is the other way round", ("UNPLANNED", pr) in edge[0] and ("IDLE", owed) not in edge[0]
          and ("UNPLANNED", pr) not in edge[1] and ("IDLE", owed) in edge[1], edge)
    stale = {goals["G2"][:8]: {"reliance": "STALE"}, owed[:8]: {"reliance": "STALE"}}
    got = rep["lineages"][goals["G2"]]["state"], rows(at[owed], {}, **stale)
    check("P45 a goal that was met is asked for no next step, and is stale once its acceptance is; an open obligation is not, for nothing rests on it",
          got[0] == "met" and ("STALE", goals["G2"]) in got[1] and ("STALE", owed) not in got[1] and not {("GOAL", g) for g in goals.values()} & got[1], got)


def schemas_due_cases():
    """A schema short of its schema/author quorum is due for each holder who may back it (graph.schemas_waiting, `roadmap
    due`, the review waker's queue): rules@1 (e8aacad8, #400) waited for Codex with no duty naming him."""
    from warrant import graph as G
    from warrant import roadmap as RM

    def repo():
        r = Repo(roles={"schema/author": ["alice", "bob"]})
        r.profile["quorum"] = {"schema/author": 2}
        r.write_config()
        return r
    body = {"name": "thing@1", "fields": {"state": "str"}, "states": {"open": None}, "closed": [], "successors": {}}
    r = repo()
    sch = r.put("alice", "schema", body)

    def rep(x=r):
        return RP.Repo(x.root).report()

    def due(actor, x=r):                          # the bootstrap schemas wait for a second author here too: thing@1 alone
        return [(d["closure"], d["schema"], d["asked"]) for d in RM.due(rep(x), x.profile, actor)
                if d["schema"] == "schema" and rep(x)["_recs"][d["closure"]]["body"]["name"] == "thing@1"]
    before = rep()
    bob, alice, carol = due("bob"), due("alice"), due("carol")
    check("SD1 a schema short of its quorum is due for a schema/author who may back it (asked: any verdict answers), not "
          "for its filer and not for an actor without the role; the gate's due set holds it as `roadmap due` does",
          sch in before["schemas_pending"] and bob == [(sch, "schema", True)] and alice == [] and carol == []
          and sch in [d["version"] for d in G.due(before, r.profile, "bob", ())]
          and sch not in [d["version"] for d in G.due(before, r.profile, "alice", ())], (bob, alice, carol))
    view = E.View(r.store.snapshot(), r.trust, r.profile)
    fr = {a: G.frontier(view.report(), r.profile, a, view.recs)["schemas"] for a in ("alice", "bob", "carol")}
    check("SD3 the frontier lists the schema a schema/author may back, and what is due holds the same: bob's, not "
          "the filer's, not carol's, who holds no such role",
          {"version": sch, "name": "thing@1"} in fr["bob"] and sch not in [x["version"] for x in fr["alice"]] and fr["carol"] == []
          and all([d["version"] for d in G.due(before, r.profile, a, ())] == [x["version"] for x in fr[a]]
                  for a in fr), fr)
    r.attest("bob", sch)
    after = rep()
    r2 = repo()
    s2 = r2.put("alice", "schema", body)
    r2.put("bob", "challenge", {"target": s2, "statement": "states name no closed state"}, refs=[s2])
    check("SD2 bob's acceptance counts the schema (no longer pending, so due for no one), and a challenge by him also "
          "answers it", "thing@1" in after["schemas"] and sch not in after["schemas_pending"] and due("bob") == []
          and due("bob", r2) == [], (after["schemas"], due("bob"), due("bob", r2)))


def subscription_cases():
    """Subscriptions as records (`store@1`, obligation da1c408c): sources, Home, across and resolve read signed
    ELIGIBLE `store@1` records of the reader's own store (never of a source), merging roles per rules@1
    identity without duplicate copies."""
    from warrant import across as AC
    from warrant import gate as GT
    from warrant import home as H
    from warrant import resolve as RS
    from warrant import sources as SRC
    from warrant import subscriptions as SUB
    from warrant_agent import api as AG
    from warrant_agent.config import Config

    def put_branch(main_repo, branch, side_repo):
        git(main_repo.root, "checkout", "-q", "--orphan", branch)
        git(main_repo.root, "rm", "-rqf", "--cached", "--ignore-unmatch", ".")
        (main_repo.root / ".warrant").mkdir(exist_ok=True)
        keep = main_repo.dot / "records.jsonl"
        mine = keep.read_bytes()
        keep.write_bytes(side_repo.dot.joinpath("records.jsonl").read_bytes())
        git(main_repo.root, "add", ".warrant/records.jsonl")
        git(main_repo.root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", branch)
        git(main_repo.root, "checkout", "-q", "-f", "master")
        keep.write_bytes(mine)

    here = RP.Repo(ROOT).report()
    check("SB0 the store@1 this repository counts is the one the code reads: a subscription filed by it has the states and members read here",
          here["_recs"][here["schemas"]["store@1"]]["body"] == SUB.STORE_SCHEMA, here["schemas"].get("store@1"))

    # SB1 + SB2 + SB3: store@1 source subscription, challenged/dropped exclusion, and source non-transitivity
    r = Repo(git_init=True)
    r.attest("alice", r.put("bob", "schema", GT.RULES_SCHEMA))
    r.attest("alice", r.put("bob", "schema", SUB.STORE_SCHEMA))
    r.put("alice", "entity", {**json.loads((r.dot / "v3.json").read_text()), "state": "in force"}, GT.RULES)
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "subscribed goal", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "subscribed goal", "serves": []}, lineage=o)
    r.commit("base")

    # Side store holding bob's acceptance (allowed actor) + eve's noise + a tricky store@1 record pointing elsewhere
    hidden_side = Repo()
    secret_acc = hidden_side.put("bob", "attest", {"target": d, "verdict": "accept"}, refs=[d])
    put_branch(r, "stores/hidden", hidden_side)

    side = Repo()
    side.attest("alice", side.put("bob", "schema", SUB.STORE_SCHEMA))
    acc = side.put("bob", "attest", {"target": d, "verdict": "accept"}, refs=[d])
    noise = side.entity("eve", "obligation@1", {"state": "open", "statement": "eve noise", "serves": []})
    side.put("bob", "entity", {
        "state": "read", "identity": "a" * 64, "where": ["refs/heads/stores/hidden"],
        "roles": ["roadmap/acceptor"], "name": "hidden", "actors": ["bob"],
    }, SUB.SCHEMA, refs=["a" * 64])
    put_branch(r, "stores/bob", side)

    # Without sources.json or store@1, obligation is open
    before = RP.Repo(r.root).report()
    sub = r.put("alice", "entity", {
        "state": "read", "where": ["refs/heads/stores/bob"],
        "roles": ["roadmap/acceptor"], "name": "bob-src", "actors": ["bob"],
    }, SUB.SCHEMA)
    after = RP.Repo(r.root).report()
    cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(r.root), "operations": ["context"]}}})
    ctx = AG.call(cfg, "context", {"workspace": "w", "targets": [d]}).get("ok", {}).get("targets", {}).get(d, {})
    check("SB1 an ELIGIBLE store@1 subscription loads declared-actor source records across Repo and agent context",
          before["lineages"][o]["state"] == "open"
          and after["lineages"][o]["state"] == "done"
          and acc in after["_recs"] and noise not in after["_recs"]
          and (ctx.get("lineage") or {}).get("state") == "done",
          (before["lineages"][o], after["lineages"][o], ctx))

    # SB3: tricky store@1 inside stores/bob must never be followed to stores/hidden
    side2 = Repo()
    side2.attest("alice", side2.put("bob", "schema", SUB.STORE_SCHEMA))
    side2.put("bob", "entity", {
        "state": "read", "identity": "c" * 64, "where": ["refs/heads/stores/hidden"],
        "roles": ["roadmap/acceptor"], "name": "hidden2", "actors": ["bob"],
    }, SUB.SCHEMA, refs=["c" * 64])
    put_branch(r, "stores/chain", side2)
    r.put("alice", "entity", {
        "state": "read", "where": ["refs/heads/stores/chain"],
        "roles": ["roadmap/acceptor"], "name": "chain-src", "actors": ["bob"],
    }, SUB.SCHEMA)
    rep_chain = RP.Repo(r.root).report()
    check("SB3 a source cannot declare sources: store@1 records inside a source branch are never followed",
          secret_acc not in rep_chain["_recs"], sorted(rep_chain["_recs"]))

    # SB2: challenging the store@1 record (reproduced by replayer) withdraws the source; dropping another does too
    chal = r.put("bob", "challenge", {"target": sub, "statement": "revoke subscription"}, refs=[sub])
    r.put("carol", "attest", {"target": chal, "verdict": "reproduces", "on": sub}, refs=[chal, sub])
    after_chal = RP.Repo(r.root).report()
    sub2 = r.put("alice", "entity", {
        "state": "read", "where": ["refs/heads/stores/bob"],
        "roles": ["roadmap/acceptor"], "name": "bob-src2", "actors": ["bob"],
    }, SUB.SCHEMA)
    r.put("alice", "entity", {
        "state": "dropped", "where": ["refs/heads/stores/bob"],
        "roles": ["roadmap/acceptor"], "name": "bob-src2", "actors": ["bob"],
    }, SUB.SCHEMA, lineage=sub2)
    after_ret = RP.Repo(r.root).report()
    check("SB2 challenged or dropped store@1 subscriptions are ignored by sources",
          acc not in after_chal["_recs"] and acc not in after_ret["_recs"],
          (acc in after_chal["_recs"], acc in after_ret["_recs"]))

    # SB4: Home, across and resolve read store@1 from the reader's own store, merging roles per rules@1 identity
    target = Repo(git_init=True)
    target.attest("alice", target.put("bob", "schema", GT.RULES_SCHEMA))
    t_ident = target.put("alice", "entity", {**json.loads((target.dot / "v3.json").read_text()), "state": "in force"}, GT.RULES)
    cited_rec = target.entity("alice", "obligation@1", {"state": "open", "statement": "held in target", "serves": []})
    target.commit("target")

    reader = Repo(git_init=True)
    reader.attest("alice", reader.put("bob", "schema", GT.RULES_SCHEMA))
    reader.attest("alice", reader.put("bob", "schema", SUB.STORE_SCHEMA))
    reader.put("alice", "entity", {**json.loads((reader.dot / "v3.json").read_text()), "state": "in force"}, GT.RULES)
    reader.entity("alice", "obligation@1", {"state": "open", "statement": "cites target", "serves": []}, refs=[cited_rec])
    reader.put("alice", "entity", {
        "state": "read", "identity": t_ident, "where": [str(target.root)],
        "roles": ["replayer"], "name": "target-one", "actors": ["alice"],
    }, SUB.SCHEMA, refs=[t_ident])
    reader.put("alice", "entity", {
        "state": "read", "identity": t_ident, "where": [str(target.root)],
        "roles": ["roadmap/acceptor"], "name": "target-two", "actors": ["alice"],
    }, SUB.SCHEMA, refs=[t_ident])
    reader.commit("reader")

    home_doc = H.add_repository(H.empty(), str(reader.root), name="reader")
    listed = H.listing(home_doc, store_root=reader.root)
    target_rows = [row for row in listed if row.get("identity") == t_ident]
    res_ans = RS.answer(home_doc, store_root=reader.root)
    acr_ans = AC.answer(AC.home_readings(home_doc, store_root=reader.root), {"query": "open"})
    check("SB4 Home, across and resolve read store@1 from the reader's own store, merging roles under one rules@1 identity",
          len(target_rows) == 1
          and target_rows[0].get("roles") == ["replayer", "roadmap/acceptor"]
          and any(row["id"] == cited_rec and row["state"] == "RESOLVED" for row in res_ans["rows"])
          and any(node["id"] == cited_rec for node in acr_ans["nodes"]),
          (target_rows, res_ans["rows"], acr_ans["nodes"]))

    # SB6 + SB7: a location says where to look, the identity found there says which store it is (Codex 4fba13d5)
    def store_named(name):
        x = Repo(git_init=True)
        x.attest("alice", x.put("bob", "schema", GT.RULES_SCHEMA))
        x.write_config(name)
        ident = x.put("alice", "entity", {**json.loads((x.dot / "v3.json").read_text()), "state": "in force"}, GT.RULES)
        held = x.entity("alice", "obligation@1", {"state": "open", "statement": f"held in {name}", "serves": []})
        x.commit(name)
        return x, ident, held
    (a, a_id, a_held), (b, b_id, b_held), (me, _, _) = store_named("one/a"), store_named("two/b"), store_named("me/reader")
    me.attest("alice", me.put("bob", "schema", SUB.STORE_SCHEMA))
    me.entity("alice", "obligation@1", {"state": "open", "statement": "cites b", "serves": []}, refs=[b_held])

    # SB8: what a store reads beside its own records names it by nothing and takes no name from it
    (main, m_id, _), (other, x_id, _), bare = store_named("main/store"), store_named("other/store"), Repo(git_init=True)
    bare.commit("no rules")
    named = {}
    for x in (main, bare):
        for step in ("alone", "beside"):
            if step == "beside":
                git(x.root, "fetch", "-q", str(other.root), "HEAD:refs/heads/stores/other")
                (x.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
                    {"name": "other", "ref": "refs/heads/stores/other", "actors": ["alice", "bob"]}]}))
            st = json.loads(cli(x.root, "status", "--json")[1])
            one = H.add_repository(H.empty(), str(x.root), "x")
            read = AC.home_readings(one)
            named[x is main, step] = (st["identity"]["identity"], H.listing(one)[0]["identity"], read[0].identity,
                                      AC.united([*read, *AC.home_readings(one)])[0].identity, sum(s["records"] for s in st["sources"]) > 0)
    check("SB8 a store's identity is read from its own records: a rules@1 genesis in a source it reads neither names a store that has none "
          "nor takes its name from one that has, in status, Home, across and a reading united from two",
          named == {(True, "alone"): (m_id,) * 4 + (False,), (True, "beside"): (m_id,) * 4 + (True,),
                    (False, "alone"): (None,) * 4 + (False,), (False, "beside"): (None,) * 4 + (True,)} and x_id != m_id, (named, m_id, x_id))

    def subscribe(name, ident, where, lineage=None):
        return me.put("alice", "entity", {"state": "read", "identity": ident, "where": where, "name": name, "actors": ["alice"]},
                      SUB.SCHEMA, **({"lineage": lineage} if lineage else {}))

    def seen():
        rows = H.listing(H.empty(), store_root=me.root)
        got = AC.answer(AC.home_readings(H.empty(), store_root=me.root), {"query": "open"})
        told = RS.answer(H.empty(), ids=[b_held], store_root=me.root)
        return (rows, {n["id"] for n in got["nodes"]}, [x["store"] for x in got["unavailable"]], told["rows"][0]["state"], [x["store"] for x in told["unavailable"]])
    only_b = subscribe("want-a", a_id, [str(b.root)])
    rows0, across0, gone0, res0, left0 = seen()
    subscribe("want-a", a_id, [str(b.root), str(a.root)], lineage=only_b)
    rows1, across1, gone1, res1, _ = seen()
    check("SB6 a subscription to store A never reads store B: B at its location is passed over and the next one tried, and where "
          "none holds A the subscription is named as not read by Home, across and resolve",
          a_id != b_id and [r.get("identity") for r in rows0] == [None] and b_id[:12] in rows0[0]["problem"] and across0 == set()
          and gone0 == ["want-a"] == left0 and res0 == "MISSING"
          and [r.get("identity") for r in rows1] == [a_id] and a_held in across1 and b_held not in across1 and gone1 == [] and res1 == "MISSING",
          (rows0, across0, gone0, res0, left0, rows1, across1, gone1, res1))
    for side, branch in ((a, "store-a"), (b, "store-b")):
        git(me.root, "fetch", "-q", str(side.root), f"master:refs/heads/{branch}")
    subscribe("src-wrong", a_id, ["refs/heads/store-b"])
    subscribe("src-right", b_id, ["refs/heads/store-b"])
    subscribe("src-gone", a_id, ["refs/heads/store-none"])
    trust, profile, _ = RP.Repo(me.root).config()
    info = {x["name"]: x for x in SRC.with_sources(me.root, RP.Repo(me.root).store.snapshot(), {}, trust=trust, profile=profile)[1]}
    recs, wrong, right = RP.Repo(me.root).report()["_recs"], info.get("src-wrong", {}), info.get("src-right", {})
    check("SB7 a ref is read for the identity its subscription names: another store there adds nothing and says why, and the one that "
          "names what is there is read beside it",
          wrong.get("records") == 0 and b_id[:12] in wrong.get("why", "") and right.get("records", 0) > 0 and "why" not in right
          and info["src-gone"]["commit"] is None and "why" not in info["src-gone"] and b_held in recs, info)
    me.put("alice", "entity", {"state": "dropped", "identity": b_id, "where": ["refs/heads/store-b"], "name": "src-right", "actors": ["alice"]},
           SUB.SCHEMA, lineage=next(i for i, r in recs.items() if r["body"].get("name") == "src-right"))
    check("SB7b with only the subscription to another store left, nothing of the ref's store is read",
          b_held not in RP.Repo(me.root).report()["_recs"])

    # SB9: a record that names no ref was passed over unsaid; two of them by one actor are two
    for n in ("away", "farther"):
        me.put("alice", "entity", {"state": "read", "where": ["/elsewhere", "https://example.org/x/"], "name": n, "actors": ["alice"]}, SUB.SCHEMA)
    told = cli(me.root, "status")[1]
    none = Repo(git_init=True)
    none.attest("alice", none.put("bob", "schema", SUB.STORE_SCHEMA))
    none.put("alice", "entity", {"state": "read", "where": ["/elsewhere"], "name": "away", "actors": ["alice"]}, SUB.SCHEMA)
    check("SB9 a subscription that names no Git ref is named by status as not read, each of them, beside other sources or alone",
          [told.count(f"{n} at no ref: not read: none of the 2 location(s)") for n in ("away", "farther")] == [1, 1]
          and "away at no ref: not read: none of the 1 location(s)" in cli(none.root, "status")[1], told)

    # SB5: store@1 name collisions terminate cleanly across subscriptions, home, and _merge_sources (finding 916a9884)
    def mk_sub(idx, name, refs=None):
        return {
            "identity": f"{idx:064x}", "lineage": str(idx), "version": f"v{idx}",
            "where": refs or [f"refs/heads/s{idx}"], "roles": [], "name": name, "actors": ["claude"],
        }
    orig_subs = SUB.subscriptions
    try:
        SUB.subscriptions = lambda *a: [mk_sub(1, "a-1"), mk_sub(2, "a-4"), mk_sub(3, "a"), mk_sub(4, "a"),
                                        mk_sub(5, "m", ["refs/heads/m1", "refs/heads/m2", "refs/heads/m3"])]
        sub_names = [s["name"] for s in SUB.sources_from_store(None, None, None)]
    finally:
        SUB.subscriptions = orig_subs
    used_home = {"w", "w-2", "w-3"}
    picked_home = H._unique_sub_name({"name": "w"}, "0" * 64, used_home)
    long_base = "z" * 63
    long_pick = H._unique_sub_name({"name": long_base}, "0" * 64, {long_base, f"{long_base[:61]}-2"})
    merged = SRC._merge_sources(
        [{"name": "x-3", "ref": "refs/heads/a", "actors": ["claude"]},
         {"name": "x", "ref": "refs/heads/b", "actors": ["claude"]}],
        [{"name": "x", "ref": "refs/heads/c", "actors": ["claude"], "identity": "0" * 64, "roles": []}],
    )
    merged_names = [s["name"] for s in merged]
    check("SB5 store@1 name collisions increment to a fresh unique handle <=63 chars without looping",
          len(set(sub_names)) == len(sub_names) == 7
          and picked_home not in {"w", "w-2", "w-3"}
          and len(long_pick) <= 63 and long_pick not in {long_base, f"{long_base[:61]}-2"}
          and len(set(merged_names)) == len(merged_names) == 3,
          (sub_names, picked_home, long_pick, merged_names))


def files_blob_cases():
    # FB1: claims replay deduplicates identical files maps into one blob; drift and verify resolve both forms
    import contextlib
    import io
    quiet = contextlib.redirect_stdout(io.StringIO())
    r = checker_repo()
    (r.root / "lib").mkdir()
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    (r.root / "tests" / "mutants.py").write_text(HARNESS.replace("warrant/engine.py", "lib/code.py"))
    l1 = claim(r, id="FB-1")
    l2 = claim(r, id="FB-2")
    base = r.commit("two claims sharing one import closure")
    with quiet:
        filed = CL.replay(RP.Repo(r.root), CHECKER_KEY)
    r.commit("replay accepts both claims")
    rep = RP.Repo(r.root).report()
    accepts = [rep["_recs"][i] for i in filed]
    blobs_dir = r.root / ".warrant" / "blobs"
    blob_files = [p.name for p in sorted(blobs_dir.iterdir())] if blobs_dir.is_dir() else []
    files_ref = accepts[0]["body"]["files"]
    resolved_map = P.resolve_files(files_ref, rep.get("_blobs"))
    with quiet:
        again = CL.replay(RP.Repo(r.root), CHECKER_KEY)
    d_fresh_1, rel_fresh_1 = gated(r, l1)
    d_fresh_2, rel_fresh_2 = gated(r, l2)
    # verify passes with the blob present (catch failures so mutants still reach check())
    try:
        verified_ok = CL.verify(RP.Repo(r.root), base)
    except RP.Failed:
        verified_ok = -1
    # non-checker counted acceptance on goal@1 citing the blob ref resolves via drift.pinned & gate
    g_root = r.entity("alice", "goal@1", {"state": "open", "key": "G-BLOB-PY", "text": "blob pinned goal"})
    g_met = r.entity("alice", "goal@1", {"state": "met", "key": "G-BLOB-PY", "text": "blob pinned goal", "established": ["held"]}, lineage=g_root)
    lead_acc = r.attest("bob", g_met, commit=git(r.root, "rev-parse", "HEAD"), files=files_ref)
    # legacy inline files dict on l2 beside checker's blob ref
    inline_acc = r.attest("bob", l2, commit=git(r.root, "rev-parse", "HEAD"), files={"lib/code.py": resolved_map["lib/code.py"]} if isinstance(resolved_map, dict) else {})
    r.commit("non-checker blob and inline pins")
    pinned_map = D.pinned(RP.Repo(r.root).report())
    _, rel_goal_fresh = gated(r, g_root)
    # Verify fails if the referenced files blob is missing
    missing_failed = False
    blob_path = blobs_dir / files_ref if isinstance(files_ref, str) else None
    if blob_path is not None and blob_path.is_file():
        saved_blob = blob_path.read_bytes()
        blob_path.unlink()
        try:
            try:
                CL.verify(RP.Repo(r.root), base)
            except RP.Failed as e:
                missing_failed = e.code == "CLAIM_REPLAY_DIFFERS"
        finally:
            blob_path.write_bytes(saved_blob)
    # Edit code -> both blob-pinned claims and non-checker blob-pinned goal read CHANGED / STALE
    (r.root / "lib" / "code.py").write_text("X = 2\n")
    r.commit("edit pinned module")
    d_stale_1, rel_stale_1 = gated(r, l1)
    d_stale_2, rel_stale_2 = gated(r, l2)
    d_goal_stale, rel_goal_stale = gated(r, g_root)
    check("FB1 claims replay deduplicates identical import-closure files maps into one blob; second replay skips both; "
          "drift and verify resolve both blob-referenced and inline pins and reject missing blobs",
          len(accepts) == 2 and isinstance(files_ref, str) and len(files_ref) == 64
          and accepts[1]["body"]["files"] == files_ref
          and all(files_ref in rec["refs"] for rec in accepts)
          and len(blob_files) == 1 and blob_files[0] == files_ref
          and isinstance(resolved_map, dict) and set(resolved_map) == {"lib/code.py", "tests/q_test.py"}
          and again == []
          and d_fresh_1.get("verdict") == "UNCHANGED" == d_fresh_2.get("verdict")
          and rel_fresh_1 == "ELIGIBLE" == rel_fresh_2 == rel_goal_fresh
          and verified_ok == 2
          and lead_acc in RP.Repo(r.root).report()["_recs"]
          and inline_acc in RP.Repo(r.root).report()["_recs"]
          and any(f == resolved_map for _, f, *_ in pinned_map.get(g_met, []))
          and missing_failed
          and d_stale_1.get("verdict") == "CHANGED" == d_stale_2.get("verdict") == d_goal_stale.get("verdict")
          and rel_stale_1 == D.STALE == rel_stale_2 == rel_goal_stale,
          (blob_files, files_ref, again, d_fresh_1, rel_fresh_1, verified_ok, missing_failed, d_stale_1, rel_stale_1, rel_goal_stale))
def native_envelope_cases():
    """A line signed in the form `dsse` is an in-toto attestation already (docs/INTOTO.md, record-v1): `warrant intoto records` writes its
    envelope with no key and no new signature, and `verify` holds it to the record it carries."""
    import base64
    import intoto_vectors as IV
    from warrant import intoto as I
    from warrant import jcs as C
    kept = json.loads(IV.NATIVE.read_text())
    vtrust = {"warrant": "trust/3", "keys": {a: [kept["actorKey"]] for a in ("codex", "claude")}}

    def held(x):
        try:
            return I.verify_record(x["envelope"], [], vtrust)["record"] == x["id"] == R.rid(x["line"]["record"]) and I.native(x["line"]) == x["envelope"]
        except I.Refused as e:
            return e.code
    got = [held(x) for x in kept["lines"]]
    check("IT28 docs/intoto/vectors/record-v1.json is what tests/intoto_vectors.py builds, and each of its lines is the envelope beside it",
          IV.NATIVE.read_text() == IV.text(IV.natives) and got == [True] * 9, got)
    r = Repo()
    t = r.entity("alice", "pr-head@1", {"state": "head", "commit": "c" * 40, "tree": "d" * 40})
    old = r.attest("bob", t)
    rec = R.record("attest", "bob", r.t + 1, {"target": t, "verdict": "accept"}, refs=[t], prev=old)
    i, line = R.line(rec, KEYS["bob"], "dsse")
    r.store.add_lines([line])
    code, out = cli(r.root, "intoto", "records", "--all", "--store", ".warrant")
    rows = [json.loads(x) for x in out.splitlines() if x.startswith("{")]
    env = rows[0] if rows else {}
    stmt = json.loads(base64.b64decode(env.get("payload", "e30=")))
    check("IT21 records --all writes the envelope of each line signed as DSSE, and no other line's: the record is the predicate, its signature the "
          "actor's own", code == 0 and len(rows) == 1 and stmt.get("predicate") == rec and stmt["predicateType"] == R.PREDICATE
          and base64.b64decode(env["signatures"][0]["sig"]).hex() == json.loads(line)["sig"]["dsse"], (code, out[:300]))
    one, wrote = cli(r.root, "intoto", "records", i, "--store", ".warrant", "--out", "one.jsonl")
    told = [I.natives(r.store.snapshot(), x)[1] for x in ([i], [i, old], [old, t], None)]
    check("DL21 how many of the records asked for have no such envelope is counted: whoever names one of each is told of the one passed over",
          told == [0, 1, 2, len(r.store.snapshot().lines) - 1], told)
    none = [cli(r.root, "intoto", "records", x, "--store", ".warrant")[0] for x in (old, "f" * 64)]
    check("IT22 records ID writes that record's envelope to a file; an id signed in the other form alone, or not held, is refused",
          one == 0 and json.loads((r.root / "one.jsonl").read_text()) == env and none == [2, 2], (one, wrote, none))

    def said(e, signers=(), trust=None):
        try:
            return I.verify_record(e, signers, trust)["verdict"]
        except I.Refused as x:
            return x.code
        except Exception as x:                          # noqa: BLE001 - a crash is a verdict of this case, not of the run
            return repr(x)[:80]

    def carrying(payload, key=KEYS["bob"]):
        payload = payload if isinstance(payload, bytes) else C.canon(payload)
        return {"payloadType": I.PAYLOAD_TYPE, "payload": base64.b64encode(payload).decode(),
                "signatures": [{"keyid": key.id, "sig": base64.b64encode(bytes.fromhex(key.sign(R.pae(I.PAYLOAD_TYPE, payload)))).decode()}]}
    bob, trust = KEYS["bob"].public, r.trust
    good = [said(env, [bob]), said(env, [], trust), said(env, [bob], trust), said(carrying(stmt), [bob])]
    check("IT23 the envelope verifies under the signer's key, under a receiver's trust, and under both", good == ["VERIFIED"] * 4, good)
    text = base64.b64decode(env["payload"])
    challenge = R.record("challenge", f"key:{KEYS['eve'].public}", 5, {"target": t, "statement": "s"}, refs=[t])
    bad = {"another signer": said(env, [KEYS["eve"].public]), "signed by another": said(carrying(stmt, KEYS["eve"]), [], trust),
           "a signer the receiver does not bind": said(env, [KEYS["eve"].public], trust), "no key": said(env), "no trust": said(env, [], {"keys": 7}),
           "a space more": said(carrying(text + b" "), [bob]), "another subject": said(carrying(dict(stmt, subject=stmt["subject"][:1] * 2)), [bob]),
           "another type": said(carrying(dict(stmt, predicateType="x")), [bob]), "no record": said(carrying(dict(stmt, predicate=dict(rec, warrant="4"))), [bob]),
           "a record of no shape": said(carrying(dict(stmt, predicate=7)), [bob]), "no predicate": said(carrying({"predicateType": R.PREDICATE}), [bob]),
           "a list": said(carrying([]), [bob]), "not JSON": said(carrying(b"{"), [bob]), "no signature": said(dict(env, signatures=[]), [bob])}
    want = {"another signer": "SIGNATURE", "signed by another": "SIGNATURE", "a signer the receiver does not bind": "UNBOUND", "no key": "SIGNATURE", "no trust": "RECEIVER",
            "a space more": "STATEMENT", "another subject": "STATEMENT", "another type": "STATEMENT", "no record": "RECORD", "a record of no shape": "RECORD",
            "no predicate": "STATEMENT", "a list": "STATEMENT", "not JSON": "STATEMENT", "no signature": "ENVELOPE"}
    check("IT24 an envelope that is not the one its record makes, or not signed by a key asked for, is refused by its reason", bad == want,
          {k: v for k, v in bad.items() if want[k] != v})
    named = I.native(json.loads(R.line(challenge, KEYS["eve"], "dsse")[1]))
    check("IT25 a challenge under key:<hex> is held to the key it names, with no entry in the receiver's trust",
          said(named, [], trust) == "VERIFIED" and said(carrying(json.loads(base64.b64decode(named["payload"]))), [], trust) == "SIGNATURE")
    (r.root / "two.jsonl").write_text(json.dumps(env) + "\n" + json.dumps(carrying(text + b" ")) + "\n")
    ok, bad = (cli(r.root, "intoto", "verify", n, "--receiver", ".warrant/v3.json") for n in ("one.jsonl", "two.jsonl"))
    check("IT26 `warrant intoto verify` reads such an envelope by its predicate's type, and one bad among several is a refusal",
          ok[0] == 0 and "VERIFIED" in ok[1] and bad[0] != 0, (ok, bad))
    rep = r.report()
    left = cli(r.root, "intoto", "export", i, "--key", str(r.seed("bob")), "--store", ".warrant")[0]
    code, out = cli(r.root, "intoto", "export", "--all", "--key", str(r.seed("bob")), "--store", ".warrant")
    wrote = [json.loads(base64.b64decode(json.loads(x)["payload"]))["predicate"]["acceptance"] for x in out.splitlines() if x.startswith("{")]
    check("IT27 the store counts that acceptance as any other; acceptance-v1, which names the other form alone, is not written for it, and "
          "export --all still writes the others", rep["basis"].get("SIGNED", 0) > 0 and not rep["rejected"] and left == 2 and (code, wrote) == (0, [old]),
          (left, rep["rejected"], code, wrote, old))
    can = I.acceptances(r.store.snapshot(), trust)
    check("DL22 and how many it cannot write is counted", can == ([old], 1), can)


def intoto_cases():
    """Acceptances as in-toto attestations (warrant/intoto.py, docs/INTOTO.md): the conformance vectors are the
    build's, every refusal they list is refused with its code, and a store's acceptance goes out through `warrant
    intoto export` and comes back through `warrant intoto verify` and `blob`."""
    import base64
    import intoto_vectors as IV
    from warrant import intoto as I
    XR_NOTE = next(ast.literal_eval(n.value) for n in ast.parse((ROOT / "experiments/export-read/ask.py").read_text()).body
                   if isinstance(n, ast.Assign) and n.targets[0].id == "NOTE")          # the words the six models were given
    try:
        vec = IV.build()
    except Exception as e:                              # the case's FAIL, not the run's crash
        check("IT1 the vectors can be built", False, repr(e)[:200])
        return
    check("IT1 docs/intoto/vectors/acceptance-v1.json is what tests/intoto_vectors.py builds, byte for byte (RFC 8785 "
          "statement, deterministic Ed25519)", IV.OUT.read_text() == IV.text(), "run python3 tests/intoto_vectors.py")
    trust = vec["receiver_trust"]
    try:
        got = I.verify(vec["envelope"], [vec["keys"]["exporter"]], trust)
        first = I.verify(vec["first_person"], [], trust)
    except ValueError as e:
        check("IT2 the vector's two envelopes verify", False, repr(e)[:200])
        return
    check("IT2 the vector's envelope verifies under the exporter's key with the actor's key bound, not first person; "
          "the actor's own envelope verifies under the receiver's keys alone and is first person; the subjects are the "
          "target record and its commit",
          got["verdict"] == "VERIFIED" and got["actor_key_bound"] is True and got["first_person"] is False
          and first["first_person"] is True and first["signer_actor"] == "codex"
          and got["subjects"] == ["git:s0fractal/warrant@" + IV.COMMIT, "warrant:record:" + got["target"]], (got, first))
    wrong = []
    for c in vec["refused"]:
        try:
            I.verify(c["envelope"], c["signers"], c["trust"])
            wrong.append((c["case"], "VERIFIED"))
        except Exception as e:                     # one that is no Refused has no code: it would stop a whole file of envelopes
            code = getattr(e, "code", type(e).__name__)
            if code != c["code"]:
                wrong.append((c["case"], code, str(e)))
    check("IT3 every refused vector is refused with its code (another signer, a payload changed after signing, another "
          "predicate type, a member named twice in the payload, a member that is not its record's, a record whose signature is another key's, changed or none, "
          "a decline, another target, another subject, an actor key the receiver does not bind; bytes that are no JSON in UTF-8, a value with no canonical bytes)",
          not wrong and len(vec["refused"]) == 156, wrong)
    said, off = 0, []
    for c in vec["verified"]:
        try:
            said += I.verify(c["envelope"], c["signers"], c["trust"])["verdict"] == "VERIFIED"
        except ValueError as e:
            off.append((c["case"], str(e)[:100]))
    check("IT8 what the document leaves open verifies: spaces, a member it does not name, a wrong keyid, a signature of another before the right one; and so do a record outside ASCII, a later version, a target that is no entity, and what lies at the edge of each limit",
          said == 35 and not off, (said, off))
    says, off, two = 0, [], IV.build2()
    for c in [*two["verified"], *two["refused"]]:
        env, why = c["envelope"], c["case"]
        says += 1
        want = c.get("code", "VERIFIED")
        try:
            got = I.verify(env, c["signers"], c["trust"])["verdict"]
        except Exception as e:                          # NOSONAR: a crash is no answer
            got = getattr(e, "code", repr(e))
        if got != want:
            off.append((why, want, got))
    check("IT30 every vector whose envelope holds a statement of version 1, carried over to the draft of version 2, gets the same answer; only a member of the predicate "
          "that the document does not name is ignored there and refused by version 1; and so do the cases of the four differences alone", not off and says > 118, (says, off[:6]))
    shapes = [json.loads(p.read_text()) for p in (IV.SHAPE, IV.SHAPE2)]
    check("IT34 the draft's vectors and its JSON Schema are what tests/intoto_vectors.py builds, and each version's schema names the members its reader asks for: closed in version 1, open in the draft",
          IV.DRAFT.read_text() == IV.text(IV.build2) and IV.SHAPE2.read_text() == IV.shape2()
          and [(x["required"], list(x["properties"]), x["additionalProperties"]) for x in shapes] == [(list(m), list(m), o) for m, o in ((I.PREDICATE_MEMBERS, False), (I.PREDICATE2_MEMBERS, True))],
          "run python3 tests/intoto_vectors.py")
    two = I.statement(vec["actor_line"], IV.ACTOR.public, vec["target_record"], IV.REPO, I.PREDICATE2)
    said = {}
    for name, change in {"as it is": {}, "seconds": {"acceptedAt": vec["actor_line"]["record"]["at"]}, "another time": {"acceptedAt": "2026-11-13T00:00:00Z"}, "another spelling": {
            "acceptedAt": two["predicate"]["acceptedAt"].replace("Z", "+00:00")}, "other words": {"notEstablished": "nothing"}, "no words": {"notEstablished": None},
            "version 1's member beside it": {"at": 1}, "of version 1": {"kind": I.PREDICATE}, "a member dropped": {"drop": "notEstablished"}}.items():
        x = json.loads(json.dumps(two))
        x["predicateType"] = change.pop("kind", I.PREDICATE2)
        x["predicate"].pop(change.pop("drop", None), None)
        x["predicate"].update(change)
        try:
            said[name] = I.verify(I.envelope(x, IV.EXPORTER), [IV.EXPORTER.public])["verdict"]
        except Exception as e:                          # NOSONAR: a crash is no answer
            said[name] = getattr(e, "code", repr(e))
    check("IT31 the draft says the time as RFC 3339 does and, in the words that were tried, what it does not establish; any other time or words are refused",
          said == dict(dict.fromkeys(said, "PREDICATE"), **{"as it is": "VERIFIED", "version 1's member beside it": "VERIFIED"})
          and two["predicate"]["acceptedAt"] == "2026-11-14T00:37:34Z" and two["predicate"]["notEstablished"] == XR_NOTE
          and all(x in (IV.ROOT / "docs/intoto/acceptance-v2.md").read_text() for x in (f"   > {XR_NOTE}\n", f"`{I.PREDICATE2}`", str(I.LAST_SECOND))), (said, two["predicate"]["acceptedAt"]))
    ends = []
    for at in (0, I.LAST_SECOND, I.LAST_SECOND + 1, 2 ** 53 - 1):
        line = IV.stored(vec["target_record"], at=at)
        try:
            ends.append(I.statement(line, IV.ACTOR.public, vec["target_record"], IV.REPO, I.PREDICATE2)["predicate"]["acceptedAt"])
        except Exception as e:                          # NOSONAR: a crash is no answer
            ends.append(getattr(e, "code", repr(e)))
    check("IT32 a time RFC 3339 cannot write has no statement of version 2, and that is an answer", ends == ["1970-01-01T00:00:00Z", "9999-12-31T23:59:59Z", "PREDICATE", "PREDICATE"], ends)
    check("IT18 docs/intoto/unicode-14.0.0-assigned.txt, which a reader with another Unicode library goes by, is the table the reader here has",
          IV.TABLE.read_text() == IV.table() and sum(int(b, 16) - int(a, 16) + 1 for a, b in (x.split("-") for x in IV.TABLE.read_text().split()))
          == sum(IV.S.assigned14(c) for c in range(0x110000)))
    import intoto_odd as IO
    counts, off = IO.differences(vec)
    check("IT19 a verifier another family wrote from the document alone (tests/second_reader) gives this one's answer on every vector and on every envelope "
          "with one value replaced, dropped or added", not off and sum(counts.values()) > 2700 and len(counts) == 11, (off[:5], dict(counts)))
    doc = (IV.ROOT / "docs/intoto/acceptance-v1.md").read_text()
    check("IT20 the weak keys the document lists are the ones the reader refuses", {bytes.fromhex(x) for x in re.findall(r"^  `([0-9a-f]{64})`[,.]$", doc, re.M)} == IV.K._WEAK)
    r = Repo()
    t = r.entity("alice", "pr-head@1", {"state": "head", "commit": "c" * 40, "tree": "d" * 40})
    a = r.attest("bob", t)
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    r.attest("bob", o, verdict="decline", reason="r")
    seed = r.seed("bob")
    code, out = cli(r.root, "intoto", "export", "--all", "--key", str(seed), "--store", ".warrant")
    envs = [json.loads(x) for x in out.splitlines() if x.strip()]
    (r.root / "env.jsonl").write_text(out)
    code2, out2 = cli(r.root, "intoto", "verify", "env.jsonl", "--receiver", ".warrant/v3.json", "--json")
    rep = [json.loads(x) for x in out2.splitlines() if x.strip()]
    said = cli(r.root, "intoto", "verify", "env.jsonl", "--receiver", ".warrant/v3.json")[1].splitlines()
    drafted = cli(r.root, "intoto", "export", "--all", "--draft-v2", "--key", str(seed), "--store", ".warrant")[1]
    (r.root / "env2.jsonl").write_text(drafted)
    read = cli(r.root, "intoto", "verify", "env2.jsonl", "--receiver", ".warrant/v3.json", "--json")
    check("IT33 `export` writes version 1 unless the draft is asked for by name, and `verify` reads both and says which it was",
          [x.get("predicate_type") for x in rep] == [I.PREDICATE] and read[0] == 0 and [json.loads(x).get("predicate_type") for x in read[1].splitlines()] == [I.PREDICATE2], (rep, read))
    check("IT29 `warrant intoto verify` says once, under its lines, what a verified envelope does not establish, and with --json in each answer; the four things only the store tells are named",
          sum(x.startswith("NOT ESTABLISHED ") for x in said) == 1 and said[-1] == f"NOT ESTABLISHED {I.NOT_ESTABLISHED}" and len(said) == len(out2.splitlines()) + 1
          and all(json.loads(x)["not_established"] == I.NOT_ESTABLISHED for x in out2.splitlines())
          and all(w in I.NOT_ESTABLISHED for w in ("a role", "enough others", "an objection stands", "a later version")), (said, out2[:300]))
    check("IT4 `warrant intoto export --all` writes one DSSE envelope per signed acceptance (a decline is none), and "
          "`warrant intoto verify --receiver` verifies it under the store's own trust, first person, actor key bound",
          code == 0 and len(envs) == 1 and envs[0]["payloadType"] == I.PAYLOAD_TYPE and code2 == 0
          and [(x["verdict"], x["acceptance"], x["actor"], x["first_person"], x["actor_key_bound"]) for x in rep]
          == [("VERIFIED", a, "bob", True, True)], (code, code2, out2))
    snap, said = r.store.snapshot(), []
    line, other, bob = snap.lines[a][0], snap.lines[o][0]["record"], KEYS["bob"].public
    for ask in (lambda: I.export(snap, ["f" * 64], KEYS["bob"], r.trust, "o/r"), lambda: I.statement(line, bob, other, "o/r"),
                lambda: I.statement(dict(line, sig=None), bob, snap.lines[t][0]["record"], "o/r"),
                lambda: I.native(line), lambda: I.natives(snap, ["f" * 64])):
        try:
            ask()
            said.append("made")
        except I.Refused as e:
            said.append((e.code, str(e)))
        except Exception as e:                          # NOSONAR: a crash is no answer
            said.append(repr(e))
    check("DL20 no statement is made of a record the store lacks, of an acceptance beside another record than its target, or of one nobody signed, nor is a line signed in the other form given as an envelope; and the refusal says why",
          said[:1] == [("RECORD", "f" * 64 + ": no such record in the store")] and [x[0] for x in said[1:]] == ["TARGET", "ACTOR_SIG", "ACTOR_SIG", "RECORD"]
          and all(isinstance(x[1], str) and " " in x[1] for x in said), said)
    empty = Repo()
    empty.entity("alice", "goal@1", {"state": "open", "text": "t", "key": "G1"})
    key = ("--key", str(empty.seed("bob")), "--store", ".warrant")
    got = []
    for ask in (("blob", "f" * 64, *key[2:]), ("export", "--all", *key, "--out", "none.jsonl"), ("export", *key), ("records", *key[2:])):
        err = io.StringIO()
        with contextlib.chdir(empty.root), contextlib.redirect_stderr(err), mock.patch.dict(os.environ):
            os.environ.pop("WARRANT_REPO_ROOT", None)
            got.append((I.main([*ask]), err.getvalue().strip()))
    check("DL26 a command given nothing to write says so and writes no file: a record the store lacks, a store with no acceptance, no record named",
          got == [(2, f"REFUSED RECORD {'f' * 64}: no such record in the store"), (2, "REFUSED RECORD the store has no acceptance to export"),
                  (2, "REFUSED RECORD name acceptances, or --all"), (2, "REFUSED RECORD name records, or --all")] and not (empty.root / "none.jsonl").exists(), got)
    text = io.StringIO()
    with contextlib.chdir(r.root), contextlib.redirect_stdout(text), mock.patch.dict(os.environ):
        os.environ.pop("WARRANT_REPO_ROOT", None)
        code = I.main(["blob", t, "--store", ".warrant"])
    check("DL27 a record's bytes go also to an output that takes text alone", code == 0 and hashlib.sha256(text.getvalue().encode()).hexdigest() == t, text.getvalue()[:80])
    blob_out = io.BytesIO()
    old, env = os.getcwd(), os.environ.pop("WARRANT_REPO_ROOT", None)
    try:
        os.chdir(r.root)
        with contextlib.redirect_stdout(io.TextIOWrapper(blob_out, encoding="utf-8")) as w:
            bcode = I.main(["blob", t, "--store", ".warrant"])
            w.flush()
    finally:
        os.chdir(old)
        if env is not None:
            os.environ["WARRANT_REPO_ROOT"] = env
    stmt = json.loads(base64.b64decode(envs[0]["payload"])) if envs else {}
    check("IT5 `warrant intoto blob` writes the target record's canonical bytes: their SHA-256 is the statement's "
          "record subject, the blob a generic tool (cosign verify-blob-attestation) checks the attestation against",
          bcode == 0 and hashlib.sha256(blob_out.getvalue()).hexdigest() == t
          and {"sha256": t} in [x["digest"] for x in stmt.get("subject", [])], (bcode, blob_out.getvalue()[:80]))
    tampered = dict(envs[0], payload=base64.b64encode(base64.b64decode(envs[0]["payload"]).replace(b'"bob"', b'"eve"')).decode()) if envs else {}
    (r.root / "bad.json").write_text(json.dumps(tampered))
    code3, out3 = cli(r.root, "intoto", "verify", "bad.json", "--receiver", ".warrant/v3.json")
    code4, _ = cli(r.root, "intoto", "verify", "env.jsonl", "--signer", KEYS["carol"].public)
    (r.home / "env.jsonl").write_text(out)
    outside = (str(r.home / "env.jsonl"), "--receiver", ".warrant/v3.json"), ("env.jsonl", "--receiver", str(r.home / "nowhere.json"))
    (code8, _), (code9, _) = (cli(r.root, "intoto", "verify", *x) for x in outside)
    codes = []
    for x in outside:                                   # `cli` keeps no standard error, where the refusal's code is said
        try:
            with contextlib.chdir(r.root):
                codes.append(I._verify_cmd(I._parser().parse_args(["verify", *x])))
        except I.Refused as e:
            codes.append(e.code)
        except OSError as e:
            codes.append(type(e).__name__)
    check("IT6 `warrant intoto verify` exits 1 on an envelope changed after signing, and on one no --signer key signed; "
          "it reads no envelope or receiver outside the current directory (exit 2, and PATH is what it says)",
          code3 == 1 and out3.startswith("REFUSED SIGNATURE") and code4 == 1 and code8 == 2 and code9 == 2
          and codes == ["PATH", "PATH"], (code3, out3, code4, code8, code9, codes))
    git(r.root, "init", "-q")                            # so that a --store left out has a store to fall back to
    fallback = cli(r.root, "intoto", "blob", t)[0]
    def direct(*argv):                                   # past `warrant`'s own dispatch
        with contextlib.chdir(r.root), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                return I.main(list(argv))
            except SystemExit as e:
                return e.code
    unset = (
        ("verify", "env.jsonl", "--signer", KEYS["bob"].public, "--receiver", ""), ("export", "--all", "--key", str(seed), "--store", ""),
        ("export", "--all", "--key", str(seed), "--store", ".warrant", "--out", ""), ("blob", t, "--store", ""))
    bare = [direct(*x) for x in unset]
    with mock.patch.object(Args, "_get_value", argparse.ArgumentParser._get_value):       # and the code behind the parser takes none either
        behind = [direct(*x) for x in unset]
    check("IT13 an option given as an empty string (an unset variable of a shell) is refused, never taken for one left out: with no "
          "receiver the actor's key would go unbound", fallback == 0 and bare == behind == [2, 2, 2, 2], (fallback, bare, behind))
    # the third round (308e41ed, dacd1d7f, fd97d83f, 57eaba26). No vector holds a lone surrogate in a trust: some languages could not read the file
    odd = {"warrant": "trust/3", "keys": {"\ud800": [], "bob": [KEYS["bob"].public]}}
    text = json.dumps({"trust": r.trust, "x": "\u2241"}, ensure_ascii=False)
    deeper = json.dumps({"trust": r.trust, "a": "\u2241", "x": IV.nest(600)}, ensure_ascii=False)
    for n, raw in (("odd.json", json.dumps({"trust": odd}).encode()), ("u16.json", text.encode("utf-16-le")), ("bom.json", b"\xef\xbb\xbf" + text.encode()),
                   ("deep16.json", deeper.encode("utf-16-le")), ("deep8.json", deeper.encode()), ("u8.json", text.encode())):
        (r.root / n).write_bytes(raw)
    got = {n: cli(r.root, "intoto", "verify", "env.jsonl", "--signer", KEYS["bob"].public, "--receiver", n)[0]
           for n in ("odd.json", "u16.json", "bom.json", "deep16.json", "deep8.json", "u8.json")}
    try:
        I.verify(envs[0], [KEYS["bob"].public], odd)
        why = "VERIFIED"
    except I.Refused as e:
        why = e.code
    check("IT15 a receiver is JSON in UTF-8 with no byte order mark, nested 512 deep at most, and its trust has canonical bytes", why == "RECEIVER"
          and got == {"odd.json": 2, "u16.json": 2, "bom.json": 2, "deep16.json": 2, "deep8.json": 2, "u8.json": 0}, (why, got))
    lines = [json.dumps(dict(envs[0], note=f"a{c}b"), ensure_ascii=False) for c in "\u2028\u2029\x85"]
    (r.root / "seps.jsonl").write_bytes("\r\n".join(lines + [""]).encode())
    code, said = cli(r.root, "intoto", "verify", "seps.jsonl", "--signer", KEYS["bob"].public)
    check("IT16 a file of envelopes is cut at newlines alone: U+2028, U+2029 and U+0085 may stand in a JSON string", code == 0
          and said.count("VERIFIED") == 3, (code, said[:200]))
    store = json.loads((r.dot / "v3.json").read_text())
    (r.dot / "v3.json").write_text(json.dumps(dict(store, repository="\ud800")))
    try:
        with contextlib.chdir(r.root):
            I._read_store(I._parser().parse_args(["export", "--all", "--key", str(seed), "--store", ".warrant"]))
        why = "read"
    except I.Refused as e:
        why = e.code
    r.write_config()
    check("IT17 a store whose repository is no name UTF-8 can hold is refused as RECEIVER, before anything is written", why == "RECEIVER", why)
    deep = Repo()                                       # 8389af88: near the depth limit `export --all` stopped with nothing written
    root = deep.entity("alice", "pr-head@1", {"state": "head", "commit": "a" * 40, "tree": "b" * 40})
    low = deep.entity("alice", "pr-head@1", {"state": "head", "commit": "c" * 40, "opened": {"x": IV.nest(252)}})
    ids = sorted([deep.attest("bob", root), deep.attest("bob", root, x=IV.nest(253)), deep.attest("bob", low)])
    code, out = cli(deep.root, "intoto", "export", "--all", "--key", str(deep.seed("bob")), "--store", ".warrant")
    (deep.root / "deep.jsonl").write_text(out)
    back, said = cli(deep.root, "intoto", "verify", "deep.jsonl", "--receiver", ".warrant/v3.json")
    check("IT14 an acceptance or a target nested as deep as a store holds one is exported with the others, and verifies: only its "
          "payload is not in canonical form, which no reader needs", code == 0 and back == 0
          and sorted(json.loads(base64.b64decode(json.loads(x)["payload"]))["predicate"]["acceptance"] for x in out.splitlines()) == ids
          and said.count("VERIFIED") == 3, (code, back, said[:300]))
    code7, _ = cli(r.root, "intoto", "export", a, "--key", str(seed), "--store", ".warrant", "--out", str(r.home / "out.jsonl"))
    r.trust["keys"]["bob"] = [KEYS["carol"].public]
    r.write_config()
    code5, _ = cli(r.root, "intoto", "export", a, "--key", str(seed), "--store", ".warrant")
    code6, _ = cli(r.root, "intoto", "export", o, "--key", str(seed), "--store", ".warrant")
    check("IT7 export refuses an acceptance no line of which is signed by a key the receiver binds to its actor, a "
          "record that is no acceptance, and --out outside the current directory", code5 == 2 and code6 == 2 and code7 == 2
          and not (r.home / "out.jsonl").exists(), (code5, code6, code7))
    # antigravity's findings on head version 79b0f876a50d (commit 5a6bf7a9): an unvalidated receiver, export --all
    # stopped by one acceptance, a v3.json link followed out of the store, a lax envelope reader
    r.trust["keys"]["bob"] = [KEYS["bob"].public]
    r.write_config()
    for name, doc in (("null.json", {"trust": None}), ("bare.json", {"trust": {"warrant": "trust/3", "keys": {"bob": KEYS["bob"].public}}}),
                      ("list.json", [1]), ("keys.json", {"trust": {"warrant": "trust/3", "keys": [1]}})):
        (r.root / name).write_text(json.dumps(doc))
    got = [cli(r.root, "intoto", "verify", "env.jsonl", "--signer", KEYS["bob"].public, "--receiver", n)[0]
           for n in ("null.json", "bare.json", "list.json", "keys.json")]
    bare = {"warrant": "trust/3", "keys": {"bob": KEYS["bob"].public}}
    try:
        I.verify(envs[0], [KEYS["bob"].public], bare)
        why = "VERIFIED"
    except I.Refused as e:
        why = e.code
    check("IT9 verify refuses a receiver whose trust is null, binds a string where a list of keys stands, or is no "
          "trust at all (exit 2, no traceback): such a receiver skipped or faked the actor's key binding",
          got == [2, 2, 2, 2] and why == "RECEIVER", (got, why))
    other = Repo()
    t2 = other.entity("alice", "pr-head@1", {"state": "head", "commit": "e" * 40, "tree": "f" * 40})
    good = other.attest("bob", t2)
    other.attest("carol", t2)
    other.trust["keys"]["carol"] = [KEYS["dave"].public]
    other.write_config()
    code, out = cli(other.root, "intoto", "export", "--all", "--key", str(other.seed("bob")), "--store", ".warrant")
    rows = [json.loads(base64.b64decode(json.loads(x)["payload"]))["predicate"]["acceptance"] for x in out.splitlines() if x.strip()]
    check("IT10 export --all writes every acceptance it can and leaves out one whose key the receiver no longer binds, "
          "where it wrote nothing before", code == 0 and rows == [good], (code, rows))
    outside = r.home / "elsewhere.json"
    outside.write_text((r.dot / "v3.json").read_text())
    (r.dot / "v3.json").unlink()
    (r.dot / "v3.json").symlink_to(outside)
    code_l, _ = cli(r.root, "intoto", "export", "--all", "--key", str(seed), "--store", ".warrant")
    code_b, _ = cli(r.root, "intoto", "blob", t, "--store", ".warrant")
    (r.dot / "v3.json").unlink()
    r.write_config()
    r.dot.rename(r.root / "real")
    r.dot.symlink_to("real", target_is_directory=True)
    code_d, _ = cli(r.root, "intoto", "blob", t, "--store", ".warrant")
    r.dot.unlink()
    (r.root / "real").rename(r.dot)
    check("IT11 export and blob refuse a store whose v3.json is a link out of it, never reading its trust there, and a repository's own that is a link",
          code_l == 2 and code_b == 2 and code_d == 2, (code_l, code_b, code_d))
    env0 = json.loads(out.splitlines()[0]) if out.strip() else {}
    twice = '{"payload":"AAAA",' + json.dumps(env0, sort_keys=True)[1:]
    files = {"twice.json": twice, "nan.json": '{"a":NaN,' + json.dumps(env0, sort_keys=True)[1:], "scalar.json": "123", "deep.json": "[" * 100000 + "]" * 100000}
    for n, text in files.items():
        (r.root / n).write_text(text)
    res = {n: cli(r.root, "intoto", "verify", n, "--signer", KEYS["bob"].public) for n in files}
    check("IT12 verify refuses, one by one and with exit 1, an envelope that names a member twice (a first-wins reader "
          "sees another payload) or holds NaN, a value that is no object, and JSON nested past any reader's depth",
          all(c == 1 and o.startswith("REFUSED ENVELOPE") for c, o in res.values()), res)
    got = {}
    for n in (511, 512):                                 # beside what is signed, in a member nobody reads
        (r.root / "beside.json").write_text(json.dumps(dict(env0, x=IV.nest(n))))
        got[n] = cli(r.root, "intoto", "verify", "beside.json", "--signer", KEYS["bob"].public)
    check("DL23 the depth an envelope may have is the one the document names, also where nothing signed is that deep",
          got[511][0] == 0 and got[512][0] == 1 and "nested more than 512 deep" in got[512][1], got)


def envelope_cases():
    import envelope_test
    for fn in envelope_test.SECTIONS:
        fn()


def rebuild_cases():
    # RB: tools/rebuild_release.py compares a published release with a build of its tag, member by member (no network)
    import contextlib
    import hashlib
    import io
    import tarfile
    import zipfile
    sys.path.insert(0, str(ROOT / "tools"))
    import rebuild_release as RR

    def wheel(when=(2026, 1, 1, 0, 0, 0), mode=0o644, **files):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for name, text in files.items():
                i = zipfile.ZipInfo(name + ".py", when)
                i.external_attr = (0o100000 | mode) << 16
                z.writestr(i, text)
        return out.getvalue()

    def sdist(user, mtime):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz") as t:
            i = tarfile.TarInfo("w/a.py")
            i.size, i.uname, i.mtime = 1, user, mtime
            t.addfile(i, io.BytesIO(b"1"))
        return out.getvalue()

    def answer(theirs, ours, digest=None, version="1.0"):
        """(exit status, what was printed) of the command over these two releases."""
        def get(url):
            if url.endswith("/json"):
                return json.dumps({"urls": [{"filename": n, "url": "https://files/" + n, "digests": {
                    "sha256": digest or hashlib.sha256(b).hexdigest()}} for n, b in theirs.items()]}).encode()
            return theirs[url.rsplit("/", 1)[1]]
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            code = RR.main([version], get=get, build=lambda version, root, work: ours)
        return code, o.getvalue() + e.getvalue()
    base = {"w.whl": wheel(a="1", b="2"), "w.tar.gz": sdist("runner", 1)}
    later = {"w.whl": wheel(when=(2026, 2, 2, 0, 0, 0), a="1", b="2"), "w.tar.gz": sdist("me", 2)}
    code, text = answer(base, later)
    check("RB1 other times and another builder's name are the same release, and the two digests are shown",
          code == 0 and text.count("same  ") == 2 and "sha256 published" in text and "sha256 rebuilt" in text, (code, text))
    got = {k: answer({"w.whl": w}, {"w.whl": base["w.whl"]}) for k, w in {
        "contents differ: b.py": wheel(a="1", b="3"), "only in the published package: c.py": wheel(a="1", b="2", c=""),
        "only in the rebuilt one: b.py": wheel(a="1"), "kind or mode differs: a.py": wheel(mode=0o755, a="1", b="2")}.items()}
    check("RB2 another content, a member more, a member less and another mode are each named, exit 1",
          all(code == 1 and k in text for k, (code, text) in got.items()), got)
    code, text = answer(base, {"w.whl": base["w.whl"]})
    check("RB3 a file PyPI has and the tag does not build is a difference", code == 1 and "published only" in text, (code, text))
    with __import__("warnings").catch_warnings():
        __import__("warnings").simplefilter("ignore")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for text in ("bad", "1"):
                i = zipfile.ZipInfo("a.py")
                i.external_attr = 0o100644 << 16
                z.writestr(i, text)
        twice = out.getvalue()
    none = [answer(base, later, digest="0" * 64), answer({}, {}), answer({"w.whl": twice}, {"w.whl": wheel(a="1")}),
            answer(base, later, version="../x")]
    check("RB4 bytes PyPI's digest does not name, an empty release, a member held twice and a name that is no version: "
          "no answer, exit 2", all(code == 2 and text.startswith("NOT ANSWERED") for code, text in none)
          and "holds a.py twice" in none[2][1], none)

    def moded(mode, kind=tarfile.REGTYPE):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz") as t:
            i = tarfile.TarInfo("w/pkg")
            i.type, i.mode = kind, mode
            t.addfile(i)
        return {"w.tar.gz": out.getvalue()}
    pairs = [(0o644, 0o600), (0o755, 0o4755), (0o755, 0o700)]
    got = [answer(moded(x, k), moded(y, k)) for k in (tarfile.REGTYPE, tarfile.DIRTYPE) for x, y in pairs]
    got += [answer({"w.whl": wheel(mode=x, a="1")}, {"w.whl": wheel(mode=y, a="1")}) for x, y in pairs]
    check("RB6 other permissions with the same executable bit (0600, set-uid, 0700) differ, in an sdist's file and directory "
          "and in a wheel, and both modes are named (Codex's finding on #712)",
          len(got) == 9 and all(code == 1 and f"{x:04o}, rebuilt" in text and f" {y:04o})" in text
                                for (code, text), (x, y) in zip(got, pairs * 3)), got)
    def umask_now(*_):
        now = os.umask(0)
        os.umask(now)
        return now
    real, RR._build, mine = RR._build, umask_now, os.umask(0o077)
    try:
        during, after = RR.rebuilt("1.0", None, None), umask_now()
    finally:
        os.umask(mine)
        RR._build = real
    check("RB7 the tag is built under umask 022 whatever the user's is, and the user's is put back", (during, after) == (0o022, 0o077),
          (during, after))
    import stat

    def special(kind, minor=0):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz") as t:
            i = tarfile.TarInfo("w/pkg/a")
            i.type, i.linkname, i.devminor, i.mode = kind, "w/a.py", minor, 0o644
            t.addfile(i)
        return {"w.tar.gz": out.getvalue()}

    def unix(kind, name="w/a.py", body=b""):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            i = zipfile.ZipInfo(name)
            i.create_system, i.external_attr = 3, (kind | 0o644) << 16
            z.writestr(i, body)
        return {"w.whl": out.getvalue()}
    reg, folder = unix(stat.S_IFREG), unix(stat.S_IFDIR, "w/")
    odd = {f"tar {k!r}": special(k) for k in (tarfile.LNKTYPE, tarfile.SYMTYPE, tarfile.CHRTYPE, tarfile.BLKTYPE, tarfile.FIFOTYPE)}
    odd.update({f"zip {k:o}": unix(k) for k in (0, stat.S_IFLNK, stat.S_IFCHR, stat.S_IFIFO, stat.S_IFDIR)})
    odd["zip file named as a directory"] = unix(stat.S_IFREG, "w/")
    got = {k: (answer(x, x), answer(x, special(tarfile.REGTYPE) if "w.tar.gz" in x else reg)) for k, x in odd.items()}
    got["two devices"] = (answer(special(tarfile.CHRTYPE, 3), special(tarfile.CHRTYPE, 5)),) * 2
    check("RB5 a member that is neither a regular file nor a directory (a link, a device, a pipe, in either archive; a name and a "
          "type that disagree) is not answered, exit 2, even against itself; regular files and directories are (Codex 1c2c3002, 9b007eba)",
          all(code == 2 and "neither a regular file nor a directory" in text for pair in got.values() for code, text in pair)
          and answer(reg, reg)[0] == answer(folder, folder)[0] == 0
          and answer(folder, unix(stat.S_IFDIR, "w/", b"x"))[0] == 1, got)



def accepted_again_cases():
    """Who accepted work on a file that changed since is told of it, and what a reader of the work is shown (experiments/flow, 2027-01-01)."""

    def cmd(repo, *argv):
        with mock.patch.dict(os.environ, {"HOME": str(repo.root.parent)}):
            return cli(repo.root, *argv)
    r = Repo(git_init=True)
    (r.root / "one.py").write_text("a = 1\n"), (r.root / "two.py").write_text("b = 1\n")
    r.commit("code")
    goal = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"})
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "one is right", "serves": [], "answers": goal})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "one is right", "serves": [], "answers": goal, "established": ["one is 1"], "residual": ["two was not read"], "refs": ["one.py"]}, lineage=o)
    r.commit("records")
    seed = str(r.seed("bob"))
    waits = cmd(r, "roadmap", "due", "--actor", "bob")[1]
    unnamed = cmd(r, "attest", d, "--actor", "bob", "--key", seed), cli.err
    named = cmd(r, "attest", d, "--file", "one.py", "--file", "two.py", "--actor", "bob", "--key", seed), cli.err
    r.commit("accepted")
    before = [cmd(r, "roadmap", "due", "--actor", "bob"), cli.err, cmd(r, "status", "--actor", "bob")[1], cmd(r, "show", d)[1]]
    (r.root / "one.py").write_text("a = 2\n")
    edited = cmd(r, "drift"), cli.err
    r.commit("edit")
    due, said = cmd(r, "roadmap", "due", "--actor", "bob"), cli.err
    other = cmd(r, "roadmap", "due", "--actor", "carol"), cli.err
    status, shown, calm = cmd(r, "status", "--actor", "bob")[1], cmd(r, "show", d)[1], (cmd(r, "drift"), cli.err)
    old = cmd(r, "show", o)[1]
    git(r.root, "mv", "one.py", "uno.py"), r.commit("moved")
    moved = cli(r.root, "drift")[1]
    (r.root / "two.py").rename(r.root / "dos.py"), r.commit("moved alone")
    cmd(r, "roadmap", "due", "--actor", "bob")
    after_move = cli.err
    git(r.root, "revert", "--no-edit", "HEAD", "HEAD~1")
    command = said.split("then: warrant ")[-1].split()
    again = cmd(r, *command, "--actor", "bob", "--key", seed)[0], cmd(r, "roadmap", "due", "--actor", "bob"), cli.err
    r.commit("accepted again"), (r.root / "two.py").write_text("b = 2\n"), r.commit("the other one")
    narrowed = cmd(r, "drift")
    (r.root / "a; touch b").write_text("1"), r.commit("odd")
    w = r.entity("alice", "obligation@1", {"state": "done", "statement": "odd", "serves": []})
    cmd(r, "attest", w, "--file", "a; touch b", "--actor", "bob", "--key", seed), (r.root / "a; touch b").write_text("2"), r.commit("odd changed"), cmd(r, "roadmap", "due", "--actor", "bob")
    odd = cli.err
    check("AG1 whoever accepted work on files that changed since is told so by `roadmap due` and `status`, with the files and the command that accepts it again, which runs as given; nobody else is, nor they before the change or after it",
          "changed since" not in before[1] + before[2] and due[0] == 0 and "accepted by bob, and one.py changed since" in said and d in said and "two.py changed" not in said and "changed since" not in other[1]
          and "accepted by bob, changed since: one.py" in status and again[0] == 0 and "changed since" not in again[2], (before[1], said, other, status, again, moved, after_move))
    check("AG2 `show` gives who reads the work what its author says holds and is left open, and where to look; and, once stale, which files changed, of the version in force alone",
          "holds now, says alice: one is 1" in shown and "left open, says alice: two was not read" in shown and "see: one.py" in shown and "files changed since it was accepted: one.py" in shown
          and "files changed" not in before[3] + old, (shown, old))
    check("AG6 the command that accepts again names every file the acceptance did, one that only moved where it lies now, so that a later edit of any of them is still seen; one that is gone is told and not named",
          said.rstrip().endswith("--file one.py --file two.py") and "and one.py changed since" in after_move and after_move.rstrip().endswith(d + " --file dos.py") and narrowed[0] == 1 and "two.py" in narrowed[1]
          and "touch" in odd and "--file 'a; touch b'" in odd, (said, after_move, narrowed, odd))
    check("AG3 an acceptance beside a checkout that names no file is filed and says that no later edit will make it stale; one that names them says nothing", unnamed[0][0] == 0 and "names no file" in unnamed[1]
          and named[0][0] == 0 and named[1] == "", (unnamed, named))
    check("AG4 `drift` compares HEAD and says which of the files were edited and not committed; `due` gives the whole id, which the commands that write take",
          "edited and not committed: one.py" in edited[1] and "two.py" not in edited[1] and edited[0][0] == 0 and calm[0][0] == 1 and "not committed" not in calm[1] and f"DUE {d} " in waits, (edited, calm, waits))
    pull = r.entity("alice", "pr-head@1", {"state": "head", "pr": 7, "commit": "a" * 40})
    quiet = [(cmd(r, "attest", x, "--actor", "bob", "--key", seed, *more)[0], cli.err) for x, more in ((pull, ()), (d, ("--body", '{"verdict": "decline", "reason": "no time"}')))]
    lone = Repo()
    at = lone.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []})
    quiet.append((cmd(lone, "attest", at, "--actor", "bob", "--key", str(lone.seed("bob")))[0], cli.err))
    check("AG5 nothing of files is said of a pull request's head, which names its commit, of a word that is no acceptance, or where no checkout lies beside the store",
          [x[0] for x in quiet] == [0, 0, 0] and not any("names no file" in x[1] for x in quiet), quiet)


def init_hint_cases():
    """What `warrant init` says next: to a person at a terminal, on stderr, and to nobody else."""
    import contextlib
    import io

    class Terminal(io.StringIO):
        def isatty(self):
            return True
    said = {}
    for name, argv, err in (("person", ["init"], Terminal()), ("pipe", ["init"], io.StringIO()), ("voices", ["init", "--voices"], Terminal()), ("named", ["init", "--as", "me"], Terminal())):
        home = Path(os.path.realpath(tempfile.mkdtemp()))
        root = home / "repo"
        root.mkdir(), git(root, "init", "-q")
        with mock.patch.dict(os.environ, {"HOME": str(home), "WARRANT_HOME": str(home / ".warrant" / "home.json")}), contextlib.chdir(root), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            os.environ.pop("WARRANT_REPO_ROOT", None)
            CLI.main(argv)
        said[name] = "next: `warrant init --as NAME`" in err.getvalue()
    check("IH1 a person who runs `warrant init` at a terminal is told what comes next; a pipe is not, nor one who gave a name and has it done", said["person"] and not said["pipe"] and not said["named"] and not said["voices"], said)


def init_as_cases():
    """`warrant init --as NAME`: everything between an empty repository and a first record, in one command (experiments/flow, 2027-01-01)."""
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(os.path.realpath(tmp))
        for d in ("home", "one", "two", "three", "x/one", "sub/in"):
            (base / d).mkdir(parents=True)
        with mock.patch.dict(os.environ, {"HOME": str(base / "home")}):
            for k in ("WARRANT_HOME", "WARRANT_REPO_ROOT", "XDG_CONFIG_HOME"):
                os.environ.pop(k, None)

            def begin(d, *argv):
                rc, out = cli(base / d, "init", *argv)
                return rc, json.loads(out) if rc == 0 else cli.err
            first, again, second = begin("one", "--as", "me"), begin("one", "--as", "you"), begin("two", "--as", "me")
            runs = [[x["run"] for x in r[1]["did"]] if r[0] == 0 else r for r in (first, second)]
            goal = cli(base / "one", "put", "--kind", "entity", "--schema", "goal@1", "--actor", "me", "--key", str(base / "home/.warrant/me.seed"), '{"key": "G1", "state": "open", "text": "t"}')
            doc = json.loads((base / "one/.warrant/v3.json").read_text())
            seed = base / "home/.warrant/me.seed"
            keys = {json.dumps(json.loads((base / d / ".warrant/v3.json").read_text())["trust"]["keys"]) for d in ("one", "two")}
            check("IA1 `init --as` in an empty repository makes the store, the key, its name in the rules, the kinds of record and Home's entry by the commands it names, and a goal can be filed; "
                  "in a second repository the same name signs with the same key, made once",
                  first[0] == second[0] == 0 and [r.split()[1] for r in runs[0]] == ["init", "key", "trust", "bootstrap", "home", "home"] and [r.split()[1] for r in runs[1]] == ["init", "trust", "bootstrap", "home"]
                  and goal[0] == 0 and all(any(w in x for x in first[1]["next"]) for w in ("commit it. Then", "goal@1", "roadmap oblige", "roadmap close", "--role roadmap/acceptor=THEM", "attest ID --file FILE", "warrant drift")) and "files nothing" in first[1]["agents"] and seed.stat().st_mode & 0o777 == 0o600 and len(keys) == 1 and doc["profile"]["roles"]["schema/author"] == ["me"] and all(x["why"] for x in first[1]["did"]),
                  (first, second, goal, cli.err))
            before = sorted(str(p) for p in base.rglob("*"))
            odd = [again, begin("three", "--as", "../me"), begin("three", "--as", "Me Too"), begin("three", "--as", ""), begin("three", "--as", "me", "--voices"), begin("three", "--as", "me", "--store", "s"),
                   begin("three", "--as", "me", "--no-mcp"), begin("three", "--as", "me", "--no-entry")]
            said = io.StringIO()
            with mock.patch.dict(os.environ, {"WARRANT_REPO_ROOT": str(base / "sub")}), contextlib.chdir(base / "sub/in"), contextlib.redirect_stderr(said), contextlib.redirect_stdout(io.StringIO()):
                inner = CLI.main(["init", "--as", "me"]), said.getvalue()
            check("IA2 it is refused, and nothing is written, in a store that has begun, for a name that is no plain word, with a flag that asks for less, and where the store would be another directory's",
                  [x[0] for x in (*odd, inner)] == [2] * 9 and "has begun" in odd[0][1] and "a name is" in odd[1][1] and "no other flag" in odd[4][1] and "run it in the directory" in inner[1]
                  and sorted(str(p) for p in base.rglob("*")) == before, (odd, inner))
            begun = {}
            for d, v3, records in (("plain", None, None), ("bound", {"trust": {"keys": {"zed": ["00" * 32]}}}, ""), ("filed", {"trust": {"keys": {}}}, "{}\n"), ("torn", "{", ""), ("odd", [], ""), ("less", {}, "")):
                (base / "s" / d).mkdir(parents=True)
                if v3 is None:
                    cli(base / "s" / d, "init")
                else:
                    (base / "s" / d / ".warrant").mkdir()
                    (base / "s" / d / ".warrant/v3.json").write_text(v3 if isinstance(v3, str) else json.dumps(v3))
                    (base / "s" / d / ".warrant/records.jsonl").write_text(records)
                begun[d] = begin("s/" + d, "--as", "me")
            check("IA4 a store has begun when its rules bind a key or a record lies in it; one a plain `init` made is taken from there, and rules that cannot be read are refused by the step that reads them",
                  begun["plain"][0] == 0 and [d for d, x in begun.items() if "has begun" in str(x[1])] == ["bound", "filed"] and all(begun[d][0] == 2 and "stopped there" in begun[d][1] for d in ("torn", "odd", "less")), begun)
            (base / "home/.warrant/kept.seed").write_text("%064x\n" % 7)
            os.chmod(base / "home/.warrant/kept.seed", 0o600)
            stopped, kept = begin("x/one", "--as", "me"), begin("three", "--as", "kept")
            (base / "home/elsewhere.seed").write_text("9".zfill(64)), os.chmod(base / "home/elsewhere.seed", 0o600)
            named = cli(base, "home", "identity", "away", "--seed", str(base / "home/elsewhere.seed"))[0], begin("x", "--as", "away")
            check("IA3 a step that is refused stops it, and what is left to run is told; a key already there under that name, or named for it in Home, is used and no other made",
                  stopped[0] == 2 and "registered as 'one'" in stopped[1] and "3 of 4 steps" in stopped[1] and "warrant home add . --signer me" in stopped[1] and kept[0] == 0
                  and not any(" key " in x["run"] for x in kept[1]["did"]) and (base / "home/.warrant/kept.seed").read_text() == "%064x\n" % 7
                  and named[0] == 0 and named[1][0] == 0 and named[1][1]["key"] == str(base / "home/elsewhere.seed") and not (base / "home/.warrant/away.seed").exists(), (stopped, kept, named))


if __name__ == "__main__":
    sys.exit(run_sections([unread_cases, 
        claims_cases,
        preflight_cases,
        drift_cases,
        pinned_cases,
        quorum_pin_cases,
        entry_cases,
        freshness_cases,
        runner_cases,
        unreachable_cases,
        drift_merge_cases,
        drift_impact_cases, impact_foreign_verdict_cases, view_binding_cases,
        review_cases,
        review_join_cases,
        roadmap_cases,
        schemas_due_cases,
        status_brakes_cases,
        shown_store_cases,
        end_key_cases,
        first_signer_cases, newcomer_cases, own_repository_cases, unheard_acceptance_cases, named_by_bytes_cases, removed_records_cases,
        removed_records_review_cases,
        odd_names_cases,
        random_history_cases,
        roadmap_clause_cases,
        writer_reads_back_cases,
        ended_mid_chain_cases, ended_source_shelf_cases, ended_own_shelf_cases, ended_worlds_cases, odd_name_cases, no_fork_cases, schema_fork_cases, schema_role_cases, source_fork_cases, begun_twice_cases, put_cases, listed_cases, ended_meanwhile_cases, damaged_files_cases, writers_terms_cases,


        roadmap_view_cases,
        sources_cases,
        source_blobs_cases,
        misnamed_source_cases,
        serve_source_cases,
        first_contact_cases,
        across_checkout_cases,
        empty_option_cases,
        whole_line_cases, cli_cases,
        chain_join_cases,
        home_cases,
        impact_cases,
        differential_cases,
        release_sources_cases, brought_home_cases, moved_source_cases, changed_mutants_cases, another_store_cases,
        ledger_cases,
        canary_cases,
        foreign_json_cases,
        grounded_cases, ungrounded_cases, out_of_reach_cases,
        identity_cases,
        own_rules_cases,
        observer_cases,
        merged_cases,
        voices_cases,
        bridge_cases,
        bridge_step_cases,
        receipt_cases,
        one_reading_cases, finding_brings_work_cases, roadmap_render_stale_cases,
        roadmap_reader_cases,
        review_snapshot_view_cases,
        read_beside_cases,
        across_metadata_cases,
        replace_refs_cases,
        lens_as_of_cases,
        cli_view_binding_cases,
        narrow_cases,
        resolve_cases,
        dropped_cases,
        harness_cases, layer_cases,
        asked_cases,
        subscription_cases,
        files_blob_cases,
        envelope_cases,
        intoto_cases, native_envelope_cases,
        rebuild_cases,
        init_hint_cases,
        init_as_cases,
        accepted_again_cases,
    ]))
