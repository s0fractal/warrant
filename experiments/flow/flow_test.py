"""The nine rules of README.md and the launcher, each on a store of real signed records. The amounts are made up for
the cases: no number here is anybody's. tests/mutants.py names the cases that kill each change (FL...)."""
import contextlib
import datetime
import io
import json
import os
import random
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tests")]

import flow as F                                     # noqa: E402
import run as L                                      # noqa: E402
from warrant import records as R                     # noqa: E402
from warrant.repo import Repo                        # noqa: E402
from warrant.store import Refused, Store                    # noqa: E402
from world import KEYS, check, git, run_sections          # noqa: E402
from world import Repo as World                         # noqa: E402

W1, W2, W3 = "2027-W01", "2027-W02", "2027-W03"
ROLES = {"schema/author": ["dave"], F.OWNER: ["dave"], F.METER: ["carol"], "challenger": ["dave"]}      # dave is the person, carol the launcher, alice and bob agents


class Flow:
    """A store of a flow, and the short words the cases are told in."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "flow"
        self.root.mkdir()
        F.start(self.root, "example/flow", ROLES, {a: k.public for a, k in KEYS.items()}, KEYS["dave"])
        self.aim = self.purpose("the aim", state="named", yes=True)

    def put(self, actor, schema, body, lineage=None, yes=False):
        """A record of `actor`'s; `yes`: and the person's acceptance of it."""
        i = F.put(self.root, actor, KEYS[actor], schema, body, lineage)
        if yes:
            Repo(self.root).file("dave", KEYS["dave"], [R.record("attest", "dave", 0, {"target": i, "verdict": "accept"}, refs=[i])])
        return i

    def purpose(self, text, state="open", serves=(), lineage=None, yes=False, **kw):
        return self.put("alice", "purpose@1", dict(kw, state=state, text=text, serves=list(serves)), lineage, yes)

    def source(self, amount, currency="s", cycle=W1, until=W3, state="flowing", lineage=None, yes=True, **kw):
        return self.put("alice", "source@1", dict(kw, state=state, text="an example", currency=currency, amount=amount, cycle=cycle, until=until), lineage, yes)

    def grant(self, frm, bp, to="alice", serves=None, floor=0, ceiling=None, until=W3, state="given", actor="alice", lineage=None, yes=None):
        return self.put(actor, "grant@1", {"state": state, "from": frm, "serves": serves or self.aim, "to": to, "share_bp": bp, "floor": floor,
                                           "ceiling": ceiling, "until": until}, lineage, state == "given" if yes is None else yes)

    def spend(self, grant, amount, cycle=W1, currency="s", actor="carol", limit=None, unplanned=None):
        return self.put(actor, "spend@1", {"state": "running" if amount is None else "measured", "grant": grant, "cycle": cycle, "currency": currency,
                                           "amount": amount, "limit": limit, "what": "work", "by": "alice", "unplanned": unplanned})

    def figure(self, cycle=W1, **kw):
        return F.flow(Repo(self.root).report(), cycle, **kw)

    def node(self, g, cycle=W1, **kw):
        return F.find(self.figure(cycle, **kw), g)


def three(n):
    return n["in"], n["passed"], n["spent"], n["reserve"]


def nodes(f):
    todo = list(f["sources"])
    for n in todo:
        todo += n["grants"]
    return todo


def conserving_cases():
    w = Flow()
    S = w.source(1001)
    a, b = w.grant(S, 3333), w.grant(S, 3333, to="bob")
    c = w.grant(a, 5000, to="bob", state="passed", actor="alice")
    w.spend(a, 40)
    w.spend(c, 7)
    f = w.figure()
    check("FL1 (rule 1) at every node what came in is what went on, was spent and is left; a share is rounded down and what is lost by it stays with the giver",
          [three(F.find(f, x)) for x in (S, a, b, c)] == [(1001, 666, 0, 335), (333, 166, 40, 127), (333, 0, 0, 333), (166, 0, 7, 159)]
          and f["totals"] == {"s": {"in": 1001, "spent": 47, "reserve": 954, "apart": 0, "back": 0, "not_measured": 0}}, f)
    w.spend(c, 200)
    over = w.node(c)
    check("FL2 more spent than given is said, below zero, and takes nothing from another", three(over) == (166, 0, 207, -41) and "OVER" in F.text(w.figure())
          and three(w.node(a)) == (333, 166, 40, 127), over)

    rng, bad, kinds = random.Random(1), [], set()
    for n in range(12):                                 # stores made at random: whatever stands in them, nothing appears and nothing is lost
        w = Flow()
        dead = w.purpose("given up", "closed")
        given = [w.source(rng.randrange(1000), cur, cycle=rng.choice([W1, W1, W2])) for cur in ("s", "tok")]
        for _ in range(9):
            frm = rng.choice(given)
            top = frm in given[:2]
            given.append(w.grant(frm, rng.choice([1, 999, 3333, 5000, 9000]), to="alice", serves=rng.choice([w.aim, w.aim, dead]), floor=rng.choice([0, 0, 90]),
                                 ceiling=rng.choice([None, None, 50]), until=rng.choice([W3, W2]), state="given" if top else "passed"))
        for _ in range(8):
            w.spend(rng.choice(given[2:]), rng.choice([0, 5, 77, None]), currency=rng.choice(["s", "tok"]))
        f = w.figure()
        filed = [x["body"] for x in Repo(w.root).report()["_recs"].values() if x["schema"] == "spend@1"]
        for x in nodes(f):
            kinds.add((x["why"] or "live").split(":")[0].split(" of ")[0])
            if x["in"] != sum(k["in"] for k in x["grants"]) + x["spent"] + x["reserve"] or x["passed"] != sum(k["in"] for k in x["grants"]):
                bad.append((n, x))
        for cur in ("s", "tok"):
            t = f["totals"].get(cur, dict(F._ZERO))
            if t["spent"] + t["apart"] != sum(b["amount"] or 0 for b in filed if b["currency"] == cur) or t["in"] != t["spent"] + t["reserve"]:
                bad.append((n, cur, t))
    check("FL3 (rule 1) in stores made at random every node conserves, and each currency's spends are all found, on a grant or beside",
          bad == [] and len(kinds) >= 5, (bad[:2], kinds))


def shape_cases():
    w = Flow()
    S = w.source(1000, until=W2)
    longer, kid = w.grant(S, 1000, until=W3), w.grant(S, 5000, until=W2)
    passed = w.grant(kid, 10_000, to="bob", state="passed", actor="alice", until=W3)
    fits = w.grant(kid, 10_000, to="bob", state="passed", actor="alice", until=W1)
    foreign = w.grant(kid, 100, to="bob", state="passed", actor="bob", until=W1)
    straight = w.grant(S, 100, to="bob", state="passed", actor="alice", until=W1)
    f = w.figure()
    check("FL4 (rule 2) a grant that runs longer than what it is taken from gives nothing, and one within it does; it never has more than its giver",
          [F.find(f, x)["live"] for x in (longer, passed, fits)] == [False, False, True] and "longer than" in F.find(f, longer)["why"]
          and F.find(f, fits)["in"] == F.find(f, kid)["in"] == 500, f)
    check("FL5 only the actor a grant was given to passes it on, and only a person gives from a source",
          not F.find(f, foreign)["live"] and not F.find(f, straight)["live"] and "was not passed on by" in F.find(f, foreign)["why"]
          and "a person gives" in F.find(f, straight)["why"], f)
    given = w.grant(kid, 100, to="bob", until=W1)
    f = w.figure()
    check("FL28 nor does a person's acceptance give out of what is another's: under a grant its holder alone gives, by passing on",
          not F.find(f, given)["live"] and F.find(f, given)["why"] == F.find(f, foreign)["why"], F.find(f, given))
    draft, mine = w.grant(S, 1000, yes=False), w.source(10**6, yes=False)
    with contextlib.suppress(Refused):
        mine = F.put(w.root, "dave", KEYS["dave"], "source@1", {"state": "flowing", "text": "", "currency": "s", "amount": 5, "cycle": W1, "until": W1}) and None
    f = w.figure()
    check("FL6 a source or a grant from one that no person accepted is not in force", F.find(f, draft) is None and mine and F.find(f, mine) is None
          and f["totals"]["s"]["in"] == 1000, f)
    check("FL24 what waits for a person's yes is named with the command that says it", sorted(x["id"] for x in f["waiting"]) == sorted([draft, mine])
          and f"  {draft[:12]}  alice asks to give 'the aim': 0h01m40s a week, 10% of" in F.text(f) and "has not accepted" in L.may_start(Repo(w.root).report(), W1, {}, draft, "alice", 1, 0), F.text(f))
    more = w.grant(S, 9000, lineage=kid, until=W2, yes=False)
    f = w.figure()
    check("FL35 a change of what is in force is named too while it waits, and what is in force stays so until then",
          [(x["id"], x["version"]) for x in f["changes"]] == [(kid, more)] and f"  {more[:12]}  alice asks to change 'the aim': 0h08m20s a week, 50% of" in F.text(f)
          and w.node(kid)["in"] == 500, (f["changes"], F.text(f)))
    check("FL7 a grant ends with its last cycle, and a source flows in its own cycles only", str(w.node(fits, W2)["why"]).startswith("it ended")
          and w.figure(W3)["sources"] == [] and w.node(kid, W2)["live"], w.figure(W2))

    w = Flow()
    S = w.source(1000)
    a, b = w.grant(S, 6000), w.grant(S, 3000)
    was = [w.node(x)["in"] for x in (a, b)]
    w.source(200, lineage=S)
    now = [w.node(x)["in"] for x in (a, b)]
    c = w.grant(S, 1001)
    f = w.figure()
    check("FL8 (rule 3) another amount of a source moves every share of it, no grant touched", (was, now) == ([600, 300], [120, 60]), (was, now))
    check("FL9 (rule 3) shares that come to more than the whole give nothing to any of them, and it says so", all(not F.find(f, x)["live"] and "100.01% of" in F.find(f, x)["why"]
          for x in (a, b, c)) and F.find(f, S)["reserve"] == 200, f)
    w.grant(S, 1001, state="withdrawn", lineage=c)
    check("FL10 a share withdrawn is asked for no longer", w.node(a)["in"] == 120 and w.node(c)["why"] == "it was withdrawn", w.figure())

    w = Flow()
    S = w.source(1000)
    low, enough, held = w.grant(S, 1000, floor=101), w.grant(S, 1000, floor=100), w.grant(S, 5000, ceiling=30)
    under = w.grant(low, 10_000, state="passed", actor="alice")
    f = w.figure()
    check("FL11 (rule 4) a branch given less than its floor sleeps, with all under it; what it would have had stays with the giver and goes to no other",
          F.find(f, low)["asleep"] and not F.find(f, under)["live"] and F.find(f, enough)["in"] == 100 and F.find(f, held)["in"] == 30
          and three(F.find(f, S)) == (1000, 130, 0, 870), f)


def meaning_cases():
    w = Flow()
    S, T = w.source(1000), w.source(50, "tok")
    a, t = w.grant(S, 5000), w.grant(T, 10_000)
    w.spend(a, 10)
    w.spend(t, 20, currency="tok")
    w.spend(a, 999, currency="tok")
    f = w.figure()
    check("FL12 (rule 5) currencies are never added: each has its own totals, and a spend in another than its grant's stands beside",
          (f["totals"]["s"]["spent"], f["totals"]["tok"]["spent"], f["totals"]["tok"]["apart"]) == (10, 20, 999) and F.find(f, a)["spent"] == 10
          and f["apart"][0]["why"] == "its grant is in s", f)

    w = Flow()
    S = w.source(1000)
    a = w.grant(S, 5000)
    w.spend(a, 100)
    b = w.grant(a, 5000, state="passed", actor="alice")
    c = w.grant(b, 5000, state="passed", actor="alice")
    w.grant(c, 5000, state="passed", actor="alice", lineage=b)    # b now from c, and c from b
    w.spend(b, 5)
    w.spend(b, None, limit=300)
    f = w.figure()
    n, under = (F.find(f, x) or {"live": None, "why": "", "spent": None} for x in (b, c))
    check("FL13 (rule 6) a grant that a later version takes from something else gives nothing, in a circle or not, and what ran on it stays with its first giver",
          n["live"] is False and "something else at first" in n["why"] and under["live"] is False and (n["spent"], F.find(f, a)["passed"], F.room(f, a)) == (5, 5, 95) and f["idle"] == f["apart"] == [], f)
    v = Flow()

    def owners(*who):
        doc = json.loads((v.root / ".warrant" / "v3.json").read_text())
        doc["profile"]["roles"][F.OWNER] = list(who)
        (v.root / ".warrant" / "v3.json").write_text(json.dumps(doc))
    seen = []
    for direct in (True, False):            # the run is on the grant itself, or on one passed on twice from it
        owners("bob", "dave")
        S = v.source(100)
        g = v.grant(S, 10_000, yes=False)
        Repo(v.root).file("bob", KEYS["bob"], [R.record("attest", "bob", 0, {"target": g, "verdict": "accept"}, refs=[g])])
        low = g if direct else v.grant(v.grant(g, 10_000, to="alice", state="passed", actor="alice"), 10_000, to="bob", state="passed", actor="alice")
        v.spend(low, None, limit=80)
        seen.append((v.node(g)["live"], F.room(v.figure(), low), len(v.figure()["waiting"])))
        owners("dave")                      # who accepted the grant is no owner now
        f = v.figure()
        n = F.find(f, g) or {"live": None}
        seen.append((n["live"], F.room(f, S), len(f["waiting"])))
    check("FL32 a grant whose acceptance no longer counts waits for another, and what runs on it, or under it, is held by its giver still",
          seen == [(True, 20, 0), (False, 20, 1), (True, 20, 0), (False, 20, 2)] and f["apart"] == [], (seen, f))
    next_, same = w.source(60, cycle=W2, until=W2, back=W1), w.source(500, cycle=W1, until=W1, back=W1)
    w.source(700, cycle=W3, until=W2, back=W1)                  # ends before it begins
    f = w.figure()
    check("FL14 (rule 6) what a cycle's work brought back is counted to that cycle and flows in a later one; into its own it does not flow",
          f["totals"]["s"]["back"] == 60 and f["totals"]["s"]["in"] == 1000 and F.find(f, same) is None and w.node(next_, W2)["in"] == 60
          and "0h01m came back for 0h01m45s spent" in F.text(f), F.text(f))

    w = Flow()
    S = w.source(1000)
    x = w.purpose("x")
    y = w.purpose("y", serves=[x])
    w.purpose("x", serves=[y], lineage=x)
    step = w.purpose("a step", serves=[w.aim])
    deep = w.purpose("a step of it", serves=[y, step])
    alone = w.purpose("my own", state="named")                    # an agent says a person named it: nobody accepted it
    gx, gd, ga = (w.grant(S, 1000, serves=p) for p in (x, deep, alone))
    f = w.figure()
    check("FL15 (rule 7) work serves something only by a path that ends at what a person named: not in a circle, and not at what an agent calls so",
          [F.find(f, g)["live"] for g in (gx, gd, ga)] == [False, True, False] and "a person named" in F.find(f, gx)["why"], f)

    kid = w.grant(gd, 5000, state="passed", actor="alice", serves=w.aim)
    w.spend(gd, 30)
    w.spend(kid, 4)
    before = w.node(gd)
    w.purpose("a step", state="closed", lineage=step)
    f = w.figure()
    check("FL16 (rule 8) once what it serves was given up a grant issues nothing new, nor does what is taken from it; what was spent stays, and the rest is back with the giver",
          three(before) == (100, 50, 30, 20) and three(F.find(f, gd)) == (34, 4, 30, 0) and three(F.find(f, kid)) == (4, 0, 4, 0)
          and "gives nothing" in F.find(f, kid)["why"] and F.find(f, S)["reserve"] == 966 and not F.find(f, gd)["live"], f)
    w = Flow()
    S = w.source(1000)
    g = w.grant(S, 1000)
    was = w.node(g)["live"]
    Repo(w.root).file("dave", KEYS["dave"], [R.record("challenge", "dave", 0, {"target": w.aim, "statement": "it is met"}, refs=[w.aim])])
    f = w.figure()
    check("FL23 (rule 8) an objection to what a person named stops it as an end does", was and F.find(f, g)["why"] == "it is CHALLENGED" and F.find(f, S)["reserve"] == 1000, f)
    far = w.purpose("a goal of another store", "named", yes=True, elsewhere="ab" * 32)
    g = w.grant(S, 1000, serves=far)
    said = [w.node(g, outside=o) for o in ({"ab" * 32: "open"}, {"ab" * 32: "withdrawn"}, {})]
    check("FL17 (rule 8, 9) a purpose that stands for a goal elsewhere lives while that goal is open there; one that was not seen is not taken for open",
          [n["live"] for n in said] == [True, False, False] and "is withdrawn" in said[1]["why"] and "not seen" in said[2]["why"], said)

    w = Flow()
    S = w.source(1000)
    a = w.grant(S, 5000)
    w.spend(a, 100)
    w.spend(a, None, limit=60)
    w.spend(None, None, unplanned="it burned")
    w.spend(None, 9, unplanned="it burned too")
    w.spend(a, 1, actor="alice")                                  # the agent's own word for what it took
    f = w.figure()
    n = F.find(f, a)
    check("FL18 (rule 9) what was not measured is said to be so, never counted as nothing; its limit is held", (n["spent"], n["not_measured"], n["held"], F.left(n)) == (100, 1, 60, 340)
          and f["totals"]["s"]["not_measured"] == 2 and "more was spent than this says" in F.text(f) and "1 not measured" in F.text(f), F.text(f))
    check("FL19 what was spent on no grant has its own line and its reason, and only a meter's word is counted", [(x["amount"], x["why"]) for x in f["apart"]
          if x["amount"]] == [(9, "unplanned: it burned too")] and [x["why"] for x in f["ignored"]] == ["no meter signed it"]
          and "spent on no grant: 0h00m09s" in F.text(f), F.text(f))
    v = Flow()
    g = v.grant(v.source(100), 10_000)
    runs, tells = v.spend(g, None, limit=30), v.spend(g, 40)
    for x in (runs, tells):
        Repo(v.root).file("dave", KEYS["dave"], [R.record("challenge", "dave", 0, {"target": x, "statement": "look again"}, refs=[x])])
    f = v.figure()
    n = F.find(f, g)
    seen = [(n["spent"], n["held"], F.room(f, g))]
    base = Repo(v.root).store.lines()
    sides = []
    for took in (12, 25):                   # two branches, each with its own next version of what runs
        Repo(v.root).store.write_lines(base)
        F.put(v.root, "carol", KEYS["carol"], "spend@1", {"state": "measured", "grant": g, "cycle": W1, "currency": "s", "amount": took, "limit": 30, "what": "work", "by": "alice", "unplanned": None}, runs)
        sides += Repo(v.root).store.lines()
        g_ = F.find(v.figure(), g)
        seen.append((g_["spent"], g_["held"], F.room(v.figure(), g)))
    Repo(v.root).store.write_lines(sorted(set(sides)))
    split = v.figure()
    seen.append((F.find(split, g)["spent"], F.find(split, g)["held"], F.room(split, g)))
    check("FL29 to object to what was taken, or runs, gives none of it back: it is counted and said to be in doubt; its meter's next version settles it, and of two the most is held",
          seen == [(40, 30, 30), (52, 0, 48), (65, 0, 35), (40, 25, 35)] and [x["why"] for x in f["doubted"]] == ["it is CHALLENGED"] * 2 and f["ignored"] == split["waiting"] == []
          and F.text(f).count("in doubt") == 2 and [x["spend"] for x in split["doubted"] if "two next" in x["why"]] == [runs], (seen, f["doubted"], split["doubted"]))
    seen = {}
    for unit in ("s", "tok"):                 # a run whose meter said that it is on another grant, and then two things of what it took (Codex 8f38efd7 on WAR-21)
        for sides_ in (((1, 60), (1, 75)), ((0, 60), (1, 75))):
            v = Flow()
            ab = v.grant(v.source(100), 10_000), v.grant(v.source(100, currency=unit), 10_000)
            body = {"state": "running", "cycle": W1, "currency": "s", "amount": None, "limit": 80, "what": "work", "by": "alice", "unplanned": None, "grant": ab[0]}
            runs = v.put("carol", "spend@1", body)
            moved = v.put("carol", "spend@1", dict(body, grant=ab[1], currency=unit), runs)
            base, both = Repo(v.root).store.lines(), []
            for on, took in sides_:
                Repo(v.root).store.write_lines(base)
                v.put("carol", "spend@1", dict(body, state="measured", amount=took, grant=ab[on], currency=("s", unit)[on]), moved)
                both += Repo(v.root).store.lines()
            Repo(v.root).store.write_lines(sorted(set(both)))
            f = v.figure()
            seen[unit, sides_[0][0]] = [F.room(f, g) for g in ab], f["apart"], len(f["doubted"])
    check("FL36 (rules 5 and 9) of a run with two next versions each grant that one of them names holds the most they say of it, in that grant's own currency; one that neither names any more holds nothing",
          seen == {(u, 1): ([100, 25], [], 1) for u in ("s", "tok")} | {(u, 0): ([40, 25], [], 2) for u in ("s", "tok")}, seen)
    v = Flow()
    source = v.source(100)
    g = v.grant(source, 10_000)
    again = v.grant(source, 10_000, lineage=g)
    runs = v.spend(g, None, limit=80)
    base, both = Repo(v.root).store.lines(), []
    for on, took in ((g, 60), (again, 75)):
        Repo(v.root).store.write_lines(base)
        v.put("carol", "spend@1", {"state": "measured", "grant": on, "cycle": W1, "currency": "s", "amount": took, "limit": 80, "what": "work", "by": "alice", "unplanned": None}, runs)
        both += Repo(v.root).store.lines()
    Repo(v.root).store.write_lines(sorted(set(both)))
    check("FL38 (rule 9) two versions of one grant are one grant: the two last versions of a run that name one each hold the greater on it, and not both (Codex on #940)", F.room(v.figure(), g) == 25, F.room(v.figure(), g))
    seen = {}
    for name, says in {"one": [(-5, 30)], "a limit too": [(-5, -1)], "its limit alone": [(12, -1)], "both of two": [(-5, 30), (-9, 25)], "one of two": [(-5, 30), (12, 30)]}.items():
        v = Flow()                            # antigravity's challenge on WAR-21: two versions below zero gave the grant all of it back
        g = v.grant(v.source(100), 10_000)
        runs = v.spend(g, None, limit=30)
        base, both = Repo(v.root).store.lines(), []
        for took, most in says:
            Repo(v.root).store.write_lines(base)
            v.put("carol", "spend@1", {"state": "measured", "grant": g, "cycle": W1, "currency": "s", "amount": took, "limit": most, "what": "work", "by": "alice", "unplanned": None}, runs)
            both += Repo(v.root).store.lines()
        Repo(v.root).store.write_lines(sorted(set(both)))
        f = v.figure()
        seen[name] = F.find(f, g)["spent"], F.room(f, g), len(f["doubted"]), len(f["ignored"])
    check("FL37 (rule 9) a meter's number below zero measures nothing and gives nothing back: the run's limit is held, or, where that is below zero too, no other run is promised anything",
          seen == {"one": (0, 70, 1, 0), "a limit too": (0, None, 1, 0), "its limit alone": (12, 88, 1, 0), "both of two": (0, 70, 1, 0), "one of two": (0, 70, 1, 0)}, seen)
    seen = []
    for said_ in ({"amount": 40, "limit": 80}, {"amount": None, "limit": 80}, {"limit": 80}, {"amount": None}, {}):       # what a record leaves out, it says nothing of
        v = Flow()
        g = v.grant(v.source(100), 10_000)
        runs = v.spend(g, None, limit=80)
        base, sides = Repo(v.root).store.lines(), []
        for more in ({"amount": 25}, said_):
            Repo(v.root).store.write_lines(base)
            raw(v.root, "carol", "spend@1", dict(more, state="measured", grant=g, cycle=W1, currency="s", what="work", by="alice"), runs)
            sides += Repo(v.root).store.lines()
        Repo(v.root).store.write_lines(sorted(set(sides)))
        try:
            seen.append(F.room(v.figure(), g))
        except KeyError as e:
            seen.append(repr(e))
    check("FL33 a last version that gives no amount holds its limit, and one that gives neither leaves nothing to promise, said to be nothing or left out", seen == [60, 20, 20, None, None], seen)
    v = Flow()
    S = v.source(100)
    g = v.grant(S, 10_000)
    v.spend(g, None, limit=30), v.spend(g, 40)
    base, sides = Repo(v.root).store.lines(), []
    for bp in (9000, 8000):
        Repo(v.root).store.write_lines(base)
        v.grant(S, bp, lineage=g, yes=False)
        sides += Repo(v.root).store.lines()
    Repo(v.root).store.write_lines(sorted(set(sides)))
    f = v.figure()
    n = F.find(f, g) or dict.fromkeys(("live", "why", "spent"))
    check("FL31 nor is what was taken on a grant with two next versions: it gives nothing, and its giver holds what runs on it",
          (n["live"], n["why"], n["spent"], f["sources"][0]["reserve"], F.room(f, S)) == (False, "it has two next versions", 40, 60, 30) and f["waiting"] == f["apart"] == [], F.text(f))
    one, other = World(), World()
    goal = one.entity("alice", "obligation@1", {"state": "open", "statement": "work", "serves": []})
    other.store.write_lines(one.store.lines())
    seen = [F.beside([one.root, other.root])]
    one.put("alice", "challenge", {"target": goal, "statement": "stop"}, refs=[goal])
    seen += [F.beside(x) for x in ([one.root, other.root], [other.root, one.root])]
    check("FL30 of two copies of the store a goal lies in, the one that objects decides, in whatever order they are named", seen == [{goal: "open"}, {goal: "CHALLENGED"}, {goal: "CHALLENGED"}], seen)
    w.spend(a, None)
    check("FL20 a run under way without a limit leaves nothing that could be promised", F.left(w.node(a)) is None, w.node(a))

    w = Flow()
    p, S = w.purpose("a short one", serves=[w.aim]), w.source(100)
    a = w.grant(S, 10000)
    b = w.grant(a, 8000, state="passed", to="bob", serves=p)
    c = w.grant(b, 5000, state="passed", actor="bob", to="carol", serves=p)
    w.spend(b, None, limit=30)
    w.spend(c, None, limit=40)
    before = F.left(w.node(a))
    w.purpose("a short one", state="closed", lineage=p)
    ended = w.node(a)
    w.spend(c, None)
    check("FL25 (rule 8, 9) what still runs under a grant that ended is held against the nearest one above that lives, through all that ended between",
          (before, ended["held"], F.left(ended), F.left(w.node(a))) == (20, 70, 30, None), (before, ended, w.node(a)))
    told, at = {}, F.ends(W1) - 1000
    for how in ("runs", "took it", "no limit"):                   # a run of 80 under a share of 80, cut to 10 while it ran
        w = Flow()
        a = w.grant(w.source(100), 10000)
        b = w.grant(a, 8000, state="passed", to="bob")
        w.spend(b, 80 if how == "took it" else None, limit=80 if how == "runs" else None)
        w.grant(a, 1000, state="passed", to="bob", lineage=b)
        c = w.grant(a, 9000, state="passed", to="carol")          # and all that this freed passed on
        told[how] = [three(w.node(b)), three(w.node(c)), [L.may_start(Repo(w.root).report(), W1, {}, c, "carol", n, at) is None for n in (20, 21)]]
        d = w.grant(c, 10000, state="passed", actor="carol", to="dave")
        told[how].append([L.may_start(Repo(w.root).report(), W1, {}, d, "dave", n, at) is None for n in (20, 21)])
    check("FL27 (rule 9) a share cut while a run held it is not promised again, to the giver nor to those it passes the rest on to, while the run goes on and once it took it",
          told == {"runs": [(10, 0, 0, 10), (90, 0, 0, 90)] + [[True, False]] * 2, "took it": [(10, 0, 80, -70), (90, 0, 0, 90)] + [[True, False]] * 2,
                   "no limit": [(10, 0, 0, 10), (90, 0, 0, 90)] + [[False, False]] * 2}, told)
    w = Flow()
    a = w.grant(w.source(100), 10000)
    bare = [R.record("entity", "carol", 0, dict(b, cycle=W1, currency="s", what="work", by="alice"), "spend@1", refs=[b["grant"]] if "grant" in b else [])
            for b in ({"state": "measured", "amount": 12, "grant": a}, {"state": "measured", "amount": 5}, {"state": "running", "grant": a})]
    for x in bare:
        Repo(w.root).file("carol", KEYS["carol"], [x])
    f = None
    with contextlib.suppress(KeyError):
        f = w.figure()
    n = f and F.find(f, a)
    check("FL26 what a record may leave out it may leave out: it reads as said to be nothing",
          n is not None and (n["spent"], n["held"], [x["amount"] for x in f["apart"]]) == (12, None, [5]), f)
    again = [json.dumps(w.figure()) for _ in range(2)]
    told = None
    with contextlib.suppress(Refused):
        told = w.figure("2027-W53")
    check("FL21 the same records give the same figure, and a cycle that is no week is refused", again[0] == again[1] and told is None and F.is_cycle("2026-W53"), told)


def _hold(recs, lin):
    """What the spend of lineage `lin` takes from its source, told apart from flow.py: the most that one of its last versions says; None: no limit."""
    last = [recs[v]["body"] for v in lin["versions"] if not any(recs[x]["lineage"] == v for x in lin["versions"])]
    each = [b.get("limit") if b["state"] == "running" or b.get("amount") is None else b["amount"] for b in last]
    return None if None in each else max(each)


def raw(root, actor, schema, body, lineage=None):
    """File a record as another tool may: what `body` leaves out stays left out, which F.put would write as null."""
    r = F.entity(schema, body, lineage)
    return Repo(root).file(actor, KEYS[actor], [dict(r, body=body)])[0]


def _taken(rep):
    """{source: what each run and each spend ever taken from it holds}, by the first version of every record."""
    recs, out = rep["_recs"], {}
    root_of = {v: L for L, lin in rep["lineages"].items() for v in lin["versions"]}
    for first, lin in sorted(rep["lineages"].items(), key=lambda x: recs[x[0]]["at"]):
        if lin["schema"] == "spend@1":
            at = root_of[recs[first]["body"]["grant"]]
            while recs[at]["schema"] == "grant@1":
                at = root_of[recs[at]["body"]["from"]]
            out.setdefault(at, []).append(_hold(recs, lin))
    return out


def promise_cases():
    """No source promises what it has not, whatever becomes of the records its runs stand on."""
    rng, bad, seen = random.Random(5), [], {"forks": 0, "lost": 0, "none": 0, "taken": 0, "started": 0}
    for n in range(40):
        w = Flow()
        repo, conf = Repo(w.root), w.root / ".warrant" / "v3.json"
        doc = json.loads(conf.read_text())
        doc["profile"]["roles"][F.OWNER] = ["bob", "dave"]
        conf.write_text(json.dumps(doc))
        S = [w.source(100, until=rng.choice([W1, W3])) for _ in range(2)]
        grants, spends = [], []

        def say(actor, schema, body, lineage=None, by=None):
            """The record of one of many hands: what may be left out sometimes is; None where the store refuses it."""
            body = {k: v for k, v in body.items() if v is not None or rng.random() < .5}
            try:
                i = raw(w.root, actor, schema, body, lineage)
            except Refused:
                return None
            if by:
                Repo(w.root).file(by, KEYS[by], [R.record("attest", by, 0, {"target": i, "verdict": "accept"}, refs=[i])])
            return i

        def step(act=None, on=None):
            """One act of somebody; `on`: the spend it settles."""
            act, near = act or rng.choice(["grant", "grant", "grant", "spend", "spend", "spend", "again", "settle", "doubt"]), [*S, *grants]
            if act in ("grant", "again") and (act == "grant" or grants):
                frm, old = rng.choice(near), rng.choice(grants) if act == "again" else None
                given = frm in S
                i = say("alice", "grant@1", {"state": "given" if given else rng.choice(["passed", "passed", "withdrawn"]), "from": frm, "serves": w.aim, "to": "alice",
                                             "share_bp": rng.choice([3000, 5000, 10_000]), "floor": 0, "ceiling": rng.choice([None, 60]), "until": rng.choice([W1, W1, W3])},
                        old, rng.choice(["bob", "dave"]) if given else None)
                grants.extend([i] if i and not old else [])
            elif act == "spend" and grants:
                took = rng.choice([None, None, 5, 20])
                i = say("carol", "spend@1", {"state": "running" if took is None else "measured", "grant": rng.choice(grants), "cycle": W1, "currency": "s", "amount": took,
                                             "limit": rng.choice([None, 10, 10, 10, 30]), "what": "x", "by": "alice", "unplanned": None})
                spends.extend([i] if i else [])
            elif act == "settle" and spends:
                x = on or rng.choice(spends)
                g = Repo(w.root).report()["_recs"][x]["body"]["grant"]
                say("carol", "spend@1", {"state": "measured", "grant": g, "cycle": W1, "currency": "s", "amount": rng.choice([None, 3, 12]), "limit": rng.choice([None, 9]), "what": "x",
                                         "by": "alice", "unplanned": None}, x)
            elif act == "doubt" and grants + spends:
                x = rng.choice(grants + spends)
                Repo(w.root).file("dave", KEYS["dave"], [R.record("challenge", "dave", 0, {"target": x, "statement": "?"}, refs=[x])])
        for _ in range(8):
            step()
        base, sides, known = repo.store.lines(), [], (list(grants), list(spends))
        for _ in range(2):                  # two branches, united line by line
            repo.store.write_lines(base)
            grants[:], spends[:] = known    # one branch does not see the other's
            step("settle", known[1][0] if known[1] else None)        # the same run told of in both
            step(), step()
            sides += Repo(w.root).store.lines()
        repo.store.write_lines(sorted(set(sides)))
        if rng.random() < .5:
            doc["profile"]["roles"][F.OWNER] = ["dave"]
            conf.write_text(json.dumps(doc))
        rep = Repo(w.root).report()
        seen["forks"] += sum(bool(lin["forks"]) for lin in rep["lineages"].values())
        seen["lost"] += len(w.figure()["waiting"])
        grants, was = [L for L, lin in rep["lineages"].items() if lin["schema"] == "grant@1"], _taken(rep)
        F.text(w.figure())
        for g in rng.sample(grants, len(grants)):       # each in turn starts the longest run it may
            f = w.figure()
            at, room = F.find(f, g), F.room(f, g) if F.find(f, g) else None
            if at and at["live"] and room and room > 0:
                w.spend(g, None, limit=room)
                seen["started"] += 1
        for s, each in _taken(Repo(w.root).report()).items():
            old = was.get(s, [])
            seen["none"] += None in each
            seen["taken"] += len(old)
            if None in old and len(each) > len(old) or None not in each and len(each) > len(old) and sum(each) > 100:
                bad.append((n, s[:8], old, each[len(old):]))
    check("FL34 (rules 1 and 9) in stores made at random, split in two and united, with what was agreed to doubted, moved or lost: if everyone starts the longest run they may, "
          "no source gives more than it has", bad == [] and all(x > 5 for x in seen.values()), (bad[:4], len(bad), seen))


def person_cases():
    """What an outsider met who set the experiment up for a small team (2027-01-01)."""
    w = Flow()
    src = w.source(36000)
    news, bills = w.purpose("the newsletter", "named", yes=True), w.purpose("the invoices", "named", yes=True)
    a, b = w.grant(src, 7000, "alice", news), w.grant(src, 2000, "bob", bills)
    w.spend(a, 300), w.spend(b, 300), w.spend(None, 600, unplanned="asked in passing"), w.spend(a, None, limit=60)
    said = F.words(w.figure())
    check("FL39 the figure says first, in sentences, what each thing took of what it was meant to have, and what is left; what nobody named, what was given to nothing, and what still runs",
          said == ["the newsletter: 0h05m of 7h00m, 6h55m left (alice: work). Up to 0h01m more is held by what runs", "the invoices: 0h05m of 2h00m, 1h55m left (bob: work)",
                   "Given to nothing: 1h00m of 10h00m", "Beside all of that, on what you had not agreed to: 0h10m (work)", "Still running, or never came back: 1. What that takes is not in these numbers",
                   "Nothing waits for you"] and F.text(w.figure()).startswith(said[0]), said)
    wide, thin = w.grant(src, 6000, "bob", bills, lineage=b, yes=False), w.grant(src, 4000, "alice", news, lineage=a, yes=False)
    f = w.figure()
    acts, shown = f["order"], [x.split()[0] for x in F.words(f) if "asks to change" in x]
    lives = []
    for v in [x for x in acts if len(x) == 64]:
        Repo(w.root).file("dave", KEYS["dave"], [R.record("attest", "dave", 0, {"target": v, "verdict": "accept"}, refs=[v])])
        lives.append([w.node(g)["live"] for g in (a, b)])
    check("FL40 what waits for the person is given in the order that stops nobody: shares moved from one to another and accepted in that order stop nobody on the way",
          acts == [thin, wide] and shown == [thin[:12], wide[:12]] and lives == [[True, True]] * 2 and [w.node(g)["in"] for g in (a, b)] == [14400, 21600], (acts, lives))
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err, tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": os.path.realpath(home)}):
        seeds = {}
        for who in ("dave", "alice"):
            seeds[who] = Path(os.path.realpath(home)) / who
            seeds[who].write_text(KEYS[who].seed_hex())
        by = lambda who: ("--actor", who, "--key", str(seeds[who]), "--root", str(w.root))   # noqa: E731
        codes = [F.main(["stop", bills, "--why", "we stop this", *by("alice")]), F.main(["stop", bills[:12], "--why", "x", *by("dave")]), F.main(["stop", bills, "--why", "we stop this", *by("dave")]),
                 F.main(["file", "grant@1", json.dumps({"state": "given", "from": src, "serves": news, "to": "alice", "share_bp": 5000, "floor": 0, "until": W3}), "--lineage", a, *by("alice")])]
    told = err.getvalue()
    check("FL41 a person ends what an agent named, and its grant gives no more; who is no person here ends nothing, and the beginning of an id is answered with the whole",
          codes[:3] == [2, 2, 0] and "counts for nothing" in told and bills in told and "CHALLENGED" in str(w.node(b)["why"]) and w.node(a)["live"], (codes, told))
    check("FL42 a next version is filed on the last one, whichever version of it was named", codes[3] == 0 and [x["id"] for x in w.figure()["changes"]] == [a]
          and Repo(w.root).report()["_recs"][w.figure()["changes"][0]["version"]]["lineage"] == thin, (codes, out.getvalue(), told))
    bad = {}
    for k, (schema, body) in {"a member": ("purpose@1", {"state": "named", "name": "x"}), "a state": ("source@1", {"state": "given", "currency": "s", "amount": 1, "cycle": W1}),
                              "a unit": ("source@1", {"state": "flowing", "text": "t", "currency": "Hours", "amount": 10, "cycle": W1, "until": W1}), "a schema": ("aim@1", {"state": "named"})}.items():
        try:
            bad[k] = F.entity(schema, body) and None
        except Refused as e:
            bad[k] = str(e)
    check("FL43 a record with a member, a state, a schema or a unit that is not here is refused with those that are",
          "text, serves, elsewhere" in str(bad["a member"]) and "flowing or stopped" in str(bad["a state"]) and '"amount": 36000' in str(bad["a unit"]) and "purpose@1" in str(bad["a schema"]), bad)


def one_question_cases():
    """What a second outsider met (2027-01-01): the person signed ids that did not say what they were, and one yes, given as it was offered, stopped everybody."""
    now = F.cycle_of(time.time())
    end = F.cycle_of(time.time() + 21 * 86400)
    w, met = Flow(), []           # told once stdout is stdout again
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err, tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": os.path.realpath(home)}):
        for who in ("dave", "alice", "bob"):
            (Path(os.path.realpath(home)) / who).write_text(KEYS[who].seed_hex())

        def run(who, *argv):
            """(exit, stdout, stderr) of a command of `who`'s."""
            out.seek(0), out.truncate(), err.seek(0), err.truncate()
            code = F.main([*argv, "--root", str(w.root), *(("--actor", who, "--key", str(Path(os.path.realpath(home)) / who)) if argv[0] != "show" else ())])
            return code, out.getvalue().strip(), err.getvalue()

        def asked(who, schema, body, *more):
            return run(who, "file", schema, json.dumps(body), *more)[1]

        def asks():
            return F.flow(Repo(w.root).report(), now)["asks"]

        def has(*gs):
            f = F.flow(Repo(w.root).report(), now)
            return [(n["live"], n["in"]) if (n := F.find(f, g)) else None for g in gs]

        def grant(who, src, aim, bp, *more):
            return asked(who, "grant@1", {"state": "given", "from": src, "serves": aim, "to": who, "share_bp": bp, "floor": 0, "until": end}, *more)
        news = asked("alice", "purpose@1", {"state": "named", "text": "the newsletter"})
        src = asked("alice", "source@1", {"state": "flowing", "text": "agents' hours", "currency": "s", "amount": 36000, "cycle": now, "until": end})
        bills = asked("alice", "purpose@1", {"state": "named", "text": "the invoices"})
        a, b = grant("alice", src, news, 7000, "--why", "it goes out on Friday"), grant("bob", src, bills, 3000)
        first, page = asks(), run("dave", "show")[1]
        lines = Repo(w.root).store.lines()
        wrong = [run("alice", "yes", first["code"]), run("dave", "yes", "0" * 12)]
        kept = Repo(w.root).store.lines() == lines
        agreed = run("dave", "yes", first["code"], "--why", "as we said")
        start, after = has(a, b), run("dave", "show")[1]
        met.append(("FQ1 what waits is one question: each thing in words, with who asks, why, how much a week, through whom and until when, and what everybody has if it is agreed to",
              all(x in page for x in ("alice asks to add 'the newsletter' to the things you want done\n", "alice asks to put in \"agents' hours\": every week 10h00m, from ", f"until {F.day(end)}",
                                      "alice asks to give 'the newsletter': 7h00m a week, 70% of \"agents' hours\", worked on by alice", "because it goes out on Friday", "bob asks to give 'the invoices'", f"until {F.day(end)}. Why is not said\n",
                                      "With your yes, a week:\n  the newsletter: nothing -> 7h00m (7h00m of it left this week)\n  the invoices: nothing -> 3h00m (3h00m of it left this week)\n", f"flow.py yes {first['code']} --root {w.root} ")) and len(first["items"]) == 5 and first["trouble"] == [], page))
        met.append(("FQ2 one yes, by the code of what was shown, puts all of it in force; who is no person here gives none, nor does another code, and neither writes anything",
              agreed[0] == 0 and len(agreed[1].split()) == 5 and start == [(True, 25200), (True, 10800)] and "Nothing waits for you" in after and [x[0] for x in wrong] == [2, 2]
              and "counts for nothing" in wrong[0][2] and "is not what waits now" in wrong[1][2] and kept, (agreed, start, wrong, after)))

        more = grant("alice", src, news, 9000, "--lineage", a)
        greedy, told, lines = asks(), run("dave", "show")[1], Repo(w.root).store.lines()
        forced = run("dave", "yes", greedy["code"])
        kept = Repo(w.root).store.lines() == lines
        audit = asked("bob", "purpose@1", {"state": "named", "text": "the auditor"})
        half = asks()
        c = grant("bob", src, audit, 2000)
        refused = [run("alice", "no", more, "--why", "x"), run("dave", "no", more[:7], "--why", "x"), run("dave", "no", a, "--why", "x")]
        declined = run("dave", "no", more[:12], "--why", "the invoices need it")
        rest, page = asks(), run("dave", "show")[1]
        met.append(("FQ3 what would stop somebody, or give nothing, is not offered: it says who would get no more, or nothing, and why; a yes to it is refused all the same, and nothing is written",
              greedy["trouble"] != [] and f"all this takes 2h00m a week more than the 10h00m of \"agents' hours\". Somebody has to get less, and any one of these is enough:\n  say no to {more[:12]} ('the newsletter')\n  tell bob: \"ask for 1h00m a week (10%) for 'the invoices', not 3h00m\"\n" in told and "flow.py yes" not in told and forced[0] == 2 and "does not add up" in forced[2] and kept
              and has(a, b) == start and any("'the auditor' would get nothing" in x for x in rest["trouble"]), (greedy, told, forced, rest)))
        met.append(("FQ4 a no, with why, takes one thing out of the question, and who asked reads it; a person's alone, by 8 digits or more of what waits", declined[0] == 0 and [x[0] for x in refused] == [2, 2, 2]
              and f"Declined: alice asked to change 'the newsletter': 7h00m a week, 70% of \"agents' hours\" -> 9h00m a week, 90% of \"agents' hours\"; until {F.day(end)}, as before (the invoices need it)" in page
              and more not in [x["version"] for x in rest["items"]] and [x["version"] for x in rest["declined"]] == [more] and len(half["items"]) == 2, (declined, refused, page)))
        grant("alice", src, news, 5000, "--lineage", a)
        old, page = rest["code"], run("dave", "show")[1]
        late = run("dave", "yes", old)
        whole = asks()
        done = run("dave", "yes", whole["code"], "--why", "the auditor wrote")
        moved, page2 = has(a, b, c), run("dave", "show")[1]
        met.append(("FQ5 once the agent files what was missing the question adds up, under another code: the old one is refused, and the new one moves the share with nobody stopped; a declined version that was replaced is told no more",
              late[0] == 2 and "look again" in late[2] and whole["trouble"] == [] and whole["declined"] == [] and "With your yes, a week:\n  the newsletter: 7h00m -> 5h00m (5h00m of it left this week)\n  the invoices: 3h00m, as now\n  the auditor: nothing -> 2h00m (2h00m of it left this week)\n" in page
              and done[0] == 0 and moved == [(True, 18000), (True, 10800), (True, 7200)], (late, whole, done, moved)))
        run("dave", "stop", bills, "--why", "the accountant does it")
        page3, other = run("dave", "show")[1], F.flow(Repo(w.root).report(), F.cycle_of(time.time() + 7 * 86400))["changed"]
        met.append(("FQ6 what a person changed or stopped in a week is told with the week, and why where they said it; of no other week", "Changed this week: 'the newsletter': 7h00m a week, 70% of" in page2
              and "as before (the auditor wrote)" in page2 and "Changed this week: dave stopped 'the invoices': the accountant does it" in page3 and "as we said" not in page3 and other == [], (page2, page3, other)))

        before = F.cycle_of(time.time() - 7 * 86400)
        quiet = run("dave", "show")[1]
        w = Flow()
        old_src = w.source(7200, cycle=before, until=end)
        g = w.grant(old_src, 10000, until=end)
        w.spend(g, 60, cycle=before)
        monday = run("dave", "show")[1]
        named = run("dave", "show", "--cycle", now)[1]
        w.spend(g, 60, cycle=now)
        begun = run("dave", "show")[1]
        met.append(("FQ7 a week in which nothing was done yet opens on the one before, and names how to read all of it; not where a week is named, where something was done, or where the one before was as empty",
              monday.startswith(f"Last week, {F.day(before, False)} to {F.day(before)} (what was left is not carried over; more: flow.py show --cycle {before} --root {w.root}):\n  the aim: 0h01m of 2h00m") and f"This week, from {F.day(now, False)}, nothing was done yet:\nthe aim: 0h00m of 2h00m" in monday
              and not any("Last week" in x for x in (named, begun, quiet)), (monday, named, begun)))
        spot = Path(os.path.realpath(home)) / "new"
        bad = []
        for key in ("x", "a" * 63):
            out.seek(0), out.truncate(), err.seek(0), err.truncate()
            bad.append((F.main(["init", str(spot), "--name", "a/b", "--owner", f"dave={KEYS['dave'].public}", "--meter", f"carol={key}", "--key", str(Path(os.path.realpath(home)) / "dave")]), f"carol={key}" in err.getvalue(), spot.exists()))
        met.append(("FQ8 a public key that is none is named, before anything is made that the corrected command would trip over", bad == [(2, True, False)] * 2, (bad, err.getvalue())))
        G = w.grant(old_src, 5000, lineage=g, until=end)
        rep = Repo(w.root).report()
        w.spend(g, None, cycle=now, limit=600)
        rep = Repo(w.root).report()
        says = [L.may_start(rep, now, {}, g, "alice", n, time.time()) for n in (3000, 60)]
        met.append(("FQ9 a start that is refused for want of time says what is held by what runs, how much may start now and how to ask for more", G and says[1] is None
              and all(x in says[0] for x in ("has 0h49m left", "(0h10m is held by what runs)", "--limit up to 2940s", f"--lineage {g[:12]}", "--why")), says))
    for x in met:
        check(*x)


def one_question_edges_cases():
    """The corners of the one question: what it says of each member, whose word counts in it, and what it cannot add up."""
    now, later = (F.cycle_of(time.time() + n * 7 * 86400) for n in (0, 1))
    end, past = F.cycle_of(time.time() + 21 * 86400), F.cycle_of(time.time() - 7 * 86400)

    def word(w, who, target, verdict, reason):
        return Repo(w.root).file(who, KEYS[who], [R.record("attest", who, 0, {"target": target, "verdict": verdict, "reason": reason}, refs=[target])])[0]

    def says(w, *vs):
        met = {x["version"]: x["says"] for x in w.figure(now)["asks"]["items"]}
        return [met.get(v) for v in vs]
    w = Flow()
    full = [w.purpose("a part", "named", serves=[w.aim], elsewhere="ab" * 32), w.source(7200, cycle=now, until=end, back=past, yes=False)]
    full.append(w.grant(full[1], 2500, "bob", full[0], floor=600, ceiling=900, until=later, yes=False))
    told = says(w, *full)
    check("FQ10 what is asked names every member a person would agree to: what it serves, what it stands for elsewhere, the week it came back from, the floor and the ceiling",
          told == [f"add 'a part' to the things you want done: for 'the aim', stands for {'ab' * 6}", f"put in 'an example': every week 2h00m, from {F.day(now, False)}, until {F.day(end)}, back from {past}",
                   f"give 'a part': 0h30m a week, 25% of 'an example', worked on by bob, until {F.day(later)}, at most 0h15m, nothing when under 0h10m"]
          and F.day(now) == datetime.date.fromisocalendar(*map(int, now.split("-W")), 7).isoformat() and F.day(now, False) == datetime.date.fromisocalendar(*map(int, now.split("-W")), 1).isoformat()
          and F.day("soon") == "soon", told)
    w = Flow()
    src = w.source(7200, cycle=now, until=end)
    g = w.grant(src, 5000, until=end)
    v = w.grant(src, 5000, "bob", until=later, ceiling=60, lineage=g, yes=False)
    same = w.purpose("the aim", "named", lineage=w.aim, yes=False)
    change = says(w, v, same)
    check("FQ11 a change names what it changes and nothing else, each as it was and as it would be", change == [f"change 'the aim': worked on by alice -> bob; until {F.day(end)} -> {F.day(later)}; at most nothing -> 0h01m",
                                                                                                              "change 'the aim': nothing a person would see"], change)
    word(w, "bob", v, "because", "not by who asks"), word(w, "alice", v, "accept", "x"), word(w, "alice", v, "decline", "not a person")
    mine = [x["because"] for x in w.figure(now)["asks"]["items"]]
    word(w, "alice", v, "because", "first"), word(w, "dave", same, "decline", "")
    f = w.figure(now)
    bare = f["asks"]
    lines = F.words(f)
    check("FQ12 why it is asked is the word of who asks, and a no is a person's alone; a no that gives no reason is told without one", mine == [None, None] and [x["because"] for x in bare["items"]] == ["first"]
          and "Declined: alice asked to change 'the aim': nothing a person would see" in lines and f["changed"] == [], (mine, bare, lines))
    word(w, "dave", v, "reconsidered", "later"), Repo(w.root).file("bob", KEYS["bob"], [R.record("challenge", "bob", 0, {"target": g, "statement": "mine"}, refs=[g])])
    still = w.figure(now)
    check("FQ13 what one who is no person here objects to, or agrees to, is no change that a person made; another word of a person's than yes is none either", still["changed"] == [] and len(still["asks"]["items"]) == 1, still["changed"])
    Repo(w.root).file("dave", KEYS["dave"], [R.record("challenge", "dave", 0, {"target": v, "statement": "no"}, refs=[v])])
    stood = w.figure(now)["asks"]
    check("FQ14 a yes to what a person objects to would put nothing in force, and is not offered", any("is CHALLENGED" in x for x in stood["trouble"]), stood)

    w = Flow()
    nxt = w.source(3600, cycle=later, until=end)
    a = w.grant(nxt, 5000, until=end, yes=False)
    ahead = w.figure(now)["asks"]
    old = w.source(3600, cycle=past, until=past)
    b = w.grant(old, 5000, until=past, yes=False)
    gone = w.figure(now)["asks"]
    passed = w.grant(a, 5000, "bob", state="passed", until=end, yes=False)
    check("FQ15 a share of what begins next week adds up, and what everybody has then is told; one of what has ended gives nothing, and that is said", ahead["trouble"] == [] and ahead["after"] == ["the aim: nothing -> 0h30m", "given to nothing: 1h00m -> 0h30m"] and ahead["since"] == later
          and len(gone["trouble"]) == 1 and "would get nothing" in gone["trouble"][0] and b and passed, (ahead, gone))
    w = Flow()
    src = w.source(3600, cycle=now, until=end)
    g = w.grant(src, 10000, until=end)
    kid = w.grant(g, 5000, "bob", state="passed", until=end)
    cut = w.grant(src, 1000, until=now, lineage=g, yes=False)
    under = w.figure(now)["asks"]
    check("FQ16 whoever holds a share of a share is told of too, when the change above it would end theirs", len(under["trouble"]) == 1 and "longer than" in under["trouble"][0] and kid and cut, under)

    w, w2 = Flow(), Flow()
    none = []
    src = w.source(3600, cycle=now, until=end, yes=False)
    code = w.figure(now)["asks"]["code"]
    for how in ("unread", "beside", "none"):
        lines, was = Repo(w.root).store.lines(), F.read
        if how == "none":
            Repo(w.root).file("dave", KEYS["dave"], [R.record("attest", "dave", 0, {"target": src, "verdict": "accept"}, refs=[src])])
            lines = Repo(w.root).store.lines()

        def half(root, snap=None):
            rep, no = was(root, snap)
            return rep, [*no, "a store was not read"] if (how == "unread" if Path(root) == w.root else how == "beside") else no
        try:
            with mock.patch.object(F, "read", half):
                F.yes(w.root, "dave", KEYS["dave"], code, others=[w2.root] if how == "beside" else ())
            none.append((how, "agreed"))
        except (Refused, ValueError) as e:
            none.append((how, str(e)[-60:], Repo(w.root).store.lines() == lines))
    check("FQ17 a yes is refused where a store that decides whether it adds up was not read, and where nothing waits; nothing is written",
          [x[0] for x in none if x[-1] is True] == ["unread", "beside", "none"] and "was not read" in none[0][1] and "was not read" in none[1][1] and "nothing waits" in none[2][1], none)
    w = Flow()
    x = w.source(3600, cycle=now, until=end, yes=False)
    short = []
    for n in (7, 8):
        try:
            short.append(bool(F.no(w.root, "dave", KEYS["dave"], x[:n], "no")))
        except Refused:
            short.append(None)
    left = [F.find(w.figure(now), x), w.figure(now)["asks"]["items"]]
    w.purpose("quiet", "named")
    plain = [r for r in Repo(w.root).report()["_recs"].values() if r["kind"] == "attest" and r["actor"] == "alice"]
    check("FQ18 a no takes the first 8 digits of an id, and no fewer; what is filed with no why has no word beside it", short == [None, True] and left == [None, []] and plain == [], (short, left, plain))

    w = Flow()
    src = w.source(7200, cycle=now, until=end)
    more = w.source(14400, cycle=now, until=end, lineage=src, yes=False)
    half = w.grant(src, 5000, until=end, yes=False)
    asked = says(w, half)
    word(w, "dave", more, "decline", "no")
    without = says(w, half)
    last = w.source(3600, cycle=now, until=end, lineage=more, yes=False)
    word(w, "dave", last, "accept", "less of it"), word(w, "alice", last, "accept", "mine"), word(w, "dave", last, "because", "a note"), word(w, "dave", last, "decline", "too late")
    told = w.figure(now)["changed"]
    check("FQ22 a share is told of the amount that is asked for beside it, or of the one in force once that is declined", [x[0].split(", ")[0].split(": ")[1] for x in (asked, without)] == ["2h00m a week", "1h00m a week"], (asked, without))
    check("FQ23 a change is told once, by the yes of a person that made it, whatever was said of it after", told == ["'an example': every week 2h00m -> 1h00m (less of it)"], told)

    w = Flow()
    src = w.source(36000, cycle=now, until=end)
    a, b = w.grant(src, 7000, until=end), w.grant(src, 3000, "bob", until=end)
    w.spend(a, 600, cycle=now), w.spend(a, None, cycle=now, limit=300)
    c, d = w.grant(src, 2000, "bob", until=end, yes=False), w.grant(src, 1000, "bob", until=end, yes=False)
    two, both = w.figure(now)["asks"]["short"], F.words(w.figure(now))
    big = w.grant(src, 3500, "bob", until=end, lineage=b, yes=False)
    raised = w.figure(now)["asks"]["short"][0]["ways"]
    word(w, "dave", c, "decline", ""), word(w, "dave", d, "decline", "")
    wider = w.figure(now)["asks"]["short"]
    check("FQ24 what is given out twice is told as how much and who could make room by themselves: who holds more than that files it at less, with what is spent of it; a no where the one asked for takes that much more than it has",
          [(x["text"], x["has"], x["over"], x["ways"]) for x in two] == [("an example", "10h00m", "3h00m", ["tell alice: \"ask for 4h00m a week (40%) for 'the aim', not 7h00m\"; 0h10m of it is spent this week"])]
          and any("all this takes 3h00m a week more" in x for x in both) and not any("flow.py yes" in x for x in both)
          and [(x["over"], x["ways"]) for x in wider] == [("0h30m", ["tell alice: \"ask for 6h30m a week (65%) for 'the aim', not 7h00m\"; 0h10m of it is spent this week", f"say no to {big[:12]} ('the aim')"])] and len(raised) == 1 and raised[0].startswith("tell alice"), (two, wider, raised))
    less = w.grant(src, 6000, until=end, lineage=a, yes=False)
    word(w, "dave", big, "decline", "")
    after = w.figure(now)["asks"]["after"]
    w.spend(a, None, cycle=now)
    endless = w.figure(now)["asks"]["after"]
    check("FQ25 what a changed share has left this week is what was not spent and is not held by what runs; where a run has no limit nothing is said of it", less
          and after == ["the aim: 7h00m -> 6h00m (5h45m of it left this week)", "the aim: 3h00m, as now", "given to nothing: nothing -> 1h00m"] and endless[0] == "the aim: 7h00m -> 6h00m", (after, endless))
    w = Flow()
    src = w.source(36000, cycle=now, until=end)
    for who in ("alice", "bob"):
        w.grant(src, 6000, who, until=end)
    w.purpose("another", "named")
    was = w.figure(now)["asks"]
    small = Flow()
    s2 = small.source(36000, cycle=now, until=end)
    for bp in (5000, 5000, 100):
        small.grant(s2, bp, until=end)
    for bp in (4000, 4000):
        small.grant(s2, bp, "bob", until=end, yes=False)
    small.grant(s2, 10, "bob", until=F.cycle_of(time.time() + 70 * 86400), yes=False)
    none = [F.words(small.figure(now)), small.figure(now)["asks"]]
    check("FQ26 a giver whose shares were too many before any of this was asked keeps nobody from a yes to something else; where it takes more than one to make room that is said, and what else is wrong is said too",
          was["trouble"] == [] and was["short"] == [] and any("no one of them alone is enough" in x for x in none[0]) and none[1]["short"][0]["ways"] == [] and any(x.startswith("  And 'the aim' would get nothing: it runs to") for x in none[0]), (was, none))
    w = Flow()
    nxt = w.source(3600, cycle=later, until=end)
    for bp in (6000, 7000):
        w.grant(nxt, bp, until=end, yes=False)
    then = w.figure(now)["asks"]["short"]
    w.put("alice", "spend@1", {"state": "measured", "grant": None, "cycle": now, "currency": "s", "amount": 5, "limit": None, "what": "x", "by": "alice", "unplanned": "x"})
    front, whole = F.page(dict(w.figure(now), not_read=["far: away"]), "here"), F.text(dict(w.figure(now), not_read=["far: away"]))
    check("FQ27 what begins next week is told when it is too much then; the page tells that something was not counted or not read, and how to read every id", len(then) == 1 and then[0]["over"] == "0h18m" and len(then[0]["ways"]) == 2
          and "1 not counted: see --all\n" in front and "NOT READ" in front and "NOT READ" in whole and "flow.py show --all --root here" in front and "cycle " not in front and f"cycle {now}" in whole, (then, front))

    weeks = {}
    for how in ("nothing", "apart", "running", "now apart", "now running"):
        w = Flow()
        s = w.source(3600, cycle=past, until=end)
        g = w.grant(s, 5000, until=end)
        c = now if how.startswith("now") else past
        if how.endswith("apart"):
            w.spend(None, 5, cycle=c, unplanned="x")
        elif how.endswith("running"):
            w.spend(g, None, cycle=c, limit=60)
        if how.startswith("now"):
            w.spend(g, 5, cycle=past)
        rep = Repo(w.root).report()
        weeks[how] = bool(F.last_week(rep, now, {}, F.flow(rep, now)))
    check("FQ19 what was done on no grant, or still runs, is something done, in the week before and in this one", weeks == {"nothing": False, "apart": True, "running": True, "now apart": False, "now running": False}, weeks)
    w = Flow()
    s = w.source(3600, cycle=now, until=end)
    g = w.grant(s, 10000, until=end)
    rep = Repo(w.root).report()
    free = L.may_start(rep, now, {}, g, "alice", 3601, time.time())
    w.spend(g, 3600, cycle=now)
    out_ = L.may_start(Repo(w.root).report(), now, {}, g, "alice", 1, time.time())
    check("FQ20 a start refused where nothing runs tells of nothing held, and where nothing is left it offers no smaller one", "is held" not in free and "--limit up to 3600s" in free and "start less" not in out_ and "0h00m left" in out_, (free, out_))


def guarded_cases():
    """A record that waits for a yes and that nobody is asked about: what was measured, and another schema."""
    w = Flow()
    g = w.grant(w.source(36000), 5000)
    body = {"state": "measured", "grant": g, "cycle": W1, "currency": "s", "amount": 900, "limit": None, "what": "work", "by": "alice", "unplanned": None}

    def waits(actor, schema, **kw):
        return Repo(w.root).file(actor, KEYS[actor], [R.record("entity", actor, 0, dict(body, **kw), schema=schema, guard=F._BY_OWNER, refs=[g])])[0]
    took = waits("carol", "spend@1")
    f = w.figure()
    n = F.find(f, g)
    check("FQ32 what a meter measured is counted, and in doubt, though it asks for a yes that nobody gave; it is no question, and the page stands", (n["spent"], n["reserve"]) == (900, 17100)
          and [(x["spend"], x["why"]) for x in f["doubted"]] == [(took, "no version of it is in force")] and f["asks"]["items"] == [] and "1 in doubt" in F.page(f), (n, f["doubted"], f["asks"]))
    Repo(w.root).file("dave", KEYS["dave"], [R.record("schema", "dave", 0, dict(F.SCHEMAS[3], name="note@1", fields=dict(F.SCHEMAS[3]["fields"], share_bp="str")))])
    for i in range(2):                      # its members may have our names and other types (Codex on #982)
        note = waits("alice", "note@1", share_bp="half", what=str(i))
    Repo(w.root).file("dave", KEYS["dave"], [R.record("attest", "dave", 0, {"target": note, "verdict": "decline", "reason": "no"}, refs=[note])])
    more = w.purpose("the next", "named")
    try:
        f = w.figure()
        met = [x["version"] for x in f["asks"]["items"]], f["asks"]["declined"], F.find(f, g)["spent"]
    except (KeyError, TypeError) as e:                   # it was read as a grant, and the page fell for everybody
        met = repr(e)
    check("FQ33 a record of another schema that waits for a person's yes is no part of the question", met == ([more], [], 900), met)


def put_in_force_cases():
    """What a yes puts in force is what was shown, all of it; what it leaves can be used; and the change is told once, as its doing."""
    now = F.cycle_of(time.time())

    def two():
        """A flow with two owners, dave and eve."""
        w = Flow()
        doc = w.root / ".warrant" / "v3.json"
        cfg = json.loads(doc.read_text())
        cfg["profile"]["roles"][F.OWNER].append("eve")
        doc.write_text(json.dumps(cfg))
        return w

    def accept(w, who, v, reason):
        Repo(w.root).file(who, KEYS[who], [R.record("attest", who, 0, {"target": v, "verdict": "accept", "reason": reason}, refs=[v])])

    def agree(w, who):
        try:
            return len(F.yes(w.root, who, KEYS[who], w.figure(now)["asks"]["code"]))
        except Refused as e:
            return str(e)

    def guards(w, *vs):
        rep = Repo(w.root).report()
        return [rep["versions"][v]["guard"] for v in vs]

    def moved(guard):
        """Two halves of a source, and both asked to change: one to 30%, under `guard`, the other to 70%."""
        w = two()
        s = w.source(36000, cycle=now, until=now)
        a, b = w.grant(s, 5000, until=now), w.grant(s, 5000, to="bob", until=now)
        cut = F.entity("grant@1", dict(Repo(w.root).report()["_recs"][a]["body"], share_bp=3000), a)
        cut["guard"] = guard
        return w, Repo(w.root).file("alice", KEYS["alice"], [cut])[0], w.grant(s, 7000, to="bob", until=now, lineage=b, yes=False)
    w, x, y = moved(R.guard(2, [F.OWNER], {"verdict": "accept"}))
    page, one = F.page(w.figure(now)), agree(w, "dave")
    held = guards(w, x, y)
    accept(w, "dave", x, "the first of two")
    half = w.figure(now)
    again, said = agree(w, "dave"), list(half["changed"])
    with mock.patch.object(time, "time", lambda t=time.time() + 5: t):       # in one second nobody can tell whose came last
        last = agree(w, "eve")
    check("FQ34 a yes that would put only some of it in force is not offered and not taken; who said theirs already is told that it takes another's, whose yes then takes all",
          "flow.py yes" not in page and "takes the yes of 2 more people" in page and "takes the yes of 2 more people" in str(one) and held == ["PENDING", "PENDING"]
          and "not of dave" in str(again) and half["asks"]["trouble"] == [] and said == [] and last == 2 and guards(w, x, y) == ["MET", "MET"], (page, one, held, again, said, last))
    told = w.figure(now)["changed"]
    check("FQ35 a change that took two is told once, by the yes that made them enough", len(told) == 2 and not any("the first of two" in t for t in told), told)
    pages = [F.page(moved(R.guard(1, [F.OWNER], {"verdict": "accept", "reason": "read"}))[0].figure(now))]
    w = Flow()                              # a purpose that is open asks for no yes, and its author may have it wait for one of the meter's
    part = F.entity("purpose@1", {"state": "open", "text": "a part", "serves": [w.aim]})
    part["guard"] = R.guard(1, [F.METER], {"verdict": "accept"})
    Repo(w.root).file("alice", KEYS["alice"], [part])
    pages.append(F.page(w.figure(now)))
    check("FQ36 what waits for something else than a person's yes is offered no yes, and says so", all("waits for something else than a person's yes" in p and "flow.py yes" not in p for p in pages), pages)

    w = two()
    a = w.purpose("first", "named")
    code = w.figure(now)["asks"]["code"]
    b, read, came = w.purpose("second", "named"), F.read, []

    def between(root, snap=None):
        """`read`; after the first, before the lock, eve declines the second, and the question is the first one again."""
        got = read(root, snap)
        if snap is None and not came:
            came.append(True)
            F.no(w.root, "eve", KEYS["eve"], b, "leave this one out")
        return got
    with mock.patch.object(F, "read", between):
        try:
            said = F.yes(w.root, "dave", KEYS["dave"], code)
        except Refused as e:
            said = str(e)
    check("FQ37 what a yes signs is what its code names, and nothing that was read before the lock and has left the question since", guards(w, a, b) == ["PENDING", "PENDING"] and "look again" in str(said), (guards(w, a, b), said))

    w = Flow()
    s = w.source(36000, cycle=now, until=now)
    a, b = w.grant(s, 5000, until=now), w.grant(s, 5000, to="bob", serves=w.purpose("second", serves=[w.aim]), until=now)
    w.spend(a, 18000, cycle=now)
    w.grant(s, 1000, until=now, lineage=a, yes=False)
    w.grant(s, 9000, to="bob", serves=Repo(w.root).report()["_recs"][b]["body"]["serves"], until=now, lineage=b, yes=False)
    shown = w.figure(now)["asks"]["after"]
    agree(w, "dave")
    check("FQ38 what a greater share has left this week is what can be run on it: what its giver is over by for another is not in it", shown[0] == "second: 5h00m -> 9h00m (5h00m of it left this week)" and F.room(w.figure(now), b) == 18000, shown)

    w = Flow()
    s = w.source(36000, cycle=now, until=now)
    F.stop(w.root, "dave", KEYS["dave"], s, "wait for the invoice")
    w.source(36000, cycle=now, until=now, lineage=s, yes=False)
    asked = w.figure(now)["asks"]["items"][0]["says"]
    agree(w, "dave")
    told = w.figure(now)["changed"]
    check("FQ39 what a person stopped and let go on again in one week is told as both", asked == "change 'an example': as it was, after it was stopped"
          and sorted(told) == ["'an example': as it was, after it was stopped", "dave stopped 'an example': wait for the invoice"], (asked, told))


def worlds_cases():
    """Random flows, a few of them at each run: `worlds.py` has the rest."""
    import worlds
    came = {seed: worlds.broken(worlds.build(seed)) for seed in range(40)}
    bad = {seed: out for seed, (_, out) in came.items() if out}
    check("FQ40 in flows filed at random a yes does what the page said it would", not bad and sum(how == "took" for how, _ in came.values()) >= 5, bad or came)


def page_truth_cases():
    """Where the page could say what is not so, and no case looked (the mutants of 2027-01-01 that nobody noticed)."""
    now, later = (F.cycle_of(time.time() + n * 7 * 86400) for n in (0, 1))
    end, past = F.cycle_of(time.time() + 21 * 86400), F.cycle_of(time.time() - 7 * 86400)

    def says(w, *vs):
        met = {x["version"]: x["says"] for x in w.figure(now)["asks"]["items"]}
        return [met.get(v, "") for v in vs]
    w = Flow()
    src = w.source(3600, cycle=now, until=end)
    w.source(7200, cycle=now, until=end, lineage=src)
    g, h = w.grant(src, 2500, until=end), w.grant(src, 2500, "bob", until=end)
    both, top = w.grant(src, 3000, until=later, lineage=g, yes=False), w.grant(src, 2500, "bob", ceiling=60, until=end, lineage=h, yes=False)
    new = w.grant(src, 1000, "carol", until=end, yes=False)
    told = says(w, both, top, new)
    check("FQ28 a share is told of what its source has now, not of what it began with; `as before` is said of an end that stays where the share does not, and of no other change",
          ["0h36m a week, 30%" in told[0], "until" in told[0], "as before" in told[0], told[1], ": 0h12m a week, 10%" in told[2]] == [True, True, False, "change 'the aim': at most nothing -> 0h01m", True], told)
    w = Flow()
    src = w.source(3600, cycle=now, until=end)
    g = w.grant(src, 10000, until=end)
    took = w.spend(g, 3600, cycle=now)
    Repo(w.root).file("dave", KEYS["dave"], [R.record("challenge", "dave", 0, {"target": took, "statement": "not what I saw"}, refs=[took])])
    try:
        f = w.figure(now)
        seen = f["changed"], F.words(f)
    except KeyError as no:                                # the page fell on a record of what was spent, which holds none of a share's members
        seen = repr(no), []
    check("FQ29 an objection to what was measured is no change of what was agreed; what is used up to the last second has nothing left, and not more than it had",
          seen[0] == [] and any("1h00m of 1h00m, 0h00m left" in x for x in seen[1]), seen)
    w = Flow()
    src = w.source(3600, cycle=now, until=end)
    w.grant(src, 10000, until=end)
    only = w.purpose("a wish", "named")
    wish = F.words(w.figure(now))
    dead = w.source(3600, cycle=past, until=past)
    lost = w.grant(dead, 5000, until=past, yes=False)
    f = w.figure(now)
    page = F.words(f)
    at = page.index("There is no yes to give yet, for this is what it would do:") if "There is no yes to give yet, for this is what it would do:" in page else -1
    check("FQ30 what would give nothing is told under a sentence of its own, with who can mend it, and no yes is offered; a full source is not called too full; a yes that moves no share tells of none",
          f["asks"]["short"] == [] and at > 0 and page[at + 1].startswith("  'the aim' would get nothing: ") and page[at + 2] == "  An agent files what is missing, or you say no to one of them" and page[at - 3] == "Asked for:"
          and not any("flow.py yes" in x or "With your yes" in x for x in page) and only and lost
          and "Waits for your yes:" in wish and any("flow.py yes" in x for x in wish) and not any("nothing ->" in x for x in wish), (page, wish))
    w.grant(src, 1000, "bob", until=end, yes=False)
    full = F.words(w.figure(now))
    with contextlib.redirect_stdout(io.StringIO()) as out:
        codes = [F.main(["show", "--root", str(w.root), "--json"])]
    got = json.loads(out.getvalue())
    with contextlib.redirect_stdout(io.StringIO()) as out:
        codes.append(F.main(["show", "--root", str(w.root), "--cycle", past, "--json"]))
    gone = json.loads(out.getvalue())
    check("FQ31 who has to speak to the others is said where too much is given out; `--json` is the whole figure and nothing beside it, of the week that is named",
          "  You have to tell them yourself. Once they have asked, this page offers the yes to all of it" in full and codes == [0, 0] and (got["cycle"], gone["cycle"]) == (now, past) and got["asks"]["short"] != [], (full, codes))


def sentence_cases():
    """What the sentences say where a part of the figure is missing, empty or over (every line of them that no case had asked for, 2027-01-01)."""
    w = Flow()
    none = F.words(w.figure())

    def beside(what, amount, currency="s"):
        return w.put("carol", "spend@1", {"state": "running" if amount is None else "measured", "grant": None, "cycle": W1, "currency": currency, "amount": amount,
                                          "limit": None, "what": what, "by": "alice", "unplanned": "asked"})
    beside("a", 60), beside("b", None), beside("c", 5, "tok")
    bare = F.words(w.figure())
    check("FL44 a week for which nothing was put in says so, and what was spent in it is told in each currency by itself",
          none == ["Nothing was put in for this week", "Nothing waits for you"] and bare[:2] == ["Beside all of that, on what you had not agreed to: 0h01m (a, b)", "Beside all of that, on what you had not agreed to: 5 tok (c)"]
          and "Nothing was put in for this week" in bare and any("never came back: 1." in x for x in bare), (none, bare))
    w = Flow()
    zero = w.source(0)
    a = w.grant(zero, 5000)
    w.grant(zero, 5000, "bob", w.purpose("idle", "named", yes=True))
    for what in "abcd":
        w.put("carol", "spend@1", {"state": "measured", "grant": a, "cycle": W1, "currency": "s", "amount": 60, "limit": None, "what": what, "by": "alice", "unplanned": None})
    for what in "xyzw":
        beside(what, 1)
    said = F.words(w.figure())
    said[:2] = sorted(said[:2], reverse=True)           # two that were given as much stand by their ids, which differ from run to run
    check("FL45 a source of nothing breaks no sentence and has nothing to give; the first three things done are named, of a grant and beside one, and that there were more is said",
          said[0].startswith("the aim: 0h04m of 0h00m, 0h04m more than it had (alice: ") and said[0].endswith(" ...)") and said[0].count(", ") == 3
          and said[1] == "idle: 0h00m of 0h00m" and not any("Given to nothing" in x for x in said) and any(x.endswith("(w, x, y ...)") for x in said), said)
    w = Flow()
    src = w.source(3600)
    gone, kept = w.purpose("gone", "named", yes=True), w.purpose("never begun", "named", yes=True)
    a, b = w.grant(src, 5000, "alice", gone), w.grant(src, 1000, "bob", kept)
    w.spend(None, None, unplanned="still running"), w.spend(None, 5, unplanned="in another currency", currency="tok")
    fresh = F.words(w.figure())
    w.spend(a, 60)
    for g, aim, bp in ((a, gone, 5000), (b, kept, 1000)):
        w.grant(src, bp, "alice" if g == a else "bob", aim, state="withdrawn", lineage=g, yes=True)
    ended = F.words(w.figure())
    check("FL46 before anything is spent no share of it is told; a grant that was ended is named only if something was spent on it, with why it gets no more and no share",
          fresh[0] == "gone: 0h00m of 0h30m" and ended[0].startswith("gone: 0h01m of ") and " left" not in ended[0] and "(alice: work). It gets no more: " in ended[0]
          and not any("never begun" in x for x in ended), (fresh, ended))
    z = Flow()
    whole = z.source(10000)
    had = z.grant(whole, 10000)
    less = z.grant(whole, 6000, lineage=had, yes=False)
    more = z.grant(whole, 4000, "bob", yes=False)
    order, live = z.figure()["order"], []
    for v in order:
        Repo(z.root).file("dave", KEYS["dave"], [R.record("attest", "dave", 0, {"target": v, "verdict": "accept"}, refs=[v])])
        live.append(z.node(had)["live"])
    check("FL48 a share moved from a grant to a new one is accepted in the order given with the old one flowing at every step", order == [less, more] and live == [True, True], (order == [more, less], live))
    one = w.grant(src, 100, yes=False)
    first = F.words(w.figure())
    two = w.source(5, lineage=src, yes=False)
    both = F.words(w.figure())
    check("FL47 one thing that waits is asked by itself, and the no that fits it is whole; two are asked as one", "Waits for your yes:" in first and f"flow.py no {one[:12]} " in first[-1]
          and "Waits for your yes, all of it as one:" in both and two[:12] in "".join(both) and "flow.py no ID " in both[-1], (first, both))
    w.put("alice", "source@1", {"state": "stopped", "text": "an example", "currency": "s", "amount": 3600, "cycle": W1, "until": W3}, two, yes=True)
    off = F.words(w.figure())
    check("FL48 of a source that was stopped nothing is said to be free to give", not any("Given to nothing" in x for x in off), off)
    w = Flow()
    spent, waits = w.spend(None, 5, unplanned="x"), w.purpose("not agreed to", "named")
    bad = {}
    for k, i in {"a spend": spent, "never in force": waits, "nothing": "0" * 64}.items():
        try:
            bad[k] = F.stop(w.root, "dave", KEYS["dave"], i, "why")
        except Refused as e:
            bad[k] = str(e)
    units = {}
    for u in F.TIME:
        try:
            units[u] = F.entity("source@1", {"state": "flowing", "text": "t", "currency": u, "amount": 1, "cycle": W1, "until": W1}) and None
        except Refused as e:
            units[u] = str(e)
    check("FL49 what is no purpose, source or grant in force is not stopped; every word for a span of time but `s` is refused as a currency",
          all("is no purpose, source or grant in force" in str(x) for x in bad.values()) and len(units) == 15 and all(units.values())
          and F.newest(Repo(w.root).report(), "0" * 64) == "0" * 64, (bad, units))
    forked = {"lineages": {"r": {"versions": ["r", "a", "b"], "leaf": None}}}
    check("FL50 a lineage with two last versions has none that is newest: the version named is taken, and not nothing, which would begin another", F.newest(forked, "a") == "a", F.newest(forked, "a"))


def hostile_cases():
    w = Flow()
    S = w.source(100)
    w.grant(S, 1000, to="alice\nTOTAL 0")
    w.spend(None, 5, unplanned="x\n\x1b[2JTOTAL 0")
    t = F.text(w.figure())
    check("FL22 no text of a record begins a line of its own or reaches the terminal as a command", "\x1b" not in t and not any(x.startswith("TOTAL") for x in t.split("\n")), t)


def launch_cases():
    now = time.time()
    c0, c2 = F.cycle_of(now), F.cycle_of(now + 14 * 86400)
    w = Flow()
    S = w.source(1000, cycle=c0, until=c2)
    a = w.grant(S, 5000, until=c2)
    py = [sys.executable, "-c"]
    sound = "import sys; sys.exit(3)"

    def go(command=None, grant=a, limit=60, by="alice", meter="carol", **kw):
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                return L.launch(w.root, meter, KEYS[meter], by, "a case", command or [*py, sound], grant, limit, grace=1, **kw)
            except Refused as e:
                return str(e)
            except (OSError, TypeError, IndexError, ValueError) as e:          # what no caller of the launcher is to meet
                return "BROKE", repr(e)

    def spends():
        rep = Repo(w.root).report()
        return {root: rep["_recs"][lin["effective"]]["body"] for root, lin in rep["lineages"].items() if lin["schema"] == "spend@1"}
    status, X = go()
    b = spends()[X]
    check("FR1 work under a living grant is run, and the launcher signs what it took and how it ended", status == 3 and b["state"] == "measured" and b["exit"] == 3
          and 0 < b["amount"] <= 10 and b["grant"] == a and w.node(a, c0)["spent"] == b["amount"], b)
    mark = w.root.parent / "ran"
    touch = [*py, f"open({str(mark)!r}, 'w')"]
    dead = w.purpose("given up", "closed")
    gd = w.grant(S, 100, serves=dead, until=c2)
    soon = w.grant(S, 5000 - 100, until=c0)
    count = len(spends())
    week = F.ends(c0) - int(now)
    said = {"more than is left": go(touch, limit=500), "for another": go(touch, by="bob"), "a dead purpose": go(touch, grant=gd, limit=1), "no limit": go(touch, limit=None), "a limit below zero": go(touch, limit=-5),
            "neither": go(touch, grant=None), "both": go(touch, unplanned="why"), "blank": go(touch, grant=None, unplanned="  "), "no meter": go(touch, meter="bob"), "no grant": go(touch, grant="ab" * 32)}
    check("FR2 it does not start without a grant that lives, a limit that fits what is left, and the actor it was given to; nothing is run and nothing filed",
          all(isinstance(x, str) for x in said.values()) and not mark.exists() and len(spends()) == count
          and "left in" in said["more than is left"] and "given to alice" in said["for another"] and "was closed" in said["a dead purpose"], said)
    rep = Repo(w.root).report()
    late = L.may_start(rep, c0, {}, soon, "alice", 100, F.ends(c0) - 99)
    check("FR3 a limit that would outrun the grant's end does not start", "before the limit would" in (late or "") and L.may_start(rep, c0, {}, soon, "alice", 100, F.ends(c0) - 100) is None,
          (late, week))
    status, X = go(touch, grant=None, limit=None, unplanned="nobody planned it")
    b = spends()[X]
    check("FR4 work nobody planned is run all the same, and says why", status == 0 and mark.exists() and (b["unplanned"], b["grant"]) == ("nobody planned it", None)
          and [x["why"] for x in w.figure(c0)["apart"]] == ["unplanned: nobody planned it"], b)
    left_ = w.root.parent / "left"
    child = f"import time; time.sleep(3); open({str(left_)!r}, 'w')"
    began = time.monotonic()
    status, X = go([*py, f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(30)"], limit=2)
    took = time.monotonic() - began
    stubborn = [*py, "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)"]
    hard = [(st, 1 <= spends()[Y]["amount"] <= n) for n in (1, 3) for st, Y in [go(stubborn, limit=n)]]
    short, _ = L.launch(w.root, "carol", KEYS["carol"], "alice", "x", [*py, "pass"], a, 8)       # shorter than the time an ending is given
    check("FR5 the limit ends the work, and what the work began with it, and its ending is within the limit too, though it does not listen; a short limit leaves time to work",
          status == L.LATE and took < 15 and spends()[X]["exit"] == L.LATE and 1 <= spends()[X]["amount"] <= 2 and hard == [(L.LATE, True)] * 2 and short == 0, (status, took, hard, short))
    time.sleep(max(0, 6 - (time.monotonic() - began)))
    check("FR6 nothing the work began goes on after the limit", not left_.exists(), "a child wrote after the end")
    never = [(st, *(spends().get(Y, {}).get(k) for k in ("state", "amount"))) for c in ("/no/such/command", "a\0b") for st, Y in [go([c])]]
    status, X = go([*py, "raise SystemExit(127)"])
    check("FR7 a command that could not begin is measured at nothing, and holds nothing; one that ran and ended with the same 127 took its time",
          never == [(127, "measured", 0)] * 2 and status == 127 and spends()[X]["amount"] >= 1, (never, status, spends()[X]))
    first = L.file(Repo(w.root), "carol", KEYS["carol"], {"state": "running", "grant": a, "cycle": c0, "currency": "s", "limit": 450, "what": "lost", "by": "alice"})
    said = go(limit=60)
    check("FR8 a run that never came back holds its limit: the next one is not promised the same time", isinstance(said, str) and "left in" in said and w.node(a, c0)["not_measured"] == 1, (first, said))
    turn, clock, read, to_file = F.ends(c0), [0.0], F.beside, L.file

    def slow(others, missed):
        clock[0] = turn + 1
        return read(others, missed)

    def waited(*x, **k):
        clock[0] = turn + 1
        return to_file(*x, **k)
    mark.unlink(missing_ok=True)
    n, turned = len(spends()), []
    for kw, at, name, took_long in (({}, F, "beside", slow), ({"grant": None, "limit": None, "unplanned": "nobody planned it"}, L, "file", waited)):
        clock[0] = turn - 61
        with mock.patch.object(L.time, "time", lambda: clock[0]), mock.patch.object(at, name, took_long):
            turned.append(go(touch, **kw))
    ahead = Flow()
    ahead_of = ahead.grant(ahead.source(1000, cycle=c0, until=c2), 5000, until=c2)
    trust, profile, _ = Repo(ahead.root).config()
    Repo(ahead.root).store.extend([dict(F.entity("spend@1", {"state": "measured", "grant": None, "cycle": c2, "currency": "s", "limit": None, "what": "x", "by": "alice", "unplanned": "x", "amount": 1,
                                                             "exit": 0}), actor="carol", at=turn + 5)], KEYS["carol"], trust, profile=profile, no_earlier=True)
    try:
        dated = L.launch(ahead.root, "carol", KEYS["carol"], "alice", "x", touch, ahead_of, 60)
    except Refused as e:
        dated = str(e)
    check("FR10 a week that turned while the store was read, or that the meter's own chain is past, starts nothing and is charged nothing",
          all(isinstance(x, str) and "ended before the work could begin" in x for x in [*turned, dated]) and not mark.exists() and len(spends()) == n, (turned, dated, n))
    write, took_to_write = Store.write_lines, [0]

    def slow_write(*x, **k):
        clock[0] += took_to_write[0]
        return write(*x, **k)
    late = []
    for took, unplanned in ((62, None), (2, None), (62, "nobody planned it")):
        own = Flow()                        # its chain is dated ahead of the clock from here on
        ends_first = own.grant(own.source(1000, cycle=c0, until=c2), 5000, until=c0)
        clock[0], took_to_write[0] = turn - 61, took
        with mock.patch.object(L.time, "time", lambda: clock[0]), mock.patch.object(Store, "write_lines", slow_write):
            try:
                said = L.launch(own.root, "carol", KEYS["carol"], "alice", "x", touch, None if unplanned else ends_first, None if unplanned else 60, unplanned=unplanned)
            except Refused as e:
                said = str(e)
        rep = Repo(own.root).report()
        late.append((said, [(x["state"], x["amount"], x.get("exit")) for x in (rep["_recs"][n["effective"]]["body"] for n in rep["lineages"].values() if n["schema"] == "spend@1")]))
    check("FR11 nor does it start when writing the promise down took it past the week or past the grant's end; the promise is settled at nothing",
          all(isinstance(x, str) and y == [("measured", 0, None)] for x, y in late) and "before the limit would" in late[1][0] and not mark.exists(), late)
    own = Flow()
    g = own.grant(own.source(100, cycle=c0, until=c2), 10000, until=c2)
    git(own.root, "init", "-q", "-b", "main")
    base = Repo(own.root).store.lines()
    own.spend(g, None, limit=80, cycle=c0)
    git(own.root, "add", ".warrant")
    git(own.root, "commit", "-qm", "the meter's")
    git(own.root, "branch", "stores/carol")
    Repo(own.root).store.write_lines(base)
    (own.root / ".warrant" / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "meter", "actors": ["carol"], "ref": "refs/heads/stores/carol"}]}))
    said = []
    for limit in (21, 20):
        try:
            said.append(L.launch(own.root, "carol", KEYS["carol"], "alice", "x", [*py, "pass"], g, limit)[0])
        except Refused as e:
            said.append(str(e))
    git(own.root, "add", ".warrant")
    git(own.root, "commit", "-qm", "it reads the meter's store")
    copy = own.root.parent / "copy"
    git(own.root, "clone", "-q", "--single-branch", str(own.root), str(copy))
    blind, held_, out = [], Repo(copy).store.lines(), io.StringIO()
    for at, gr, kw in ((copy, g, {}), (w.root, a, {"others": [copy]}), (copy, None, {"unplanned": "nobody planned it"})):
        try:
            blind.append(L.launch(at, "carol", KEYS["carol"], "alice", "x", [*py, "pass"], gr, 1, **kw)[0])
        except Refused as e:
            blind.append("cannot be told" in str(e) and "git fetch" in str(e))
        if gr == g:
            blind.append(Repo(copy).store.lines() == held_)
    with contextlib.redirect_stdout(out):
        F.main(["show", "--root", str(copy)])
        F.main(["show", "--root", str(own.root)])
    check("FR13 in a clone without the store its account lies in no work starts under a grant, here or for a goal kept there, and the figure says what was not read; unplanned work runs",
          blind == [True, True, True, 0] and out.getvalue().count("NOT READ") == 1, (blind, out.getvalue()))
    check("FR12 a run under way that only a source of the store holds is held too", "left in" in str(said[0]) and said[1] == 0, said)
    met = []
    for when in ("before", "between"):      # the goal's own store reads another, and an objection lies there
        far, near = World(git_init=True), Flow()
        goal = far.entity("alice", "obligation@1", {"state": "open", "statement": "work", "serves": []})
        base = far.store.lines()
        far.put("alice", "challenge", {"target": goal, "statement": "stop"}, refs=[goal])
        tip = far.commit("an objection")
        far.store.write_lines(base)
        (far.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": "alice", "actors": ["alice"], "ref": "refs/heads/stores/alice"}]}))
        aimed = near.grant(near.source(100, cycle=c0, until=c2), 10000, serves=near.purpose("other", "named", yes=True, elsewhere=goal), until=c2)
        fetch = lambda: git(far.root, "update-ref", "refs/heads/stores/alice", tip)       # noqa: B023, E731
        if when == "before":
            fetch()

        def late_file(*x, **k):
            fetch()                                                                       # noqa: B023
            return to_file(*x, **k)
        held_, seen = Repo(near.root).store.lines(), (bool(F.unread(far.root)), F.beside([far.root])[goal])
        with mock.patch.object(L, "file", late_file if when == "between" else to_file):
            try:
                L.launch(near.root, "carol", KEYS["carol"], "alice", "x", [*py, "pass"], aimed, 20, others=[far.root])
                met.append("started")
            except Refused as e:
                met.append((seen, "CHALLENGED" in str(e), Repo(near.root).store.lines() == held_))
    check("FR14 what a goal stands at in another store, and whether that store was read whole, are of one reading, made where the promise is let in", met == [((False, "CHALLENGED"), True, True), ((True, "open"), True, True)], met)
    seed = w.root.parent / "carol.seed"
    seed.write_text(KEYS["carol"].seed_hex())
    argv = ["--root", str(w.root), "--meter", "carol", "--key", str(seed), "--by", "alice", "--what", "x"]
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        codes = [L.main([*argv, "--grant", a[:12], "--limit", "5s", "--", *py, "import sys; sys.exit(4)"]), L.main([*argv, "--limit", "5s", "--", *touch]),
                 L.main([*argv, "--grant", a[:12], "--limit", "soon", "--", *touch]), L.main([*argv, "--unplanned", "x"])]
    check("FR9 the command line: the work's own exit code, and 2 with the reason when it was not started", codes == [4, 2, 2, 2] and err.getvalue().count("NOT STARTED") == 3, (codes, err.getvalue()))
    said = []
    for how in ("124 of its own", "settled by another session", "the promise too"):
        err, n = io.StringIO(), len(spends())
        mark.unlink(missing_ok=True)

        def twice(repo, meter, key, body, lineage=None, **kw):
            if lineage and how != "124 of its own":                                       # noqa: B023
                to_file(repo, meter, key, dict(body, amount=body["amount"] + 1), lineage)
            return to_file(repo, meter, key, body, lineage, **kw)
        with mock.patch.object(L, "file", twice), contextlib.redirect_stderr(err), mock.patch.object(L, "_turned", L._turned if how != "the promise too" else mock.Mock(side_effect=[None, "it turned"])):
            code = L.main([*argv, "--unplanned", "x", "--", *py, f"import sys; open({str(mark)!r}, 'w'); sys.exit(124)"])
        said.append((code, mark.exists(), err.getvalue().split(" it ")[0].strip(), "run this again" in err.getvalue(), len(spends()) - n))
    check("FR15 what ran and could not be written down is said to have run, and nobody is told to run it again; a command that exits with 124 was ended by no limit",
          said == [(124, True, "", False, 1), (125, True, "NOT WRITTEN DOWN", False, 1), (2, False, "NOT STARTED", False, 1)], said)
    mark.unlink(missing_ok=True)
    alive = f"import os, signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); open({str(mark)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
    fast = f"import sys; sys.path.insert(0, {str(HERE)!r}); import run; run.launch.__defaults__ = (*run.launch.__defaults__[:-1], 1); sys.exit(run.main())"
    p = subprocess.Popen([*py, fast, *argv, "--unplanned", "told to end", "--", *py, alive], stderr=subprocess.DEVNULL)
    until = time.monotonic() + 60
    while time.monotonic() < until and not (mark.exists() and mark.read_text()):
        time.sleep(0.05)
    for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        p.send_signal(sig)
        time.sleep(0.3)
    code = p.wait(60)
    try:
        os.kill(int(mark.read_text()), 0)
        gone = False
    except ProcessLookupError:
        gone = True
    except PermissionError:
        gone = False
    ended = [x for x in spends().values() if x["unplanned"] == "told to end"]
    check("FR16 a launcher that is told to end, in whatever way and however often, ends what it began first, and writes down what that took",
          code == 130 and gone and [(x["state"], x["amount"] > 0) for x in ended] == [("measured", True)], (code, gone, ended))


if __name__ == "__main__":
    sys.exit(run_sections([conserving_cases, shape_cases, meaning_cases, promise_cases, person_cases, one_question_cases, one_question_edges_cases, guarded_cases, put_in_force_cases, worlds_cases, page_truth_cases, sentence_cases, hostile_cases, launch_cases]))
