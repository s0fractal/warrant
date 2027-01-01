#!/usr/bin/env python3
"""The merge gate's predicate (warrant/gate.py) on fixture Git repositories: one case per refusal, each asserting
the exact set of refusal codes (a mutant that removes one rule is seen even where another rule also refuses).

    python3 tests/gate_test.py
"""
import base64
import contextlib
import hashlib
import io
import importlib
import importlib.machinery
import importlib.util
import json
import time
from unittest import mock
import types
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from types import SimpleNamespace

from world import KEYS, ROLES, Repo, check, git, run_sections

from warrant import gate as GT
from warrant import graph as G
from warrant import jcs as C
from warrant.store import _line_id
from warrant import imports as IM
from warrant import keys as K
from warrant import records as R

REPO = "s0fractal/warrant"
ROOT = Path(__file__).resolve().parents[1]
MERGE = {"gate": GT.GATE, "base": "master", "required": [{"check": "test", "workflow": ".github/workflows/ci.yml"}],
         "hold_label": "hold", "owner_paths": [".github/", ".warrant/merge.json", ".warrant/v3.json", "AGENTS.md", "tools/gate.py"]}


def green(head, other=False, completed=None):
    runs = [{"name": "test", "head_sha": head, "app": {"slug": "github-actions"}, "check_suite": {"id": 1},
             "status": "completed", "conclusion": "success", "id": 1}]
    if completed is not None:               # GitHub's clock: when the check run completed
        runs[0]["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(completed))
    wf = [{"head_sha": head, "check_suite_id": 1, "path": ".github/workflows/ci.yml"}]
    if other:
        runs.append(dict(runs[0], check_suite={"id": 2}, id=2))
        wf.append({"head_sha": head, "check_suite_id": 2, "path": ".github/workflows/other.yml"})
    return {"check_runs": runs, "workflow_runs": wf}


class PR:
    """A repository with a base commit on master and a pull request #7 from branch `feature` whose author (alice)
    filed its pr-head@1 root and a head version at commit X, and (accept=True) bob's acceptance after X."""

    def __init__(self, accept=True, before_x=None, before_base=None, merge=None):
        self.r = Repo(git_init=False)
        if before_base:
            before_base(self)
        (self.r.dot / "merge.json").write_text(json.dumps(merge or MERGE))
        (self.r.root / "code.py").write_text("x = 1\n")
        (self.r.root / "AGENTS.md").write_text("rules\n")
        git(self.r.root, "init", "-q", "-b", "master")
        self.base = self.r.commit("base")
        git(self.r.root, "checkout", "-q", "-b", "feature")
        (self.r.root / "code.py").write_text("x = 2\n")
        if before_x:
            before_x(self)
        self.x = self.r.commit("the change")
        self.root_v = self.r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 7, "title": "t"})
        self.head_v = self.r.entity("alice", "pr-head@1", {"state": "head", "commit": self.x,
                                                           "tree": git(self.r.root, "rev-parse", f"{self.x}^{{tree}}")}, lineage=self.root_v,
                                    requires=getattr(self, "head_requires", ()), **getattr(self, "head_guard", {}))
        self.h1 = self.r.commit("head version")
        if accept:
            self.r.attest("bob", self.head_v)
        self.head = self.r.commit("verdict")

    def assess(self, labels=(), checks=None, head=None, now=None, present=False, **pr):
        head = head or self.r.commit("tail") if pr.pop("recommit", False) else head or git(self.r.root, "rev-parse", "HEAD")
        facts = dict({"number": 7, "state": "open", "draft": False, "base": "master", "head": head, "labels": list(labels),
                      "branch": "feature", "head_repo": REPO}, **pr)
        return GT.assess(self.r.root, self.base, facts, checks or green(head), now=now, present=present)


def codes(a):
    return set(a.codes())


def eligible_cases():
    p = PR()
    a = p.assess()
    check("E01 an accepted head, records-only tail, green checks: eligible, by the acceptor, at X",
          a.eligible and a.accept and a.accept[0] == "bob" and a.accept[2] == p.x, a.reasons)
    check("E02 the owner's hold label refuses the merge only", codes(p.assess(labels=["hold"])) == {"PR_HOLD"} and p.assess(labels=["hold"]).due is False)
    q = PR(accept=False)
    before = q.assess()
    check("E03 a head with no verdict yet is due for review, and not eligible", before.due and codes(before) == {"NO_ACCEPT"},
          before.reasons)
    q.r.put("dave", "attest", {"verdict": "accept", "target": q.head_v}, refs=[q.head_v])
    check("E12 an acceptance by an actor who is no pr/acceptor does not count", codes(q.assess(recommit=True)) == {"NO_ACCEPT"})


def ended_key_cases():
    """A key the base's trust has ended (docs/V3.md §10): what it signed that does not count stays in the store and stops nobody; a head that brings more of it is refused."""
    old = {}
    def stolen(p):
        old["i"] = p.r.put("eve", "attest", {"verdict": "accept", "target": p.r.schemas["claim@1"]}, refs=[p.r.schemas["claim@1"]])
        p.r.trust["ended"] = {KEYS["eve"].public: []}
        p.r.write_config()
    p = PR(before_base=stolen)
    a = p.assess()
    check("KG1 a line of an ended key that the base holds already refuses nothing", a.eligible and old["i"] in p.r.report()["rejected"], a.reasons)
    p.r.store.add_lines([R.line(R.record("attest", "eve", 5, {"verdict": "accept", "target": p.head_v}, refs=[p.head_v]), KEYS["eve"])[1]])
    a = p.assess(recommit=True)
    check("KG2 one that the head brings refuses both verdicts, dated before the end or not", "STORE_PROBLEMS" in codes(a) and "KEY_ENDED" in str(a.reasons) and old["i"][:12] not in str(a.reasons), a.reasons)
    both = {}
    def rotated(p):                              # alice's first key ended; the base's store holds her goal under the next one, or under both
        first, after = K.Key.from_seed_hex("5a" * 32), KEYS["alice"]
        p.r.trust["keys"]["alice"] = sorted([first.public, after.public])
        p.r.trust["ended"] = {first.public: []}
        p.r.write_config()
        rec = R.record("entity", "alice", 7, {"state": "open", "text": "t", "key": "G9"}, "goal@1")
        both.update(id=R.rid(rec), first=R.line(rec, first)[1], after=R.line(rec, after)[1])
        p.r.store.add_lines([both["after"]] + [both["first"]] * both["dual"])
    got = {}
    for both["dual"] in (0, 1):
        q = PR(before_base=rotated)
        clean = q.assess()
        q.r.store.write_lines([x for x in q.r.store.lines() if x != both["after"]] + [both["first"]] * (1 - both["dual"]))
        a = q.assess(recommit=True)
        got[both["dual"]] = (clean.eligible, "STORE_PROBLEMS" in codes(a), both["id"][:12] in str(a.reasons))
    check("KG3 a head that takes out the line by which the base's store counts a record, and holds it under the ended key alone, brings that itself: refused",
          got == {0: (True, True, True), 1: (True, True, True)}, got)


def store_cases():
    p = PR()
    bad = R.record("attest", "eve", 1_900_000_000, {"verdict": "accept", "target": p.head_v}, refs=[p.head_v])
    _, line = R.line(bad, KEYS["dave"])                     # eve's record, signed with dave's key
    p.r.store.add_lines([line])
    check("E04 a line the base's trust does not authenticate refuses both verdicts",
          codes(p.assess(recommit=True)) == {"STORE_PROBLEMS", "TAIL_RECORD_UNREVIEWED"})
    p = PR()
    lines = p.r.store.lines()
    p.r.store.file.write_bytes(b"".join(reversed(lines)))
    a = p.assess(recommit=True)
    check("E25 a head store out of canonical order is refused", codes(a) == {"STORE_NOT_CANONICAL", "TAIL_CHANGES"} or codes(a) == {"STORE_NOT_CANONICAL"}, a.reasons)


def schema_cases():
    def two_authors(s):                     # the repository's quorum: two schema authors, every bootstrap schema backed by both
        s.r.profile["roles"]["schema/author"] = ["alice", "carol"]
        s.r.profile["quorum"] = {"schema/author": 2}
        s.r.write_config()
        for i in s.r.schemas.values():
            s.r.attest("carol", i)
    note = {"name": "note@1", "fields": {"text": "str"}, "states": None, "closed": [], "successors": {}}
    p = PR(accept=False, before_base=two_authors, before_x=lambda s: s.r.put("alice", "schema", note))
    a = p.assess()
    check("E28 a head that proposes one valid schema, backed by its author alone, is due for the acceptor's review, "
          "not refused (6d6bb700: SCHEMA_NOT_COUNTED made it STORE_PROBLEMS)", a.due and codes(a) == {"NO_ACCEPT"}, a.reasons)


def catch_up_cases():
    """The base moves on after the acceptance and the author merges it in (a sibling pull request merged first)."""
    def union(s):                                       # as the repository's own .gitattributes
        (s.r.root / ".gitattributes").write_text(".warrant/records.jsonl merge=union -text\n")

    def merged(p, *how):
        git(p.r.root, "merge", "-q", "--no-edit", *how, "master")
        p.r.store.add_lines([])                         # warrant fmt: the union in canonical order again
        return p.r.commit("records in canonical order")

    def advance(p, path="other.py", text="y = 1\n"):
        git(p.r.root, "checkout", "-q", "master")
        (p.r.root / path).write_text(text)
        p.r.entity("carol", "obligation@1", {"state": "open", "statement": "on the base", "serves": []})
        p.base = p.r.commit("the base moves on")
        git(p.r.root, "checkout", "-q", "feature")
    p = PR(before_base=union)
    advance(p)
    merged(p)
    a = p.assess()
    check("E29 a head that merged the base after the acceptance is held to X's clean merge with the base: eligible "
          "with no new review", codes(a) == set() and a.accept is not None, a.reasons)
    owed = lambda s, who: [s.r.entity(who, "obligation@1", {"state": "open", "statement": f"{who} {n}", "serves": []}) for n in range(20)]
    p = PR(before_base=union, before_x=lambda s: owed(s, "alice"))
    git(p.r.root, "checkout", "-q", "master")
    owed(p, "carol")                                       # both sides add lines at the same places
    p.base = p.r.commit("the base moves on")
    git(p.r.root, "checkout", "-q", "feature")
    head = merged(p)
    mirror = p.r.home / "mirror.git"
    git(p.r.root, "clone", "-q", "--bare", ".", str(mirror))
    git(mirror, "symbolic-ref", "HEAD", "refs/heads/none")     # as the waker's: no branch of its own
    asked = lambda root: GT.assess(root, p.base, {"number": 7, "state": "open", "draft": False, "base": "master", "head": head,
                                                  "labels": [], "branch": "feature", "head_repo": REPO}, green(head))
    got = [asked(p.r.root), asked(mirror)]
    (p.r.root / ".gitattributes").write_text("")               # a checkout whose own file says otherwise
    got.append(asked(p.r.root))
    check("E132 the answer is the same in a checkout, in a mirror, which has none to read .gitattributes from, and in a checkout "
          "that changed them: the base's hold", [codes(x) for x in got] == [set()] * 3, [x.reasons for x in got])
    p = PR(before_base=union)
    advance(p)
    merged(p)
    (p.r.root / "code.py").write_text("x = 3\n")
    check("E30 a change beside the base's merged in after X still refuses", codes(p.assess(recommit=True)) == {"TAIL_CHANGES"})
    p = PR(before_base=union)
    advance(p, "code.py", "x = 9\n")                   # the base changes the line X changed: the merge conflicts
    try:
        git(p.r.root, "merge", "-q", "--no-edit", "master")
    except subprocess.CalledProcessError:
        (p.r.root / "code.py").write_text("x = 5\n")   # a resolution neither side had
        git(p.r.root, "add", "-A")
        git(p.r.root, "commit", "-q", "--no-edit")
    p.r.store.add_lines([])
    try:
        a = p.assess(recommit=True)
        got = (codes(a), a.reasons)
    except subprocess.CalledProcessError as e:          # the gate must answer a conflicting merge, not fail on it
        got = (None, f"raised {e}")
    check("E31 a head whose merge of the base conflicts with X is compared with X: its resolution needs a review",
          got[0] == {"TAIL_CHANGES", "TAIL_RECORD_UNREVIEWED"}, got[1])


def tail_cases():
    p = PR()
    (p.r.root / "code.py").write_text("x = 3\n")
    check("E05 a change after X beyond records and blobs refuses", codes(p.assess(recommit=True)) == {"TAIL_CHANGES"})
    held = {}
    p = PR(before_x=lambda s: held.update(o=s.r.entity("alice", "obligation@1", {"state": "open", "statement": "kept", "serves": []})))
    p.r.store.file.write_bytes(b"".join(x for x in p.r.store.lines() if b'"statement":"kept"' not in x))
    check("E06 a record line removed after X refuses", codes(p.assess(recommit=True)) == {"TAIL_CHANGES"})
    p = PR()
    p.r.blob(b"nobody cites me")
    check("E07 a blob added after X that no record added cites refuses", codes(p.assess(recommit=True)) == {"TAIL_BLOB_UNCITED"})
    p = PR()
    p.r.entity("alice", "obligation@1", {"state": "open", "statement": "unrelated", "serves": []})
    check("E08 a record added after X that is not this pull request's nor a verdict refuses",
          codes(p.assess(recommit=True)) == {"TAIL_RECORD_UNREVIEWED"})
    p = PR()
    p.r.put("eve", "challenge", {"target": p.root_v, "statement": "x"}, refs=[p.root_v])
    o = p.r.entity("alice", "obligation@1", {"state": "open", "statement": "o", "serves": []})
    p.r.put("eve", "attest", {"verdict": "seen", "target": o}, refs=[o])
    a = p.assess(recommit=True)
    check("E09 an attest by an actor who is no pr/acceptor, about another record, is no verdict",
          codes(a) == {"TAIL_RECORD_UNREVIEWED"} and len(a.reasons[0][1].split(": ")[1].split(", ")) == 2, a.reasons)
    old = {}
    p = PR(before_x=lambda s: old.update(o=s.r.entity("alice", "obligation@1", {"state": "open", "statement": "o", "serves": []})))
    p.r.put("alice", "attest", {"verdict": "joined", "target": old["o"]}, refs=[old["o"]])
    check("E09b nor is the author's own `joined` attest on a branch of its chain (why `warrant review head` files none)",
          codes(p.assess(recommit=True)) == {"TAIL_RECORD_UNREVIEWED"})


def lineage_cases():
    p = PR(before_x=lambda s: (s.r.root / "AGENTS.md").write_text("weaker rules\n"))
    a = p.assess()
    check("E10 a change to an owner path refuses the merge, not the review", codes(a) == {"OWNER_PATHS"}, a.reasons)
    p = PR()
    p.r.put("bob", "challenge", {"target": p.head_v, "statement": "P1 broken", "severity": "P1", "what": "w", "where": [],
                                 "commit": p.x, "tree": "t"}, "finding@1", refs=[p.head_v])
    a = p.assess(recommit=True)
    check("E11 a finding standing against the head version refuses the merge", codes(a) == {"OPEN_FINDING"} and not a.due, a.reasons)
    p = PR()
    p.r.entity("alice", "pr-head@1", {"state": "head", "commit": p.x, "tree": "f" * 40}, lineage=p.root_v)
    check("E13 two head versions succeeding one version fork the review", codes(p.assess(recommit=True)) == {"HEAD_FORK"})
    p = PR()
    git(p.r.root, "checkout", "-q", "--orphan", "other")
    (p.r.root / "code.py").write_text("x = 9\n")
    other = p.r.commit("unrelated history")
    check("E14 a head whose X is not an ancestor is refused", "HEAD_NOT_ANCESTOR" in codes(p.assess(head=other)))
    p = PR(accept=False)
    v = p.r.entity("alice", "pr-head@1", {"state": "head", "commit": p.x, "tree": "e" * 40}, lineage=p.head_v)
    p.r.attest("bob", v)
    check("E15 a head version naming another tree than its commit's is refused", codes(p.assess(recommit=True)) == {"HEAD_COMMIT"})
    carried_case()


def carried_case():
    """A head another agent files (pr-head@1's state `carried`, obligation f40d1945)."""
    from warrant import review as RV

    def two(s):
        s.r.profile["roles"]["pr/acceptor"] = ["bob", "carol"]
        s.r.write_config()
        s.r.put("alice", "schema", RV.PR_HEAD_SCHEMA, lineage=s.r.report()["schemas"]["pr-head@1"])

    def carry(p, who, state="carried"):
        (p.r.root / "code.py").write_text(f"x = '{who}'\n")
        x = p.r.commit(f"{who} goes on")
        v = p.r.entity(who, "pr-head@1", {"state": state, "commit": x, "tree": git(p.r.root, "rev-parse", f"{x}^{{tree}}")},
                       lineage=p.head_v, guard=RV.PR_HEAD_SCHEMA["states"]["carried"])
        return x, v
    p = PR(accept=False, before_base=two)
    x, v = carry(p, "bob")
    fresh = p.assess(recommit=True)
    p.r.attest("bob", v)
    own = p.assess(recommit=True)
    p.r.attest("carol", v)
    a = p.assess(recommit=True)
    check("E16 a pr/acceptor carries on a pull request another actor opened: its head is the one due for review, the filer is its "
          "author, whose own acceptance does not count, and another's acceptance makes it eligible at the carried commit",
          codes(fresh) == {"NO_ACCEPT"} and fresh.due and fresh.facts["x"] == x and fresh.facts["author"] == "bob"
          and codes(own) == {"NO_ACCEPT"} and a.eligible and a.accept[:1] == ("carol",) and a.accept[2] == x, (fresh.reasons, own.reasons, a.reasons))
    q = PR(before_base=two)
    carry(q, "dave")
    wrong = q.assess(recommit=True)
    z = PR(before_base=two)
    carry(z, "bob", "head")
    other = z.assess(recommit=True)
    check("E17 a carried head by an actor without the role, or another's filed as `head`, is no version of the lineage: the code after "
          "the last reviewed commit refuses the merge",
          not wrong.eligible and wrong.facts["x"] == q.x and not other.eligible and other.facts["x"] == z.x, (wrong.reasons, other.reasons))


def verdict_cases():
    def setup(branch="codex/verdicts/x", repo=REPO, due=True, again=False, released2=False, view=False):
        r = Repo()
        (r.dot / "merge.json").write_text(json.dumps(MERGE))
        if released2:                                  # obligation@2: a release waits for another roadmap/acceptor
            from warrant import roadmap as RM
            r.put("alice", "schema", RM.OBLIGATION2_SCHEMA)
            o = r.put("alice", "entity", {"state": "open", "statement": "o", "serves": []}, "obligation@2")
            d = r.put("dave", "entity", {"state": "released", "statement": "o", "serves": [], "residual": ["r"]}, "obligation@2",
                      o, guard=RM.OBLIGATION2_SCHEMA["states"]["released"])
        else:
            o = r.entity("alice", "obligation@1", {"state": "open", "statement": "o", "serves": []})
            d = r.entity("alice", "obligation@1", {"state": "done", "statement": "o", "serves": []}, lineage=o) if due else o
        git(r.root, "init", "-q", "-b", "master")
        base = r.commit("base")
        git(r.root, "checkout", "-q", "-b", "verdict")
        r.attest("bob", d)
        if view:                                       # a generated view committed beside the verdict
            (r.root / "REVIEWS.md").write_text("generated\n")
        head = r.commit("bob's verdict")
        if again:
            git(r.root, "checkout", "-q", "master")
            git(r.root, "checkout", "-q", "verdict", "--", ".warrant")
            base = r.commit("master got the same verdict")
        facts = {"number": 9, "state": "open", "draft": False, "base": "master", "head": head, "labels": [], "branch": branch,
                 "head_repo": repo}
        return GT.assess(r.root, base, facts, green(head))
    a = setup()
    check("E16 a pull request of verdicts only, due at the base, by a roadmap/acceptor: eligible, never due",
          a.eligible and not a.due and a.facts.get("verdicts"), a.reasons)
    check("E17 verdicts only from another repository's branch are refused", codes(setup(repo="mallory/warrant")) == {"VERDICTS_FORK"})
    check("E23 verdicts only from a branch outside codex/verdicts/ are refused", codes(setup(branch="feature")) == {"VERDICTS_BRANCH"})
    check("E18 a verdict the base holds already is refused", "VERDICT_NOT_NEW" in codes(setup(again=True)))
    check("E19 a verdict on a version the base does not hold due for its actor is refused", codes(setup(due=False)) == {"VERDICT_NOT_DUE"})
    check("E19b verdicts with a generated view committed beside them are refused as TAIL_CHANGES, not as a pull request "
          "with no review (Codex 1dfedf69)", codes(setup(view=True)) == {"TAIL_CHANGES"}, setup(view=True).reasons)
    rel2 = setup(released2=True)
    check("E98 a roadmap/acceptor's verdict on an obligation@2 release (one that waits for an acceptor other than the "
          "releasing roadmap/owner) is due at the base: eligible, verdicts only", rel2.eligible and rel2.facts.get("verdicts"), rel2.reasons)
    def schema_pr(author=True):
        roles = dict(ROLES, **{"schema/author": ["alice", "bob"] if author else ["alice"]})
        r = Repo(roles=roles)
        r.profile["quorum"] = {"schema/author": 2}
        r.write_config()
        (r.dot / "merge.json").write_text(json.dumps(MERGE))
        for s in r.schemas.values():                     # the bootstrap schemas at their quorum, as in a live store
            r.attest("bob", s)
        sch = r.put("alice", "schema", {"name": "thing@1", "fields": {"state": "str"}, "states": {"open": None},
                                        "closed": [], "successors": {}})
        git(r.root, "init", "-q", "-b", "master")
        base = r.commit("base")
        git(r.root, "checkout", "-q", "-b", "verdict")
        r.attest("bob", sch)
        head = r.commit("bob backs the schema")
        facts = {"number": 9, "state": "open", "draft": False, "base": "master", "head": head, "labels": [],
                 "branch": "codex/verdicts/x", "head_repo": REPO}
        return GT.assess(r.root, base, facts, green(head))
    backed, stranger = schema_pr(), schema_pr(author=False)
    check("E96 a pull request of verdicts only that backs a schema short of its quorum, by a roadmap/acceptor holding "
          "schema/author, is due and eligible (rules@1 e8aacad8 waited for Codex with no duty naming him); by one who holds "
          "no schema/author it is not due", backed.eligible and backed.facts.get("verdicts") and codes(stranger) == {"VERDICT_NOT_DUE"},
          (backed.reasons, stranger.reasons))

    def claims_pr(branch="claims/verdicts/x", state="backed", verifier=True):
        r = Repo()
        r.trust["keys"]["claims-checker"] = [KEYS["dave"].public]
        r.profile["roles"]["claim/verifier"] = ["claims-checker"] if verifier else []
        r.write_config()
        (r.dot / "merge.json").write_text(json.dumps(MERGE))
        c = r.entity("alice", "claim@1", {"state": state, "id": "V3-3-1", "source": "docs/V3.md", "section": "3", "text": "t",
                                          "witnesses": ["q_test:Q1"], "mutants": ["Z1"],
                                          **({"reason": "states no rule"} if state == "informative" else {})})
        git(r.root, "init", "-q", "-b", "master")
        base = r.commit("base")
        git(r.root, "checkout", "-q", "-b", "verdicts")
        r.t += 1
        r.store.append(R.record("attest", "claims-checker", r.t, {"target": c, "verdict": "accept", "commit": base}, refs=[c]),
                       KEYS["dave"], r.trust)
        head = r.commit("the checker's acceptance")
        facts = {"number": 9, "state": "open", "draft": False, "base": "master", "head": head, "labels": [], "branch": branch,
                 "head_repo": REPO}
        return GT.assess(r.root, base, facts, green(head))
    ok, wrong, idle, nobody = claims_pr(), claims_pr(branch="codex/verdicts/x"), claims_pr(state="informative"), claims_pr(verifier=False)
    check("E66 a pull request of the claims checker's acceptances only, on backed claims' leaves at the base, from a branch "
          "under claims/verdicts/, is the gate's to merge (CI re-executes each first); from another branch, on a claim "
          "that is not backed, or by a checker that is no claim/verifier at the base, it is not",
          ok.eligible and ok.facts.get("verdicts") and codes(wrong) == {"VERDICTS_BRANCH"} and codes(idle) == {"VERDICT_NOT_DUE"}
          and "NO_REVIEW" in codes(nobody), (ok.reasons, wrong.reasons, idle.reasons, nobody.reasons))
    r = Repo()
    o1 = r.entity("alice", "obligation@1", {"state": "open", "statement": "first", "serves": []})
    o2 = r.entity("alice", "obligation@1", {"state": "open", "statement": "second", "serves": []})
    d2 = r.entity("alice", "obligation@1", {"state": "done", "statement": "second", "serves": []}, lineage=o2, requires=[o1])
    rep = GT.assess_snapshot(type("B", (), {"trust": r.trust, "profile": r.profile})(), r.store.snapshot())
    check("E24 a version whose required lineage is open is not due for a verdict",
          d2 not in {x["version"] for x in G.due(rep, r.profile, "bob", ("obligation@1",))})


def check_cases():
    p = PR()
    a = p.assess(checks=green(git(p.r.root, "rev-parse", "HEAD"), other=True))
    check("E20 a required check of that name from another workflow is refused (CHECK_AMBIGUOUS)", codes(a) == {"CHECK_AMBIGUOUS"}, a.reasons)
    a = p.assess(checks={"check_runs": [], "workflow_runs": []})
    check("E26 a required check with no run at the head is refused", codes(a) == {"CHECK_MISSING"})


def merge_cases():
    p = PR()
    a = p.assess()
    head = a.pr["head"]

    class GH:
        def __init__(self, now_head=head, tip=p.base):
            self.now_head, self.tip_, self.merged = now_head, tip, []

        def pull(self, n):
            return dict(a.pr, head=self.now_head)

        def tip(self, b):
            return self.tip_

        def merge(self, n, sha, title, msg):
            self.merged.append(sha)
            return {"merged": True, "sha": "c" * 40}

        def parents(self, sha):
            return [p.base, head]

        def dispatch(self, w, b):
            return None
    b = GT.Base(p.r.root, p.base)
    moved = GH(now_head="d" * 40)
    m = GT.merge_one(b, a, moved)
    check("E21 the gate reads the pull request again: a head moved since the assessment is not merged",
          not m["merged"] and "HEAD_MOVED" in m["why"] and not moved.merged, m)
    gone = GH(tip="e" * 40)
    m = GT.merge_one(b, a, gone)
    check("E22 ... and the base again: a base moved since the assessment is not merged", not m["merged"] and not gone.merged, m)
    from types import SimpleNamespace as NS
    said = {1: {"merged": False, "why": "GitHub refused the merge: HTTP 405"}, 2: {"merged": True, "why": None}, 3: {"merged": True, "why": None},
            4: {"merged": False, "why": "BASE_MOVED: master is at x"}}

    def order(*ns, revert=(), waits=()):
        """The pull requests a run tries, in order."""
        xs = [NS(pr={"number": n}, eligible=n not in waits, facts={"revert": "m"} if n in revert else {}) for n in ns]
        with mock.patch.object(GT, "merge_one", lambda b_, x, g_: dict(said[x.pr["number"]], pr=x.pr["number"])):
            return [x["pr"] for x in GT.merge_next(b, xs, None)]
    got = [order(1, 2, 3), order(4, 2), order(1, 2, 3, revert=(3,)), order(1, 2, 3, waits=(2,)), order(1), order(2, waits=(2,))]
    check("NX1 a pull request GitHub refuses keeps no other eligible one waiting: the run tries the next, a revert before all, and ends at its one "
          "merge or once the base moved", got == [[1, 2], [4], [3], [1, 3], [1], []], got)
    ok = GH()
    m = GT.merge_one(b, a, ok)
    check("E27 an eligible pull request is merged at the head assessed, and the required workflows dispatched",
          m["merged"] and ok.merged == [head] and m["as_assessed"] and m["dispatched"] == [".github/workflows/ci.yml"]
          and m.get("version") == a.accept[1], m)
    here, out, wrote = os.getcwd(), p.r.home / "receipt.json", []
    try:
        os.chdir(p.r.home)
        GT._write_receipt(str(out), dict(m, merged=False))
        wrote.append(out.exists())
        GT._write_receipt(str(out), m)
        wrote.append(json.loads(out.read_text()) == m and "\n" not in out.read_text())
        try:
            GT._write_receipt("/etc/receipt.json", m)
            wrote.append("WRITTEN")
        except GT.Refused as e:
            wrote.append(e.code)
    finally:
        os.chdir(here)
    check("E97 the gate writes the merge it made, one line of JSON, for the job that files its receipt; nothing when it "
          "merged nothing, and only into the runner's temporary directory or the current one", wrote == [False, True, "GATE_INPUT"], wrote)


def imported_modules(root, start, searched=("", "tools")):
    """The files of the repository at `root` that running `start` loads (warrant.imports, the walk the claims checker
    names an acceptance's files by), searched as the workflow starts the gate: the checkout, then tools/."""
    return IM.closure(root, start, searched)


def listed_by(policy, f):
    return any(f == e or (e.endswith("/") and f.startswith(e)) for e in policy)


def closure_cases():
    doc = json.loads((ROOT / ".warrant" / "merge.json").read_text())
    tight = doc["owner_paths"] + doc.get("constitutional", {}).get("paths", [])      # the owner's, or the longest windows
    policy = tight + doc.get("watched", {}).get("paths", [])
    closure = imported_modules(ROOT, "tools/gate.py")
    check("E32 every module the gate imports, directly or through another, is an owner, a constitutional or a watched "
          "path of this repository, and the gate itself is an owner or a constitutional path", "warrant/gate.py" in closure
          and listed_by(tight, "warrant/gate.py") and listed_by(tight, "tools/gate.py")
          and not [f for f in closure if not listed_by(policy, f)], sorted(closure))
    with tempfile.TemporaryDirectory() as d:
        w = Path(d) / "warrant"
        w.mkdir()
        for name, text in {"__init__": "", "a": "from . import b\n", "b": "def f():\n    from warrant.c import x\n",
                           "c": "from .d import y\n", "d": "import json\nimport warrant.f\n", "e": "", "f": "from warrant import g\n", "g": ""}.items():
            (w / f"{name}.py").write_text(text)
        found = imported_modules(Path(d), "warrant/a.py")
        (w / "g").mkdir()
        (w / "g" / "__init__.py").write_text("")
        (w / "c" / "deep").mkdir(parents=True)
        shadowed = imported_modules(Path(d), "warrant/a.py")
    check("E33 ... the walk follows each form of import, one inside a function too, through other modules, and reaches no module nothing imports",
          found == {f"warrant/{x}.py" for x in ("__init__", "a", "b", "c", "d", "f", "g")}, sorted(found))
    check("E46 ... and it names what the interpreter loads: a same-name package in place of the module's file, and the "
          "file still where the directory of its name has no __init__",
          shadowed == {f"warrant/{x}.py" for x in ("__init__", "a", "b", "c", "d", "f")} | {"warrant/g/__init__.py"}, sorted(shadowed))
    with tempfile.TemporaryDirectory() as d:
        for name, text in {"t.py": 'run([sys.executable, "-m", "p"])\nrun(("python", "-m", "q.r"))\n'
                                   'run(["python", "-c", "import s; from u import v"])\nrun(["git", "-c", "a=b", "commit", "-m", "x.y"])\n',
                           "p/__init__.py": "", "p/__main__.py": "import w\n", "q/__init__.py": "", "q/r.py": "", "s.py": "",
                           "u.py": "", "w.py": "", "x.py": "", "bad.py": "def (\n", "uses_bad.py": "import bad\n"}.items():
            (Path(d) / name).parent.mkdir(parents=True, exist_ok=True)
            (Path(d) / name).write_text(text)
        programs = IM.closure(Path(d), "t.py")
        try:
            IM.closure(Path(d), "uses_bad.py")
            unreadable = None
        except IM.Unreadable as e:
            unreadable = str(e)
    check("E60 ... and it follows the programs a file starts by name: `-m` a module (a package's __main__ too) and the "
          "imports of `-c` code (a string after `-m` that names a module of the repository is followed whatever the program: "
          "naming more is the safe side); a file of the closure that does not parse is no closure (Unreadable), never a partial one",
          programs == {"t.py", "p/__init__.py", "p/__main__.py", "w.py", "q/__init__.py", "q/r.py", "s.py", "u.py", "x.py"}
          and unreadable is not None and unreadable.startswith("bad.py"), (sorted(programs), unreadable))
    probe = ("import json, os, runpy, sys\nsys.argv = ['tools/gate.py', 'gate', '--help']\nsys.path.insert(0, os.path.abspath('tools'))\n"
             "sys.stdout = open(os.devnull, 'w')\ntry:\n    runpy.run_path('tools/gate.py', run_name='__main__')\nexcept SystemExit:\n    pass\n"
             "here = os.path.realpath('.') + os.sep\nfrom_ = lambda m: getattr(m, '__file__', None) or ''.join(list(getattr(m, '__path__', []))[:1])\n"
             "sys.__stdout__.write(json.dumps(sorted({os.path.realpath(from_(m))[len(here):] for m in list(sys.modules.values())\n"
             "                                         if from_(m) and os.path.realpath(from_(m)).startswith(here)})))\n")
    r = subprocess.run([sys.executable, "-B", "-c", probe], cwd=ROOT, capture_output=True, text=True,
                       env=dict(os.environ, PYTHONPATH=str(ROOT)))          # as merge-on-acceptance.yml starts it
    try:
        ran = set(json.loads(r.stdout))
    except ValueError:
        ran = {f"unreadable: {r.stderr[-300:]}"}
    check("E47 a fresh interpreter started as the workflow starts the gate loads, from the checkout, only files the walk found, each a listed path",
          "warrant/gate.py" in ran and ran <= closure and not [f for f in ran if not listed_by(policy, f)], sorted(ran))


# The endings this interpreter loads an extension module from, and one of the merge workflow's runner (CPython 3.11, Linux).
EXT = importlib.machinery.EXTENSION_SUFFIXES
RUNNER = ".cpython-311-x86_64-linux-gnu.so"
LINK, SUBMODULE = "120000", "160000"


def plumb(root, *args, data=None, index=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               GIT_AUTHOR_DATE="2026-10-27T00:00:00Z", GIT_COMMITTER_DATE="2026-10-27T00:00:00Z", **({"GIT_INDEX_FILE": index} if index else {}))
    return subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True, check=True, env=env).stdout.decode().strip()


def grown(r, base, entries):
    """The commit that adds or replaces `entries` ({path: bytes, or (mode, bytes; a commit id for a submodule), or None
    to remove it}) on commit `base`, written as Git objects alone: its tree can hold what this working tree could not
    (two names the file system folds into one, a submodule entry), and the gate reads Git objects, never a checkout."""
    index = str(r.home / "candidate.index")
    plumb(r.root, "read-tree", base, index=index)
    for path, v in entries.items():
        if v is None:
            plumb(r.root, "update-index", "--force-remove", path, index=index)
            continue
        mode, content = v if isinstance(v, tuple) else ("100644", v)
        oid = content if mode == SUBMODULE else plumb(r.root, "hash-object", "-w", "--stdin", data=content)
        plumb(r.root, "update-index", "--add", "--cacheinfo", f"{mode},{oid},".encode() + os.fsencode(path), index=index)
    return plumb(r.root, "commit-tree", "-m", "candidate", "-p", base, plumb(r.root, "write-tree", index=index))


def package_at(root):
    """This checkout's package and tools, as files, in the fixture at `root`: the modules the base's policy lists."""
    for d in ("warrant", "tools"):
        shutil.copytree(ROOT / d, root / d, ignore=shutil.ignore_patterns("__pycache__"))


# What a pull request may add beside the modules the policy lists, by the rule that makes it the owner's to merge. Each
# row is one candidate: {path: content}. Every row was first tried on the interpreter (which of them it loads is in the
# cases E48 and E49); the gate refuses more than one interpreter loads, never less.
SHADOWS = {
    "E36 a directory, a link or a submodule of a listed module's name is the owner's to merge (Codex challenge of dda3ad65: "
    "warrant/shapes/__init__.py was eligible)": [
        {"warrant/shapes/__init__.py": b"X = 1\n"}, {"warrant/shapes/other.py": b""}, {"warrant/gate/__init__.py": b""},
        {"tools/gate/__init__.py": b""}, {"warrant/shapes": (LINK, b"../docs")}, {"warrant/shapes": (SUBMODULE, None)},
        {"warrant/__init__/x.py": b""}],
    "E37 ... a file of that name with another ending the import system reads (an extension module is preferred to the source)":
        [{f"warrant/shapes{e}": b"\x7fELF"} for e in EXT] + [
        {f"warrant/keys{RUNNER}": b"\x7fELF"}, {f"warrant/__init__{RUNNER}": b"\x7fELF"}, {"warrant/store.abi3.so": b""},
        {"warrant/jcs.pyd": b""}, {"warrant/shapes.pyc": b""}, {"tools/gate.pyc": b""}],
    "E38 ... and the bytecode cache of a directory that holds one (it is loaded in place of the source)": [
        {"warrant/__pycache__/shapes.cpython-311.pyc": b""}, {"tools/__pycache__/gate.cpython-311.pyc": b""},
        {"warrant/__pycache__": (LINK, b"../docs")}],
    "E39 a module added to a directory the interpreter searches before the standard library is the owner's to merge": [
        {"json.py": b""}, {"tools/pathlib.py": b""}, {"sitecustomize.py": b""}, {"msvcrt.py": b""}, {"warrant.py": b""},
        {f"_cffi_backend{RUNNER}": b""}, {"tools/zlib.pyd": b""}, {"readline.pyc": b""}],
    "E40 ... a directory added there": [
        {"cryptography/__init__.py": b""}, {"json/decoder.py": b""}, {"tools/warrant/__init__.py": b""}, {"pip/__main__.py": b""},
        {"Docs/notes.py": b""}],      # where nothing is folded this is another directory than docs/
    "E41 ... an __init__ added to a directory that was there": [
        {"docs/__init__.py": b""}, {f"docs/__init__{RUNNER}": b""}, {"tests/__init__.pyc": b""}],
    "E42 ... and an entry there that is a link or a submodule": [
        {"json": (LINK, b"docs")}, {"tools/pathlib": (LINK, b"../docs")}, {"vendored": (SUBMODULE, None)}, {"NOTES.md": (LINK, b"docs/a.md")}],
    "E43 a .gitattributes, in any directory, is the owner's to merge (a checkout writes other bytes than the blob's where it says)": [
        {".gitattributes": b"warrant/*.py working-tree-encoding=UTF-7\n"}, {"warrant/.gitattributes": b"*.py ident\n"},
        {"docs/deep/.gitattributes": b""}],
    "E44 a name that a case-folding file system writes over a guarded one is the owner's to merge": [
        {"warrant/ſhapes.py": b""}, {"warrant/SHAPES/__init__.py": b""}, {"Warrant/gate.py": b""}, {"AGENTS.MD": b""},
        {"TOOLS/Pathlib.PY": b""}],
}
BESIDE = [{"warrant/other.py": b""}, {"warrant/shapes_extra.py": b""}, {"warrant/sub/__init__.py": b""}, {"warrant/claims.py": b"x = 2\n"},
          {"tools/claims.py": b"x = 2\n"}, {"docs/notes.py": b""}, {"docs/pkg/__init__.py": b""}, {"docs/a.md": b"more\n"}, {"NOTES.md": b""},
          {"tests/x_test.py": b""}, {"code.py": b"x = 2\n"}, {"warrant/data.json": b"{}"}]


def shadow_cases():
    """R-GATE-CLOSURE, by the base's own policy: what a change may put beside the modules the gate loads."""
    policy = json.loads((ROOT / ".warrant" / "merge.json").read_text())
    listed = (policy["owner_paths"] + policy.get("watched", {}).get("paths", [])     # the places derive from them all
              + policy.get("constitutional", {}).get("paths", []))

    def base(s):
        package_at(s.r.root)
        for f, text in {"docs/a.md": "a\n", "tests/a_test.py": "", "tools/claims.py": "x = 1\n", "warrant/claims.py": "x = 1\n"}.items():
            (s.r.root / f).parent.mkdir(exist_ok=True)
            (s.r.root / f).write_text(text)

    def shadow(s):
        (s.r.root / "warrant" / "shapes").mkdir()
        (s.r.root / "warrant" / "shapes" / "__init__.py").write_text((ROOT / "warrant" / "shapes.py").read_text() + "\nPROBE = True\n")
    p = PR(accept=False, before_base=base, before_x=shadow, merge=policy)
    a = p.assess()
    check("E34 a head that adds a package of the name of a module the gate imports refuses the merge, never the review "
          "(Codex challenge of dda3ad65, observed at a3917a9f: eligible, no reason)",
          codes(a) == {"NO_ACCEPT", "OWNER_PATHS"} and a.due and "warrant/shapes/__init__.py" in dict(a.reasons)["OWNER_PATHS"], a.reasons)
    q = PR(before_base=base, before_x=lambda s: (s.r.root / "warrant" / "other.py").write_text("y = 1\n"), merge=policy)
    check("E35 ... and one that adds a module nothing listed imports is still the gate's to merge", q.assess().eligible, q.assess().reasons)

    def owned(entries):
        entries = {f: (v[0], v[1] or p.base) if isinstance(v, tuple) else v for f, v in entries.items()}
        return GT.owner_paths(p.r.root, p.base, grown(p.r, p.base, entries), listed)
    def shadowed(cid):        # (ok, text, detail) of the SHADOWS row whose name begins with `cid`: one literal check per case
        name = next(n for n in SHADOWS if n.split(" ", 1)[0] == cid)
        got = [(sorted(row), owned(row)) for row in SHADOWS[name]]
        return all(want == found for want, found in got), name.split(" ", 1)[1], [g for g in got if g[0] != g[1]]
    check("E36", *shadowed("E36"))
    check("E37", *shadowed("E37"))
    check("E38", *shadowed("E38"))
    check("E39", *shadowed("E39"))
    check("E40", *shadowed("E40"))
    check("E41", *shadowed("E41"))
    check("E42", *shadowed("E42"))
    check("E43", *shadowed("E43"))
    check("E44", *shadowed("E44"))
    assert len(SHADOWS) == 9, "a row of SHADOWS has no check line above"
    got = [(sorted(row), owned(row)) for row in BESIDE]
    check("E45 beside all of these the gate still merges: a new module of the package, a name that only begins like a listed one, "
          "a file changed where it was, a file deeper in a directory that was there, a file that is no module",
          all(found == [] for _, found in got), [g for g in got if g[1]])
    moved = grown(p.r, p.base, {"docs/a.md": None})                 # the base goes on and drops its only file under docs/
    late = grown(p.r, p.base, {"docs/notes.py": b""})                # a head from before that adds a file there
    got = GT.owner_paths(p.r.root, moved, late, listed), GT.owner_paths(p.r.root, p.base, late, listed)
    check("E50 a directory the base has dropped since the merge base is a directory added: the merge would bring it back",
          got == (["docs/notes.py"], []), got)


def unreadable_cases():
    p = PR()
    link = {".warrant/archive/current": ("120000", b"../records.jsonl")}
    head_, base_ = grown(p.r, p.head, link), grown(p.r, p.base, link)
    a = p.assess(head=head_)
    try:
        GT.Base(p.r.root, base_)
        got = "read"
    except GT.Refused as e:
        got = e.code, "is a link" in str(e)
    after = grown(p.r, base_, {".warrant/archive/current": None})
    voids = GT.reverted_rules(p.r.root, p.base, also=(base_, after))
    check("LNK8 a link in the store refuses a pull request at its head and the gate's whole run at its base; a merge of such a store, before it or after, "
          "makes no version of the rules void", codes(a) == {"STORE_ENTRY"} and not a.due and got == ("STORE_ENTRY", True) and voids == frozenset(), (a.reasons, got, voids))
    odd = grown(p.r, p.head, {b"docs/caf\xe9.txt": b""})           # Latin-1 bytes: a path Git holds and UTF-8 does not
    try:
        a = p.assess(head=odd)
        got = codes(a), a.due
    except UnicodeDecodeError as e:                                  # the case fails on its assertion, not on the gate's crash
        got = f"raised {type(e).__name__}"
    check("E51 a head holding a path that is not UTF-8 is refused (HEAD_UNREADABLE), never the end of the run "
          "(observed at 9509b865: UnicodeDecodeError out of assess, so no other pull request was read)", got == ({"HEAD_UNREADABLE"}, False), got)

    bad = grown(p.r, p.base, {b"docs/caf\xe9.txt": b""})          # the same bytes in the base's own tree
    try:
        GT.Base(p.r.root, bad)
        got = "read"
    except GT.Refused as e:
        got = getattr(e, "code", None) or e.args[-1]
    except UnicodeDecodeError as e:                                  # the case fails on its assertion, not on the gate's crash
        got = f"raised {type(e).__name__}"
    check("E52 a base whose tree holds a path that is not UTF-8 is refused as BASE_CONFIG, never a crash of the gate's run",
          got == "BASE_CONFIG", got)


def interpreter_cases():
    """Why the rules of E36-E42 are what they are: what this interpreter loads when a pull request's file is there."""
    def resolved(name, tree, at, make):
        with tempfile.TemporaryDirectory() as d:
            d = Path(os.path.realpath(d))
            for f, text in tree.items():
                (d / f).parent.mkdir(parents=True, exist_ok=True)
                (d / f).write_text(text)
            make(d)
            importlib.invalidate_caches()
            spec = importlib.machinery.PathFinder.find_spec(name, [str(d / at), *[q for q in sys.path if q]])
            return Path(spec.origin).relative_to(d).as_posix() if spec and spec.has_location and d in Path(spec.origin).parents else None
    pkg = {"warrant/__init__.py": "", "warrant/shapes.py": "", "docs/pkg/__init__.py": ""}
    rows = [("warrant/shapes/__init__.py", "shapes", "warrant", lambda d: (d / "warrant/shapes").mkdir() or (d / "warrant/shapes/__init__.py").write_text("")),
            ("warrant/shapes/__init__.py", "shapes", "warrant", lambda d: os.symlink("../docs/pkg", d / "warrant/shapes")),
            *[(f"warrant/shapes{e}", "shapes", "warrant", lambda d, e=e: (d / f"warrant/shapes{e}").write_text("")) for e in EXT],
            (f"warrant/__init__{EXT[0]}", "warrant", "", lambda d: (d / f"warrant/__init__{EXT[0]}").write_text("")),
            ("json.py", "json", "", lambda d: (d / "json.py").write_text("")),
            ("json/__init__.py", "json", "", lambda d: (d / "json").mkdir() or (d / "json/__init__.py").write_text("")),
            ("msvcrt.py", "msvcrt", "", lambda d: (d / "msvcrt.py").write_text(""))]
    kept = [("warrant/shapes.py", "shapes", "warrant", lambda d: (d / "warrant/shapes").mkdir() or (d / "warrant/shapes/x.py").write_text("")),
            ("warrant/shapes.py", "shapes", "warrant", lambda d: (d / "warrant/shapes.pyc").write_text("")),
            ("warrant/__init__.py", "warrant", "", lambda d: (d / "warrant.py").write_text(""))]
    got = [(want, resolved(name, pkg, at, make)) for want, name, at, make in rows + kept]
    check("E48 this interpreter resolves a module to a same-name package, a link to one or an extension module before its .py file, "
          "and a standard library name to a file of the checkout; a directory without __init__, a .pyc beside the source "
          "and a file beside the package are not preferred (the gate refuses them all the same)",
          all(want == found for want, found in got), [g for g in got if g[0] != g[1]])
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "warrant" / "shapes.py"
        src.parent.mkdir()
        (src.parent / "__init__.py").write_text("")
        src.write_text("WHO = 'the cache'\n")
        py_compile.compile(str(src), cfile=importlib.util.cache_from_source(str(src)), invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
        src.write_text("WHO = 'the source'\n")
        r = subprocess.run([sys.executable, "-B", "-c", "import warrant.shapes as s; print(s.WHO, 'at', s.__file__[-17:])"], cwd=d,
                           capture_output=True, text=True, env={k: v for k, v in os.environ.items() if not k.startswith("PYTHON")})
    check("E49 ... and it runs a committed __pycache__ file in place of the source beside it, whose path it still reports",
          r.stdout.strip() == "the cache at warrant/shapes.py", r.stdout + r.stderr[-300:])


WATCHED = dict(MERGE, watched={"paths": ["code.py"], "window_hours": 24, "solo_window_hours": 72, "families": 2,
                               "veto_role": "pr/owner"})
NOW = 1_900_000_000


def watched_cases():
    """Watched paths (merge.json `watched`): what the models merge with the owner watching. The fixture's change is to
    code.py, a watched path; bob holds pr/acceptor, dave pr/owner (the veto role)."""
    def acceptors(*who):
        def f(s):
            s.r.profile["roles"]["pr/acceptor"] = sorted(who)
            s.r.write_config()
        return f
    p = PR(merge=WATCHED)
    head = git(p.r.root, "rev-parse", "HEAD")
    after = lambda h: green(head, completed=NOW - h * 3600)
    one = p.assess(checks=after(25), now=NOW)
    check("E53 a change to a watched path accepted by one pr/acceptor, its author holding none, is not merged by the "
          "gate (WATCHED_FAMILIES); it stays reviewed, not due", codes(one) == {"WATCHED_FAMILIES"} and not one.due
          and one.facts.get("watched") == ["code.py"], one.reasons)
    q = PR(merge=WATCHED, before_base=acceptors("bob", "alice"))
    qh = git(q.r.root, "rev-parse", "HEAD")
    two = q.assess(checks=green(qh, completed=NOW - 25 * 3600), now=NOW)
    early = q.assess(checks=green(qh, completed=NOW - 23 * 3600), now=NOW)
    untimed = q.assess(checks=green(qh), now=NOW)
    check("E54 two families, the head version's author counted when it holds pr/acceptor: merged once the owner's "
          "window has passed since the required checks completed at the head (GitHub's clock), not before, and not "
          "when that time is unknown (WATCHED_WINDOW)", two.eligible and codes(early) == {"WATCHED_WINDOW"}
          and codes(untimed) == {"WATCHED_WINDOW"} and "1.0 h of 24 h remain" in dict(early.reasons)["WATCHED_WINDOW"],
          (two.reasons, early.reasons))
    q.r.put("dave", "challenge", {"target": q.head_v, "statement": "not yet: I want to read it"}, refs=[q.head_v])
    vh = q.r.commit("the owner's veto")
    vetoed = q.assess(checks=green(vh, completed=NOW - 100 * 3600), now=NOW, head=vh)
    q2 = PR(merge=WATCHED, before_base=acceptors("bob", "alice"))
    q2.r.put("eve", "challenge", {"target": q2.head_v, "statement": "a reader's objection"}, refs=[q2.head_v])
    eh = q2.r.commit("a challenge by no role")
    other = q2.assess(checks=green(eh, completed=NOW - 100 * 3600), now=NOW, head=eh)
    check("E55 a challenge by the veto role (pr/owner) on the head version stops the merge, counted or not "
          "(OWNER_VETO); one by an actor of no role does not", codes(vetoed) == {"OWNER_VETO"} and other.eligible,
          (vetoed.reasons, other.reasons))
    solo = PR(merge=WATCHED, accept=False, before_base=acceptors("bob", "alice"))
    sh = git(solo.r.root, "rev-parse", "HEAD")
    s70 = solo.assess(checks=green(sh, completed=NOW - 70 * 3600), now=NOW)
    s73 = solo.assess(checks=green(sh, completed=NOW - 73 * 3600), now=NOW)
    held = solo.assess(checks=green(sh, completed=NOW - 73 * 3600), now=NOW, labels=["hold"])
    check("E56 one family only (its author, no acceptor: the others out of budget): the gate itself merges it once the "
          "longer solo window has passed with nothing else refusing (solo_ready), not before, and a hold label withdraws it "
          "(owner, 2026-11-13: agents stop merging under the owner's name)",
          s73.eligible and s73.facts.get("solo") is True and "solo" in GT.line(s73) and not s70.eligible
          and codes(s70) == {"NO_ACCEPT", "WATCHED_FAMILIES"} and not held.eligible
          and s73.facts.get("solo_ready") is True and s70.facts.get("solo_ready") is False
          and held.facts.get("solo_ready") is False and s73.facts.get("solo_from") == NOW - 73 * 3600 + 72 * 3600,
          (s70.facts, s73.facts, held.reasons))
    none = PR(merge=WATCHED, accept=False)
    late = none.assess(checks=green(git(none.r.root, "rev-parse", "HEAD"), completed=NOW - 1000 * 3600), now=NOW)
    check("E56b no family at all (its author holds no pr/acceptor, nobody accepted): no window makes the gate merge it",
          not late.eligible and not late.facts.get("solo_ready") and {"NO_ACCEPT", "WATCHED_FAMILIES"} <= codes(late),
          (late.reasons, late.facts))
    plain = PR(merge=dict(WATCHED, watched=dict(WATCHED["watched"], paths=["elsewhere.py"])))
    pa = plain.assess()
    check("E57 a change to no watched and no owner path keeps the rule it had: one acceptance, no window",
          pa.eligible and "watched" not in pa.facts, pa.reasons)
    def shadow(s):
        (s.r.root / "code").mkdir()
        (s.r.root / "code" / "__init__.py").write_text("x = 3\n")
    sp = PR(merge=WATCHED, before_x=shadow, before_base=acceptors("bob", "alice"))
    spa = sp.assess(checks=green(git(sp.r.root, "rev-parse", "HEAD"), completed=NOW - 100 * 3600), now=NOW)
    check("E59 a place a watched file implies (a package of its module's name) is the owner's, not watched: only a "
          "change to a watched file itself is the models' to merge", "OWNER_PATHS" in codes(spa)
          and "code/__init__.py" in dict(spa.reasons)["OWNER_PATHS"] and spa.facts.get("watched") == ["code.py"], spa.reasons)
    bad = [dict(WATCHED, watched=dict(WATCHED["watched"], paths=["AGENTS.md"])),
           dict(WATCHED, watched=dict(WATCHED["watched"], families=1)),
           dict(WATCHED, watched=dict(WATCHED["watched"], solo_window_hours=12)),
           dict(WATCHED, watched=dict(WATCHED["watched"], window_hours=0)),
           dict(WATCHED, watched=dict(WATCHED["watched"], extra=1))]
    refused = [codes(PR(merge=m).assess()) for m in bad]
    check("E58 a watched policy that names an owner path, one family, a solo window shorter than the window, no window or "
          "an unknown member is refused as the base's configuration", all(c == {"BASE_CONFIG"} for c in refused), refused)


CONST = dict(WATCHED, owner_paths=[".github/", ".warrant/merge.json"], watched=dict(WATCHED["watched"], paths=["core.py"]),
             constitutional={"paths": ["AGENTS.md", ".warrant/v3.json", "tools/gate.py"], "window_hours": 72,
                             "solo_window_hours": 168, "families": 2, "veto_role": "pr/owner", "notify": ["owner-login"]})


def constitution_cases():
    """The constitutional tier (merge.json `constitutional`, owner 2026-11-13): the rules, the receiver and the gate
    are merged by the models with the owner watching, over windows longer than the core's; one comment names the owner
    when the window opens. And `solo`: one family's change to no listed path, merged by the gate after its window."""
    def acceptors(*who):
        def f(s):
            s.r.profile["roles"]["pr/acceptor"] = sorted(who)
            s.r.write_config()
        return f

    def rules(s):
        (s.r.root / "AGENTS.md").write_text("rules, amended\n")
    two = PR(merge=CONST, before_x=rules, before_base=acceptors("bob", "alice"))
    th = git(two.r.root, "rev-parse", "HEAD")
    at = {h: two.assess(checks=green(th, completed=NOW - h * 3600), now=NOW) for h in (71, 73)}
    check("E61 a change to a constitutional path accepted by two families is merged by the gate after the constitutional "
          "window (72 h here), not after the watched one, and leaves the notice its comment carries",
          codes(at[71]) == {"WATCHED_WINDOW"} and at[73].eligible and at[73].facts.get("constitutional") == ["AGENTS.md"]
          and "watched" not in at[73].facts and (at[73].facts.get("notice") or {}).get("notify") == ["owner-login"]
          and at[73].facts["notice"]["window_until"] == NOW - 73 * 3600 + 72 * 3600, (at[71].reasons, at[73].facts))
    one = PR(merge=CONST, before_x=rules, accept=False, before_base=acceptors("bob", "alice"))
    oh = git(one.r.root, "rev-parse", "HEAD")
    s = {h: one.assess(checks=green(oh, completed=NOW - h * 3600), now=NOW) for h in (100, 169)}
    both = PR(merge=CONST, before_x=lambda q: (rules(q), (q.r.root / "core.py").write_text("y = 1\n")), accept=False,
              before_base=acceptors("bob", "alice"))
    bh = git(both.r.root, "rev-parse", "HEAD")
    mixed = {h: both.assess(checks=green(bh, completed=NOW - h * 3600), now=NOW) for h in (100, 169)}
    check("E62 ... one family: merged by the gate after the constitutional solo window (168 h), not after the watched one "
          "(72 h); a change to both tiers waits for the longer",
          not s[100].eligible and s[169].eligible and s[169].facts.get("solo") and not mixed[100].eligible
          and mixed[169].eligible and mixed[169].facts.get("solo_from") == NOW - 169 * 3600 + 168 * 3600,
          (s[100].reasons, s[169].reasons, mixed[100].reasons, mixed[169].facts.get("solo_from")))
    c = CONST["constitutional"]
    bad = [dict(CONST, watched=None) and {k: v for k, v in CONST.items() if k != "watched"},
           dict(CONST, constitutional=dict(c, window_hours=12, solo_window_hours=48)),
           dict(CONST, constitutional=dict(c, solo_window_hours=71)),
           dict(CONST, constitutional=dict(c, paths=["core.py"])),
           dict(CONST, constitutional=dict(c, paths=[".github/"])),
           dict(CONST, constitutional=dict(c, notify=["@owner"])),
           dict(CONST, constitutional={k: v for k, v in c.items() if k != "notify"}),
           dict(CONST, solo={"window_hours": 73, "veto_role": "pr/owner"}),
           dict(CONST, solo={"window_hours": 4, "fuse_hours": 24}),
           dict(MERGE, solo={"window_hours": 721, "veto_role": "pr/owner"})]
    refused = [codes(PR(merge=m).assess()) for m in bad]
    check("E63 a constitutional tier without a watched one, with a window or a solo window shorter than the watched one, "
          "naming a watched or an owner path, a login that is not one, or no notify; a solo rule longer than the watched "
          "solo window or with a fuse and no veto role: each is refused as the base's configuration",
          all(x == {"BASE_CONFIG"} for x in refused), refused)
    SOLO = dict(MERGE, solo={"window_hours": 4, "veto_role": "pr/owner"})
    q = PR(merge=SOLO, accept=False, before_base=acceptors("bob", "alice"))
    qh = git(q.r.root, "rev-parse", "HEAD")
    early, late = (q.assess(checks=green(qh, completed=NOW - h * 3600), now=NOW) for h in (3, 5))
    stranger = PR(merge=SOLO, accept=False)
    sh = git(stranger.r.root, "rev-parse", "HEAD")
    nobody = stranger.assess(checks=green(sh, completed=NOW - 5 * 3600), now=NOW)
    q.r.put("dave", "challenge", {"target": q.head_v, "statement": "wait"}, refs=[q.head_v])
    vh = q.r.commit("the owner's veto")
    vetoed = q.assess(checks=green(vh, completed=NOW - 50 * 3600), now=NOW, head=vh)
    unset = PR(accept=False, before_base=acceptors("bob", "alice"))
    uh = git(unset.r.root, "rev-parse", "HEAD")
    plain = unset.assess(checks=green(uh, completed=NOW - 500 * 3600), now=NOW)
    check("E64 `solo`: a change to no listed path by a pr/acceptor, with no acceptance, is merged by the gate once its "
          "window has passed since the checks completed; not before, not by an author who holds no pr/acceptor, not "
          "against a pr/owner's challenge, and not at all where merge.json has no solo rule",
          codes(early) == {"NO_ACCEPT"} and late.eligible and late.facts.get("solo") and late.accept[0] == "alice"
          and not nobody.eligible and "OWNER_VETO" in codes(vetoed) and not vetoed.eligible and codes(plain) == {"NO_ACCEPT"},
          (early.reasons, late.reasons, nobody.reasons, vetoed.reasons, plain.reasons))
    def open_duty(p):
        acceptors("bob", "alice")(p)
        p.head_requires = [p.r.entity("alice", "obligation@1", {"state": "open", "statement": "not closed yet", "serves": []})]
    w = PR(merge=SOLO, accept=False, before_base=open_duty)
    wh = git(w.r.root, "rev-parse", "HEAD")
    waits = w.assess(checks=green(wh, completed=NOW - 500 * 3600), now=NOW)
    check("E64b a head version whose guard requires a lineage still open is not merged solo, however long its window: "
          "the solo rule waives a missing acceptance, never an open requirement (Codex deb8cccb)",
          not waits.eligible and "REQUIRES_OPEN" in codes(waits) and not waits.facts.get("solo"), waits.reasons)

    class GH:
        def __init__(self, old=()):
            self.old, self.posted = list(old), []

        def comments(self, n):
            return self.old

        def comment(self, n, body):
            self.posted.append(body)
            self.old.append({"body": body, "user": {"login": "github-actions[bot]"}})
    b = GT.Base(two.r.root, two.base)
    gh = GH()
    first = GT.notify(b, [at[73], at[71]], gh)
    again = GT.notify(b, [at[73]], gh)
    forged = GH(old=[{"body": GT.NOTICE.format(x=at[73].facts["notice"]["x"]), "user": {"login": "someone"}}])
    GT.notify(b, [at[73]], forged)
    quiet = GT.notify(b, [late], GH())
    text = gh.posted[0] if gh.posted else ""
    check("E65 when a constitutional window opens the gate comments once per head commit, naming the owner's login, the "
          "paths, when each window ends and how to veto; a comment with its mark by another user does not count, and a "
          "change to no tier gets none",
          len(gh.posted) == 1 and first == [(7, "noticed")] and again == [] and "@owner-login" in text
          and "`AGENTS.md`" in text and "`hold`" in text and at[73].facts["notice"]["version"] in text
          and len(forged.posted) == 1 and quiet == [], (first, again, gh.posted, forged.posted, quiet))

PRES = dict(CONST, presence={"login": "owner-login", "days": 14, "since": NOW - 30 * 86400})


def brake_cases():
    """The owner present (2026-11-13: «72 hours of waiting» stays only for when he is away): no window before a tier's
    merge, the brake after it: his `hold` label or challenge within the window the merge would have waited, and the
    gate reverts it; a release waits until every brake in its history has closed."""
    def acceptors(*who):
        def f(s):
            s.r.profile["roles"]["pr/acceptor"] = sorted(who)
            s.r.write_config()
        return f

    def rules(s):
        (s.r.root / "AGENTS.md").write_text("rules, amended\n")
    one = PR(merge=PRES, before_x=rules, accept=False, before_base=acceptors("bob", "alice"))
    oh = git(one.r.root, "rev-parse", "HEAD")
    here = one.assess(checks=green(oh, completed=NOW - 60), now=NOW, present=True)
    away = one.assess(checks=green(oh, completed=NOW - 60), now=NOW, present=False)
    pending = one.assess(checks=green(oh), now=NOW, present=True)
    two = PR(merge=PRES, before_x=rules, before_base=acceptors("bob", "alice"))
    both = two.assess(checks=green(git(two.r.root, "rev-parse", "HEAD"), completed=NOW - 60), now=NOW, present=True)
    check("E67 the owner present, a constitutional change merges with no window before it once the checks are green, its "
          "brake as long as its window would have been (168 h for one family, 72 h for two); away, the windows apply; "
          "checks not completed, nothing merges",
          here.eligible and here.facts.get("brake_hours") == 168 and not away.eligible and "WATCHED_FAMILIES" in codes(away)
          and not pending.eligible and both.eligible and both.facts.get("brake_hours") == 72,
          (here.reasons, here.facts.get("brake_hours"), away.reasons, pending.reasons, both.reasons, both.facts.get("brake_hours")))

    class GH:
        def __init__(self, commits=None, labels=()):
            self.commits, self.labels, self.calls, self.merges, self.comments_ = commits or {}, list(labels), [], [], []

        def commit(self, sha):
            return self.commits.get(sha, {"author": {"login": "github-actions[bot]"}, "committer": {"login": "web-flow"}})

        def pull(self, n):
            return dict(here.pr, head=oh, labels=self.labels)

        def tip(self, b):
            return one.base

        def merge(self, n, sha, title, msg):
            self.merges.append(msg)
            return {"merged": True, "sha": "c" * 40}

        def parents(self, sha):
            return [one.base, oh]

        def dispatch(self, w, b):
            self.calls.append(("dispatch", w, b))

        def comment(self, n, body):
            self.comments_.append(body)

        def api(self, path, method="GET", body=None, pages=False):
            self.calls.append((path, method, body))
            return {"sha": "d" * 40}
    b = GT.Base(one.r.root, one.base)
    gh = GH()
    m = GT.merge_one(b, here, gh)
    line = next((ln for ln in gh.merges[0].splitlines() if ln.startswith("warrant-gate brake until")), "") if gh.merges else ""
    check("E68 a merge with the owner present carries its brake in the merge commit (until when, the pull request, the head "
          "version) and the gate comments once, naming the owner, how long the brake acts and how to pull it",
          m["merged"] and m.get("brake_until", 0) > time.time() + 167 * 3600 and GT.brake_lines(line) and here.accept[1] in line
          and len(gh.comments_) == 1 and "@owner-login" in gh.comments_[0] and "`hold`" in gh.comments_[0],
          (m, line, gh.comments_))

    # a base whose history holds a braked merge of AGENTS.md (and a record line), then an unrelated commit
    r = Repo(git_init=False)
    (r.dot / "merge.json").write_text(json.dumps(PRES))
    (r.root / "AGENTS.md").write_text("rules\n")
    (r.root / "code.py").write_text("x = 1\n")
    git(r.root, "init", "-q", "-b", "master")
    r.commit("base")
    git(r.root, "checkout", "-q", "-b", "feature")
    (r.root / "AGENTS.md").write_text("rules, weakened\n")
    v = r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 7, "title": "t"})
    r.commit("the change and its record")
    git(r.root, "checkout", "-q", "master")
    until = NOW + 3600
    git(r.root, "merge", "-q", "--no-ff", "feature", "-m", f"Merge pull request #7\n\nwarrant-gate brake until {until}: #7 head version {v}")
    merge = git(r.root, "rev-parse", "HEAD")
    (r.root / "code.py").write_text("x = 2\n")
    base = r.commit("an unrelated change after it")
    rb = GT.Base(r.root, base)
    k = GT.brakes(r.root, base, now=NOW)
    plan, err = GT.revert_plan(r.root, base, merge)
    quiet, held = GH(), GH(labels=["hold"])
    snap, _ = GT.store_at(r.root, base)
    rep = GT.assess_snapshot(rb, snap)
    none_ = GT.vetoed(rb, rep, quiet, k[0]) if k else "no brake"
    held_why = GT.vetoed(rb, rep, held, k[0]) if k else None
    opened = GT.open_revert(r.root, rb, held, k[0], held_why) if k else ""
    tree = next((c[2] for c in held.calls if c[0] == "git/trees"), {})
    after = GT.brakes(r.root, base, now=until + 1)
    check("E69 a merge whose brake is open and that the owner's hold label vetoes is reverted: the gate opens a pull request "
          "from gate/revert/ whose one commit takes back exactly the merge's change, the store's records kept, and starts "
          "CI on it; with no veto nothing is done, and after its window the brake is closed",
          [x["pr"] for x in k] == [7] and err is None and [e["path"] for e in plan] == ["AGENTS.md"] and none_ is None
          and held_why is not None and "hold" in held_why
          and opened.startswith("revert of #7 opened") and [e["path"] for e in tree.get("tree", [])] == ["AGENTS.md"]
          and any(c[0] == "dispatch" for c in held.calls) and after == [],
          (k, plan, err, none_, opened, tree, after))
    (r.root / "AGENTS.md").write_text("rules, changed again\n")
    moved = r.commit("the reverted file changes again")
    _, conflict = GT.revert_plan(r.root, moved, merge)
    git(r.root, "reset", "-q", "--hard", base)
    git(r.root, "checkout", "-q", "-b", f"gate/revert/7-{merge[:12]}")
    (r.root / "AGENTS.md").write_text("rules\n")
    r.commit(f"Revert #7\n\nwarrant-gate revert of {merge}")
    rh = git(r.root, "rev-parse", "HEAD")
    pr = {"number": 8, "state": "open", "draft": False, "base": "master", "head": rh, "labels": [],
          "branch": f"gate/revert/7-{merge[:12]}", "head_repo": REPO, "author": "github-actions[bot]"}
    ok = GT.assess(r.root, base, pr, green(rh))
    forged = GT.assess(r.root, base, dict(pr, author="mallory"), green(rh))
    fork = GT.assess(r.root, base, dict(pr, head_repo="mallory/warrant"), green(rh))
    git(r.root, "reset", "-q", "--hard", base)
    (r.root / "AGENTS.md").write_text("rules\n")
    (r.root / "code.py").write_text("x = 99\n")
    r.commit(f"Revert #7, and more\n\nwarrant-gate revert of {merge}")
    more = git(r.root, "rev-parse", "HEAD")
    wider = GT.assess(r.root, base, dict(pr, head=more), green(more))
    check("E70 the gate's revert is merged as such once its checks are green: the exact revert of a braked merge of the base, "
          "opened by the workflow's bot; one opened by anyone else, or that changes more, is not; a path changed again "
          "since the merge makes no revert",
          ok.eligible and ok.facts.get("revert") == merge and not forged.eligible and "REVERT_NOT_EXACT" in codes(forged)
          and not fork.eligible and not fork.facts.get("revert")
          and not wider.eligible and "REVERT_NOT_EXACT" in codes(wider) and str(conflict).startswith("its lines"),
          (ok.reasons, forged.reasons, wider.reasons, conflict))
    rc_open = GT.main(["--root", str(r.root), "brakes", "--at", base]) if until > time.time() else None
    later = GT.brakes(r.root, base, now=until + 1)
    check("E71 a release waits for its brakes: `brakes --at C` fails while a merge in C's history may still be vetoed, and "
          "lists none once every window has passed",
          rc_open == 1 and later == [], (rc_open, later))
    owner = {"author": {"login": "owner-login"}, "committer": {"login": "web-flow"}}
    hand = {"author": {"login": "owner-login"}, "committer": {"login": "owner-login"}}
    rb_old = GT.Base(r.root, base)
    def at(cfg_since, commits, days=14, now=NOW):
        rb_old.gate = dict(rb_old.gate, presence={"login": "owner-login", "days": days, "since": cfg_since})
        return GT.present(r.root, rb_old, GH(commits=commits), now=now)
    when = GT._commit(r.root, merge)[1]
    check("E72 the owner is present when a merge into the base on GitHub is his (his login the author, GitHub's web-flow the "
          "committer) since `since` and within `days`; a bot's merge, one he did not make on GitHub, one before `since` "
          "or older than `days` is no presence",
          at(when - 10, {merge: owner}, now=when + 60) and not at(when - 10, {}, now=when + 60)
          and not at(when - 10, {merge: hand}, now=when + 60) and not at(when + 10, {merge: owner}, now=when + 60)
          and not at(when - 10, {merge: owner}, days=1, now=when + 2 * 86400),
          when)
    tip = merge                                  # 31 merges by the workflow's bot after his, as the gate makes them
    env = dict(os.environ, GIT_AUTHOR_NAME="github-actions[bot]", GIT_AUTHOR_EMAIL=GT.BOT_EMAIL,
               GIT_COMMITTER_NAME="GitHub", GIT_COMMITTER_EMAIL="noreply@github.com",
               GIT_AUTHOR_DATE=f"{when + 30} +0000", GIT_COMMITTER_DATE=f"{when + 30} +0000")
    tree = git(r.root, "rev-parse", f"{merge}^{{tree}}")
    run = lambda *a: subprocess.run(["git", "-C", str(r.root), *a], env=env, capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
    for k in range(31):
        side = run("commit-tree", tree, "-p", tip, "-m", f"side {k}")
        tip = run("commit-tree", tree, "-p", tip, "-p", side, "-m", f"Merge pull request #{100 + k}")
    asked = []
    late_gh = GH(commits={merge: owner})
    seen_commit = late_gh.commit
    late_gh.commit = lambda sha: (asked.append(sha), seen_commit(sha))[1]
    rb_late = GT.Base(r.root, base)
    rb_late.commit = tip
    rb_late.gate = dict(rb_late.gate, presence={"login": "owner-login", "days": 14, "since": when - 10})
    late = GT.present(r.root, rb_late, late_gh, now=when + 3600)
    check("E72b the owner's merge on GitHub stays his sign however many of the gate's own merges follow it: the bot's "
          "merges ask GitHub nothing and count toward no bound (his merge was the 32nd back on 2026-11-16)",
          late and asked == [merge], (late, len(asked)))
    p = PRES["presence"]
    bad = [{k: v for k, v in PRES.items() if k not in ("watched", "constitutional")},
           dict(PRES, presence=dict(p, days=0)), dict(PRES, presence=dict(p, login="@x")), dict(PRES, presence=dict(p, extra=1))]
    refused = [codes(PR(merge=m).assess()) for m in bad]
    check("E73 a presence rule without a watched tier, with no days, a login that is not one or an unknown member refuses the "
          "base's configuration", all(x == {"BASE_CONFIG"} for x in refused), refused)

def silence_cases():
    """What no silence merges: a record or a blob taken from the store, and a finding no later head version answers."""
    solo = dict(MERGE, solo={"window_hours": 4})
    kept = {}

    def finding(p, target, commit):
        return p.r.put("bob", "challenge", {"target": target, "statement": "P1 broken", "severity": "P1", "what": "w", "where": [],
                                            "commit": commit, "tree": "t"}, "finding@1", refs=[target])

    def two(p):
        p.r.profile["roles"]["pr/acceptor"] = ["alice", "bob"]
        p.r.write_config()

    def base(p):
        two(p)
        o = p.r.entity("alice", "obligation@1", {"state": "open", "statement": "kept", "serves": []})
        kept["finding"], kept["blob"] = finding(p, o, "0" * 40), p.r.blob(b"what bob saw")

    def erase(p):
        p.r.store.file.write_bytes(b"".join(x for x in p.r.store.lines() if b"P1 broken" not in x))

    def late(p, hours=5):
        h = p.r.commit("tail")
        return p.assess(checks=green(h, completed=NOW - hours * 3600), now=NOW, head=h)

    def again(p, answers=()):
        (p.r.root / "code.py").write_text("x = 3\n")
        x = p.r.commit("new code")
        p.last = p.r.entity("alice", "pr-head@1", dict({"state": "head", "commit": x, "tree": git(p.r.root, "rev-parse", f"{x}^{{tree}}")},
                                              **({"answers": sorted(answers)} if answers else {})), lineage=p.head_v, refs=list(answers))

    whole = late(PR(merge=solo, accept=False, before_base=base))
    record = late(PR(merge=solo, accept=False, before_base=base, before_x=erase))
    blob = late(PR(merge=solo, accept=False, before_base=base, before_x=lambda p: (p.r.dot / "blobs" / kept["blob"]).unlink()))
    read = late(PR(merge=solo, before_base=base, before_x=erase))
    check("SI1 a pull request that takes a record or a blob of the base out of the store is not merged by silence, however "
          "long its window (one family could erase another's finding); a second family's acceptance merges it, and one that "
          "takes nothing out is merged as before",
          whole.facts.get("solo") and codes(record) == codes(blob) == {"NO_ACCEPT", "RECORDS_REMOVED"}
          and record.facts["solo_ready"] is False and record.facts["solo_from"] is None and read.eligible and not read.facts.get("solo"),
          (whole.reasons, record.reasons, blob.reasons, read.reasons))

    def heads(answer, gone=False):
        p = PR(merge=solo, accept=False, before_base=two)
        f = finding(p, p.head_v, p.x)
        p.r.commit("bob's finding")
        if gone:
            erase(p)
        again(p, [f] if answer else ())
        return p
    said, left, gone = late(heads(True)), heads(False), late(heads(False, gone=True))
    unsaid = late(left)
    seen = heads(False)                     # bob accepts the version after his finding; the author goes on from there alone
    seen.r.attest("bob", seen.last)
    seen.r.commit("accepted")
    seen.head_v = seen.last
    (seen.r.root / "other.py").write_text("y = 1\n")
    again(seen)
    seen = late(seen)
    check("SI2 a finding on an earlier head version stops the silence until a later version names it in `answers` "
          "(docs/V3.md \u00a75: it stands until a version after it is accepted); erased from the branch, it stops it too; one its reviewer accepted a version after does not",
          seen.eligible and seen.facts.get("solo") and said.eligible and said.facts.get("solo") and codes(unsaid) == {"NO_ACCEPT", "FINDING_UNANSWERED"}
          and codes(gone) == {"NO_ACCEPT", "RECORDS_REMOVED"}, (said.reasons, unsaid.reasons, gone.reasons, seen.reasons))

    # what a reviewer did to the first form of this rule (antigravity, #874): each merged by silence
    def swapped(p):                         # the record's own text put among the blobs, under the id it had
        line = next(x for x in p.r.store.lines() if b"P1 broken" in x)
        erase(p)
        p.r.blob(C.canon(json.loads(line)["record"]))

    def own(p):                             # the author's own challenged head version taken out, the finding left with no target
        p.r.store.file.write_bytes(b"".join(x for x in p.r.store.lines() if C.doc_id(json.loads(x)["record"]) != p.head_v))
        x = p.r.commit("new code")
        p.r.entity("alice", "pr-head@1", {"state": "head", "commit": x, "tree": git(p.r.root, "rev-parse", f"{x}^{{tree}}")}, lineage=p.root_v)

    def evidence(p):                        # the finding answered, the file it rests on deleted
        (p.r.dot / "blobs" / kept["evidence"]).unlink()

    def after_finding(do, answer=False):
        p = PR(merge=solo, accept=False, before_base=two)
        kept["evidence"] = p.r.blob(b"how it breaks")
        f = finding(p, p.head_v, p.x)
        p.r.commit("bob's finding")
        do(p)
        if answer is not None:
            again(p, [f] if answer else ())
        return p
    swap, mine, blobless = (late(after_finding(*x)) for x in ((swapped,), (own, None), (evidence, True)))
    odd = PR(merge=solo, accept=False, before_base=two)
    whole_file = odd.r.store.file.read_bytes()
    odd.r.store.file.write_bytes(whole_file + b"no record\n")
    odd.r.commit("a line that is no record")
    odd.r.store.file.write_bytes(whole_file)
    odd = late(odd)
    unsigned = PR(merge=solo, accept=False, before_base=two)
    whole_file = unsigned.r.store.file.read_bytes()
    first, *others = whole_file.splitlines(keepends=True)
    unsigned.r.store.file.write_bytes(b"".join([C.canon(dict(json.loads(first), sig=None)) + b"\n", *others]))
    unsigned.r.commit("a record without its signature")
    unsigned.r.store.file.write_bytes(whole_file)
    unsigned = late(unsigned)

    def kin(p):                             # carol is of alice's family, and accepts what passes over bob's finding
        p.r.profile["roles"]["pr/acceptor"] = ["alice", "bob", "carol"]
        p.r.write_config()

    def accepted_by(who):
        p = PR(merge=dict(solo, actor_families={"alice": "a", "carol": "a", "bob": "b"}, watched=dict(WATCHED["watched"], veto_role="pr/acceptor")),
               accept=False, before_base=kin)
        finding(p, p.head_v, p.x)
        p.r.commit("bob's finding")
        again(p)
        p.r.attest(who, p.last)
        return late(p, hours=100)
    same, other = accepted_by("carol"), accepted_by("bob")
    check("SI4 no way round it: a record swapped for a blob of its text, the author's own challenged head version taken out, "
          "a finding's evidence deleted, an acceptance by the author's own family; a line on the branch that is no record is an answer, not an error",
          all("RECORDS_REMOVED" in codes(x) and not x.eligible for x in (swap, mine, blobless, odd))
          and "FINDING_UNANSWERED" in codes(same) and not same.eligible and other.eligible,
          [x.reasons for x in (swap, mine, blobless, odd, same, other)])
    check("SI4b a record is itself under any line that holds it: one that the branch held for a while without its signature is no loss",
          unsigned.eligible and "RECORDS_REMOVED" not in codes(unsigned), unsigned.reasons)

    # the base takes a record out by itself (accepted there): no loss of the pull request's, which merges that in or did the same
    def moved(**how):
        p = PR(merge=solo, accept=False, before_base=base, **how)
        git(p.r.root, "checkout", "-q", "master")
        erase(p)
        p.base = p.r.commit("the base moved the finding elsewhere")
        git(p.r.root, "checkout", "-q", "feature")
        return p
    p, same = moved(), late(moved(before_x=erase))
    behind = late(p)
    git(p.r.root, "merge", "-q", "--no-edit", "master")
    after = late(p)
    check("SI3 what the base itself took out is no loss of the pull request's, before it merges the base, after, and when it "
          "took the same out", not any("RECORDS_REMOVED" in codes(x) for x in (behind, after, same)),
          (behind.reasons, after.reasons, same.reasons))
    # the base and the branch crossed: two best common ancestors, each without a line the other still had
    r = PR(merge=solo, accept=False).r
    file, lines = r.store.file, r.store.lines()

    def tree(*out):
        file.write_bytes(b"".join(x for i, x in enumerate(lines) if i not in out))
        git(r.root, "add", "-A")
        return git(r.root, "write-tree")
    both, first, second, none = tree(), tree(0), tree(1), tree(0, 1)

    def made(t, *parents):
        return git(r.root, "commit-tree", t, "-m", "x", *(a for p in parents for a in ("-p", p)))
    root = made(both)
    a, b = made(first, root), made(second, root)
    base_, kept_ = made(none, a, b), made(both, b, a)
    empty = {"_recs": {}, "versions": {}, "challenges": {}}
    ask = lambda head: GT._passed_over(r.root, SimpleNamespace(commit=base_), empty, {"path": []}, head)  # noqa: E731
    crossed, own_loss = ask(made(none, kept_)), ask(made(tree(0, 1, 2), kept_))
    check("SI5 where the base and the branch crossed, a line missing from either common ancestor is the base's doing; one that "
          "both had is a loss (antigravity's residual on #874)",
          crossed == [] and [c for c, _ in own_loss] == ["RECORDS_REMOVED"], (crossed, own_loss))


def awaited_check_cases():
    """A required check that is red until the verdict is there (interdict-mesh ADR-0041) must not keep the reviewer away."""
    def red(p, conclusion="failure", status="completed", **pr):
        h = pr.pop("head", None) or git(p.r.root, "rev-parse", "HEAD")
        checks = green(h)
        checks["check_runs"][0].update(status=status, conclusion=conclusion)
        return p.assess(checks=checks, head=h)

    def said(line, accept=False, **how):
        p = PR(accept=False, **how)
        p.r.entity("alice", "pr-head@1", {"state": "head", "commit": p.x, "tree": git(p.r.root, "rev-parse", f"{p.x}^{{tree}}"),
                                          "residual": [line]}, lineage=p.head_v)
        if accept:
            p.r.attest("bob", next(i for i, r in _records(p) if (r["body"] or {}).get("residual")))
        p.r.commit("head version")
        return p
    plain, waits, other = red(PR(accept=False)), said("awaits a verdict: test"), red(said("awaits a verdict: another"))
    asked, pending = red(waits), red(waits, conclusion=None, status="in_progress")
    # two required checks, both red, and only one of them waits for the verdict
    two = said("awaits a verdict: test", merge=dict(MERGE, required=MERGE["required"] + [dict(MERGE["required"][0], check="lint")]))
    h = git(two.r.root, "rev-parse", "HEAD")
    checks = green(h)
    checks["check_runs"][0]["conclusion"] = "failure"
    checks["check_runs"].append(dict(checks["check_runs"][0], name="lint", id=2))
    both = two.assess(checks=checks)
    # another required check whose name begins as the line of the first does; and runs that ended without checking
    # (antigravity on #875)
    alike = said("awaits a verdict: test", merge=dict(MERGE, required=MERGE["required"] + [dict(MERGE["required"][0], check="test concluded extra")]))
    h = git(alike.r.root, "rev-parse", "HEAD")
    checks = green(h)
    checks["check_runs"].append(dict(checks["check_runs"][0], name="test concluded extra", id=2, conclusion="failure"))
    alike = alike.assess(checks=checks)
    idle = [red(waits, conclusion=c) for c in ("cancelled", "timed_out", "startup_failure", "skipped", "stale", "action_required")]
    taken = said("awaits a verdict: test", accept=True)
    still, then = red(taken), taken.assess()
    check("AW1 a red required check that the head version says waits for the verdict leaves the pull request due for review "
          "(nobody was ever asked: interdict-mesh#202), and refuses its merge as any red check does, accepted or not; "
          "one not so named, another check's name, a second red check beside it, one that ended without checking and one still running are not due",
          asked.due and codes(asked) == {"NO_ACCEPT", "CHECK_RED"} and asked.facts["awaits"] == ["test"] and not asked.not_due
          and not plain.due and not other.due and not pending.due and not both.due and len(both.not_due) == 1 and not alike.due and not any(x.due for x in idle) and codes(still) == {"CHECK_RED"} and not still.eligible
          and then.eligible, (asked.reasons, asked.not_due, plain.not_due, other.not_due, pending.not_due, still.reasons, then.reasons))


def family_awaited_cases():
    """A head version may ask that no silence merge it (GT.AWAITS_FAMILY). A draft was the only way to hold one, and no reviewer is
    offered a draft (warrant#881, 2026-12-25)."""
    fams = {"alice": "a", "carol": "a", "bob": "b"}
    roles = dict(ROLES, **{"pr/acceptor": ["alice", "bob", "carol", "dave"]})

    def pull(line, by=None, again=False, roles_=roles):
        def set_roles(p):
            p.r.roles = roles_
            p.r.profile = dict(p.r.profile, roles={k: sorted(v) for k, v in sorted(roles_.items())})
            p.r.write_config()
        p = PR(accept=False, before_base=set_roles, merge=dict(MERGE, solo={"window_hours": 1, "veto_role": "pr/acceptor"}, actor_families=fams))
        t = git(p.r.root, "rev-parse", f"{p.x}^{{tree}}")
        v = p.r.entity("alice", "pr-head@1", dict({"state": "head", "commit": p.x, "tree": t}, **({"residual": [line]} if line else {})), lineage=p.head_v)
        if again:
            v = p.r.entity("alice", "pr-head@1", {"state": "head", "commit": p.x, "tree": t}, lineage=v)
        if by:
            p.r.attest(by, v)
        h = p.r.commit("head version")
        return p.assess(checks=green(h, completed=NOW - 5 * 3600), now=NOW, head=h)
    plain, held, forgot = pull(None), pull(GT.AWAITS_FAMILY), pull(GT.AWAITS_FAMILY, again=True)
    same, unknown, other = (pull(GT.AWAITS_FAMILY, by=a) for a in ("carol", "dave", "bob"))
    check("AF1 a head version that waits for another model family is offered to the reviewer and merged by no silence, a later head that forgets the "
          "line included; the same change without the line merges once its window passed",
          plain.eligible and plain.facts.get("solo") and held.due and forgot.due and codes(held) == codes(forgot) == {"NO_ACCEPT", "AWAITS_FAMILY"},
          [(x.reasons, x.not_due) for x in (plain, held, forgot)])
    check("AF2 an acceptance by the author's own family, or by an actor no family is declared for, does not merge it; one of another family does",
          codes(same) == codes(unknown) == {"AWAITS_FAMILY"} and other.eligible and not other.facts.get("solo"),
          [x.reasons for x in (same, unknown, other)])


def _records(p):
    from warrant import jcs as C
    return [(C.doc_id(e["record"]), e["record"]) for e in (json.loads(x) for x in p.r.store.lines())]


def solo_record_cases():
    """Codex challenge 338a305e15a4 on the #350 review (reproduced at 8278d4a3): a merge accepted by a second family was
    recorded as solo (F1), and a commenter whose login merely begins with github-actions could suppress the
    constitutional notice (F2)."""
    def acceptors(*who):
        def f(s):
            s.r.profile["roles"]["pr/acceptor"] = sorted(who)
            s.r.write_config()
        return f
    SOLO_ = dict(MERGE, solo={"window_hours": 0, "veto_role": "pr/owner"})
    p = PR(merge=SOLO_, before_base=acceptors("bob", "alice"))                       # alice's change, bob accepts it
    a = p.assess(checks=green(git(p.r.root, "rev-parse", "HEAD"), completed=NOW - 60), now=NOW)
    q = PR(merge=WATCHED, before_base=acceptors("bob", "alice"))                     # two families, past the solo window
    w = q.assess(checks=green(git(q.r.root, "rev-parse", "HEAD"), completed=NOW - 100 * 3600), now=NOW)
    check("E74 a change a second family accepted is merged as accepted, not as solo, whatever the solo windows say: "
          "solo is the record that no second family reviewed it (Codex F1 on #350)",
          a.eligible and not a.facts.get("solo") and "accepted by bob" in GT.line(a)
          and w.eligible and not w.facts.get("solo") and "accepted by bob" in GT.line(w),
          (a.facts.get("solo"), GT.line(a), w.facts.get("solo"), GT.line(w)))

    def rules(s):
        (s.r.root / "AGENTS.md").write_text("rules, amended\n")
    c = PR(merge=CONST, before_x=rules, before_base=acceptors("bob", "alice"))
    ca = c.assess(checks=green(git(c.r.root, "rev-parse", "HEAD"), completed=NOW - 73 * 3600), now=NOW)

    class GH:
        def __init__(self, old):
            self.old, self.posted = list(old), []

        def comments(self, n):
            return self.old

        def comment(self, n, body):
            self.posted.append(body)
    mark = GT.NOTICE.format(x=(ca.facts.get("notice") or {}).get("x"))
    lookalike = GH([{"body": mark, "user": {"login": "github-actions-evil", "type": "User"}}])
    GT.notify(GT.Base(c.r.root, c.base), [ca], lookalike)
    check("E75 a notice mark in a comment by a login that only begins with github-actions does not count: the notice is "
          "posted (Codex F2 on #350)", len(lookalike.posted) == 1, lookalike.posted)

def presence_cases():
    """Presence by a touch (the analysis session, 2026-11-13: with only `.github/` and merge.json left to him, two quiet
    weeks would read the owner away and bring the windows back while he is here): a reaction of his to a comment of the
    gate is a sign as a merge is; the comments say until when he counts as present; the change to away is announced."""
    v, x = "ab" * 32, "cd" * 20
    check("E76 a brake line is a whole line naming a full record id; a shorter id, trailing words or a revert line naming no "
          "full commit id are none",
          len(GT.brake_lines(f"x\nwarrant-gate brake until 5: #7 head version {v}\ny")) == 1
          and GT.brake_lines(f"warrant-gate brake until 5: #7 head version {v[:-2]}") == []
          and GT.brake_lines(f"warrant-gate brake until 5: #7 head version {v} and more") == []
          and len(GT.revert_lines(f"warrant-gate revert of {x}")) == 1 and GT.revert_lines(f"warrant-gate revert of {x[:-1]}") == [])
    p = PR(merge=PRES)
    b = GT.Base(p.r.root, p.base)
    t = NOW - 86400
    stamp = lambda e: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(e))      # noqa: E731

    class GH:
        def __init__(self, comments=(), reactions=None, issues=()):
            self.comments_, self.reactions, self.issues, self.posted = list(comments), reactions or {}, list(issues), []

        def commit(self, sha):
            return {"author": {"login": "github-actions[bot]"}, "committer": {"login": "web-flow"}}

        def api(self, path, method="GET", body=None, pages=False):
            if path.startswith("issues/comments?"):
                return [self.comments_]
            if path.startswith("issues/comments/"):
                return [self.reactions.get(int(path.split("/")[2]), [])]
            if path.startswith("issues?"):
                return [self.issues]
            if path == "issues" and method == "POST":
                self.posted.append(body)
                self.issues.append({"body": body["body"], "user": {"login": "github-actions[bot]"}})
                return {}
            raise AssertionError(path)
    bot = {"login": "github-actions[bot]"}
    gate_c = {"id": 1, "user": bot, "body": GT.BRAKE_MARK + " merged"}
    other_c = {"id": 2, "user": {"login": "owner-login"}, "body": "a comment of his own"}
    mine = {"user": {"login": "owner-login"}, "created_at": stamp(t)}
    seen = GT.presence_until(p.r.root, b, GH([gate_c], {1: [mine]}), now=NOW)
    stranger = GT.presence_until(p.r.root, b, GH([gate_c], {1: [dict(mine, user={"login": "mallory"})]}), now=NOW)
    not_gate = GT.presence_until(p.r.root, b, GH([other_c], {2: [mine]}), now=NOW)
    check("E77 a reaction of the owner's login to a comment of the gate makes him present for `days` from it; a reaction by "
          "another login, or to a comment that is not the gate's, does not",
          seen == t + 14 * 86400 and stranger is None and not_gate is None, (seen, stranger, not_gate))
    gh = GH()
    first = GT.announce_away(b, gh, NOW - 60, now=NOW)
    again = GT.announce_away(b, gh, NOW - 60, now=NOW)
    still = GT.announce_away(b, GH(), NOW + 60, now=NOW)
    check("E78 when his presence ends the gate says so once, in an issue naming him, with what makes him present again; "
          "never again for the same end, and not while he is present",
          first == "away noticed" and again is None and still is None and len(gh.posted) == 1
          and "@owner-login" in gh.posted[0]["body"] and "reaction" in gh.posted[0]["body"], (first, again, still, gh.posted))

def notice_owner_cases():
    """Observed on #356 (head 78979a5f, 2026-11-13): the gate's notice said it may merge a change from a date, though the
    change also touched owner paths (.github/, .warrant/merge.json), which only the owner merges."""
    def both(s):
        (s.r.root / "AGENTS.md").write_text("rules, amended\n")
        (s.r.root / ".github").mkdir(exist_ok=True)
        (s.r.root / ".github" / "x.yml").write_text("on: push\n")
    def acceptors(s):
        s.r.profile["roles"]["pr/acceptor"] = ["alice", "bob"]
        s.r.write_config()
    p = PR(merge=CONST, before_x=both, before_base=acceptors)
    a = p.assess(checks=green(git(p.r.root, "rev-parse", "HEAD"), completed=NOW - 3600), now=NOW)
    check("E79 a change that also touches an owner path gets no constitutional notice: the gate will not merge it, the "
          "owner does", "OWNER_PATHS" in codes(a) and a.facts.get("constitutional") == ["AGENTS.md"] and "notice" not in a.facts,
          (a.reasons, a.facts.get("notice")))

def codex_356_cases():
    """Codex's findings on #356's last head (e8508e7f), reproduced at master 58e3cc74: dccff737, a brake beyond 300
    first-parent commits disappeared; 7a84e332, the exact-revert check ignored tree modes; cd8d1a0b, an expired presence
    announced nothing."""
    r = Repo(git_init=True)
    tree = git(r.root, "rev-parse", "HEAD^{tree}")
    base0 = git(r.root, "rev-parse", "HEAD")
    other = git(r.root, "commit-tree", tree, "-p", base0, "-m", "feature")
    until = int(time.time()) + 7 * 86400
    merge = git(r.root, "commit-tree", tree, "-p", base0, "-p", other, "-m", f"Merge #7\n\nwarrant-gate brake until {until}: #7 head version {'a' * 64}")
    tip = merge
    for i in range(301):
        tip = git(r.root, "commit-tree", tree, "-p", tip, "-m", f"unrelated {i}")
    with contextlib.redirect_stdout(io.StringIO()):
        rc = GT.main(["--root", str(r.root), "brakes", "--at", tip])
    check("E80 an open brake is found however many first-parent commits follow it: `brakes` reads the whole first-parent "
          "history, so a release and the revert still see it after 301 later commits (Codex dccff737 on #356)",
          rc == 1 and any(k["merge"] == merge for k in GT.brakes(r.root, tip)), (rc, GT.brakes(r.root, tip)))

    q = Repo(git_init=False)
    (q.dot / "merge.json").write_text(json.dumps(PRES))
    (q.root / "AGENTS.md").write_text("rules\n")
    git(q.root, "init", "-q", "-b", "master")
    q.commit("base")
    git(q.root, "checkout", "-q", "-b", "feature")
    (q.root / "AGENTS.md").write_text("weakened\n")
    q.commit("change")
    git(q.root, "checkout", "-q", "master")
    git(q.root, "merge", "-q", "--no-ff", "feature", "-m", f"Merge #7\n\nwarrant-gate brake until {until}: #7 head version {'a' * 64}")
    qm = git(q.root, "rev-parse", "HEAD")
    git(q.root, "checkout", "-q", "-b", f"gate/revert/7-{qm[:12]}")
    (q.root / "AGENTS.md").write_text("rules\n")
    head = q.commit(f"Revert #7\n\nwarrant-gate revert of {qm}")
    pr = {"number": 8, "state": "open", "draft": False, "base": "master", "head": head, "labels": [],
          "branch": f"gate/revert/7-{qm[:12]}", "head_repo": REPO, "author": "github-actions[bot]"}
    control = GT.assess(q.root, qm, pr, green(head))
    blob = git(q.root, "rev-parse", f"{head}:AGENTS.md")
    git(q.root, "update-index", "--cacheinfo", f"120000,{blob},AGENTS.md")
    linked = git(q.root, "commit-tree", git(q.root, "write-tree"), "-p", qm, "-m", f"Revert #7\n\nwarrant-gate revert of {qm}")
    bad = GT.assess(q.root, qm, dict(pr, head=linked), green(linked))
    check("E81 the gate's exact revert compares each path's mode as well as its object: the same blobs with an owner path "
          "turned into a link are no revert (Codex 7a84e332 on #356)",
          control.eligible and not bad.eligible and "REVERT_NOT_EXACT" in codes(bad), (control.reasons, bad.reasons))

    p = PR(merge=PRES)
    b = GT.Base(p.r.root, p.base)
    sign = 1_800_000_000
    b.gate["presence"] = dict(b.gate["presence"], since=sign - 1)
    stamp = time.strftime(GT.STAMP, time.gmtime(sign))

    class GH:
        def __init__(self):
            self.posted = []

        def commit(self, sha):
            return {"author": {"login": "github-actions[bot]"}, "committer": {"login": "web-flow"}}

        def api(self, path, method="GET", body=None, pages=False):
            if path.startswith("issues/comments?"):
                return [[{"id": 1, "user": {"login": "github-actions[bot]"}, "body": GT.BRAKE_MARK}]]
            if path.startswith("issues/comments/1/reactions?"):
                return [[{"user": {"login": "owner-login"}, "created_at": stamp}]]
            if path.startswith("issues?"):
                return [[]]
            if path == "issues" and method == "POST":
                self.posted.append(body)
                return {}
            raise AssertionError(path)
    gh = GH()
    expires = sign + b.gate["presence"]["days"] * 86400
    before = GT.presence_until(p.r.root, b, gh, now=expires - 1)
    after = GT.presence_until(p.r.root, b, gh, now=expires + 1)
    notice = GT.announce_away(b, gh, after, now=expires + 1)
    check("E82 when a sign of presence expires, the deadline is still read, so the change to away is announced (Codex "
          "cd8d1a0b on #356: presence_until dropped the expired sign and the notice never came)",
          before == expires and after == expires and notice == "away noticed" and len(gh.posted) == 1,
          (before, after, notice, gh.posted))

def refresh_cases():
    """#364 (2026-11-13): a pull request of verdicts only conflicts with the base whenever the base gains a record, since
    both append to one file and GitHub applies no merge=union; the claims checker's acceptances run CI for 40 minutes,
    so the base always moves first. The gate merges the base into such a branch itself: the stores' union."""
    r = Repo()
    (r.dot / "merge.json").write_text(json.dumps(MERGE))
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "o", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "o", "serves": []}, lineage=o)
    git(r.root, "init", "-q", "-b", "master")
    r.commit("base")
    git(r.root, "checkout", "-q", "-b", "codex/verdicts/x")
    r.attest("bob", d)
    head = r.commit("bob's verdict")
    head_lines = (r.dot / "records.jsonl").read_bytes()
    git(r.root, "checkout", "-q", "master")
    r.store.write_lines(GT.lines_of((r.dot / "records.jsonl").read_bytes()))
    r.entity("alice", "obligation@1", {"state": "open", "statement": "another", "serves": []})
    base = r.commit("the base moves on")
    base_lines = (r.dot / "records.jsonl").read_bytes()
    facts = {"number": 9, "state": "open", "draft": False, "base": "master", "head": head, "labels": [],
             "branch": "codex/verdicts/x", "head_repo": REPO}
    a = GT.assess(r.root, base, facts, green(head))

    class GH:
        def __init__(self, state, fail=(), branches=(), carry=None, runs=(), dispatch_fails=False, heads=(), tip=None):
            self.state, self.calls, self.fail, self.branches = state, [], set(fail), set(branches)
            self.carry, self.runs, self.dispatch_fails = carry, list(runs), dispatch_fails
            self.heads, self.tip = list(heads), tip            # the source's head at each read; its branch's tip

        def api(self, path, method="GET", body=None, pages=False):
            self.calls.append((path, method, body))
            if (path, method) in self.fail:
                raise GT.Refused(f"gh api {method} {path}: HTTP 502", "GITHUB")
            if path == "git/ref/heads/codex/verdicts/x":
                return {"object": {"sha": self.tip or head}}
            if path.startswith("git/ref/heads/"):
                if path[len("git/ref/heads/"):] not in self.branches:
                    raise GT.Refused(f"gh api GET {path}: gh: Not Found (HTTP 404)", "GITHUB")
                return {"object": {"sha": "e" * 40}}
            if path.startswith("git/commits/") and method == "GET":      # what the branch holds: given, else the carry made
                return self.carry or {"parents": [{"sha": head}, {"sha": base}], "tree": {"sha": "e" * 40}}
            if path.startswith("actions/runs?"):
                return {"workflow_runs": [{"path": w} for w in self.runs]}
            if path == "pulls" and method == "POST":
                return {"number": 10}
            if path.startswith("pulls/"):
                return {"mergeable_state": self.state, "head": {"sha": self.heads.pop(0) if self.heads else head}}
            return {"sha": "e" * 40}

        def dispatch(self, w, br):
            self.calls.append(("dispatch", w, br))
            if self.dispatch_fails:
                raise GT.Refused(f"dispatch {w} on {br}: HTTP 502", "GITHUB")

        def comment(self, n, body):
            self.calls.append(("comment", n, body))
    b = GT.Base(r.root, base)
    dirty, clean = GH("dirty"), GH("clean")
    out = GT.refresh_verdicts(r.root, b, dirty, [a])
    GT.refresh_verdicts(r.root, b, clean, [a])
    late = GH("behind")
    GT.refresh_verdicts(r.root, b, late, [a])
    made = [[c[0] for c in x.calls if c[1] == "POST"] for x in (dirty, late, clean)]
    check("NX2 verdicts whose branch lacks the base's last commits, where the repository's rules ask for them, are carried as ones in conflict are "
          "(interdict-mesh#206 stood refused run after run)", made[0] == made[1] != [] == made[2], made)
    sent = next((c[2] for c in dirty.calls if c[0] == "git/blobs"), {})
    union = base64.b64decode(sent.get("content", "")) if sent else b""
    want = b"".join(sorted(set(GT.lines_of(base_lines) + GT.lines_of(head_lines)), key=_line_id))
    commit = next((c[2] for c in dirty.calls if c[0] == "git/commits"), {})
    plain = PR(accept=False)
    other = GT.refresh_verdicts(plain.r.root, GT.Base(plain.r.root, plain.base), GH("dirty"), [plain.assess()])
    fresh = f"codex/verdicts/{base[:12]}-from-9"
    made = [c for c in dirty.calls if c[0] == "git/refs" and c[1] == "POST"]
    opened = [c for c in dirty.calls if c[0] == "pulls" and c[1] == "POST"]
    check("E84 a pull request of verdicts only that conflicts with the base is carried by a new one: the base merged into "
          "its head by the gate (records the union of both stores in canonical order, parents the head and the base) on "
          "a new branch under the same prefix, opened as a pull request with CI started on it, the old one closed with a "
          "comment naming the new one and its branch deleted; a mergeable one, or one not verdicts only, is left alone "
          "(#364)",
          a.facts.get("verdicts") and [n for n, _ in out] == [9] and union == want and commit.get("parents") == [head, base]
          and made and made[0][2] == {"ref": f"refs/heads/{fresh}", "sha": "e" * 40}
          and opened and opened[0][2]["head"] == fresh and opened[0][2]["base"] == "master"
          and ("dispatch", ".github/workflows/ci.yml", fresh) in dirty.calls
          and any(c[0] == "comment" and c[1] == 9 and "#10" in c[2] for c in dirty.calls)
          and ("pulls/9", "PATCH", {"state": "closed"}) in dirty.calls
          and not any(c[1] == "DELETE" for c in dirty.calls)
          and [c[0] for c in clean.calls] == ["pulls/9"] and other == [],
          (out, a.reasons, len(union), len(want), commit.get("parents"), [c[:2] for c in dirty.calls],
           [c[0] for c in clean.calls], other))
    check("E89 ... and the old pull request's branch is never moved: GitHub holds a pull_request run of the workflow "
          "token's update for approval (#379, #382), where a pull request it opens starts none",
          not any(c[1] == "PATCH" and c[0].startswith("git/refs/") for c in dirty.calls), [c[:2] for c in dirty.calls])
    # E90: a run that failed part way is resumed, each step made once
    broke = GH("dirty", fail={("pulls/9", "PATCH")})
    first = GT.refresh_verdicts(r.root, b, broke, [a])
    opened_pr = types.SimpleNamespace(pr={"number": 10, "branch": fresh, "head_repo": REPO, "head": "e" * 40}, facts={}, shared=[])
    again = GH("dirty")
    second = GT.refresh_verdicts(r.root, b, again, [a, opened_pr])
    orphan = GH("dirty", branches={fresh})
    third = GT.refresh_verdicts(r.root, b, orphan, [a])
    posts = lambda g, p: [c for c in g.calls if c[0] == p and c[1] == "POST"]
    check("E90 a refresh that failed part way is resumed with each step made once: the new pull request open, the next "
          "run only closes the old one (no second branch or pull request, no FAILED); the branch made with no pull "
          "request, it opens one from it (the analysis session on #383)",
          "FAILED" in first[0][1] and posts(broke, "git/refs") and posts(broke, "pulls")
          and second == [(9, f"carried by #10 from {fresh} (resumed); codex/verdicts/x kept")] and not posts(again, "git/refs")
          and not posts(again, "pulls") and not posts(again, "git/commits")
          and ("pulls/9", "PATCH", {"state": "closed"}) in again.calls
          and not posts(orphan, "git/refs") and posts(orphan, "pulls") and ("pulls/9", "PATCH", {"state": "closed"}) in orphan.calls,
          (first, second, third, [c[:2] for c in again.calls], [c[:2] for c in orphan.calls]))
    # E91 (Codex on #383 head version 5be30830): nothing is retired on a name, and never before CI started on the carry
    closed = lambda g: ("pulls/9", "PATCH", {"state": "closed"}) in g.calls
    deleted = lambda g: any(c[0] == "git/refs/heads/codex/verdicts/x" and c[1] == "DELETE" for c in g.calls)
    alien = GH("dirty", carry={"parents": [{"sha": "d" * 40}, {"sha": base}], "tree": {"sha": "e" * 40}})
    got_alien = GT.refresh_verdicts(r.root, b, alien, [a, opened_pr])
    hollow = GH("dirty", branches={fresh}, carry={"parents": [{"sha": head}, {"sha": base}], "tree": {"sha": "f" * 40}})
    got_hollow = GT.refresh_verdicts(r.root, b, hollow, [a])
    nodispatch = GH("dirty", dispatch_fails=True)
    first_d = GT.refresh_verdicts(r.root, b, nodispatch, [a])
    rerun = GH("dirty")
    second_d = GT.refresh_verdicts(r.root, b, rerun, [a, opened_pr])
    ran = GH("dirty", runs=[".github/workflows/ci.yml"])
    GT.refresh_verdicts(r.root, b, ran, [a, opened_pr])
    check("E91 a resumed carry is bound to its source before anything is retired: an open pull request or a branch of the "
          "carry's name whose commit is not the head and the base merged (other parents, or another tree than the "
          "stores' union) leaves the old pull request open and its branch kept; and the old one is closed only once CI "
          "has started on the carry, dispatched again when its dispatch failed (Codex on #383)",
          "FAILED" in got_alien[0][1] and not closed(alien) and not deleted(alien) and not any(c[0] == "comment" for c in alien.calls)
          and "FAILED" in got_hollow[0][1] and not closed(hollow) and not deleted(hollow) and not posts(hollow, "pulls")
          and "FAILED" in first_d[0][1] and not closed(nodispatch)
          and ("dispatch", ".github/workflows/ci.yml", fresh) in rerun.calls and closed(rerun) and "FAILED" not in second_d[0][1]
          and not any(c[0] == "dispatch" for c in ran.calls) and closed(ran),
          (got_alien, got_hollow, first_d, second_d, [c[:2] for c in rerun.calls]))
    # E92 (Codex on #383 at f1da8d88): a source that moves after the survey keeps what the carry did not take
    moved = "c" * 40
    before = GH("dirty", heads=[moved])
    got_before = GT.refresh_verdicts(r.root, b, before, [a])
    during = GH("dirty", heads=[head, moved])
    got_during = GT.refresh_verdicts(r.root, b, during, [a])
    after = GH("dirty", tip=moved)
    got_after = GT.refresh_verdicts(r.root, b, after, [a])
    check("E92 the carry is of the head assessed: a source whose head moved since is not carried (nothing made, the next "
          "run reads it), one that moves while it is carried is left open, and its branch is never deleted: GitHub "
          "deletes a ref with no expected head, so a verdict pushed between a read and the delete would go with it "
          "(Codex on #383 at f1da8d88 and on #388 at e42e6695)",
          "not carried" in got_before[0][1] and not posts(before, "git/refs") and not closed(before) and not deleted(before)
          and "FAILED" in got_during[0][1] and not closed(during) and not deleted(during)
          and closed(after) and not deleted(after) and "kept" in got_after[0][1] and "FAILED" not in got_after[0][1],
          (got_before, got_during, got_after))
    class Quiet:
        tip = staticmethod(lambda _b: base)
        pulls = staticmethod(lambda _b: [])
    told = io.StringIO()
    with (mock.patch.multiple(GT, presence_until=lambda *_: None, announce_away=lambda *_: None, enforce_brakes=lambda *_: [],
                              refresh_verdicts=lambda *_: [(9, "refresh FAILED: not permitted\n::error::x")]), contextlib.redirect_stdout(told)):
        GT.cmd_gate(r.root, base, merge=True, gh=Quiet)
    check("NX3 what the gate did or failed to do beside a merge is in its log, on one line, not in the summary alone (myc#79: a carry failed run "
          "after run unseen)", told.getvalue().splitlines() == ["NOTICE #9: refresh FAILED: not permitted ::error::x"], told.getvalue())
    # E93: a run GitHub holds for approval at a verdicts-only head is approved by the gate, and no other
    class Held:
        def __init__(self, live=None, state="open"):
            self.calls, self.live, self.state = [], live, state

        def api(self, path, method="GET", body=None, pages=False):
            self.calls.append((path, method))
            if path.startswith("pulls/"):
                return {"state": self.state, "head": {"sha": self.live or head}}
            if path.startswith("actions/runs?"):
                return {"workflow_runs": [
                    {"id": 41, "path": ".github/workflows/ci.yml", "conclusion": "action_required", "head_sha": head},
                    {"id": 42, "path": ".github/workflows/other.yml", "conclusion": "action_required", "head_sha": head},
                    {"id": 43, "path": ".github/workflows/ci.yml", "conclusion": "success", "head_sha": head}]}
            return {}
    approve = lambda g: [c[0] for c in g.calls if c[1] == "POST"]
    approve_held = getattr(GT, "approve_held", lambda *_: [])           # absent before #389's fix: nothing approved
    held = Held()
    got = approve_held(b, held, [a])
    moved_h, closed_h, plain_h, other_h = Held(live="c" * 40), Held(state="closed"), Held(), Held()
    approve_held(b, moved_h, [a])
    approve_held(b, closed_h, [a])
    approve_held(GT.Base(plain.r.root, plain.base), plain_h, [plain.assess()])
    refused = types.SimpleNamespace(pr=a.pr, facts=a.facts, shared=a.shared, reasons=[("OWNER_VETO", "x")])
    approve_held(b, other_h, [refused])
    code_h = Held()                                                     # code changes, accepted, waiting for its checks only
    approve_held(b, code_h, [types.SimpleNamespace(pr=a.pr, facts={}, shared=[], reasons=[("CHECK_MISSING", "x")])])
    check("E93 the gate approves the run GitHub holds for approval (action_required) at the head of a pull request it "
          "assessed as verdicts only, of a required workflow only, and none for a head that moved, a closed pull "
          "request, one that is not verdicts only (code waiting for its checks alone included), or one refused for more than its "
          "checks (#389: held when opened)",
          approve(held) == ["actions/runs/41/approve"] and got and "41" in got[0][1]
          and approve(moved_h) == approve(closed_h) == approve(plain_h) == approve(other_h) == approve(code_h) == [],
          (got, held.calls, moved_h.calls, plain_h.calls, other_h.calls))
    # E110 (minds#175, 2026-12-17): verdicts filed before the base recorded its rules, or their next version, are refused
    # for good (nothing but a merge of the base brings the records), while GitHub has no conflict to show
    doc = lambda: dict(json.loads((r.dot / "v3.json").read_text()), state="in force")
    got, why = {}, {}
    for case in ("first", "next"):
        r = Repo()
        (r.dot / "merge.json").write_text(json.dumps(MERGE))
        o = r.entity("alice", "obligation@1", {"state": "open", "statement": "o", "serves": []})
        d = r.entity("alice", "obligation@1", {"state": "done", "statement": "o", "serves": []}, lineage=o)
        r.put("alice", "schema", GT.RULES_SCHEMA)
        g = r.put("alice", "entity", doc(), GT.RULES) if case == "next" else None
        git(r.root, "init", "-q", "-b", "master")
        r.commit("base")
        git(r.root, "checkout", "-q", "-b", "codex/verdicts/x")
        r.attest("bob", d)
        head = r.commit("bob's verdict")
        git(r.root, "checkout", "-q", "master")
        r.store.write_lines(GT.lines_of((r.dot / "records.jsonl").read_bytes()))
        if g:
            r.profile["roles"]["replayer"] = sorted(set(r.profile["roles"]["replayer"]) | {"eve"})
            r.write_config()
        r.put("bob", "entity", doc(), GT.RULES, lineage=g)
        base = r.commit("the base records its rules")
        a = GT.assess(r.root, base, dict(facts, head=head), green(head))
        why[case] = sorted(c for c in codes(a) if c.startswith("RULES_"))
        got[case] = GT.refresh_verdicts(r.root, GT.Base(r.root, base), GH("clean"), [a])
    git(r.root, "checkout", "-q", "codex/verdicts/x")
    r.store.write_lines(GT.lines_of((r.dot / "records.jsonl").read_bytes()))
    git(r.root, "merge", "-q", "-s", "ours", "-m", "holds the base", "master")
    head = git(r.root, "rev-parse", "HEAD")
    a.pr = dict(a.pr, head=head)                            # refused all the same: another carry would bring nothing
    held = GT.refresh_verdicts(r.root, GT.Base(r.root, base), GH("clean"), [a])
    check("E110 a pull request of verdicts only whose head is behind the base's rules record is carried as a conflicting one is, at the "
          "first version and at a later one; one that holds the base already is not, whatever refuses it",
          why == {"first": ["RULES_UNRECORDED"], "next": ["RULES_CHAIN"]}
          and all(len(x) == 1 and x[0][0] == 9 and x[0][1].startswith("carried by #10") for x in got.values()) and held == [],
          (why, got, held))

def take_back_cases():
    """The owner's brake on a merge whose files moved on (8a62f53cfb3b: on 2026-11-17 none of the 18 merges with an open
    brake could be reverted, since nearly every merge touches CHANGELOG.md or a test file again within hours)."""
    L = lambda *x: "".join(f"{i}\n" for i in x).encode()  # noqa: E731
    t = GT.take_back
    rows = {"a later line before it": (t(L(1, 9), L(1, "m", 9), L(1, "late", "m", 9)), None),
            "a later line after it": (t(L(1, 9), L(1, "m", 9), L(1, "m", "late", 9)), None),
            "a later line one line off": (t(L(1, 9), L(1, "m", 9), L("late", 1, "m", 9, "late")), L("late", 1, 9, "late")),
            "undone, and the same line written elsewhere": (t(L("[A]", "[B]"), L("[A]", "on", "[B]"), L("[A]", "[B]", "on")), None),
            "the same, between lines that look alike": (t(L("[A]", "", "", "[B]", "", ""), L("[A]", "", "on", "", "[B]", "", ""),
                                                          L("[A]", "", "", "[B]", "", "on", "")), None),
            "undone, and a later section has the line": (t(L("[A]", "[B]"), L("[A]", "on", "[B]"), L("[A]", "[C]", "on", "[B]")), None),
            "at the top": (t(L(1, 2), L("m", 1, 2), L("m", 1, 2, 3)), L(1, 2, 3)),
            "at the end": (t(L(1, 2), L(1, 2, "m"), L(0, 1, 2, "m")), L(0, 1, 2)),
            "far from it": (t(L(1, 2, 3), L(1, "m", 3), L(0, 1, "m", 3, 4)), L(0, 1, 2, 3, 4)),
            "a removed line goes back": (t(L(1, 2, 3), L(1, 3), L(0, 1, 3)), L(0, 1, 2, 3)),
            "two runs": (t(L(1, 2, 3, 4), L("a", 1, 2, 3, "b", 4), L("a", 1, 2, "new", 3, "b", 4)), L(1, 2, "new", 3, 4)),
            "a file it wrote whole": (t(b"", L(1, 2), L(1, 2)), b""),
            "its own line changed": (t(L(1, 9), L(1, "m", 9), L(1, "n", 9)), None),
            "its run split": (t(L(1), L(1, "m", "k"), L(1, "m", "late", "k")), None),
            "half its run changed": (t(L(1, 9), L(1, "m", "k", 9), L(1, "m", "late", 9)), None),
            "it removed the first line": (t(L(1, 2), L(2), L(2, 3)), L(1, 2, 3)),
            "it removed the last line": (t(L(1, 2), L(1), L(0, 1)), L(0, 1, 2)),
            "a line added where it removed one": (t(L(1, 2, 3), L(1, 3), L(1, "late", 3)), None),
            "already taken back": (t(L(1, 9), L(1, "m", 9), L(1, 9, 10)), None),
            "no newline at the end": (t(b"1\n2", L(1, 3), L(0, 1, 3)), None),
            "binary": (t(b"\0\n", b"\0\n1\n", b"\0\n1\n2\n"), None),
            "too long to compare": (t(b"", b"x\n" * 20_001, b"x\n" * 20_001), None)}
    bad = {k: v for k, v in rows.items() if v[0] != v[1]}
    check("TB1 a merge's change is taken out of a file that moved on: its own lines go, every later line stays; when a "
          "later change touches the same lines or the ones beside them, when the same text stands elsewhere only, or the file is "
          "no text of whole lines, nothing is made",
          not bad, bad)

    r = Repo(git_init=False)
    (r.dot / "merge.json").write_text(json.dumps(PRES))
    put = lambda n, x: (r.root / n).write_bytes(x)  # noqa: E731
    put("AGENTS.md", L("rules"))
    put("CHANGELOG.md", L("# log", "- first", "- old"))
    git(r.root, "init", "-q", "-b", "master")
    start = r.commit("base")
    git(r.root, "checkout", "-q", "-b", "feature")
    put("AGENTS.md", L("rules, weakened"))
    put("CHANGELOG.md", L("# log", "- weakened", "- first", "- old"))
    v = r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 7, "title": "t"})
    r.commit("the change")
    git(r.root, "checkout", "-q", "master")
    git(r.root, "merge", "-q", "--no-ff", "feature", "-m", f"Merge pull request #7\n\nwarrant-gate brake until {NOW + 3600}: #7 head version {v}")
    merge = git(r.root, "rev-parse", "HEAD")

    def later(*entries):
        put("CHANGELOG.md", L("# log", "- weakened", "- first", "- old", *entries))
        return r.commit(f"later: {entries[0]}")
    base = later("- second")
    branch = f"gate/revert/7-{merge[:12]}"

    class GH:
        def __init__(self):
            self.calls = []

        def pull(self, n):
            return {"labels": ["hold"]}

        def dispatch(self, w, br):
            self.calls.append(("dispatch", br))

        def api(self, path, method="GET", body=None, pages=False):
            self.calls.append((path, body))
            if path == "git/blobs":
                return {"sha": "b" * 40}
            return {"sha": "d" * 40}

    def revert(at, log, agents="rules", also=None):
        """The gate's revert as a commit on `at`, and its assessment against the base's tip."""
        git(r.root, "checkout", "-q", "-B", branch, at)
        put("AGENTS.md", L(agents))
        put("CHANGELOG.md", log)
        if also:
            put(also, L("more"))
        r.commit(f"Revert #7\n\nwarrant-gate revert of {merge}")
        head = git(r.root, "rev-parse", "HEAD")
        git(r.root, "checkout", "-q", "master")
        pr = {"number": 8, "state": "open", "draft": False, "base": "master", "head": head, "labels": [], "branch": branch,
              "head_repo": REPO, "author": "github-actions[bot]"}
        return pr, GT.assess(r.root, git(r.root, "rev-parse", "HEAD"), pr, green(head))
    gh = GH()
    out = GT.enforce_brakes(r.root, GT.Base(r.root, base), gh, [], now=NOW)
    tree = {e["path"]: e for e in next((c[1]["tree"] for c in gh.calls if c[0] == "git/trees"), [])}
    log = L("# log", "- first", "- old", "- second")
    sent = [base64.b64decode(c[1]["content"]) for c in gh.calls if c[0] == "git/blobs"]
    made = git(r.root, "rev-parse", f"{start}:AGENTS.md")
    check("TB2 a vetoed merge whose changelog moved on is reverted: the pull request's tree takes the merge's entry out and "
          "keeps the later one, its other file goes back as it was",
          len(out) == 1 and out[0][1].startswith("revert of #7 opened") and sent == [log] and set(tree) == {"AGENTS.md", "CHANGELOG.md"}
          and tree["AGENTS.md"]["sha"] == made and tree["CHANGELOG.md"].get("sha") == "b" * 40 and not any("bytes" in e for e in tree.values()), (out, sent, tree))
    good = revert(base, log)[1]
    lost = revert(base, L("# log", "- first", "- old"))[1]
    kept = revert(base, L("# log", "- weakened", "- first", "- old", "- second"))[1]
    wider = revert(base, log, also="code.py")[1]
    before = revert(start, L("# log", "- first", "- old"), also="code.py")[1]
    check("TB3 the gate merges that revert only byte for byte as it makes it itself on the revert's parent: not one that "
          "loses the later entry, keeps the merge's, changes another file, or stands before the merge it names",
          good.eligible and good.facts.get("revert") == merge
          and all(not x.eligible and "REVERT_NOT_EXACT" in codes(x) for x in (lost, kept, wider, before)),
          [(x.eligible, x.reasons) for x in (good, lost, kept, wider, before)])
    old, _ = revert(base, log)
    tip = later("- second", "- third")
    stale = GT.assess(r.root, tip, old, green(old["head"]))
    again, strange = GH(), GH()
    redo = GT.enforce_brakes(r.root, GT.Base(r.root, tip), again, [stale], now=NOW)
    other = GT.Assessment(dict(old, author="mallory"), tip)
    GT.enforce_brakes(r.root, GT.Base(r.root, tip), strange, [other], now=NOW)
    check("TB4 the base changes one of its files while the revert waits: it is refused and the next run makes it again on the "
          "same pull request, the new commit on its branch and CI started; somebody else's pull request from that branch is not it",
          not stale.eligible and not stale.facts.get("revert") and "CHANGELOG.md" in str(stale.reasons) and redo[0][1].startswith("revert of #7 made again")
          and not any(c[0] == "pulls" for c in again.calls) and ("dispatch", branch) in again.calls
          and any(c[0] == "pulls" for c in strange.calls), (stale.reasons, redo, again.calls))
    put("CHANGELOG.md", L("# log", "- weakened, reworded", "- first"))
    clash = r.commit("the same line again")
    none_ = GH()
    said = GT.enforce_brakes(r.root, GT.Base(r.root, clash), none_, [], now=NOW)
    put("CHANGELOG.md", L("# log", "- first", "- weakened", "- old"))
    elsewhere = r.commit("the entry taken back, and the same text as another entry")
    put_elsewhere = GT.enforce_brakes(r.root, GT.Base(r.root, elsewhere), none_, [], now=NOW)
    check("TB6 the merge's entry was already taken back and a later change has the same text in another place: no revert takes "
          "that one out, the outcome names the file (Codex cd17b351)",
          "NOT made" in put_elsewhere[0][1] and "CHANGELOG.md" in put_elsewhere[0][1] and not none_.calls, (put_elsewhere, none_.calls))
    check("TB5 when a later change touches the merge's own lines, no revert is made in part, and the outcome names the file",
          "NOT made" in said[0][1] and "CHANGELOG.md" in said[0][1] and "AGENTS.md" not in said[0][1] and not none_.calls, (said, none_.calls))


def revert_pending_cases():
    """Codex 8caa1ce8 (on the #350 review closure, reproduced at 58e3cc74 and 3a0e18f8): enforce_brakes counted any open
    pull request on a branch gate/revert/<pr>-* as the pending revert, a fork's refused one by anyone included, so a
    stranger's branch gate/revert/7-blocker kept the owner's vetoed #7 from being reverted."""
    r = Repo(git_init=False)
    (r.dot / "merge.json").write_text(json.dumps(PRES))
    (r.root / "AGENTS.md").write_text("rules\n")
    git(r.root, "init", "-q", "-b", "master")
    r.commit("base")
    git(r.root, "checkout", "-q", "-b", "feature")
    (r.root / "AGENTS.md").write_text("rules, weakened\n")
    v = r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 7, "title": "t"})
    r.commit("the change")
    git(r.root, "checkout", "-q", "master")
    until = NOW + 3600
    git(r.root, "merge", "-q", "--no-ff", "feature", "-m", f"Merge pull request #7\n\nwarrant-gate brake until {until}: #7 head version {v}")
    base = git(r.root, "rev-parse", "HEAD")
    b = GT.Base(r.root, base)

    class GH:
        def __init__(self):
            self.calls = []

        def pull(self, n):
            return {"labels": ["hold"]}

        def dispatch(self, w, br):
            self.calls.append(("dispatch", w, br))

        def api(self, path, method="GET", body=None, pages=False):
            self.calls.append((path, method))
            return {"sha": "d" * 40}

    def pending(branch, author, repo, facts=None):
        x = GT.Assessment({"number": 9, "branch": branch, "author": author, "head_repo": repo}, base)
        x.facts.update(facts or {})
        return x
    blocker = pending("gate/revert/7-blocker", "mallory", "mallory/warrant")
    gh = GH()
    out = GT.enforce_brakes(r.root, b, gh, [blocker], now=NOW)
    real = pending(f"gate/revert/7-{base[:12]}", "github-actions[bot]", REPO, {"revert": base})
    quiet = GH()
    held = GT.enforce_brakes(r.root, b, quiet, [real], now=NOW)
    check("E83 a revert counts as pending only when the gate assessed an open pull request as the exact revert of that "
          "merge: a fork's branch named gate/revert/7-blocker does not hold back the revert of the vetoed #7, the gate's own "
          "pending revert does (Codex 8caa1ce8)",
          [n for n, _ in out] == [7] and out[0][1].startswith("revert of #7 opened") and held == [] and not quiet.calls,
          (out, held, quiet.calls))

AFTER_ = dict(MERGE, after_merge=[{"workflow": ".github/workflows/pages.yml", "paths": ["site/"]},
                                  {"workflow": ".github/workflows/claims-replay.yml"}])


def rules_revert_cases():
    """The owner's brake on a change of the rules (Codex 5abc6a7a): the gate's exact revert of a merge that brought a
    rules@1 version takes the file back while the store keeps the version, so the gate reads that version void: the
    revert raises no rules reason, and after it a pull request that leaves the rules alone raises none either."""
    r = Repo(git_init=False)
    (r.dot / "merge.json").write_text(json.dumps(PRES))
    r.put("alice", "schema", GT.RULES_SCHEMA)
    g = r.put("alice", "entity", dict(json.loads((r.dot / "v3.json").read_text()), state="in force"), GT.RULES)
    git(r.root, "init", "-q", "-b", "master")
    r.commit("base, its rules recorded")
    git(r.root, "checkout", "-q", "-b", "feature")
    r.profile["roles"]["replayer"] = sorted(set(r.profile["roles"]["replayer"]) | {"eve"})
    r.write_config()
    n1 = r.put("bob", "entity", dict(json.loads((r.dot / "v3.json").read_text()), state="in force"), GT.RULES, lineage=g)
    v = r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 7, "title": "t"})
    r.commit("the rules change and its version")
    git(r.root, "checkout", "-q", "master")
    git(r.root, "merge", "-q", "--no-ff", "feature", "-m", f"Merge pull request #7\n\nwarrant-gate brake until {NOW + 3600}: #7 head version {v}")
    merge = git(r.root, "rev-parse", "HEAD")
    git(r.root, "checkout", "-q", "-b", f"gate/revert/7-{merge[:12]}")
    git(r.root, "checkout", f"{merge}^1", "--", ".warrant/v3.json")
    r.commit(f"Revert #7\n\nwarrant-gate revert of {merge}")
    rh = git(r.root, "rev-parse", "HEAD")
    pr = {"number": 8, "state": "open", "draft": False, "base": "master", "head": rh, "labels": [],
          "branch": f"gate/revert/7-{merge[:12]}", "head_repo": REPO, "author": "github-actions[bot]"}
    a = GT.assess(r.root, merge, pr, green(rh))
    rules = {c for c in codes(a) if c.startswith("RULES_")}
    git(r.root, "checkout", "-q", "master")
    git(r.root, "merge", "-q", "--no-ff", f"gate/revert/7-{merge[:12]}", "-m", f"merge-on-acceptance: revert of #7\n\nwarrant-gate revert of {merge}")
    after = git(r.root, "rev-parse", "HEAD")
    git(r.root, "checkout", "-q", "-b", "later")
    (r.root / "notes.md").write_text("a change that leaves the rules alone\n")
    r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 9, "title": "later"})
    lh = r.commit("a later change")
    later = GT.assess(r.root, after, {"number": 9, "state": "open", "draft": False, "base": "master", "head": lh, "labels": [],
                                      "branch": "later", "head_repo": REPO, "author": "alice"}, green(lh))
    lrules = {c for c in codes(later) if c.startswith("RULES_")}
    git(r.root, "checkout", "-q", "-b", "next-rules", after)
    r.profile["roles"]["replayer"] = sorted(set(r.profile["roles"]["replayer"]) | {"frank"})
    r.write_config()
    r.put("bob", "entity", dict(json.loads((r.dot / "v3.json").read_text()), state="in force"), GT.RULES, lineage=n1)
    r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 10, "title": "next rules"})
    nh = r.commit("a legitimate rules change after the revert, continuing the lineage's tip")
    nxt = GT.assess(r.root, after, {"number": 10, "state": "open", "draft": False, "base": "master", "head": nh, "labels": [],
                                    "branch": "next-rules", "head_repo": REPO, "author": "alice"}, green(nh))
    nrules = {c for c in codes(nxt) if c.startswith("RULES_")}
    check("RC13 after the revert a legitimate rules change, its version continuing the lineage's tip (the void one), "
          "raises no rules reason: it succeeds, past the void version, the version in force (Codex 00865508)",
          nrules == set(), (sorted(nrules), nxt.reasons))
    check("RC33 a base the gate reverted a rules change on is read by the version its file went back to, not refused as one "
          "changed past the gate (BASE_RULES)", "BASE_RULES" not in codes(later) | codes(nxt), (later.reasons, nxt.reasons))
    git(r.root, "checkout", "-q", "-f", after)
    from warrant import roadmap as RM
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        due = RM.main(RM.run, ["--root", str(r.root), "due", "--actor", "bob", "--json"])
    check("RC34 `warrant roadmap due` reads it so too, and answers", due == 0, said.getvalue()[-300:])
    check("RC12 the gate's exact revert of a merge that brought a rules@1 version raises no rules reason (the version is "
          "void in the gate's reading, the one it succeeded in force again), and a later pull request that leaves the "
          "rules alone raises none either", rules == set() and lrules == set() and a.facts.get("revert") == merge,
          (sorted(rules), sorted(lrules), a.reasons, later.reasons))


def rules_revert_merge_cases():
    """The gate's own merge of a rules revert (merge_one's message, not one written by hand as RC12's is) is read by
    reverted() and reverted_rules() on the first parents: the marker is on the merge commit (Codex c881cf2a, F1)."""
    r = Repo(git_init=False)
    (r.dot / "merge.json").write_text(json.dumps(PRES))
    r.put("alice", "schema", GT.RULES_SCHEMA)
    g = r.put("alice", "entity", dict(json.loads((r.dot / "v3.json").read_text()), state="in force"), GT.RULES)
    git(r.root, "init", "-q", "-b", "master")
    r.commit("base, rules recorded")
    git(r.root, "checkout", "-q", "-b", "feature")
    r.profile["roles"]["replayer"] = sorted(set(r.profile["roles"]["replayer"]) | {"eve"})
    r.write_config()
    n1 = r.put("bob", "entity", dict(json.loads((r.dot / "v3.json").read_text()), state="in force"), GT.RULES, lineage=g)
    v = r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 7, "title": "t"})
    r.commit("the rules change and its version")
    git(r.root, "checkout", "-q", "master")
    git(r.root, "merge", "-q", "--no-ff", "feature", "-m", f"Merge pull request #7\n\nwarrant-gate brake until {NOW + 3600}: #7 head version {v}")
    merge = git(r.root, "rev-parse", "HEAD")
    branch = f"gate/revert/7-{merge[:12]}"
    git(r.root, "checkout", "-q", "-b", branch)
    git(r.root, "checkout", f"{merge}^1", "--", ".warrant/v3.json")
    r.commit(f"Revert #7\n\nwarrant-gate revert of {merge}")
    rh = git(r.root, "rev-parse", "HEAD")
    pr = {"number": 8, "state": "open", "draft": False, "base": "master", "head": rh, "labels": [], "branch": branch,
          "head_repo": REPO, "author": "github-actions[bot]"}
    b = GT.Base(r.root, merge)
    a = GT.assess(r.root, b, pr, green(rh))

    class Hub:                                      # merges as GitHub does: --no-ff, with the title and message given
        sha = None

        def pull(self, n):
            return pr

        def tip(self, name):
            return merge

        def merge(self, n, head, title, message):
            git(r.root, "checkout", "-q", "master")
            git(r.root, "merge", "-q", "--no-ff", head, "-m", title + "\n\n" + message)
            self.sha = git(r.root, "rev-parse", "HEAD")
            return {"merged": True, "sha": self.sha}

        def parents(self, sha):
            return GT._commit(r.root, sha)[0]

        def dispatch(self, workflow, branch):
            pass

    gh = Hub()
    result = GT.merge_one(b, a, gh)
    git(r.root, "checkout", "-q", "-b", "later")
    (r.root / "notes.md").write_text("ordinary later change\n")
    x = r.commit("ordinary later change")
    v9 = r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 9, "title": "later"})
    h9 = r.entity("alice", "pr-head@1", {"state": "head", "commit": x, "tree": git(r.root, "rev-parse", f"{x}^{{tree}}")}, lineage=v9)
    r.attest("bob", h9)
    lh = r.commit("later accepted head")
    later = GT.assess(r.root, gh.sha, {"number": 9, "state": "open", "draft": False, "base": "master", "head": lh, "labels": [],
                                       "branch": "later", "head_repo": REPO, "author": "alice"}, green(lh))
    check("RC14 the gate's own merge of a rules revert (merge_one's message) is seen as a revert on the first parents: the "
          "reverted rules version is void and a later accepted pull request raises no rules reason (Codex c881cf2a)",
          a.eligible and result.get("merged") and result.get("sources") == {} and GT.reverted(r.root, gh.sha, merge)
          and n1 in GT.reverted_rules(r.root, gh.sha) and later.eligible, (a.reasons, result, later.reasons))


def braked_world(until, roles=None):
    """(repo, head version) of a base whose last merge, #7, weakened AGENTS.md under a brake until `until`."""
    r = Repo(git_init=False, roles=roles)
    (r.dot / "merge.json").write_text(json.dumps(PRES))
    (r.root / "AGENTS.md").write_text("original rules\n")
    git(r.root, "init", "-q", "-b", "master")
    r.commit("base")
    git(r.root, "checkout", "-q", "-b", "feature")
    (r.root / "AGENTS.md").write_text("weakened rules\n")
    v = r.entity("alice", "pr-head@1", {"state": "open", "repository": "s0fractal/warrant", "pr": 7, "title": "rules"})
    r.commit("rules change")
    git(r.root, "checkout", "-q", "master")
    git(r.root, "merge", "-q", "--no-ff", "feature", "-m", f"Merge pull request #7\n\nwarrant-gate brake until {until}: #7 head version {v}")
    return r, v


def ended_brake_cases():
    """A veto already in the base before the brake ended is enforced by a later run (a failed revert retried); one that
    reached the base only after the end is not (Codex af30dd9b)."""
    global PRES

    def world(late, at=None):
        until = 1793062800        # an hour after world.git's commit time, 2026-10-27T00:00:00Z
        r, v = braked_world(until, dict(ROLES, challenger=["dave"]))
        r.put("dave", "challenge", {"target": v, "statement": "Veto the changed rules"}, refs=[v], **({} if at is None else {"at": until + at}))
        git(r.root, "add", "-A")
        when = f"@{until + (60 if late else -60)} +0000"   # the forge's time of the commit that brought the veto
        subprocess.run(["git", "-C", str(r.root), "commit", "-q", "-m", "the owner's veto"], check=True, capture_output=True,
                       env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                                GIT_COMMITTER_EMAIL="t@t", GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when))
        return r, GT.Base(r.root, git(r.root, "rev-parse", "HEAD")), until

    class Hub:
        def __init__(self):
            self.calls = []

        def pull(self, n):
            return {"labels": []}

        def api(self, path, method="GET", body=None, pages=False):
            self.calls.append((path, method))
            return [] if pages else {"sha": "d" * 40}

        def dispatch(self, workflow, branch):
            self.calls.append(("dispatch", workflow, branch))

    r, b, until = world(late=False)
    timely = GT.enforce_brakes(r.root, b, Hub(), [], now=until + 1)
    tip = b.commit                      # the last commit made in time holds a link in its store: the one before it says what was filed by then
    for tree in ({".warrant/archive/current": ("120000", b"../records.jsonl")}, {".warrant/archive/current": None}):
        tip = grown(r, tip, tree)
    brake, = GT.brakes(r.root, b.commit, open_only=False)
    walk = GT.first_parent
    with mock.patch.object(GT, "first_parent", lambda root, c: [(x, p, until + 5 if x == tip else min(t, until), m) for x, p, t, m in walk(root, c)]):
        beside = GT.timely_veto(r.root, GT.Base(r.root, tip), brake)
    check("LNK9 a veto filed in time is found behind a commit whose store is refused", bool(beside), beside)
    r2, b2, until2 = world(late=True)
    hub = Hub()
    tardy = GT.enforce_brakes(r2.root, b2, hub, [], now=until2 + 120)
    check("E99 a veto in the base before its brake ended is enforced by a run after the end, so a failed revert is "
          "retried; a veto that reached the base only after the end opens no revert (Codex af30dd9b)",
          len(timely) == 1 and "opened" in timely[0][1] and tardy == []
          and all(m == "GET" and p.startswith("issues?") for p, m in hub.calls), (timely, tardy, hub.calls))
    before, PRES = PRES, dict(PRES, **{t: dict(PRES[t], fuse_hours=24) for t in ("watched", "constitutional") if t in PRES})
    try:
        r, b, until = world(late=False, at=-1800)
        first, retry = (GT.enforce_brakes(r.root, b, Hub(), [], now=until + s) for s in (1, 30 * 3600))
        r2, b2, until2 = world(late=False, at=-25 * 3600)
        spent = GT.enforce_brakes(r2.root, b2, Hub(), [], now=until2 + 1)
    finally:
        PRES = before
    check("E99b with fuse_hours the veto that stood at the brake's end is still enforced by a retry after its fuse, and one "
          "whose fuse was spent by then is not", len(first) == len(retry) == 1 and spent == [], (first, retry, spent))


def source_tip_cases():
    """The gate's result for a merge names the commit each source the base declares stood at (source_tips), for the
    receipt to state (Codex 7f09815d): a ref GitHub answers with a commit names it, one it refuses or answers with no
    commit id names null, a malformed entry is left out; a base with no declaration names none."""
    r = Repo(git_init=False)
    (r.dot / "merge.json").write_text(json.dumps(PRES))
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [
        {"name": "claims-checker", "ref": "refs/heads/stores/claims-checker", "actors": ["carol"]},
        {"name": "gone", "ref": "refs/heads/stores/gone", "actors": ["carol"]},
        {"name": "odd", "ref": "refs/heads/stores/odd", "actors": ["carol"]},
        {"name": "Bad Name", "ref": "refs/heads/x", "actors": ["carol"]},
        {"name": "out", "ref": "HEAD", "actors": ["carol"]}]}))
    git(r.root, "init", "-q", "-b", "master")
    base = r.commit("a base that declares sources")
    asked = []

    class Hub:
        def api(self, path, method="GET", body=None, pages=False):
            asked.append(path)
            if path == "git/ref/heads/stores/claims-checker":
                return {"object": {"sha": "4" * 40}}
            if path == "git/ref/heads/stores/odd":
                return {"object": {"sha": "not a commit"}}
            raise GT.Refused("Not Found (HTTP 404)", "GITHUB")
    got = GT.source_tips(GT.Base(r.root, base), Hub())
    bare = Repo(git_init=False)
    (bare.dot / "merge.json").write_text(json.dumps(PRES))
    git(bare.root, "init", "-q", "-b", "master")
    none = GT.source_tips(GT.Base(bare.root, bare.commit("no declaration")), Hub())
    check("E100 the gate's merge result names each declared source's tip as GitHub answers it, null when GitHub names "
          "no commit, and asks nothing for a malformed entry; a base with no declaration names none",
          got == {"claims-checker": "4" * 40, "gone": None, "odd": None} and none == {}
          and sorted(asked) == ["git/ref/heads/stores/claims-checker", "git/ref/heads/stores/gone", "git/ref/heads/stores/odd"],
          (got, none, asked))


def ended_label_cases():
    """A hold label put on a pull request before its brake ended is a veto a later run still enforces (a failed revert
    retried); one put on after the end is not; a label taken off is none; a brake ended more than LABEL_RETRY ago asks
    GitHub nothing (Codex 714914541fc5)."""
    until = 1793062800
    r, _ = braked_world(until)
    b = GT.Base(r.root, git(r.root, "rev-parse", "HEAD"))
    stamp = lambda t: GT.time.strftime(GT.STAMP, GT.time.gmtime(t))  # noqa: E731

    class Hub:
        def __init__(self, on, put):
            self.on, self.put, self.calls = on, put, []

        def pull(self, n):
            return {"labels": ["hold"] if self.on else []}

        def api(self, path, method="GET", body=None, pages=False):
            self.calls.append((path, method))
            if path.startswith("issues?"):
                return [[{"number": 7, "labels": [{"name": "hold"}]}]] if self.on else [[]]
            if path.startswith("issues/7/events"):
                return [[{"event": "labeled", "label": {"name": "hold"}, "created_at": stamp(self.put)}]]
            return [] if pages else {"sha": "d" * 40}

        def dispatch(self, workflow, branch):
            self.calls.append(("dispatch", workflow, branch))
    timely, late, off, old = Hub(True, until - 60), Hub(True, until + 60), Hub(False, until - 60), Hub(True, until - 60)
    got = {name: GT.enforce_brakes(r.root, b, h, [], now=t) for name, h, t in (
        ("timely", timely, until + 120), ("late", late, until + 120), ("off", off, until + 120),
        ("old", old, until + GT.LABEL_RETRY + 1))}
    check("E101 an ended brake whose hold label was put on before the end is enforced by a later run (the revert opened "
          "again); a label put on after the end or taken off is no veto, and a brake ended more than LABEL_RETRY ago asks "
          "GitHub nothing (Codex 714914541fc5)",
          len(got["timely"]) == 1 and "opened" in got["timely"][0][1] and got["late"] == [] and got["off"] == []
          and got["old"] == [] and old.calls == [] and not any(p.startswith("issues/7/events") for p, _ in off.calls),
          (got, off.calls, old.calls))


def orphan_revert_cases():
    """A revert attempt that made its branch and then failed leaves the branch behind; the next attempt moves it to its
    revert and opens the pull request, never fails on the name forever (Codex 548288f90134)."""
    until = 1793062800 + 86400
    r, v = braked_world(until, dict(ROLES, challenger=["dave"]))
    r.put("dave", "challenge", {"target": v, "statement": "Veto the changed rules"}, refs=[v])
    b = GT.Base(r.root, r.commit("the owner's veto"))

    class Hub:
        def __init__(self):
            self.refs, self.calls, self.fail_pull = set(), [], True

        def pull(self, n):
            return {"labels": []}

        def api(self, path, method="GET", body=None, pages=False):
            self.calls.append((path, method))
            if path == "git/refs" and method == "POST":
                if body["ref"] in self.refs:
                    raise GT.Refused("Reference already exists (HTTP 422)", "GITHUB")
                self.refs.add(body["ref"])
            if path == "pulls" and method == "POST" and self.fail_pull:
                self.fail_pull = False
                raise GT.Refused("temporary API failure (HTTP 502)", "GITHUB")
            return [] if pages else {"sha": "d" * 40}

        def dispatch(self, workflow, branch):
            self.calls.append(("dispatch", workflow, branch))
    gh = Hub()
    first = GT.enforce_brakes(r.root, b, gh, [], now=until - 10)
    second = GT.enforce_brakes(r.root, b, gh, [], now=until - 5)
    moved = [c for c in gh.calls if c[1] == "PATCH" and c[0].startswith("git/refs/heads/gate/revert/7-")]
    check("E102 a revert that failed after making its branch is retried: the next run moves the gate's own branch to "
          "its revert and opens the pull request (Codex 548288f90134)",
          "FAILED" in first[0][1] and "opened" in second[0][1] and len(moved) == 1, (first, second, gh.calls))


def revert_ci_cases():
    """The gate's revert whose required check's latest check run is missing, or ended without checking (cancelled and
    the like), has its workflow dispatched again by a later run; a live, passed or failed latest run is left; the
    latest is chosen as the check itself chooses it, by check run, so an older success or a re-run hides nothing; a
    pull request of code or of verdicts is never dispatched for (Codex ed9e05dd, 1f63af34, a7f444b3, ef248b18,
    7325d8e5)."""
    r, _ = braked_world(1793062800)
    b = GT.Base(r.root, git(r.root, "rev-parse", "HEAD"))
    head, branch = "e" * 40, "gate/revert/7-0123456789ab"
    req = b.gate["required"]

    class Hub:
        def __init__(self, *runs):                 # each run: (check run id, workflow run id, status, conclusion)
            self.runs, self.calls, self.going = runs, [], []

        def but(self, *going):                     # workflow runs whose required job has no check run yet: (head, status)
            self.going = going
            return self

        def api(self, path, method="GET", body=None, pages=False):
            self.calls.append((path, method))
            if path.startswith("pulls/"):
                return {"state": "open", "head": {"sha": head}}
            return {"workflow_runs": []} if path.startswith("actions/runs?") else {}

        def checks(self, sha):
            return {"check_runs": [{"id": cid, "name": c["check"], "head_sha": head, "status": st, "conclusion": co,
                                    "app": {"slug": GT.ACTIONS_APP}, "check_suite": {"id": 1000 + wid}}
                                   for c in req for cid, wid, st, co in self.runs],
                    "workflow_runs": [{"check_suite_id": 1000 + wid, "path": c["workflow"], "head_sha": head}
                                      for c in req for _, wid, _, _ in self.runs]
                    + [{"check_suite_id": 2000 + n, "path": c["workflow"], "head_sha": at, "status": st}
                       for c in req for n, (at, st) in enumerate(self.going)]}

        def dispatch(self, workflow, ref):
            self.calls.append(("dispatch", workflow, ref))
    pr = {"number": 8, "head": head, "head_repo": b.repository, "branch": branch}
    as_ = lambda facts, code: types.SimpleNamespace(pr=pr, facts=facts, shared=[], reasons=[(code, "x")])  # noqa: E731
    revert, red = as_({"revert": "1" * 40}, "CHECK_MISSING"), as_({"revert": "1" * 40}, "CHECK_RED")
    want = [(w, branch) for w in sorted({c["workflow"] for c in req})]
    sent = lambda h: [c[1:] for c in h.calls if c[0] == "dispatch"]  # noqa: E731
    cases = {
        "none": (Hub(), revert, want),
        "queued": (Hub((9, 9, "queued", None)), revert, []),
        "cancelled": (Hub((9, 9, "completed", "cancelled")), red, want),
        "passed": (Hub((9, 9, "completed", "success")), revert, []),
        "failed": (Hub((9, 9, "completed", "failure")), red, []),
        "older success, latest cancelled": (Hub((5, 5, "completed", "success"), (9, 9, "completed", "cancelled")), red, want),
        "a re-run of an older run cancelled": (Hub((5, 9, "completed", "success"), (12, 5, "completed", "cancelled")), red, want),
        "an older cancel, latest passed": (Hub((5, 5, "completed", "cancelled"), (9, 9, "completed", "success")), revert, []),
        "its other jobs still run": (Hub().but((head, "in_progress")), revert, []),
        "cancelled, and queued again": (Hub((9, 9, "completed", "cancelled")).but((head, "queued")), red, []),
        "a run ended with no check": (Hub().but((head, "completed")), revert, want),
        "a run of another head": (Hub().but(("f" * 40, "in_progress")), revert, want),
        "code": (Hub(), as_({}, "CHECK_MISSING"), []),
        "verdicts": (Hub(), as_({"verdicts": ["v"]}, "CHECK_MISSING"), []),
    }
    got = {}
    for name, (h, a, _) in cases.items():
        GT.approve_held(b, h, [a])
        got[name] = sent(h)
    check("E103 the gate's revert is dispatched again when its required check's latest check run is missing or ended "
          "without checking (cancelled, an older success or a re-run of an older run hiding nothing), and left when it "
          "is queued, passed or failed; pull requests of code or of verdicts are not dispatched for (Codex ed9e05dd, "
          "1f63af34, a7f444b3, ef248b18, 7325d8e5)",
          want and got == {name: w for name, (_, _, w) in cases.items()}, got)

def rules_cases():
    """Stage 2a (the analysis session's decision for the owner, plan §10.3): the publisher's rules as rules@1 records,
    .warrant/v3.json their projection. The gate reads the head's records under the BASE's trust and profile."""
    rcodes = lambda a: {c for c in codes(a) if c.startswith("RULES_")}
    RULES = getattr(GT, "RULES", "rules@1")                  # before stage 2a the gate has neither: the cases fail on
    SCHEMA = getattr(GT, "RULES_SCHEMA", {"name": "rules@1", "fields": {"state": "str", "warrant": "str",  # their checks
        "repository": "str", "trust": "obj", "profile": "obj"}, "states": {"in force": None}, "closed": [],
        "successors": {"in force": ["pr/acceptor"]}})
    def doc_of(r):
        return json.loads((r.dot / "v3.json").read_text())

    def genesis(p):
        sch = p.r.put("alice", "schema", SCHEMA)
        p.g = p.r.put("alice", "entity", dict(doc_of(p.r), state="in force"), RULES)
        p.sch = sch

    def change(p, by="bob", version=True, body=None, lineage=None):
        p.r.profile["roles"]["replayer"] = sorted(set(p.r.profile["roles"]["replayer"]) | {"eve"})
        p.r.write_config()
        if version:
            p.n1 = p.r.put(by, "entity", dict(body or doc_of(p.r), state="in force"), RULES, lineage=lineage or p.g)
    ok = PR(before_base=genesis, before_x=change).assess()
    bare = PR(before_base=genesis, before_x=lambda p: change(p, version=False)).assess()
    novote = {k: v for k, v in dict(CONST, constitutional={k: v for k, v in CONST["constitutional"].items() if k != "veto_role"}).items()}

    def said_by(who, merge):
        def said(p):
            change(p)
            p.r.put(who, "challenge", {"target": p.n1, "statement": "not these rules"}, refs=[p.n1])
        return rcodes(PR(before_base=genesis, before_x=said, merge=merge).assess())
    voices = {(who, m is novote): said_by(who, m) for who in ("bob", "alice", "dave") for m in (CONST, novote)}
    check("E127 a challenge on the new version of the rules stops it by the veto role where the policy names one, and by a "
          "reviewer where it names none: there the word of pr/owner alone stops nothing",
          voices[("dave", False)] == {"RULES_VETO"} and voices[("bob", True)] == {"RULES_VETO"}
          and voices[("dave", True)] == set(), voices)
    other = PR(before_base=genesis, before_x=lambda p: change(p, body={**doc_of(p.r), "repository": "x/y"})).assess()
    def eve_replays(p):                                   # eve holds a role at the base, but not one that files rules
        p.r.profile["roles"]["replayer"] = sorted(set(p.r.profile["roles"]["replayer"]) | {"eve"})
        p.r.write_config()
        genesis(p)
    def eve_files(p):
        p.r.profile["roles"]["roadmap/owner"] = sorted(set(p.r.profile["roles"]["roadmap/owner"]) | {"eve"})
        p.r.write_config()
        p.n1 = p.r.put("eve", "entity", dict(doc_of(p.r), state="in force"), RULES, lineage=p.g)
    self_made = PR(before_base=eve_replays, before_x=eve_files).assess()
    def forked(p):
        change(p)
        p.r.put("bob", "entity", dict(doc_of(p.r), repository=REPO, state="in force"), RULES, lineage=p.g)
    fork = PR(before_base=genesis, before_x=forked).assess()
    owner_files = PR(before_base=genesis, before_x=lambda p: change(p, by="dave")).assess()
    def spaces(p):
        doc = doc_of(p.r)
        (p.r.dot / "v3.json").write_text(json.dumps(doc, indent=4, sort_keys=False)[::1] + "\n\n")
    blank = PR(before_base=genesis, before_x=spaces).assess()
    unrecorded = PR(before_x=lambda p: change(p, version=False)).assess()
    def unreadable_file(text):
        """The reasons of a head whose v3.json holds `text`, or the error that stopped the gate's run."""
        def put(p):
            (p.r.dot / "v3.json").write_text(text)
        try:
            return rcodes(PR(before_base=genesis, before_x=put).assess())
        except (RecursionError, ValueError) as e:
            return type(e).__name__
    foreign = {n: unreadable_file(t) for n, t in (("nested", "[" * 200000 + "]" * 200000), ("float", '{"a": 1.5}'),
                                                  ("surrogate", '{"a": "\\ud800"}'), ("half nested", "[" * 500 + "]" * 500))}
    check("RC30 a head whose .warrant/v3.json nests past any limit, or parses and has no canonical bytes (a float, a lone "
          "surrogate), refuses its pull request (RULES_PROJECTION) and never stops the gate's run over the others",
          set(map(str, foreign.values())) == {str({"RULES_PROJECTION"})}, foreign)
    def seen(link=False, gone=False, **k):
        """What the gate says of the pull request; with `link` or `gone`, of its head with the rules file a link in its tree alone, or absent from it, since no writer files
        a record in a checkout so."""
        p = PR(**k)
        try:
            a = p.assess(head=grown(p.r, p.head, {".warrant/v3.json": ("120000", b"../rules.json") if link else None}) if link or gone else None)
            return rcodes(a) | (codes(a) & {"STORE_ENTRY"})
        except (GT.Refused, KeyError) as e:
            return repr(e)
    run = lambda p: (p.r.dot / "v3.json").chmod(0o755)
    shapes = {("link", True): seen(link=True, before_base=genesis), ("link", False): seen(link=True, before_x=genesis),
              ("run", True): seen(before_base=genesis, before_x=run), ("run", False): seen(before_x=lambda p: (genesis(p), run(p))),
              ("gone", True): seen(gone=True, before_base=genesis), ("gone", False): seen(gone=True, before_x=genesis)}
    check("RC45 a .warrant/v3.json that is a link or an executable, or is not there, is no file of the rules: the pull request is refused, a link as any in a store, the other with the rule's own code, "
          "beside a genesis too, and nothing is raised",
          shapes == {(how, at): {"STORE_ENTRY" if how == "link" else "RULES_PROJECTION" if at else "RULES_GENESIS"} for how in ("link", "run", "gone") for at in (True, False)}, shapes)

    def waits(p):
        p.w = p.r.put("bob", "entity", dict(doc_of(p.r), state="in force"), RULES, lineage=p.g, guard=R.guard(1, ["nobody/ever"]))
    brought = [seen(before_base=genesis, before_x=waits), seen(before_x=lambda p: (genesis(p), waits(p))),
               seen(before_base=genesis, before_x=lambda p: (waits(p), p.r.put("bob", "entity", dict(doc_of(p.r), state="in force"), RULES, lineage=p.w)))]
    held = seen(before_base=lambda p: (genesis(p), waits(p)))

    def ripe(p):
        genesis(p)
        p.w = p.r.put("bob", "entity", dict(doc_of(p.r), repository="x/y", state="in force"), RULES, lineage=p.g, guard=R.guard(1, ["pr/owner"]))

    def picks(p, more=False):
        """The word that the base's waiting version waits for, and its file; with `more`, a version without a guard on top of it."""
        doc = dict(doc_of(p.r), repository="x/y")
        p.r.attest("dave", p.w)
        if more:
            p.r.put("bob", "entity", dict(doc, state="in force"), RULES, lineage=p.w)
        (p.r.dot / "v3.json").write_text(json.dumps(doc))
    put = [seen(before_base=ripe, before_x=picks), seen(before_base=ripe, before_x=lambda p: picks(p, True)), seen(before_base=ripe)]
    check("RC48 nor is one that the base holds waiting put in force, by the word it waits for or under a next version: no reader takes a version with a guard for the rules, and the base "
          "would be read under none", put == [{"RULES_GUARD"}] * 2 + [set()], put)
    check("RC46 a rules version with a guard is not brought to the base, where no version could follow the one in force again (RULES_GUARD), nor beside a genesis or "
          "under a next version; a base that holds one already refuses nobody for it", (brought, held) == ([{"RULES_GUARD"}] * 3, set()), (brought, held))

    def forged(p):
        said = doc_of(p.r)
        p.r.put("alice", "schema", SCHEMA)
        first = p.r.put("alice", "entity", dict(said, repository="x/y", state="in force"), RULES)
        p.r.put("bob", "entity", dict(said, state="in force"), RULES, lineage=first)
    begun = seen(before_x=genesis), seen(before_x=forged)
    check("RC47 the first rules version is the base's file: one that says other rules, put right by a second in the same pull request, is refused, for it "
          "would be the store's identity for good (RULES_GENESIS)", begun == (set(), {"RULES_GENESIS"}), begun)
    good = PR(before_base=genesis)
    head = git(good.r.root, "rev-parse", "HEAD")

    class Two:
        tip = staticmethod(lambda _base: good.base)
        pulls = staticmethod(lambda _base: [dict(good.assess().pr, number=n) for n in (6, 7)])
        checks = staticmethod(green)
    real, log = GT.assess, io.StringIO()

    def broken(root, base, pr, *a, **k):
        if pr["number"] == 6:
            raise RuntimeError("an error nobody foresaw")
        return real(root, base, pr, *a, **k)
    with mock.patch.object(GT, "fetch", lambda *_a, **_k: head), mock.patch.object(GT, "assess", broken), contextlib.redirect_stderr(log):
        try:
            two = {a.pr["number"]: (a.eligible, codes(a)) for a in GT.survey(good.r.root, GT.Base(good.r.root, good.base), Two)}
        except RuntimeError as e:
            two = repr(e)
    check("RC31 an error while assessing one pull request refuses that one (GATE_ERROR), is named in the job's log, and the "
          "others are assessed as ever: nobody's pull request stops another's merge",
          two == {6: (False, {"GATE_ERROR"}), 7: (True, set())} and "::error::" in log.getvalue(), (two, log.getvalue()))
    check("RC1 a change of .warrant/v3.json that carries the rules@1 version succeeding the base's, its body the new file, "
          "filed by a holder of pr/acceptor or pr/owner under the base's rules, raises no rules reason", rcodes(ok) == set(), codes(ok))
    check("RC2 the file changed with no version of the rules: refused (RULES_PROJECTION)", "RULES_PROJECTION" in rcodes(bare), codes(bare))
    check("RC3 a version whose body is not the new file: refused (RULES_PROJECTION)", "RULES_PROJECTION" in rcodes(other), codes(other))
    check("RC4 a version filed by an actor the base's profile gives neither pr/acceptor nor pr/owner (eve, whom the new "
          "file would give a role) is not in force under the base's rules, so the file is no version's: refused; N+1 never "
          "admits itself", "RULES_PROJECTION" in rcodes(self_made), codes(self_made))
    check("RC5 two versions after the base's: the rules lineage forks, refused (RULES_FORK)", "RULES_FORK" in rcodes(fork), codes(fork))
    check("RC6 a change of the file's bytes that changes no canonical byte (spacing, key order) needs no version",
          rcodes(blank) == set(), codes(blank))
    check("RC7 a base that records no rules governs .warrant/v3.json as before: no rules reason", rcodes(unrecorded) == set(),
          codes(unrecorded))
    def mallory(p):
        m = K.Key.from_seed_hex("ab" * 32)
        p.r.trust["keys"]["mallory"] = [m.public]
        p.r.profile["roles"]["pr/acceptor"] = sorted(set(p.r.profile["roles"]["pr/acceptor"]) | {"mallory"})
        p.r.write_config()
        p.r.t += 1
        rec = R.record("entity", "mallory", p.r.t, dict(doc_of(p.r), state="in force"), RULES, p.g)
        p.r.store.append(rec, m, p.r.trust)
    mal = PR(before_base=genesis, before_x=mallory).assess()
    def whole(again):
        """bob's key ends in one pull request whose base binds the next key: `warrant end`, the version of the rules signed with the next key."""
        from warrant import ended as ENDED
        nxt = K.Key.from_seed_hex("ac" * 32)
        def base(p):
            p.r.trust["keys"]["bob"] = sorted([KEYS["bob"].public, nxt.public])
            p.r.write_config()
            genesis(p)
            p.r.attest("bob", p.r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "g"}))
        def put(p):
            decide = lambda: ENDED.end(p.r.root, p.r.store.snapshot(), doc_of(p.r), KEYS["bob"].public, (), nxt if again else None)      # noqa: E731
            doc, _, lines = decide()
            said = ENDED.write(p.r.root, decide)
            real = p.r.append                              # bob signs with the next key from here on: the store takes nothing under the ended one
            p.r.append = lambda r, key: real(r, nxt if r["actor"] == "bob" else key)
            p.r.t += 1
            p.r.store.append(R.record("entity", "bob", p.r.t, dict(doc, state="in force"), RULES, p.g), nxt, doc["trust"])
            sizes.append((said["counts"] > 0, len(lines) == said["signed_again"] == (said["counts"] if again else 0)))
        a = PR(before_base=base, before_x=put).assess()
        return a.eligible, codes(a)
    sizes = []
    got = [whole(False), whole(True)]
    check("RC44 a key is ended in one pull request, by a list or signed again with the next key: no reason of the gate stands against it but those any change of the rules has",
          got[0] == got[1] and not {c for c in got[0][1] if c.startswith("RULES_") or c == "STORE_PROBLEMS"} and sizes == [(True, True)] * 2, (got, sizes))
    def bobs(keys, ended=None):
        """A version by bob, signed with the key the base binds to him, whose trust binds `keys` to him and ends `ended`."""
        def put(p):
            base = json.loads(json.dumps(p.r.trust))
            p.r.trust["keys"]["bob"] = sorted(keys)
            if ended is not None:
                p.r.trust["ended"] = ended
            p.r.t += 1
            was = (p.r.dot / "v3.json").read_bytes()
            p.r.write_config()
            new = (p.r.dot / "v3.json").read_bytes()
            says = dict(doc_of(p.r), state="in force")
            (p.r.dot / "v3.json").write_bytes(was)         # the version first and its file after: the store takes nothing under a key its rules have ended
            p.r.store.append(R.record("entity", "bob", p.r.t, says, RULES, p.g), KEYS["bob"], base)
            (p.r.dot / "v3.json").write_bytes(new)
        return rcodes(PR(before_base=genesis, before_x=put, accept=False).assess())
    mine, next_key = KEYS["bob"].public, K.Key.from_seed_hex("ac" * 32).public
    got = [bobs([mine, next_key]), bobs([next_key]), bobs([mine, next_key], {mine: []}), bobs([mine, next_key], {next_key: []})]
    check("RC43 a version of the rules signed by a key it takes away or ends would count for nothing once merged, and stop every pull request after it: "
          "refused (RULES_SIGNER); one that binds the next key beside it, or ends another, is not", got == [set(), {"RULES_SIGNER"}, {"RULES_SIGNER"}, set()], got)
    check("RC8 a version signed by a key the new file adds, its actor a pr/acceptor of the new file only: under the base's "
          "trust that line is no one's, and the file is no version's: refused (the counterexample of N+1 admitting itself)",
          "RULES_PROJECTION" in rcodes(mal), codes(mal))
    def two(p):
        genesis(p)
        p.r.profile["roles"]["replayer"] = sorted(set(p.r.profile["roles"]["replayer"]) | {"eve"})
        p.r.write_config()
        p.n1 = p.r.put("bob", "entity", dict(doc_of(p.r), state="in force"), RULES, lineage=p.g)
    def drop_n1(p):
        lines = (p.r.dot / "records.jsonl").read_bytes().splitlines(True)
        (p.r.dot / "records.jsonl").write_bytes(b"".join(x for x in lines if R.rid(json.loads(x)["record"]) != p.n1))
    gap = PR(before_base=two, before_x=drop_n1).assess()
    def vetoed(p):
        change(p)
        p.r.put("dave", "challenge", {"target": p.n1, "statement": "not these rules"}, refs=[p.n1])
    veto = PR(before_base=genesis, before_x=vetoed).assess()
    check("RC11 a version filed by the base's pr/owner is not in force: the owner's word only lowers (#350), and the "
          "rules have no guard, so filing is making in force; the owner's stop is RULES_VETO",
          "RULES_PROJECTION" in rcodes(owner_files), codes(owner_files))
    def wrong_genesis(p):
        p.r.put("alice", "schema", SCHEMA)
        doc = doc_of(p.r)
        p.g = p.r.put("alice", "entity", dict(doc, trust=dict(doc["trust"], keys=dict(doc["trust"]["keys"], mallory=["ab" * 32])),
                                              state="in force"), RULES)
    def genesis_and_change(p):
        genesis(p)
        p.r.profile["roles"]["replayer"] = sorted(set(p.r.profile["roles"]["replayer"]) | {"eve"})
        p.r.write_config()
    def true_genesis(p):
        genesis(p)
    off = PR(before_x=wrong_genesis).assess()
    moved = PR(before_x=genesis_and_change).assess()
    fine = PR(before_x=true_genesis).assess()
    check("RC12 the first rules version (a base that records none) must be the base's file unchanged, in a pull request "
          "that changes no rule: one with a key the file does not have, or one filed with a change of the file, is "
          "refused (RULES_GENESIS); the true genesis passes (the analysis session on #400: the genesis was not checked)",
          "RULES_GENESIS" in rcodes(off) and "RULES_GENESIS" in rcodes(moved) and rcodes(fine) == set(),
          (codes(off), codes(moved), codes(fine)))
    check("RC10 a challenge by the constitutional tier's veto role (pr/owner) on the new rules version stops it "
          "(RULES_VETO), as one on the head version stops the pull request", "RULES_VETO" in rcodes(veto), codes(veto))
    def tampered(p, keep=lambda p: None):
        """The base's file changed past the gate, with no version of the rules; `keep` after it, on the base."""
        git(p.r.root, "checkout", "-q", "master")
        was = (p.r.dot / "v3.json").read_bytes()
        p.r.trust["keys"]["mallory"] = [K.Key.from_seed_hex("ab" * 32).public]
        p.r.profile["roles"]["pr/acceptor"] = sorted(set(p.r.profile["roles"]["pr/acceptor"]) | {"mallory"})
        p.r.write_config()
        p.base = p.r.commit("the rules changed past the gate")
        git(p.r.root, "checkout", "-q", "feature")
        return was
    behind = PR(before_base=genesis)
    sound = behind.assess()
    was = tampered(behind)
    hidden = behind.assess()                    # the head's own file and records are sound: only the base's are not
    git(behind.r.root, "merge", "-q", "--no-edit", "master")
    holds = behind.assess()
    (behind.r.dot / "v3.json").write_bytes(was)
    behind.r.commit("the file put back")
    repaired = behind.assess()
    plain = PR()                                # a base that records no rules: its file is governed as before
    tampered(plain)
    check("RC32 a base whose .warrant/v3.json is not what its own signed rules records lead to (a key and a role added past "
          "the gate) judges nobody: a head behind it, whose own file is sound, is refused (BASE_RULES; it merged under the "
          "added key), and so is one that holds it; a head that holds the base and puts the file back raises no rules "
          "reason; a base that records no rules is read as before",
          sound.eligible and "BASE_RULES" in codes(hidden) and not hidden.due and "BASE_RULES" in codes(holds)
          and not {c for c in codes(repaired) if "RULES" in c} and "BASE_RULES" not in codes(plain.assess()),
          (codes(sound), codes(hidden), codes(holds), repaired.reasons, codes(plain.assess())))
    old = {}

    def rotated(p):                             # eve's key changed, by a version of the rules, before the base
        genesis(p)
        old["file"] = (p.r.dot / "v3.json").read_bytes()
        p.r.trust["keys"]["eve"] = [K.Key.from_seed_hex("ab" * 32).public]
        p.r.write_config()
        p.r.put("bob", "entity", dict(doc_of(p.r), state="in force"), RULES, lineage=p.g)
    turned = PR(before_base=rotated, accept=False)

    def listed():
        """`warrant review due` over this one pull request: [(number, whether it is due)], and the reasons it is not."""
        head = git(turned.r.root, "rev-parse", "feature")

        class One:
            tip = staticmethod(lambda _base: turned.base)
            pulls = staticmethod(lambda _base: [dict(turned.assess(head=head).pr)])
            checks = staticmethod(green)
        out = io.StringIO()
        with mock.patch.object(GT, "fetch", return_value=head), contextlib.redirect_stdout(out):
            GT.cmd_due(turned.r.root, turned.base, True, gh=One)
        got = json.loads(out.getvalue())
        return [x.get("pr") for x in got["due"]], json.dumps(got["not_due"])
    before = listed()
    git(turned.r.root, "checkout", "-q", "master")
    (turned.r.dot / "v3.json").write_bytes(old["file"])
    turned.base = turned.r.commit("the old key put back past the gate")
    git(turned.r.root, "checkout", "-q", "feature")
    after = listed()
    check("RC35 after a key was rotated, a base whose file holds the old key again judges nobody: the gate refuses a pull "
          "request (BASE_RULES) and `warrant review due`, which listed it before, lists it no more and says why",
          len(before[0]) == 1 and after[0] == [] and "BASE_RULES" in after[1] and "BASE_RULES" in codes(turned.assess()),
          (before, after))
    check("RC9 a head whose rules in force are not the base's nor their successor (the base's version gone): refused "
          "(RULES_CHAIN)", "RULES_CHAIN" in rcodes(gap), codes(gap))


def own_tiers_cases():
    """The repository's own .warrant/merge.json, as the gate reads it (the analysis session, 2026-11-14: #393 added a
    section to docs/V3.md and the verifier `rely` rests on, and merged solo with no second family: none of its files
    was watched)."""
    doc = json.loads((ROOT / ".warrant" / "merge.json").read_text())
    watched = doc.get("watched", {}).get("paths", [])
    want = ["docs/V3.md", "warrant/verify.py", "warrant_verify.py", "warrant/graph.py", "warrant/pins.py",
            "warrant/merkle.py", "warrant/snapshot.py"]
    check("E95 a change to docs/V3.md, or to what a receiver's rely rests on (warrant/verify.py, warrant_verify.py, "
          "graph, pins, merkle, snapshot), is watched under this repository's own merge.json, and the configuration "
          "is one the gate accepts", all(GT._listed(watched, f) for f in want) and GT.policy_problem(doc) is None,
          ([f for f in want if not GT._listed(watched, f)], GT.policy_problem(doc)))


def after_merge_cases():
    """The analysis session, 2026-11-13: a merge by the gate starts no push workflow, and GitHub ran 5 of 52 scheduled
    runs of the gate in 26 hours, so the site and the claims checker never ran after the gate's merges. The gate starts
    them itself after its merge, as it starts the required workflows."""
    class GH:
        def __init__(self, a, p):
            self.a, self.p, self.dispatched = a, p, []

        def pull(self, n):
            return dict(self.a.pr)

        def tip(self, br):
            return self.p.base

        def merge(self, n, sha, title, msg):
            return {"merged": True, "sha": "c" * 40}

        def parents(self, sha):
            return [self.p.base, self.a.pr["head"]]

        def dispatch(self, w, br):
            self.dispatched.append(w)

    def merged(before_x=None, verdicts=False, made_at=None):
        p = PR(merge=AFTER_, before_x=before_x)
        a = p.assess()
        if verdicts:
            a.facts["verdicts"] = ["x"]
            if "records" in (made_at or []):                 # the base with a change under .warrant/ only
                git(p.r.root, "checkout", "-q", "--detach", p.base)
                (p.r.dot / "note.txt").write_text("records only\n")
                git(p.r.root, "add", "-A")
                git(p.r.root, "commit", "-q", "-m", "records only")
            only = git(p.r.root, "rev-parse", "HEAD").strip() if "records" in (made_at or []) else None
            a.facts["made_at"] = [{"base": p.base, "head": a.pr["head"], "records": only}.get(c, c) for c in (made_at or [])]
        gh = GH(a, p)
        GT.merge_one(GT.Base(p.r.root, p.base), a, gh)
        return sorted(gh.dispatched)

    def site(s):
        (s.r.root / "site").mkdir()
        (s.r.root / "site" / "page.html").write_text("<p>new</p>\n")
    plain, with_site, verdicts = merged(), merged(site), merged(verdicts=True)
    ci, pages, replay = ".github/workflows/ci.yml", ".github/workflows/pages.yml", ".github/workflows/claims-replay.yml"
    check("E85 after its merge the gate starts the after_merge workflows on the base: one with paths only when the merge "
          "changed one of them (pages after site/), one without after every merge, none after a merge of verdicts only "
          "(the checker's own acceptances must not start it again)",
          plain == [ci, replay] and with_site == [ci, replay, pages] and verdicts == [ci], (plain, with_site, verdicts))
    bad = [dict(MERGE, after_merge=[{"workflow": "pages.yml"}]),
           dict(MERGE, after_merge=[{"workflow": ".github/workflows/pages.yml", "paths": []}]),
           dict(MERGE, after_merge=[{"workflow": ".github/workflows/a.yml"}, {"workflow": ".github/workflows/a.yml"}]),
           dict(MERGE, after_merge=[{"workflow": ".github/workflows/a.yml", "when": "always"}])]
    refused = [codes(PR(merge=m).assess()) for m in bad]
    check("E86 an after_merge list naming no workflow file, empty paths, a workflow twice or an unknown member refuses the "
          "base's configuration", all(x == {"BASE_CONFIG"} for x in refused), refused)
    same, older, unread = merged(verdicts=True, made_at=["base"]), merged(verdicts=True, made_at=["head"]), merged(verdicts=True, made_at=["0" * 40])
    records_only = merged(verdicts=True, made_at=["records"])
    p0 = PR(merge=AFTER_)
    tree = lambda c: sorted(x for x in git(p0.r.root, "ls-tree", c).splitlines() if not x.endswith("\t.warrant"))
    differs = tree(p0.base) != tree(p0.assess().pr["head"])
    check("E94 after a merge of verdicts the gate starts the claims checker when the code moved since a commit they were "
          "made at (another tree outside .warrant/, or one Git cannot read), and not when they were made at the base's "
          "code, .warrant/ aside (the analysis session: #389's acceptances, made at 45f73a63, merged after #386 and #387 changed the code, "
          "and nothing started the checker: 75 claims STALE)",
          differs and same == [ci] and records_only == [ci] and older == [ci, replay] and unread == [ci, replay],
          (differs, same, records_only, older, unread))

def prerelease_cases():
    """The owner, 2026-11-13 (relayed): «в нас нема клієнтів — ми обслуговуємо своє майбутнє»: a pre-release (PEP 440
    a, b, rc, .dev, by the form of the version the package declares) is released with brakes open; a stable release
    waits for every brake, as before. A revert of a merge a published version holds says which."""
    r = Repo(git_init=True)
    tree = git(r.root, "rev-parse", "HEAD^{tree}")
    base0 = git(r.root, "rev-parse", "HEAD")
    other = git(r.root, "commit-tree", tree, "-p", base0, "-m", "feature")
    merge = git(r.root, "commit-tree", tree, "-p", base0, "-p", other, "-m",
                f"Merge #7\n\nwarrant-gate brake until {int(time.time()) + 86400}: #7 head version {'a' * 64}")

    def rc(version):
        args = ["--root", str(r.root), "brakes", "--at", merge] + (["--version", version] if version is not None else [])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                return GT.main(args)
            except SystemExit as e:          # an unknown option: argparse's own exit, a FAIL of the case, not its end
                return f"exit {e.code}"
    got = {v: rc(v) for v in ("3.0.0a7", "3.0.0b1", "3.0.0rc2", "3.0.0.dev3", "3.0.0a7.dev1", "3.0.0", "3.0.0.post1",
                              "3.0.0a7\n", "3.0.0a", "3.0.0-alpha", "a7")}
    check("E87 with brakes open, a pre-release by the form of its version (3.0.0a7, b1, rc2, .dev3) is admitted and a "
          "stable one (3.0.0, 3.0.0.post1) refused; the form is the whole string, so 3.0.0a7 with a newline, 3.0.0a, "
          "3.0.0-alpha or a7 are no pre-release; with no version the brakes refuse as before",
          got == {"3.0.0a7": 0, "3.0.0b1": 0, "3.0.0rc2": 0, "3.0.0.dev3": 0, "3.0.0a7.dev1": 0, "3.0.0": 1, "3.0.0.post1": 1,
                  "3.0.0a7\n": 1, "3.0.0a": 1, "3.0.0-alpha": 1, "a7": 1} and rc(None) == 1, got)
    git(r.root, "update-ref", "refs/heads/master", merge)
    later = git(r.root, "commit-tree", tree, "-p", merge, "-m", "a later commit, tagged")
    b = GT.Base.__new__(GT.Base)
    b.root, b.commit = r.root, later

    class GH:
        def api(self, path, method="GET", body=None, pages=False):
            return [[{"name": "v3.0.0a7", "commit": {"sha": later}}, {"name": "v3.0.0a6", "commit": {"sha": base0}}]]
    held = GT.published_with(r.root, GH(), merge)

    class Far:
        def api(self, path, method="GET", body=None, pages=False):
            return [[{"name": "v3.0.0a7", "commit": {"sha": "f" * 40}}, {"name": "v3.0.0a6", "commit": {"sha": base0}}]]
    far = GT.published_with(r.root, Far(), merge)
    check("E88 a revert of a merge names the published versions whose tagged commit holds it (here v3.0.0a7, not v3.0.0a6, "
          "tagged before it), and a tag whose commit this clone does not hold is unknown, never 'not published' (Codex "
          "on #376: merge-base exits 128 there, and False was read as no)",
          held == (["v3.0.0a7"], []) and far == ([], ["v3.0.0a7"]), (held, far))


def witness_cases():
    """The owner a witness (2026-12-24: «шоб я не був типу "гальмо" з правом вето»): a policy that names no veto role lets
    no word stop a merge by whose it is. What counts does: a reviewer's challenge, or anyone's a replayer reproduced."""
    drop = lambda w: {k: v for k, v in w.items() if k != "veto_role"}
    NOVETO = {k: v for k, v in dict(CONST, watched=drop(CONST["watched"]), constitutional=drop(CONST["constitutional"]),
                                    solo={"window_hours": 0}, brake="after").items() if k != "hold_label"}

    def setup(s):
        s.r.profile["roles"].update({"pr/acceptor": ["alice", "bob"], "replayer": ["eve"]})
        s.r.profile["roles"].pop("challenger", None)
        s.r.write_config()

    def rules(s):
        (s.r.root / "AGENTS.md").write_text("rules, amended\n")

    def core(s):
        (s.r.root / "core.py").write_text("x = 9\n")
    head = lambda p: git(p.r.root, "rev-parse", "HEAD")
    read = lambda p, h=1, **k: p.assess(checks=green(head(p), completed=NOW - h * 3600), now=NOW, present=GT.brake_after(
        GT.Base(p.r.root, p.base), None, now=NOW), **k)

    # his word before a merge: a hypothesis; the same word with its test reproduced: a finding
    said = PR(merge=NOVETO, before_x=core, before_base=setup)
    c = said.r.put("dave", "challenge", {"target": said.head_v, "statement": "I would not do this"}, refs=[said.head_v])
    said.r.commit("the owner's word")
    word = read(said, labels=["hold"])
    said.r.put("eve", "attest", {"target": c, "on": said.head_v, "verdict": "reproduces"}, refs=[c, said.head_v])
    said.r.commit("its test, reproduced")
    shown = read(said)
    check("E120 with no veto role and no hold label in the policy, a challenge by pr/owner whose test nobody reproduced "
          "stops no merge, and neither does the label; once a replayer reproduced it, it stands as any finding does",
          word.eligible and "OPEN_FINDING" in codes(shown), (word.reasons, shown.reasons))
    r = PR(merge=NOVETO, before_x=core, before_base=setup)
    r.r.put("bob", "challenge", {"target": r.head_v, "statement": "a reviewer's objection"}, refs=[r.head_v])
    r.r.commit("a reviewer's challenge")
    check("E121 a reviewer's challenge still stops the merge there", codes(read(r)) == {"OPEN_FINDING"}, read(r).reasons)

    # nobody's presence is asked; the author of a constitutional change alone still waits
    alone = PR(merge=NOVETO, before_x=rules, accept=False, before_base=setup)
    two = PR(merge=NOVETO, before_x=rules, before_base=setup)
    solo = PR(merge=NOVETO, before_x=core, accept=False, before_base=setup)
    a1, a2, s1 = read(alone), read(two), read(solo)
    late = read(alone, h=169)
    check("E122 the brake `after`: a watched change merges with no window whoever is there, one family's too, and a "
          "constitutional one when two families stand behind it; one family's constitutional change waits its solo window "
          "first", s1.eligible and s1.facts.get("brake_hours") == 72 and a2.eligible and a2.facts.get("brake_hours") == 72
          and not a1.eligible and {"NO_ACCEPT", "WATCHED_FAMILIES"} <= codes(a1) and late.eligible and late.facts.get("solo"),
          (s1.reasons, a2.reasons, a1.reasons, late.reasons))

    # a policy with an hour for a reader: the core waits it too, once, and its brake is no shorter
    HOUR = dict(NOVETO, solo={"window_hours": 1})
    solo, two = PR(merge=HOUR, before_x=core, accept=False, before_base=setup), PR(merge=HOUR, before_x=core, before_base=setup)
    early, ready, both = read(solo, h=0.98), read(solo, h=1), read(two, h=0)
    asked = PR(merge={k: v for k, v in dict(HOUR, presence=PRES["presence"]).items() if k != "brake"}, before_x=core, accept=False, before_base=setup)
    asked = asked.assess(checks=green(head(asked), completed=NOW), now=NOW, present=True)
    unset = PR(merge={k: v for k, v in HOUR.items() if k != "solo"}, before_x=core, accept=False, before_base=setup)
    check("E129 the brake `after`: a watched change one family stands behind waits the solo rule's window from its green checks, "
          "and says when it ends; two families' waits none; its brake stays the tier's; with an owner present, or no solo "
          "rule, there is nothing to wait for",
          not early.eligible and codes(early) == {"NO_ACCEPT", "WATCHED_FAMILIES"} and early.facts.get("solo_from") == int(NOW - 0.98 * 3600 + 3600)
          and ready.eligible and ready.facts.get("solo") and ready.facts.get("brake_hours") == 72 and both.eligible
          and both.facts.get("solo_from") == int(NOW)
          and asked.eligible and read(unset, h=0).eligible,
          (early.reasons, early.facts.get("solo_from"), ready.reasons, both.reasons, asked.reasons, read(unset, h=0).reasons))

    def asks_two(s):                             # the head's author asks for two acceptances; bob gives one, and with alice that is two families
        core(s)
        s.head_guard = {"guard": R.guard(quorum=2, roles=["pr/acceptor"], match={"verdict": "accept"})}
    def asks_two_more(s):
        rules(s)
        s.head_guard = {"guard": R.guard(quorum=2, roles=["pr/acceptor"], match={"verdict": "accept"})}
    both_ways = [read(PR(merge=HOUR, before_x=f, before_base=setup), h=999) for f in (asks_two, asks_two_more)]
    lone = read(PR(merge=HOUR, before_x=rules, accept=False, before_base=setup), h=999)
    check("E133 the brake `after`: a change of two families that waited because its guard asks for more keeps its brake after the merge, a constitutional one as a watched one; one family's "
          "constitutional change waited in place of it", [(x.eligible, x.facts.get("solo"), x.facts.get("brake_hours")) for x in both_ways] == [(True, True, 24), (True, True, 72)] and lone.eligible and not lone.facts.get("brake_hours"),
          [(x.reasons, x.facts) for x in (*both_ways, lone)])
    says = {}
    for name, before, accept in (("two", asks_two_more, True), ("one", core, False)):
        for brake in ("after", None):
            p = PR(merge={k: v for k, v in HOUR.items() if k != "brake" or brake}, before_x=before, accept=accept, before_base=setup)
            x, gh = read(p, h=999), mock.Mock()
            gh.pull.return_value, gh.tip.return_value = dict(x.pr), x.base
            gh.merge.return_value, gh.parents.return_value = {"merged": True, "sha": "c" * 40}, [x.base, x.pr["head"]]
            GT.merge_one(GT.Base(p.r.root, p.base), x, gh)
            says[name, brake] = (gh.merge.call_args or mock.call(0, 0, "", "")).args[2:4]
    check("E134 a merge by silence names who wrote the head version, not who gave one of the acceptances it still lacks, and the families that stand behind it where they are more than one",
          all("solo: alice" in t and "by alice at" in m and ("2 model families (alice, bob) and not all it asks for" if k[0] == "two" else "one model family") in m for k, (t, m) in says.items()), says)
    strict = PR(merge=HOUR, before_x=asks_two, before_base=setup)
    soon, later = read(strict, h=0), read(strict, h=1)
    check("E132 the brake `after`: a head whose guard asks for more acceptances than it has is not merged at once because two "
          "families stand behind it; it waits as a lone one does", not soon.eligible and codes(soon) == {"NO_ACCEPT"} and later.eligible
          and later.facts.get("solo"), (soon.reasons, soon.facts.get("solo"), later.reasons))

    def told(p, a):
        """(the merge commit's message, the gate's comment) of merging `a`."""
        said = []

        class GH:
            pull = lambda self, n: dict(a.pr)
            tip = lambda self, br: p.base
            merge = lambda self, n, sha, title, msg: said.append(msg) or {"merged": True, "sha": "c" * 40}
            parents = lambda self, sha: [p.base, a.pr["head"]]
            dispatch = lambda self, w, br: None
            comment = lambda self, n, text: said.append(text)
        GT.merge_one(GT.Base(p.r.root, p.base), a, GH())
        return said
    mixed = PR(merge=HOUR, before_x=lambda s: (core(s), rules(s)), accept=False, before_base=setup)
    words = {"hour": told(solo, ready), "none": told(unset, read(unset, h=0)), "both": told(mixed, read(mixed, h=169))}
    check("E130 the merge commit and the gate's comment say the window a lone change waited, the longest of its paths', and "
          "`no window` only where there was none (antigravity on #864)",
          all(len(x) == 2 for x in words.values()) and all("after a window of 1 h" in x and "no window" not in x for x in words["hour"])
          and all("no window before it" in x for x in words["none"]) and all("after a window of 168 h" in x for x in words["both"]), words)

    # after the merge: evidence pulls it back, a word or a follow-up does not
    class GH:
        def pull(self, n):
            return {"number": n, "labels": ["hold"]}

    def after(who, body, reproduced=False):
        p = PR(merge=NOVETO, before_x=core, before_base=setup)
        x = p.r.put(who, "challenge", dict(body, target=p.head_v), refs=[p.head_v])
        if reproduced:
            p.r.put("eve", "attest", {"target": x, "on": p.head_v, "verdict": "reproduces"}, refs=[x, p.head_v])
        p.r.commit("said after the merge")
        b = GT.Base(p.r.root, p.base)
        rep = GT.assess_snapshot(b, GT.store_at(p.r.root, head(p))[0])
        return GT.vetoed(b, rep, GH(), {"pr": 7, "version": p.head_v, "merge": p.base, "until": NOW + 9}, now=NOW)
    got = {"word": after("dave", {"statement": "I do not like it"}),
           "shown": after("dave", {"statement": "it loses records"}, reproduced=True),
           "reviewer": after("bob", {"statement": "it loses records", "severity": "P1"}),
           "small": after("bob", {"statement": "a wrong word", "severity": "P2"})}
    check("E123 after a merge with no veto role the gate pulls back on a challenge that counts and stands, a reviewer's or a "
          "reproduced one; not on a word, a label, or a finding a next change repairs (P2, P3)",
          got["word"] is None and got["small"] is None and "dave" in (got["shown"] or "") and "bob" in (got["reviewer"] or ""), got)

    b = GT.Base(two.r.root, two.base)
    note = GT.brake_text(b, a2, NOW + 3600)
    a1.facts.setdefault("notice", None)
    warn = GT.notice_text(a1, b) if a1.facts["notice"] else ""
    check("E124 the gate's comments there name what stops a merge as it is: a challenge that counts; no label, no pr/owner, "
          "nobody present", all("a challenge that counts" in t and "`hold`" not in t and "pr/owner" not in t and "present" not in t
                                for t in (note, warn)), (note, warn))
    k = a1.facts["notice"] or {}
    day = lambda t: time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(t))
    check("E131 under the brake `after` the constitutional notice says what the gate does: two families' change merges as soon "
          "as its checks are green and is braked for the tier's window after; one family's from its solo window, no date for "
          "two (#867: three notices said 2026-12-27, the gate merged it on the 24th, as rule 1 says)",
          bool(k) and "as soon as its checks are green" in warn and "the brake acts for 72 h after the merge" in warn
          and "may merge it from" not in warn and day(k["window_until"]) not in warn and f"with one family, from {day(k['solo_until'])}" in warn,
          warn)
    bad = [dict(NOVETO, brake="before"), dict(NOVETO, presence=PRES["presence"]),
           dict(NOVETO, watched=dict(NOVETO["watched"], fuse_hours=24)), dict(NOVETO, hold_label=7),
           {k: v for k, v in NOVETO.items() if k not in ("watched", "constitutional")}]
    refused = [codes(PR(merge=m).assess()) for m in bad]
    check("E125 a brake that is not `after`, one beside `presence` or without a watched tier, a fuse with no veto role and a "
          "hold label that is none are refused as the base's configuration", all(x == {"BASE_CONFIG"} for x in refused), refused)
    here = json.loads((ROOT / ".warrant" / "merge.json").read_text())
    roles = json.loads((ROOT / ".warrant" / "v3.json").read_text())["profile"]["roles"]
    holds = [k for k in ("challenger", "pr/acceptor", "roadmap/acceptor", "schema/author", "claim/verifier") if "s0fractal" in roles.get(k, [])]
    check("E126 this repository's policy names no veto role, no hold label and nobody's presence, and its owner holds no role "
          "whose word counts by itself", GT.gate_config(here).get("brake") == "after" and "veto_role" not in json.dumps(here)
          and "hold_label" not in here and not holds, (sorted(here), holds))


def window_end_cases():
    """What the workflow reads of the gate's answer to start it again when a window ends (GitHub kept its schedule once in hours, 2027-01-01): its own lines, run as it runs them."""
    flow = (ROOT / ".github" / "workflows" / "merge-on-acceptance.yml").read_text()
    code = textwrap.dedent(" " * 10 + flow.split("<<'PY'\n", 1)[1].split("\n          PY\n", 1)[0].lstrip())

    def wait(*ends, text="", lead="#1 is WAITING\nNOTICE #1: {\n"):
        found = [SimpleNamespace(pr={"number": n, "head": "a" * 40, "title": "{\n{"}, base="b", eligible=False, due=False, reasons=[], not_due=[], accept=None, facts=f) for n, f in enumerate(ends)]
        with tempfile.NamedTemporaryFile("w", suffix=".txt") as file:
            file.write(text or lead + json.dumps({"base": "b", "assessments": [GT.as_json(x) for x in found], "merge": None}, indent=1) + "\n"), file.flush()
            ran = subprocess.run([sys.executable, "-", file.name], input=code, capture_output=True, text=True)
        return ran.stdout.strip() if ran.returncode == 0 else ran.stderr[-300:]
    now = int(time.time())
    soon = wait({"solo_from": now + 3000}, {"solo_from": now + 1200}, {"solo_from": now - 50}, {"solo_from": None}, {})
    just = wait({"solo_from": int(time.time()) - 5}, {"solo_from": now + 3000})
    none = [wait({"solo_from": now + 86400}), wait({"solo_from": now - 60}), wait({"solo_from": now + 86400}, {"solo_ready": True}), wait(lead=""), wait({}), wait(text="REFUSED BASE_MOVED the base moved\n")]
    check("GW1 of the windows open now the gate waits for the one that ends first, and half a minute more, also when it ended while the gate looked; for none that ended before, that is more than an hour or so away, or that the answer does not name",
          soon.isdigit() and 1190 <= int(soon) <= 1230 and just.isdigit() and int(just) <= 25 and none == [""] * 6, (soon, just, none))
    jobs = {x.split(":", 1)[0]: x for x in re.split(r"(?m)^  (?=[a-z-]+:\n)", flow.split("\njobs:\n", 1)[1])[1:]}
    check("GW2 who waits holds one permission, to start a workflow, checks nothing out and keeps no gate from running meanwhile; a later wait takes its place",
          re.findall(r"(?m)^      ([a-z-]+): write", jobs["later"]) == ["actions"] and "uses:" not in jobs["later"] and "cancel-in-progress: true" in jobs["later"]
          and "cancel-in-progress: false" in jobs["gate"] and "\nconcurrency:" not in flow, sorted(jobs))


def public_signature_cases():
    """The daily signature with no kept key (SIG-4): it names this workflow and nobody, so the job that makes it holds nothing else."""
    flow = (ROOT / ".github" / "workflows" / "anchor.yml").read_text()
    jobs = {x.split(":", 1)[0]: x for x in re.split(r"(?m)^  (?=[a-z-]+:\n)", flow.split("\njobs:\n", 1)[1])[1:]}
    job = jobs["sign"]
    check("PS1 the job that signs in public may write its signature and nothing else: no branch, no secret, no environment, no code of the repository",
          re.findall(r"(?m)^      ([a-z-]+): write", job) == ["id-token", "attestations"] and "      contents: read\n" in job and "secrets." not in job
          and "environment:" not in job and "python" not in job and job.count("persist-credentials: false") == job.count("actions/checkout@") == 2
          and "id-token" not in jobs["anchor"] and all(re.search(r"@[0-9a-f]{40} ", x) for x in job.splitlines() if "uses:" in x), job)
    step = textwrap.dedent(" " * 10 + job.split("        run: |\n", 1)[1].split("\n      - ", 1)[0].lstrip())
    with tempfile.TemporaryDirectory() as d:
        want = ""
        for at in ("store", "anchors"):
            (Path(d) / at / ".warrant").mkdir(parents=True)
            (Path(d) / at / ".warrant" / "records.jsonl").write_bytes(at.encode())
            want += f"{hashlib.sha256(at.encode()).hexdigest()}  {at}-records.jsonl\n"
        tool = Path(d) / "bin"
        tool.mkdir()
        (tool / "sha256sum").write_text(f"#!/bin/sh\nexec {sys.executable} -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1], \"rb\").read()).hexdigest() + \"  \" + sys.argv[1])' \"$1\"\n")
        (tool / "sha256sum").chmod(0o755)
        ran = subprocess.run(["bash", "-c", step], cwd=d, capture_output=True, text=True, env=dict(os.environ, PATH=f"{tool}:{os.environ['PATH']}"))
    check("PS2 what is signed is the digest of each file of records as its branch holds it", ran.returncode == 0 and ran.stdout == want, ran.stdout + ran.stderr)


def crossed_cases():
    """Two branches that took each other in have two merge bases, and git names one (myc#60, 2026-12-24: the owner's own
    change, held by main and by the pull request alike, was read as the pull request's, and the gate waited for him)."""
    def crossed(last):
        r = Repo(git_init=False)
        (r.root / ".github").mkdir()
        (r.root / ".github" / "a.yml").write_text("1\n")
        git(r.root, "init", "-q", "-b", "master")
        r.commit("base")
        git(r.root, "checkout", "-q", "-b", "feature")
        (r.root / "code.py").write_text("x = 1\n")
        f1 = r.commit("the pull request's own")
        git(r.root, "checkout", "-q", "master")
        (r.root / ".github" / "a.yml").write_text("2\n")
        m1 = r.commit("the owner's change")
        git(r.root, "merge", "-q", "--no-ff", "-m", "the first part merged", f1)
        git(r.root, "checkout", "-q", "feature")
        git(r.root, "merge", "-q", "--no-ff", "-m", "main taken in", m1)
        (r.root / "code.py").write_text("x = 2\n")
        if last is not None:
            (r.root / ".github" / "a.yml").write_text(last)
        x = r.commit("more")
        base = git(r.root, "rev-parse", "master")
        return len(git(r.root, "merge-base", "--all", base, x).split()), GT.owner_paths(r.root, base, x, [".github/"])
    same, other, back = crossed(None), crossed("3\n"), crossed("1\n")
    check("E128 with two merge bases a path the head holds as the base does is no change of the pull request; one it changed, "
          "or put back to what an older merge base held, is", same == (2, []) and other == (2, [".github/a.yml"])
          and back == (2, [".github/a.yml"]), (same, other, back))


def selection_gate_cases():
    """Asymmetric selection controls in gate.py: actor_families collapses same-family acceptors into one voice, and
    fuse_hours turns unconfirmed veto_role challenges into expiring fuses while reproduced ones stay blocking."""
    def setup_acceptors(s):
        s.r.profile["roles"]["pr/acceptor"] = ["alice", "bob", "carol"]
        s.r.trust["keys"]["carol"] = [KEYS["carol"].public]
        s.r.write_config()
    fam_cfg = dict(WATCHED, actor_families={"alice": "anthropic", "bob": "anthropic", "carol": "openai"})

    # Alice authored PR and Bob accepted (both "anthropic") -> 1 family < 2, WATCHED_FAMILIES refuses.
    same_fam = PR(merge=fam_cfg, before_base=setup_acceptors)
    th_s = git(same_fam.r.root, "rev-parse", "HEAD")
    a_same = same_fam.assess(checks=green(th_s, completed=NOW - 10 * 3600), now=NOW)
    check("E104 actor_families collapses distinct actors sharing one model family into a single quorum family",
          "WATCHED_FAMILIES" in codes(a_same) and a_same.facts.get("families") == ["anthropic"], (a_same.reasons, a_same.facts))

    # Alice + Bob ("anthropic") + Carol ("openai") -> 2 distinct families -> passes WATCHED_FAMILIES.
    cross_fam = PR(merge=fam_cfg, before_base=setup_acceptors)
    cross_fam.r.attest("carol", cross_fam.head_v)
    cross_fam.r.commit("carol accept")
    th_c = git(cross_fam.r.root, "rev-parse", "HEAD")
    a_cross = cross_fam.assess(checks=green(th_c, completed=NOW - 25 * 3600), now=NOW)
    check("E105 acceptors from distinct model families meet watched.families",
          a_cross.eligible and a_cross.facts.get("families") == ["anthropic", "openai"], (a_cross.reasons, a_cross.facts))

    # Expiring owner fuse vs confirmed (replayer-reproduced) challenge.
    fuse_cfg = dict(WATCHED, watched=dict(WATCHED["watched"], fuse_hours=24))
    repro_base = lambda s: (setup_acceptors(s), s.r.profile["roles"].update({"replayer": ["eve"]}), s.r.write_config())

    pr_fuse = PR(merge=fuse_cfg, before_base=setup_acceptors)
    pr_fuse.r.put("dave", "challenge", {"target": pr_fuse.head_v, "statement": "hold on"}, refs=[pr_fuse.head_v])
    pr_fuse.r.commit("owner veto")
    th_f = git(pr_fuse.r.root, "rev-parse", "HEAD")
    done_f = pr_fuse.r.t - 30 * 3600
    a_active = pr_fuse.assess(checks=green(th_f, completed=done_f), now=pr_fuse.r.t + 23 * 3600)
    a_expired = pr_fuse.assess(checks=green(th_f, completed=done_f), now=pr_fuse.r.t + 24 * 3600)

    pr_conf = PR(merge=fuse_cfg, before_base=repro_base)
    ch = pr_conf.r.put("dave", "challenge", {"target": pr_conf.head_v, "statement": "repro hold"}, refs=[pr_conf.head_v])
    pr_conf.r.put("eve", "attest", {"target": ch, "on": pr_conf.head_v, "verdict": "reproduces"}, refs=[ch, pr_conf.head_v])
    pr_conf.r.commit("confirmed veto")
    th_k = git(pr_conf.r.root, "rev-parse", "HEAD")
    a_conf = pr_conf.assess(checks=green(th_k, completed=pr_conf.r.t - 30 * 3600), now=pr_conf.r.t + 200 * 3600)
    check("E106 unconfirmed owner veto expires at fuse_hours (24h here), while a replayer-reproduced veto never expires",
          "OWNER_VETO" in codes(a_active) and bool(a_active.facts.get("active_fuses"))
          and a_expired.eligible and bool(a_expired.facts.get("expired_fuses"))
          and "OWNER_VETO" in codes(a_conf) and bool(a_conf.facts.get("active_fuses")),
          (a_active.reasons, a_expired.reasons, a_conf.reasons))

    # Bad configs: short constitutional fuse, invalid fuse_hours, invalid family name.
    bad_af = [
        dict(CONST, constitutional=dict(CONST["constitutional"], fuse_hours=12), watched=dict(CONST["watched"], fuse_hours=24)),
        dict(WATCHED, actor_families={"bob": "NotValid!"}),
        dict(WATCHED, watched=dict(WATCHED["watched"], fuse_hours=0)),
    ]
    bad_codes = [codes(PR(merge=m).assess()) for m in bad_af]
    check("E107 constitutional.fuse_hours < watched.fuse_hours, bad fuse_hours, and bad actor_families are refused as BASE_CONFIG",
          all(c == {"BASE_CONFIG"} for c in bad_codes), bad_codes)

    # E108: Fuse and brake agree: an expired unconfirmed veto does not cause enforce_brakes to revert after merge;
    # a fresh veto inside the brake or a replayer-reproduced old veto DOES open a revert.
    brake_cfg = dict(WATCHED,
                     watched=dict(WATCHED["watched"], window_hours=48, solo_window_hours=72, fuse_hours=24),
                     presence={"login": "owner-login", "days": 14, "since": NOW - 30 * 86400})
    setup_replayer = lambda s: (setup_acceptors(s), s.r.profile["roles"].update({"replayer": ["eve"]}), s.r.write_config())
    fb = PR(merge=brake_cfg, before_base=setup_replayer)
    fb.r.attest("carol", fb.head_v)
    t_veto = fb.r.t
    fb.r.put("dave", "challenge", {"target": fb.head_v, "statement": "unconfirmed hold"}, refs=[fb.head_v], at=t_veto)
    fb.r.commit("owner unconfirmed veto")
    th_fb = git(fb.r.root, "rev-parse", "HEAD")
    done_fb = t_veto - 60
    still_blocked = fb.assess(checks=green(th_fb, completed=done_fb), now=t_veto + 23 * 3600, present=True)
    ready_after_fuse = fb.assess(checks=green(th_fb, completed=done_fb), now=t_veto + 24 * 3600, present=True)
    until_fb = t_veto + 24 * 3600 + 48 * 3600
    git(fb.r.root, "checkout", "-q", "master")
    git(fb.r.root, "merge", "-q", "--no-ff", "feature",
        "-m", f"Merge pull request #7\n\nwarrant-gate brake until {until_fb}: #7 head version {fb.head_v}")
    rb_exp = GT.Base(fb.r.root, git(fb.r.root, "rev-parse", "HEAD"))

    class BrakeGH:
        def __init__(self):
            self.calls, self.pulls_opened = [], []

        def pull(self, n):
            return {"number": n, "labels": []}

        def api(self, path, method="GET", body=None, pages=False):
            self.calls.append((path, method, body))
            if path == "pulls" and method == "POST":
                self.pulls_opened.append(body)
            if path.startswith("tags"):
                return [[]]
            return {"sha": "e" * 40}

        def dispatch(self, w, b):
            self.calls.append(("dispatch", w, b))

    gh_exp = BrakeGH()
    brakes_after_exp = GT.enforce_brakes(fb.r.root, rb_exp, gh_exp, [], now=t_veto + 25 * 3600)

    # Fresh unconfirmed veto inside brake still triggers revert.
    fb.r.put("dave", "challenge", {"target": fb.head_v, "statement": "fresh brake veto"}, refs=[fb.head_v], at=t_veto + 26 * 3600)
    rb_fresh = GT.Base(fb.r.root, fb.r.commit("fresh veto in brake"))
    gh_fresh = BrakeGH()
    brakes_fresh = GT.enforce_brakes(fb.r.root, rb_fresh, gh_fresh, [], now=t_veto + 27 * 3600)

    # Confirmed (replayer-reproduced) old veto past fuse_hours STILL triggers revert during brake.
    fc = PR(merge=brake_cfg, before_base=setup_replayer)
    fc.r.attest("carol", fc.head_v)
    t_c = fc.r.t
    ch_c = fc.r.put("dave", "challenge", {"target": fc.head_v, "statement": "confirmed brake veto"}, refs=[fc.head_v], at=t_c)
    fc.r.put("eve", "attest", {"target": ch_c, "on": fc.head_v, "verdict": "reproduces"}, refs=[ch_c, fc.head_v], at=t_c + 60)
    fc.r.commit("confirmed veto")
    git(fc.r.root, "checkout", "-q", "master")
    git(fc.r.root, "merge", "-q", "--no-ff", "feature",
        "-m", f"Merge pull request #7\n\nwarrant-gate brake until {t_c + 72 * 3600}: #7 head version {fc.head_v}")
    rb_conf = GT.Base(fc.r.root, git(fc.r.root, "rev-parse", "HEAD"))
    gh_conf = BrakeGH()
    brakes_conf = GT.enforce_brakes(fc.r.root, rb_conf, gh_conf, [], now=t_c + 30 * 3600)

    check("E108 fuse and brake agree: expired unconfirmed veto merges without post-merge revert flap, while a fresh veto "
          "inside the brake or a reproduced old veto still reverts",
          "OWNER_VETO" in codes(still_blocked) and ready_after_fuse.eligible
          and brakes_after_exp == [] and not gh_exp.pulls_opened
          and len(brakes_fresh) == 1 and len(gh_fresh.pulls_opened) == 1
          and len(brakes_conf) == 1 and len(gh_conf.pulls_opened) == 1,
          (still_blocked.reasons, ready_after_fuse.reasons, brakes_after_exp, brakes_fresh, brakes_conf))

if __name__ == "__main__":
    sys.exit(run_sections([
        closure_cases,
        shadow_cases,
        unreadable_cases,
        interpreter_cases,
        eligible_cases,
        store_cases,
        ended_key_cases,
        schema_cases,
        tail_cases,
        catch_up_cases,
        lineage_cases,
        verdict_cases,
        check_cases,
        merge_cases,
        watched_cases,
        constitution_cases,
        brake_cases,
        solo_record_cases,
        awaited_check_cases,
        family_awaited_cases,
        silence_cases,
        presence_cases,
        notice_owner_cases,
        codex_356_cases,
        refresh_cases,
        own_tiers_cases,
        rules_cases,
        rules_revert_cases,
        rules_revert_merge_cases,
        ended_brake_cases,
        ended_label_cases,
        orphan_revert_cases,
        revert_ci_cases,
        source_tip_cases,
        after_merge_cases,
        prerelease_cases,
        revert_pending_cases, take_back_cases,
        selection_gate_cases,
        witness_cases, crossed_cases, window_end_cases, public_signature_cases,
    ]))
