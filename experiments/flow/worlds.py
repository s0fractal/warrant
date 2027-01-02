#!/usr/bin/env python3
"""Random flows: does a person's yes do what the page said it would?

    PYTHONPATH=. python experiments/flow/worlds.py [SECONDS] [SEED]

Each world is a store that agents, one or two owners and a meter filed at random into, with what the schemas allow and the page's authors did not think of: a guard of two, a spend under a guard, a record
of another schema whose members have our names. Where the page offers a yes, the yes is given, and what came about is read beside what was promised. Written after one review of Codex found five
faults of this page (#982); on the code it read, this finds three of them in a minute. What it cannot see: two writers at once, and whether a sentence is understood.
"""
import collections
import json
import random
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from flow_test import F, Flow, KEYS, R, Refused, Repo     # noqa: E402

WEEK = 7 * 86400


def _guarded(w, actor, schema, body, refs, lineage=None, quorum=1):
    """A record with a guard of our own on it, which `flow.py file` would not write and the store takes."""
    Repo(w.root).file(actor, KEYS[actor], [R.record("entity", actor, 0, body, schema=schema, lineage=lineage, guard=R.guard(quorum, [F.OWNER], {"verdict": "accept"}), refs=refs)])


def build(seed):
    """(the flow of a seed, whether it has two owners)."""
    rng, w = random.Random(seed), Flow()
    now, nxt, far = (F.cycle_of(time.time() + n * WEEK) for n in (0, 1, 3))
    two = rng.random() < .4
    if two:
        doc = w.root / ".warrant" / "v3.json"
        cfg = json.loads(doc.read_text())
        cfg["profile"]["roles"][F.OWNER].append("eve")
        doc.write_text(json.dumps(cfg))
    P, S, G = [w.aim], [], []

    def leaf(i):
        rep = Repo(w.root).report()
        v = next(lin["leaf"] for lin in rep["lineages"].values() if i in lin["versions"])
        return v, dict(rep["_recs"][v]["body"]), rep["_recs"][v]["actor"]

    def step(k, yes):
        if k == "purpose":
            P.append(w.purpose(f"p{len(P)}", state=rng.choice(["named", "open"]), serves=[] if rng.random() < .3 else [rng.choice(P)], yes=yes))
        elif k == "source":
            S.append(w.source(rng.choice([7200, 36000, 10001]), cycle=rng.choice([now, now, nxt]), until=rng.choice([now, nxt, far]), yes=yes, currency=rng.choice(["s", "s", "usd"])))
        elif k == "stop":
            F.stop(w.root, "dave", KEYS["dave"], rng.choice(P + G + S), "stop")
        elif k == "no" and (it := w.figure(now)["asks"]["items"]):
            F.no(w.root, "dave", KEYS["dave"], rng.choice(it)["version"], "no")
        elif k == "amount" and S:
            v, b, who = leaf(rng.choice(S))
            w.put(who, "source@1", dict(b, amount=rng.choice([3600, 20000])), v, yes)
        elif k == "give" and S:
            G.append(w.grant(rng.choice(S), rng.choice([1000, 3000, 5000, 7000]), to=rng.choice(["alice", "bob"]), serves=rng.choice(P), until=rng.choice([now, nxt]),
                             floor=rng.choice([0, 0, 900]), ceiling=rng.choice([None, None, 5000]), yes=yes))
        elif not G:
            return
        elif k == "pass":
            a = rng.choice(G)
            _, b, _ = leaf(a)
            G.append(w.grant(a, rng.choice([2000, 5000, 9000]), to="bob", state="passed", actor=b["to"], until=b["until"], serves=rng.choice(P)))
        elif k == "share":
            v, b, who = leaf(rng.choice(G))
            b["share_bp"] = rng.choice([1000, 3000, 5000, 7000, 9000])
            if rng.random() < .2 and b["state"] == "given":
                b["state"] = "withdrawn"
            w.put(who, "grant@1", b, v, yes and b["state"] == "given")
        elif k == "share of two" and two:
            v, b, who = leaf(rng.choice(G))
            if b["state"] == "given":
                _guarded(w, who, "grant@1", dict(b, share_bp=rng.choice([1000, 4000])), sorted({b["from"], b["serves"]}), v, 2)
        elif k == "spend":
            w.spend(rng.choice(G), rng.choice([60, 1800, 9000, 20000]), cycle=now)
        elif k == "run":
            w.spend(rng.choice(G), None, limit=rng.choice([None, 600, 7200]), cycle=now)
        elif k == "guarded spend":
            g = rng.choice(G)
            _guarded(w, "carol", "spend@1", {"state": "measured", "grant": g, "cycle": now, "currency": "s", "amount": 700, "limit": None, "what": "work", "by": "alice", "unplanned": None}, [g])
        elif k == "note":
            if "note@1" not in Repo(w.root).report()["schemas"]:
                Repo(w.root).file("dave", KEYS["dave"], [R.record("schema", "dave", 0, {"name": "note@1", "fields": {"state": "str", "share_bp": "str"}, "states": {"open": F._BY_OWNER}, "closed": [], "successors": {}})])
            _guarded(w, "alice", "note@1", {"state": "open", "share_bp": "half"}, [])
    for _ in range(rng.randint(3, 14)):
        try:
            step(rng.choice(["purpose", "source", "source", "give", "give", "give", "pass", "share", "share", "share", "share of two", "spend", "spend", "run", "amount", "stop", "no", "guarded spend", "note"]), rng.random() < .6)
        except Refused:                     # a wrong thing to file: the world goes on without it
            pass
    return w


def broken(w):
    """(what the yes came to: none, refused, took; the promises of the page that did not hold)."""
    now = F.cycle_of(time.time())
    f = w.figure(now)
    asks, out = f["asks"], []
    offered = "flow.py yes" in F.page(f)
    F.text(f)
    if offered != (bool(asks["items"]) and not asks["trouble"]):
        out.append("the page offers a yes where it says that it does not add up, or none where it does")
    if not asks["items"]:
        return "none", out
    try:
        F.yes(w.root, "dave", KEYS["dave"], asks["code"])
    except Refused as e:
        return "refused", out + ([f"the yes that was offered is refused: {e}"] if offered and "not of dave" not in str(e) else [])
    if not offered:
        out.append("a yes that was not offered was taken")
    g, rep = w.figure(now), Repo(w.root).report()
    here = {n["id"]: n for n in F._nodes(g)}
    out += [f"not in force after the yes: {x['says']}" for x in asks["items"] if rep["lineages"][x["id"]]["effective"] != x["version"]]
    out += [f"still asked after the yes: {x['says']}" for x in g["asks"]["items"]]
    out += [f"gets no more after the yes: {n['text']}" for n in F._nodes(f) if n["live"] and not here.get(n["id"], {"live": False})["live"]]
    if asks["since"]:
        h = g if asks["since"] == now else w.figure(asks["since"])
        live = [(s["currency"], k) for s in h["sources"] for k in s["grants"] if k["live"]]
        told = collections.Counter(x.split(" (")[0].split("-> ")[-1].split(": ")[-1].removesuffix(", as now") for x in asks["after"])
        if miss := collections.Counter(F.amount(k["in"], c) for c, k in live if k["in"]) - told:
            out.append(f"told {asks['after']}, and it is {dict(miss)}")
        for c, k in live:
            mine, rest = [x for x in asks["after"] if x.startswith(k["text"] + ": ")], F.room(h, k["id"])
            if len(mine) == 1 and "left this week" in mine[0] and (rest is None or f"({F.amount(max(0, rest), c)} of it left" not in mine[0]):
                out.append(f"told {mine[0]}, and what can be run is {rest}")
    fresh = [x for x in asks["items"] if any(rep["versions"][v]["guard"] == "MET" for v in rep["lineages"][x["id"]]["versions"] if v != x["version"])]
    if len(g["changed"]) != len(f["changed"]) + len(fresh):
        out.append(f"{len(fresh)} changed, and the week tells {g['changed']} after {f['changed']}")
    return "took", out


def main(seconds=60.0, seed=1):
    end, n, came, met = time.time() + float(seconds), 0, collections.Counter(), {}
    while time.time() < end:
        at = int(seed) * 1_000_000 + n
        n += 1
        try:
            how, out = broken(build(at))
        except Exception as e:              # the page fell, which is a promise too
            how, out = "fell", [repr(e)]
        came[how] += 1
        if out:
            met[at] = out
    print(f"{n} flows; the yes: {dict(came)}; promises broken in {len(met)}")
    for at, out in list(met.items())[:8]:
        print(f"  {at}: {' | '.join(out)[:400]}")
    return 1 if met else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
