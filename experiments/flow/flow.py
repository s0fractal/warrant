"""The figure of a flow: what comes in, what each piece of work may take of it, and what it took. An experiment
(README.md; WAR-21), outside the core: it reads a Warrant 3 store of its own and adds nothing to Warrant.

    python3 experiments/flow/flow.py init DIR --name OWNER/NAME --owner ACTOR=PUBLIC --meter ACTOR=PUBLIC [--agent ACTOR=PUBLIC ...] --key SEED
    python3 experiments/flow/flow.py file SCHEMA JSON --root DIR --actor A --key SEED [--lineage ID]
    python3 experiments/flow/flow.py show --root DIR [--cycle 2027-W02] [--beside CHECKOUT ...] [--all | --json]
    python3 experiments/flow/flow.py yes CODE --root DIR --actor PERSON --key SEED [--why TEXT]
    python3 experiments/flow/flow.py no ID --why TEXT --root DIR --actor PERSON --key SEED

`flow(rep, cycle, outside)` is pure: the same records under the same rules give the same figure. The nine rules it keeps
are README.md's; each has a case in flow_test.py and mutants in tests/mutants.py (FL...)."""
import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]

from warrant import plain as PL             # noqa: E402
from warrant import records as R            # noqa: E402
from warrant import sources as SRC          # noqa: E402
from warrant.graph import reported         # noqa: E402
from warrant.repo import Failed, Repo, load_key       # noqa: E402
from warrant.shapes import hex_of, whole_of         # noqa: E402
from warrant.store import Refused, Store    # noqa: E402

OWNER, METER = "flow/owner", "flow/meter"
GIVING = ("purpose@1", "source@1", "grant@1")        # what a person agrees to; spend@1 is measured
WHOLE, DEEPEST = 10_000, 64                 # a share is in basis points of what its grantor was given
TIME = {"second", "seconds", "sec", "secs", "minute", "minutes", "min", "m", "hour", "hours", "h", "hr", "hrs", "day", "days"}      # a source in one of these no launched work could take from
CYCLE = re.compile(r"[0-9]{4}-W[0-9]{2}\Z")
_BY_OWNER = R.guard(1, [OWNER], {"verdict": "accept"})
SCHEMAS = [
    # what work is for. `named`: a person said so; `open`: it serves another; `elsewhere`: the goal or obligation it stands for in another store
    {"name": "purpose@1", "fields": {"state": "str", "text": "str", "serves": "refs", "elsewhere": "str?"},
     "states": {"named": _BY_OWNER, "open": None, "closed": None}, "closed": [], "successors": {}},
    # what comes in: `amount` in the smallest unit of `currency`, in every cycle from `cycle` to `until`; `back`: the earlier cycle whose work brought it
    {"name": "source@1", "fields": {"state": "str", "text": "str", "currency": "str", "amount": "int", "cycle": "str", "until": "str", "back": "str?"},
     "states": {"flowing": _BY_OWNER, "stopped": None}, "closed": [], "successors": {}},
    # a share of a source (`given`, by a person) or of a grant (`passed`, by the actor it was given to)
    {"name": "grant@1", "fields": {"state": "str", "from": "ref", "serves": "ref", "to": "str", "share_bp": "int", "floor": "int", "ceiling": "int?", "until": "str"},
     "states": {"given": _BY_OWNER, "passed": None, "withdrawn": None}, "closed": [], "successors": {}},
    # what was taken, by who measured it. `running`: begun and not measured yet; `limit`: the most it may take
    {"name": "spend@1", "fields": {"state": "str", "grant": "ref?", "cycle": "str", "currency": "str", "amount": "int?", "limit": "int?", "what": "str",
                                   "by": "str", "unplanned": "str?", "exit": "int?"},
     "states": {"running": None, "measured": None}, "closed": [], "successors": {}},
]


def cycle_of(at):
    """The ISO week (UTC) of a time in seconds."""
    y, w, _ = datetime.fromtimestamp(at, timezone.utc).isocalendar()
    return f"{y:04d}-W{w:02d}"


def ends(cycle):
    """The second a cycle ends; ValueError for a week its year does not have (strptime of Python 3.11 gives the next year's first)."""
    y, w = map(int, cycle.split("-W"))
    return int(datetime.fromisocalendar(y, w, 1).replace(tzinfo=timezone.utc).timestamp()) + 7 * 86400


def is_cycle(c):
    if not (isinstance(c, str) and CYCLE.match(c)):
        return False
    try:
        return bool(ends(c))
    except ValueError:                      # a week 53 of a year that has 52
        return False


def flow(rep, cycle, outside=None):
    """The figure of `cycle` (`_figure`), with what waits for a person as one question (`_asks`) and what a person changed in that cycle (`_changed`)."""
    f = _figure(rep, cycle, outside)
    return dict(f, asks=_asks(rep, cycle, outside, f), changed=_changed(rep, cycle))


def _figure(rep, cycle, outside=None):
    """The figure of `cycle` over the report of a store: {cycle, sources, apart, ignored, doubted, waiting, changes, order, idle, totals}.

    A node (a source or a grant): `in` = `passed` (to the grants under it) + `spent` (measured on it) + `reserve`. `in` of a
    node that is not live is what was already spent under it, so nothing new is issued and what was spent stays in
    sight. `reserve` may fall below zero: more was spent than given. `outside`: {id: state} of what a purpose stands
    for in other stores, as their readers see it; an id it lacks was not seen."""
    if not is_cycle(cycle):
        raise Refused(f"{cycle!r} is no cycle: an ISO week, as 2027-W02")
    recs, basis, roles = rep["_recs"], rep["_basis"], rep["_profile"]["roles"]
    root_of = {v: L for L, lin in rep["lineages"].items() for v in lin["versions"]}
    optional = {s["name"]: {k: None for k, t in s["fields"].items() if t.endswith("?")} for s in SCHEMAS}      # a record may leave these out (docs/V3.md §4)
    now, waiting, spent = {}, {}, []        # {lineage: (record, why it does not hold or None)} by schema; what has no version in force; [(lineage, record, why)] of what was taken
    for L, lin in rep["lineages"].items():
        v = lin["effective"]
        if lin["forks"] and basis.get(L) == "SIGNED":       # it gives nothing, and what was taken on it, or by it, is not forgotten
            why = "it has two next versions"
            if lin["schema"] == "spend@1":
                spent += [(L, x, why) for x in _split(recs, lin, optional["spend@1"], root_of)]
            else:
                now.setdefault(lin["schema"], {})[L] = (dict(recs[L], body={**optional.get(lin["schema"], {}), **recs[L]["body"]}), why)
        elif v is None or basis.get(v) != "SIGNED":
            why = "no version of it is in force"
            if lin["schema"] == "spend@1" and lin["leaf"] and basis.get(lin["leaf"]) == "SIGNED":       # a guard that waits hides nothing of what was taken
                r = recs[lin["leaf"]]
                spent.append((L, dict(r, body={**optional["spend@1"], **r["body"]}), why))
            else:
                waiting[L] = why
        else:
            r = dict(recs[v], body={**optional.get(lin["schema"], {}), **recs[v]["body"]})
            why = None if lin["reliance"] == "ELIGIBLE" else f"it is {lin['reliance']}"
            if lin["schema"] == "spend@1":
                spent.append((L, r, why))
            else:
                now.setdefault(lin["schema"], {})[L] = (r, why)
    for _, r, _ in spent:       # a grant that work ran on, or under, stays where it was, though what made it one no longer counts
        G = root_of.get(r["body"]["grant"])
        while G is not None and recs[G]["schema"] == "grant@1" and basis.get(G) == "SIGNED":
            if G in waiting:
                now.setdefault("grant@1", {})[G] = (dict(recs[G], body={**optional["grant@1"], **recs[G]["body"]}), waiting[G])
            G = root_of.get(recs[G]["body"]["from"])         # what it was first taken from: no circle
    purposes, sources, grants = (now.get(n, {}) for n in ("purpose@1", "source@1", "grant@1"))
    living = _living(purposes, root_of, outside or {})

    under, idle, taken = {}, {}, {G: root_of.get(recs[G]["body"]["from"]) for G in grants}        # `taken`: what each was taken from first, and for good
    for G, parent in sorted(taken.items()):
        if parent in sources or parent in grants:
            under.setdefault(parent, []).append(G)
        else:
            idle[G] = waiting.get(parent, "what it is taken from is not here")

    def not_in_force(G):
        """Why grant G gives nothing whatever its share comes to, or None."""
        r, why = grants[G]
        b, parent = r["body"], taken[G]
        above = (sources.get(parent) or grants.get(parent))[0]["body"]
        if why:
            return why
        if b["state"] == "withdrawn":
            return "it was withdrawn"
        if root_of.get(b["from"]) != parent:                    # what ran on it would leave the giver it was promised by
            return "it was taken from something else at first: file a grant of its own for this"
        if parent in grants and (b["state"] != "passed" or r["actor"] != above["to"]):
            return "it was not passed on by the one who was given what it is taken from"
        if parent in sources and b["state"] != "given":
            return "it was passed on by one who was not given what it is taken from: a person gives from a source"
        if not (0 < b["share_bp"] <= WHOLE and b["floor"] >= 0 and (b["ceiling"] is None or b["ceiling"] >= 0) and is_cycle(b["until"])):
            return "its share, floor, ceiling or end is out of bounds"
        if b["until"] > above["until"]:
            return f"it runs to {b['until']}, longer than what it is taken from ({above['until']})"
        return f"it ended with {b['until']}" if b["until"] < cycle else None

    def not_flowing(S):
        r, why = sources[S]
        b = r["body"]
        if why or b["state"] != "flowing":
            return why or "it was stopped"
        return _unsound(b) or (None if b["cycle"] <= cycle <= b["until"] else f"it flows from {b['cycle']} to {b['until']}")

    on, apart, ignored, doubted = {}, [], [], []
    currency = {}                           # {node: its source's currency}: what no source reaches has none
    todo = [(S, sources[S][0]["body"]["currency"], 0) for S in sorted(sources)]
    for n, cur, deep in todo:
        currency[n] = cur
        todo += [(k, cur, deep + 1) for k in under.get(n, ()) if deep < DEEPEST]
    for G in grants:
        if G not in currency:
            idle.setdefault(G, "no source reaches it, or it lies too deep")
    for X, r, why in sorted(spent, key=lambda x: x[0]):
        b = r["body"]
        if b["cycle"] != cycle:
            continue
        G = root_of.get(b["grant"], b["grant"])
        amount, limit = _took(b)
        item = {"spend": X, "what": b["what"], "by": b["by"], "currency": b["currency"], "amount": amount, "limit": limit, "grant": G, "unplanned": b["unplanned"]}
        if r["actor"] not in roles.get(METER, []):
            ignored.append(dict(item, why="no meter signed it"))
            continue
        why = why or ("it says less than nothing was taken, which measures nothing" if (amount, limit) != (b["amount"] if b["state"] == "measured" else None, b["limit"]) else None)
        if why:                             # it is counted all the same: to doubt what was taken gives none of it back (Codex on #906)
            doubted.append(dict(item, why=why))
        if G is None:
            apart.append(dict(item, why=f"unplanned: {b['unplanned']}"))
        elif currency.get(G) != b["currency"] or G not in grants:
            apart.append(dict(item, why=idle.get(G) or waiting.get(G) or (f"its grant is in {currency.get(G)}" if G in grants else "its grant is not here")))
        else:
            on.setdefault(G, []).append(item)

    def node(n, given, why):
        """The node `n`, given `given`, or None and why it is not live."""
        b = (sources.get(n) or grants.get(n))[0]["body"]
        kids = [k for k in under.get(n, ()) if k in currency]
        out = {k: not_in_force(k) for k in kids}
        asked = sum(grants[k][0]["body"]["share_bp"] for k in kids if out[k] is None)
        nodes = []
        for k in kids:
            kb, amount, asleep = grants[k][0]["body"], None, False
            no = out[k] or (f"what it is taken from gives nothing: {why}" if given is None else None)
            no = no or (f"more is given out than there is: {asked / 100:g}% of what it is taken from" if asked > WHOLE else None)
            no = no or living.get(root_of.get(kb["serves"]), "what it serves is not here")
            if no is None:
                amount = given * kb["share_bp"] // WHOLE
                amount = amount if kb["ceiling"] is None else min(amount, kb["ceiling"])
                if amount < kb["floor"]:
                    no, asleep = f"asleep: {amount} is under its floor of {kb['floor']}", True
            nodes.append(dict(node(k, None if no else amount, no), asleep=asleep, given=out[k] is None))
        mine = on.get(n, [])
        spent = sum(x["amount"] for x in mine if x["amount"] is not None)
        passed = sum(k["in"] for k in nodes)
        inflow = passed + spent if given is None else given
        blind = [x for x in mine if x["amount"] is None]
        # what runs on here, and what a grant under this one has promised or spent beyond its own: all of it, where that one no longer lives
        held = [x["limit"] for x in blind] + [_over(k) for k in nodes]
        P = root_of.get(b.get("serves")) if n in grants else None
        return {"id": n, "text": purposes[P][0]["body"]["text"] if P in purposes else b.get("text", ""), "currency": currency[n], "live": given is not None,
                "why": why, "to": b.get("to"), "share_bp": b.get("share_bp"), "until": b["until"], "in": inflow, "passed": passed, "meant": inflow - passed,
                "spent": spent, "reserve": inflow - passed - spent, "not_measured": len(blind),
                "held": None if None in held else sum(held), "did": sorted({x["what"] for x in mine}), "grants": nodes}
    figure = []
    for S in sorted(sources):
        why = not_flowing(S)
        figure.append(node(S, None if why else sources[S][0]["body"]["amount"], why))
    figure = [n for n in figure if n["live"] or n["in"] or _any(n, "not_measured")]

    totals = {}
    for n in figure:
        t = totals.setdefault(n["currency"], dict(_ZERO))
        t["in"] += n["in"]
        for key in ("spent", "reserve", "not_measured"):
            t[key] += _any(n, key)
    for x in apart:
        t = totals.setdefault(x["currency"], dict(_ZERO))
        t["apart"] += x["amount"] or 0
        t["not_measured"] += x["amount"] is None
    for S, (r, why) in sources.items():
        b = r["body"]
        if b["back"] == cycle and not why and b["state"] == "flowing" and not _unsound(b):       # what can flow in no week brings nothing back
            totals.setdefault(b["currency"], dict(_ZERO))["back"] += b["amount"]
    return {"cycle": cycle, "sources": figure, "apart": apart, "ignored": ignored, "doubted": doubted,
            "order": _order(rep, recs, waiting),
            "waiting": [{"id": L, "schema": rep["lineages"][L]["schema"], "version": rep["lineages"][L]["leaf"] or L} for L in sorted(waiting)],
            "changes": [{"id": L, "schema": lin["schema"], "version": lin["leaf"]} for L, lin in sorted(rep["lineages"].items())       # what is in force stays so until its next version is accepted
                        if lin["schema"] in optional and lin["leaf"] and lin["effective"] and lin["leaf"] != lin["effective"]],
            "idle": [{"id": g, "why": w} for g, w in sorted(idle.items())], "totals": dict(sorted(totals.items()))}


def _order(rep, recs, waiting):
    """The versions that wait for a yes, by how much each asks for beyond what is in force, all of it for a new grant: the least first, so that shares moved
    from one to another, or to a new one, accepted in this order never come to more than the whole on the way (Codex on #964)."""
    def wider(L, v):
        now, then = (recs[x]["body"].get("share_bp", 0) if x else 0 for x in (rep["lineages"][L]["effective"], v))
        return then - now
    asked = [(L, rep["lineages"][L]["leaf"] or L) for L in waiting if rep["lineages"][L]["schema"] in GIVING] + [(L, lin["leaf"]) for L, lin in rep["lineages"].items()
                                                                     if lin["schema"] in GIVING and lin["leaf"] and lin["effective"] and lin["leaf"] != lin["effective"]]
    return [v for _, _, v in sorted((wider(L, v), L, v) for L, v in asked)]


def day(cycle, last=True):
    """The last day of a cycle, or its first: what a person calls it."""
    return datetime.fromtimestamp(ends(cycle) - (1 if last else 7 * 86400), timezone.utc).strftime("%Y-%m-%d") if is_cycle(cycle) else str(cycle)


def _told(rep, v, at):
    """(what version `v` is about, {what it says of it: in words}): all that a person agrees to. `at`: the version to read of each thing it names."""
    recs, r = rep["_recs"], rep["_recs"][v]
    b, kind = r["body"], r["schema"].split("@")[0]

    def named(i):
        return recs[at.get(i, i)]["body"] if at.get(i, i) in recs else {}
    if kind == "purpose":
        for_ = ", ".join(repr(named(s).get("text", s[:12])) for s in b["serves"])
        return b["text"], {"state": b["state"], "text": repr(b["text"]), "for": for_ or None, "stands for": (b.get("elsewhere") or "")[:12] or None}
    if kind == "source":
        return b["text"], {"state": b["state"], "text": repr(b["text"]), "every week": amount(b["amount"], b["currency"]), "from": day(b["cycle"], False), "until": day(b["until"]), "back from": b.get("back")}
    src = named(b["from"])
    cur, whole = src.get("currency"), src.get("amount")
    return named(b["serves"]).get("text", b["serves"][:12]), {
        "share": (f"{amount(whole * b['share_bp'] // WHOLE, cur)} a week, " if type(whole) is int else "") + f"{b['share_bp'] / 100:g}% of {src.get('text', b['from'][:12])!r}",
        "for": repr(named(b["serves"]).get("text", b["serves"][:12])), "worked on by": b["to"], "until": day(b["until"]), "state": b["state"],
        "at most": None if b.get("ceiling") is None else amount(b["ceiling"], cur), "nothing when under": amount(b["floor"], cur) if b["floor"] else None}


def _says(rep, v, old, at):
    """In one sentence what version `v` asks for, or what it changes of `old`."""
    what, new = _told(rep, v, at)
    if old is None:
        kind = rep["_recs"][v]["schema"].split("@")[0]
        head = {"purpose": f"add {what!r} to the things you want done", "source": f"put in {what!r}", "grant": f"give {what!r}"}[kind]
        rest = [x if k == "share" else f"{k} {x}" for k, x in new.items() if x is not None and k not in ("state", "text") and not (k == "for" and kind == "grant")]
        return head + (": " + ", ".join(rest) if rest else "")
    what, was = _told(rep, old, at)
    same = "as it was, after it was stopped" if any(c["counted"] and c["target"] == old for c in rep["challenges"].values()) else "nothing a person would see"
    return f"change {what!r}: " + ("; ".join(("" if k == "share" else f"{k} ") + f"{was[k] or 'nothing'} -> {new[k] or 'nothing'}" for k in new if new[k] != was[k]) or same) + (
        f"; until {new['until']}, as before" if "share" in new and new["share"] != was["share"] and new["until"] == was["until"] else "")


def _word(rep, v, who, verdict):
    """The reason of the last attest of one of `who` on `v` that says `verdict`, or None where there is none."""
    met = [(r["at"], i, r["body"]) for i, r in rep["_recs"].items() if r["kind"] == "attest" and r["actor"] in who and r["body"].get("target") == v and r["body"].get("verdict") in ("accept", "decline", "because")]
    last = max([x for x in met if (x[2]["verdict"] == "because") == (verdict == "because")], default=None, key=lambda x: x[:2])
    return str(last[2].get("reason") or "") if last and last[2]["verdict"] == verdict else None


def _asks(rep, cycle, outside, f):
    """What waits for a person's yes as one question: {items, declined, after, trouble, code}. One decision is often several records (a thing named, its share, the share it is taken
    from), and said yes to one by one, or before the last of them was filed, they stopped everybody (an outsider's run, 2027-01-01). `after`: what each thing has now and would have
    with all of them in force, from the cycle `since`; `trouble`: why it does not add up; `short`: what is given out twice, and who could make room for it (`_short`); `code`: these versions and no other, which the yes names."""
    recs, lins = rep["_recs"], rep["lineages"]
    owners = set(rep["_profile"]["roles"].get(OWNER, []))
    of = {x["version"]: x["id"] for x in (*f["waiting"], *f["changes"]) if x["schema"] in GIVING}        # a store may hold other schemas, and they are no part of a flow
    out = {"items": [], "declined": [], "after": [], "since": None, "trouble": [], "short": [], "code": None}
    if not of:
        return out
    no = {v: why for v in of if (why := _word(rep, v, owners, "decline")) is not None}
    asked = [v for v in f["order"] if v in of and v not in no]
    at = {x: (of.get(lin["leaf"]) and lin["leaf"] not in no and lin["leaf"]) or lin["effective"] or L for L, lin in lins.items() for x in lin["versions"]}
    for v in (*asked, *sorted(no)):
        row = {"version": v, "id": of[v], "by": recs[v]["actor"], "says": _says(rep, v, lins[of[v]]["effective"], at)}
        if v in no:
            out["declined"].append(dict(row, why=no[v]))
        else:
            out["items"].append(dict(row, because=_word(rep, v, {row["by"]}, "because") or None))
    if not asked:
        return out
    objected = {c["target"] for c in rep["challenges"].values() if c["stands"]}
    then = dict(rep, lineages=dict(lins, **{of[v]: dict(lins[of[v]], effective=v, reliance="CHALLENGED" if v in objected else "ELIGIBLE") for v in asked}))
    begins = {recs[v]["body"]["cycle"] for v in (*asked, *(lin["effective"] for lin in lins.values())) if v and recs[v].get("schema") == "source@1" and is_cycle(recs[v]["body"]["cycle"])}
    met, trouble = {}, {}
    for c in sorted({cycle} | {x for x in begins if x > cycle}):
        was, now = _figure(rep, c, outside), _figure(then, c, outside)
        here = {n["id"]: n for n in _nodes(now)}
        for n in _nodes(was):
            if n["live"] and not here.get(n["id"], {"live": False})["live"]:
                trouble[n["id"]] = f"{n['text']!r} would get no more: {here[n['id']]['why'] if n['id'] in here else 'it is taken from nothing'}"
        idle = {x["id"]: x["why"] for x in now["idle"]}
        for v in asked:
            n = here.get(of[v])
            if recs[v]["schema"] != "purpose@1" and not met.get(v, (False,))[0]:
                met[v] = (bool(n and n["live"]), n["why"] if n else idle.get(of[v], f"nothing flows in {c}"))
        if told := _shares(was, now, c == cycle):
            out["after"], out["since"] = told, c
        out["short"] = out["short"] or _short(now, {of[v]: (v, recs[e]["body"]["share_bp"] if (e := lins[of[v]]["effective"]) else 0) for v in asked if recs[v]["schema"] == "grant@1"}, c == cycle)
    for v, (lives, why) in met.items():
        if not lives:
            trouble.setdefault(of[v], f"{_told(rep, v, at)[0]!r} would get nothing: {why}")
    out["trouble"] = [*filter(None, (_beyond(rep, v) for v in asked)), *(trouble[k] for k in sorted(trouble))]
    out["short"] = out["short"] if trouble else []                                # it was so before any of this was asked, and a yes stops nobody more
    out["code"] = hashlib.sha256("\n".join(asked).encode()).hexdigest()[:12]
    return out


def _nodes(f):
    todo = list(f["sources"])
    for n in todo:
        todo += n["grants"]
    return todo


def _shares(was, now, running):
    """What each thing has in a cycle and would have, in words; `running`: the cycle is the one under way, so what is left of a changed share in it is told (two readers worked out by
    themselves that a yes left somebody half an hour)."""
    had, rows = {n["id"]: n for n in _nodes(was) if n["live"]}, []

    def row(what, old, new, c, rest=None):
        if old or new:
            rows.append(f"{what}: " + (f"{amount(new, c)}, as now" if old == new else f"{amount(old, c) if old else 'nothing'} -> {amount(new, c)}"
                                       + ("" if rest is None else f" ({amount(max(0, rest), c)} of it left this week)" if running else "")))
    for s in now["sources"]:
        for g in sorted(s["grants"], key=lambda g: (-g["in"], g["id"])):
            if g["live"]:
                row(g["text"], had.get(g["id"], {"in": 0})["in"], g["in"], s["currency"], room(now, g["id"]))
        if s["live"]:
            row("given to nothing", max(0, had.get(s["id"], {"meant": 0})["meant"]), max(0, s["meant"]), s["currency"])
    return rows


def _short(f, asked, running):
    """Where the shares taken from one thing come to more than it has: {text, has, over, ways}, each way one that makes room by itself: the holder of a share files it at less, or a person
    says no to one that is asked for (`asked`: {id: (its version, the share it has now)}). Told only that it does not add up, two readers could not go on."""
    out = []
    for n in _nodes(f):
        kids = [k for k in n["grants"] if k["given"]]
        over = sum(k["share_bp"] for k in kids) - WHOLE
        if not n["live"] or over <= 0:
            continue
        c, ways = n["currency"], []
        for k in sorted(kids, key=lambda k: (-k["share_bp"], k["id"])):
            if k["share_bp"] > over and k["id"] not in asked:
                to = k["share_bp"] - over
                ways.append(f"tell {k['to']}: \"ask for {amount(n['in'] * to // WHOLE, c)} a week ({to / 100:g}%) for {k['text']!r}, not {amount(n['in'] * k['share_bp'] // WHOLE, c)}\""
                            + (f"; {amount(took, c)} of it is spent this week" if running and (took := _any(k, "spent")) else ""))
            elif k["id"] in asked and k["share_bp"] - asked[k["id"]][1] >= over:
                ways.append(f"say no to {asked[k['id']][0][:12]} ({k['text']!r})")
        out.append({"text": n["text"], "has": amount(n["in"], c), "over": amount(-(-n["in"] * over // WHOLE), c), "ways": ways})
    return out


def _by(rep, v):
    """The attest that put version `v` in force, or None: of the actors its guard counts, the first yes of each, the one that made them enough. A yes said again changes nothing."""
    g, first = rep["_recs"][v]["guard"], {}
    if rep["versions"][v]["guard"] != "MET" or not g or not g["quorum"]:
        return None
    for _, i, who in sorted((r["at"], i, r["actor"]) for i, r in rep["_recs"].items() if r["kind"] == "attest" and r["body"].get("target") == v and r["body"].get("verdict") == "accept"):
        if who in rep["versions"][v]["accepted_by"]:
            first.setdefault(who, i)
    return list(first.values())[g["quorum"] - 1]


def _beyond(rep, v, actor=None):
    """Why one more person's yes, or that of `actor`, does not put version `v` in force, in words, or None. What only some of the question needs more for would leave the rest
    in force without it: a share made greater and not the one it is taken from made less (Codex on #982)."""
    g, now = rep["_recs"][v]["guard"] or R.guard(), rep["versions"][v]
    if OWNER not in g["roles"] or g["match"] != {"verdict": "accept"} or now["open"]:
        return f"{v[:12]} waits for something else than a person's yes: warrant show {v[:12]}"
    if now["short"] > 1 or actor in (*now["accepted_by"], rep["_recs"][v]["actor"]):
        return f"{v[:12]} takes the yes of {now['short']} more {'people' if now['short'] > 1 else 'person, and not of ' + str(actor)}: each of them says it with `warrant attest {v[:12]}`, before the rest is agreed to"
    return None


def _changed(rep, cycle):
    """What a person changed or stopped in `cycle`, in the order they did, each in a sentence, with why where they said it: a week read later looked as if it had always been so."""
    recs, owners, out = rep["_recs"], rep["_profile"]["roles"].get(OWNER, []), []
    at = {x: lin["effective"] or L for L, lin in rep["lineages"].items() for x in lin["versions"]}
    for i, r in recs.items():
        t, b = recs.get(r["body"].get("target")) if r["kind"] in ("attest", "challenge") else None, r["body"]
        if t is None or t.get("schema") not in ("purpose@1", "source@1", "grant@1") or cycle_of(r["at"]) != cycle:
            continue
        v = b["target"]
        if r["kind"] == "challenge" and rep["challenges"][i]["counted"]:      # one that a later version answered stopped it all the same
            out.append((r["at"], i, f"{r['actor']} stopped {_told(rep, v, at)[0]!r}: {b.get('statement')}"))
        elif r["kind"] == "attest" and r["actor"] in owners and i == _by(rep, v):
            was = t["lineage"]
            while was and rep["versions"][was]["guard"] != "MET":      # one that was declined, or passed over, was never so
                was = recs[was]["lineage"]
            if was:
                out.append((r["at"], i, _says(rep, v, was, at).removeprefix("change ") + (f" ({b['reason']})" if b.get("reason") else "")))
    return [x for _, _, x in sorted(out)]


def _unsound(b):
    """Why a source that says `b` can flow in no cycle, or None."""
    if not (b["amount"] >= 0 and is_cycle(b["cycle"]) and is_cycle(b["until"]) and b["cycle"] <= b["until"]):
        return "its amount or its cycles are out of bounds"
    if b["back"] is not None and not (is_cycle(b["back"]) and b["back"] < b["cycle"]):
        return f"what came back from {b['back']} feeds a later cycle only"
    return None


def _took(b):
    """(what a spend that says `b` took, or None: not measured; the most it may take, or None: no limit). A number below zero is neither: it gives nothing back."""
    amount, limit = b["amount"] if b["state"] == "measured" else None, b["limit"]
    return amount if amount is None or amount >= 0 else None, limit if limit is None or limit >= 0 else None


def _split(recs, lin, optional, root_of):
    """What a spend whose lineage has two next versions holds, [record]: not measured, and on each grant that one of its last versions names, in the currency and the cycle it
    names, the most that those versions say. Which of them is right nobody here knows, so none of the grants is given back what the other may have borne."""
    by = {}
    for v in sorted(set(lin["versions"]) - {recs[x]["lineage"] for x in lin["versions"]}):
        b = {**optional, **recs[v]["body"]}
        by.setdefault((root_of.get(b["grant"], b["grant"]) or "", b["currency"], b["cycle"]), []).append((v, b))
    out = []
    for _, last in sorted(by.items()):
        most = [limit if amount is None else amount for amount, limit in (_took(b) for _, b in last)]
        out.append(dict(recs[last[0][0]], body=dict(last[0][1], state="running", limit=None if None in most else max(most))))
    return out


_ZERO = {"in": 0, "spent": 0, "reserve": 0, "apart": 0, "back": 0, "not_measured": 0}


def _any(n, key):
    return n[key] + sum(_any(k, key) for k in n["grants"])


def _living(purposes, root_of, outside):
    """{purpose: None when work may be done for it, or why not}: it, and one path of `serves` from it to a purpose a person named, hold."""
    why, up = {}, {}
    for P, (r, fault) in purposes.items():
        b = r["body"]
        there = b["elsewhere"]
        if fault or b["state"] == "closed":
            why[P] = fault or "what it serves was closed"
        elif there is not None and outside.get(there) != "open":
            why[P] = f"what it serves stands for {there[:12]} elsewhere, which " + (f"is {outside[there]}" if outside.get(there) else "was not seen")
        elif b["state"] == "named":
            why[P] = None
        else:
            up[P] = {root_of.get(s) for s in b["serves"]}
    grew = True
    while grew:                             # from what a person named, down; a circle of purposes is never reached
        met = [P for P in up if P not in why and any(why.get(s, "") is None for s in up[P])]
        why.update(dict.fromkeys(met))
        grew = bool(met)
    return {P: why.get(P, "no living path from what it serves leads to what a person named") for P in purposes}


def find(figure, G):
    """The node of grant G in a figure, or None."""
    todo = list(figure["sources"])
    for n in todo:
        if n["id"] == G:
            return n
        todo += n["grants"]
    return None


def left(n):
    """What may still be promised on a node: what is meant for it, less what was spent and what the runs under way may take. None: one has no limit."""
    return None if n["held"] is None else n["reserve"] - n["held"]


def _over(n):
    """What the runs under a node may take, or took, beyond what it has: its giver holds it. None: one has no limit."""
    rest = left(n)
    return None if rest is None else max(0, -rest)


def room(figure, G):
    """What a run on grant G may still be promised: what is left on it, less what its giver is over by for others than it, and so on up. None: a run on
    the way up has no limit. A share cut while a run held it is held above; shared out again there, the same time would be promised twice."""
    def down(n, above):
        """[the room of G], met at `n` or under it; `above`: the room of the giver of `n`."""
        rest = left(n)
        rest = None if rest is None or above is None else rest - max(0, -(above + _over(n)))
        return [rest] if n["id"] == G else [x for k in n["grants"] for x in down(k, rest)]
    return next((x for n in figure["sources"] for x in down(n, 0)), None)


def read(root, snap=None):
    """(the report of the store at `root`, or of `snap` in its place; the stores it names that could not be read here, each with why), of one reading:
    asked for apart, a store that comes between the two is in neither (Codex on #906)."""
    repo = Repo(root)
    trust, profile, _ = repo.config()
    snap, got = SRC.with_sources(repo.root, repo.store.snapshot() if snap is None else snap, SRC.config_doc(repo.root), trust=trust, profile=profile)
    return dict(reported(snap.reading.view(snap, trust, profile)), _profile=profile), SRC.unread(got)


def unread(root):
    """The stores that the store at `root` names and that could not be read here, each with why."""
    return read(root)[1]


def beside(repos, missed=None):
    """{id: state} of the goals and obligations of other checkouts, each under its own rules: `open` only where it is in force and not objected to.
    One that two of them hold is open where each says so. `missed`, a list, is told what this very reading could not read."""
    said, missed = {}, [] if missed is None else missed
    for repo in repos:
        rep, no = read(repo)
        missed += [f"{repo}: {w}" for w in no]
        for lin in rep["lineages"].values():
            if lin["schema"].split("@")[0] in ("goal", "obligation"):
                state = str(lin["state"]) if lin["reliance"] == "ELIGIBLE" else lin["reliance"]
                for v in lin["versions"]:
                    said.setdefault(v, set()).add(state)
    return {v: " and ".join(sorted(s - {"open"})) or "open" for v, s in said.items()}


def amount(n, currency):
    if currency != "s":
        return f"{n} {currency}"
    sign, n = ("-" if n < 0 else ""), abs(n)
    return f"{sign}{n // 3600}h{n % 3600 // 60:02d}m" + (f"{n % 60:02d}s" if n % 60 else "")


def words(f, root="DIR"):
    """The figure in sentences, for who reads it between two other things: where it went, beside where it was meant to go, and what waits for them. No ids but in
    what is to be pasted (an outsider's reading, 2027-01-01: the numbers were all there, and no sentence said them)."""
    rows = []
    for src in f["sources"]:
        c = src["currency"]
        for g in sorted(src["grants"], key=lambda g: (-g["in"], g["id"])):
            went, did = _any(g, "spent"), g["did"][:3]
            rest = g["in"] - went
            if g["live"] or went:
                rows.append(f"{g['text']}: {amount(went, c)} of {amount(g['in'], c)}" + ((f", {amount(rest, c)} left" if rest >= 0 else f", {amount(-rest, c)} more than it had") if g["live"] and went else "")
                            + (f" ({g['to']}: {', '.join(PL.cut(x, 60) for x in did)}{' ...' if len(g['did']) > 3 else ''})" if did else "") + ("" if g["live"] else f". It gets no more: {g['why']}")
                            + (f". Up to {amount(g['held'], c)} more is held by what runs" if g["held"] else ""))
        if src["reserve"] > 0:
            rows.append(f"Given to nothing: {amount(src['reserve'], c)} of {amount(src['in'], c)}")
    for c in sorted({x["currency"] for x in f["apart"]}):
        mine = [x for x in f["apart"] if x["currency"] == c]
        names = sorted({x["what"] for x in mine})
        rows.append(f"Beside all of that, on what you had not agreed to: {amount(sum(x['amount'] or 0 for x in mine), c)} ({', '.join(PL.cut(x, 60) for x in names[:3])}{' ...' if len(names) > 3 else ''})")
    if not f["sources"]:
        rows.append("Nothing was put in for this week")
    blind = sum(t["not_measured"] for t in f["totals"].values())
    if blind:
        rows.append(f"Still running, or never came back: {blind}. What that takes is not in these numbers")
    rows += [f"Changed this week: {x}" for x in f["changed"]]
    asks, mine = f["asks"], f"--root {root} --actor YOU --key YOUR_SEED"
    rows += [f"Declined: {x['by']} asked to {x['says']}" + (f" ({x['why']})" if x["why"] else "") for x in asks["declined"]]
    if not asks["items"]:
        return [*rows, "Nothing waits for you"]
    rows.append("Asked for:" if asks["trouble"] else "Waits for your yes, all of it as one:" if len(asks["items"]) > 1 else "Waits for your yes:")
    rows += [f"  {x['version'][:12]}  {x['by']} asks to {x['says']}" + (f", because {x['because']}" if x["because"] else "" if x["says"].startswith("add ") else ". Why is not said") for x in asks["items"]]
    if asks["short"]:
        for x in asks["short"]:
            rows += [f"There is no yes to give yet: all this takes {x['over']} a week more than the {x['has']} of {x['text']!r}. Somebody has to get less, and " + ("any one of these is enough:" if x["ways"] else "no one of them alone is enough."), *(f"  {w}" for w in x["ways"]),
                     "  You have to tell them yourself. Once they have asked, this page offers the yes to all of it"]
        rows += [f"  And {x}" for x in asks["trouble"] if "more is given out than there is" not in x]
    elif asks["trouble"]:
        rows += ["There is no yes to give yet, for this is what it would do:", *(f"  {x}" for x in asks["trouble"]), "  An agent files what is missing, or you say no to one of them"]
    else:
        if asks["after"]:
            rows += [f"With your yes, a week{'' if asks['since'] == f['cycle'] else ' from ' + day(asks['since'], False)}:", *(f"  {x}" for x in asks["after"])]
        rows.append(f"To agree{' to all of it' if len(asks['items']) > 1 else ''}:  flow.py yes {asks['code']} {mine}")
    return rows + ["To decline" + (" one of them, and be asked about the rest again:  flow.py no ID" if len(asks["items"]) > 1 else f":  flow.py no {asks['items'][0]['version'][:12]}") + f" --why TEXT {mine}"]


def page(f, root="DIR"):
    """What `show` gives a person: the sentences, and that there is more to read. Two readers of the whole called the rest of it bookkeeping, in a worse language."""
    off = [f"{len(f[k])} {what}" for k, what in (("ignored", "not counted"), ("doubted", "in doubt")) if f[k]]
    return PL.lines([*words(f, root), *([f"Of what was measured, {' and '.join(off)}: see --all"] if off else []), *_not_read(f), f"(every id and number: flow.py show --all --root {root})"]) + "\n"


def _not_read(f):
    return [f"NOT READ, so this may leave out what was given, taken or objected to: {x}" for x in f.get("not_read", ())]


def text(f, root="DIR"):
    """The figure for a person: in words, then what was meant beside what was."""
    rows = [*words(f, root), "", f"cycle {f['cycle']}", f"{'meant':>10} {'spent':>10} {'left':>10}"]

    def lines(n, deep):
        c = n["currency"]
        blind = f" · {n['not_measured']} not measured" if n["not_measured"] else ""
        rows.append(f"{amount(n['meant'], c):>10} {amount(n['spent'], c):>10} {amount(n['reserve'], c):>10}  {'  ' * deep}{n['id'][:12]} {n['text']}"
                    + (f" [{n['share_bp'] / 100:g}% to {n['to']}]" if n["to"] else f" [{amount(n['in'], c)} in]")
                    + (" OVER" if n["reserve"] < 0 else "") + blind + ("" if n["live"] else f" · gives nothing: {n['why']}"))
        for k in n["grants"]:
            lines(k, deep + 1)
    for n in f["sources"]:
        lines(n, 0)
    for name, what in (("apart", "spent on no grant"), ("ignored", "not counted"), ("doubted", "counted, and in doubt")):
        rows += [f"{what}: {'not measured' if x['amount'] is None else amount(x['amount'], x['currency'])}  {x['spend'][:12]} {x['what']} ({x['why']})" for x in f[name]]
    rows += [f"idle grant: {x['id'][:12]} ({x['why']})" for x in f["idle"]]
    for c, t in f["totals"].items():
        took = t["spent"] + t["apart"]
        back = "nothing was spent" if not took else f"{amount(t['back'], c)} came back for {amount(took, c)} spent"
        rows.append(f"{c}: in {amount(t['in'], c)} = spent {amount(t['spent'], c)} + left {amount(t['reserve'], c)}; on no grant {amount(t['apart'], c)}; {back}"
                    + (f"; {t['not_measured']} not measured, so more was spent than this says" if t["not_measured"] else ""))
    rows += _not_read(f)
    return PL.lines(rows) + "\n"


def last_week(rep, cycle, outside, f, root="DIR"):
    """What the week before came to, where nothing was done yet in this one: on a Monday the page was empty, and did not say that there is another."""
    before = cycle_of(ends(cycle) - 7 * 86400 - 1)
    was = _figure(rep, before, outside)
    if any(_any(n, k) for n in f["sources"] for k in ("spent", "not_measured")) or f["apart"] or not (was["apart"] or any(_any(n, "spent") or _any(n, "not_measured") for n in was["sources"])):
        return ""
    was = dict(was, changed=_changed(rep, before), asks=dict(f["asks"], items=[], declined=[]))
    return PL.lines([f"Last week, {day(before, False)} to {day(before)} (what was left is not carried over; more: flow.py show --cycle {before} --root {root}):", *(f"  {x}" for x in words(was)[:-1]), "", f"This week, from {day(cycle, False)}, nothing was done yet:"]) + "\n"


def start(root, name, roles, keys, key):
    """A store of the experiment's own at root/.warrant: its rules and its four schemas, signed by the owner's `key`."""
    bad = [f"{a}={k}" for a, k in sorted(keys.items()) if not hex_of(k, 64)]
    if bad:                                 # said before a folder is made, which the corrected command would trip over
        raise Refused(f"{', '.join(bad)}: a public key is 64 hex digits, what `warrant key --out SEED` prints")
    dot = Path(root) / ".warrant"
    if dot.exists():
        raise Refused(f"{dot} exists")
    store = Store(dot).init()
    trust = {"warrant": "trust/3", "keys": {a: [k] for a, k in sorted(keys.items())}}
    profile = {"warrant": "profile/3", "roles": {r: sorted(a) for r, a in sorted(roles.items())}}
    (dot / "v3.json").write_text(json.dumps({"warrant": "repository/3", "repository": name, "trust": trust, "profile": profile}, indent=1, sort_keys=True) + "\n")
    owner = roles["schema/author"][0]
    return store.extend([R.record("schema", owner, int(time.time()), s) for s in SCHEMAS], key, trust, profile=profile)


def entity(schema, body, lineage=None):
    s = next((x for x in SCHEMAS if x["name"] == schema), None)
    if s is None:
        raise Refused(f"no schema {schema} here: {', '.join(x['name'] for x in SCHEMAS)}")
    if body.get("state") not in s["states"] or set(body) - set(s["fields"]):
        raise Refused(f"a {schema} has the state {' or '.join(s['states'])} and the members {', '.join(s['fields'])} (one with ? may be left out: "
                      f"{', '.join(k for k, t in s['fields'].items() if t.endswith('?')) or 'none'}), not {json.dumps(body, ensure_ascii=False)[:200]}")
    if str(body.get("currency")).lower() in TIME:
        raise Refused(f"the launcher measures time in seconds and calls them s: 10 hours are \"currency\": \"s\", \"amount\": 36000, not {body['currency']!r}")
    body = {k: [] if t == "refs" else None for k, t in s["fields"].items()} | body       # a purpose that a person names serves nothing else
    return R.record("entity", "x", 0, body, schema, lineage, sorted(R.body_refs(s["fields"], body)), s["states"][body["state"]])


def put(root, actor, key, schema, body, lineage=None, why=None):
    """File one record. What only a person's word puts in force is drafted by an agent and accepted by the person
    (`yes`): nobody's acceptance of their own record counts, so a person who drafted it could not. `why`: what the person is told beside it."""
    repo, r = Repo(root), entity(schema, body, lineage)
    if r["guard"] and actor in repo.config()[1]["roles"].get(OWNER, []):
        raise Refused(f"{actor} is who accepts a {schema} here: let an agent file it")
    i = repo.file(actor, key, [r])[0]
    if why:                                 # a word on one's own record: it moves no guard
        repo.file(actor, key, [R.record("attest", actor, 0, {"target": i, "verdict": "because", "reason": why}, refs=[i])])
    return i


def _person(repo, actor):
    if actor not in repo.config()[1]["roles"].get(OWNER, []):
        raise Refused(f"{actor}'s yes or no counts for nothing here: {' or '.join(repo.config()[1]['roles'].get(OWNER, [])) or 'nobody'} decides")


def yes(root, actor, key, code, why=None, others=()):
    """A person's yes to all that `show` put before them, whole or not at all: under the writers' lock it is asked again what waits, and another question, or one that does
    not add up, takes none of it."""
    repo = Repo(root)
    _person(repo, actor)

    def now(snap=None):
        missed = []
        rep, no = read(repo.root, snap)
        asks = flow(rep, cycle_of(time.time()), beside(others, missed))["asks"]
        return rep, asks, [f"it cannot be told whether it adds up without what was not read: {'; '.join(no + missed)}"] if no or missed else []

    def admit(snap, _):
        rep, asks, why_not = now(snap)
        if asks["code"] != code or [x["version"] for x in asks["items"]] != asked:      # what is signed is what the code names: it was read before the lock (Codex on #982)
            return [f"{code} is not what waits now" + (f", which is {asks['code']}" if asks["code"] else ": nothing does") + ": look again (`show`)"]
        return why_not + [f"it does not add up: {x}" for x in asks["trouble"] or filter(None, (_beyond(rep, v, actor) for v in asked))]
    trust, profile, _ = repo.config()
    at = int(time.time())
    asked = [x["version"] for x in now()[1]["items"]]
    if not asked:
        raise Refused("nothing waits for a yes")
    records = [R.record("attest", actor, at, {"target": v, "verdict": "accept", **({"reason": why} if why else {})}, refs=[v]) for v in asked]
    return repo.store.extend(records, key, trust, profile=profile, no_earlier=True, admit=admit, joined=SRC.joined(repo.root))


def no(root, actor, key, i, why):
    """A person's no to one of the things that wait: it leaves the question, and who asked is told why."""
    repo = Repo(root)
    _person(repo, actor)
    rep, _ = read(root)
    met = [x["version"] for x in flow(rep, cycle_of(time.time()))["asks"]["items"] if len(i) >= 8 and x["version"].startswith(i)]
    if len(met) != 1:
        raise Refused(f"{i!r} names {len(met)} of the things that wait here")
    return repo.file(actor, key, [R.record("attest", actor, 0, {"target": met[0], "verdict": "decline", "reason": why}, refs=[met[0]])])[0]


def newest(rep, i):
    """The last version of the lineage that `i` names, whichever of its versions, or `i` itself."""
    return next((lin["leaf"] for L, lin in rep["lineages"].items() if i in lin["versions"] and lin["leaf"]), i)


def stop(root, actor, key, i, why):
    """A person ends what somebody else named or gave: only who filed a purpose closes it, and a person's objection stops it, with all under it (rule 8)."""
    repo = Repo(root)
    rep = repo.report()
    if actor not in repo.config()[1]["roles"].get("challenger", []):
        raise Refused(f"{actor}'s objection counts for nothing here: {' or '.join(repo.config()[1]['roles'].get('challenger', [])) or 'nobody'} stops a purpose, a source or a grant")
    L = next((L for L, lin in rep["lineages"].items() if i in lin["versions"]), None)
    if L is None or rep["lineages"][L]["schema"] == "spend@1" or not rep["lineages"][L]["effective"]:
        raise Refused(f"{i[:12]} is no purpose, source or grant in force here" + whole_of(i, rep["lineages"]))
    v = rep["lineages"][L]["effective"]
    return repo.file(actor, key, [R.record("challenge", actor, 0, {"target": v, "statement": why}, refs=[v])])[0]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], prog="flow.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init")
    i.add_argument("dir")
    i.add_argument("--name", required=True)
    for who in ("owner", "meter", "agent"):
        i.add_argument(f"--{who}", action="append", default=[], required=who != "agent", metavar="ACTOR=PUBLIC")
    i.add_argument("--key", required=True, help="the first owner's seed file")
    f = sub.add_parser("file")
    f.add_argument("schema")
    f.add_argument("json")
    f.add_argument("--lineage")
    f.add_argument("--why", help="what the person is told beside it")
    f.add_argument("--actor", required=True)
    f.add_argument("--key", required=True)
    e = sub.add_parser("stop", help="a person ends a purpose, a source or a grant, whoever filed it")
    e.add_argument("id")
    e.add_argument("--why", required=True)
    e.add_argument("--actor", required=True)
    e.add_argument("--key", required=True)
    y = sub.add_parser("yes", help="a person agrees to all that `show` put before them, by its code")
    y.add_argument("code")
    y.add_argument("--why")
    y.add_argument("--beside", action="append", default=[])
    n = sub.add_parser("no", help="a person declines one of the things that wait")
    n.add_argument("id")
    n.add_argument("--why", required=True)
    for x in (y, n):
        x.add_argument("--actor", required=True)
        x.add_argument("--key", required=True)
    s = sub.add_parser("show")
    s.add_argument("--cycle")
    s.add_argument("--beside", action="append", default=[])
    s.add_argument("--json", action="store_true")
    s.add_argument("--all", action="store_true", help="every id, what was meant beside what was, and why each thing counts or does not")
    for x in (f, e, y, n, s):
        x.add_argument("--root", required=True)
    a = p.parse_args(argv)
    try:
        if a.cmd == "init":
            named = {w: dict(x.split("=", 1) for x in getattr(a, w)) for w in ("owner", "meter", "agent")}
            roles = {"schema/author": list(named["owner"])[:1], OWNER: list(named["owner"]), METER: list(named["meter"]), "challenger": list(named["owner"])}
            start(a.dir, a.name, roles, {k: v for w in named.values() for k, v in w.items()}, load_key(a.key, a.dir))
        elif a.cmd == "file":
            print(put(a.root, a.actor, load_key(a.key, a.root), a.schema, json.loads(a.json), newest(Repo(a.root).report(), a.lineage), a.why))
        elif a.cmd == "stop":
            print(stop(a.root, a.actor, load_key(a.key, a.root), a.id, a.why))
        elif a.cmd == "yes":
            print(PL.lines(yes(a.root, a.actor, load_key(a.key, a.root), a.code, a.why, a.beside)))
        elif a.cmd == "no":
            print(no(a.root, a.actor, load_key(a.key, a.root), a.id, a.why))
        else:
            rep, own = read(a.root)
            missed = [f"{a.root}: {w}" for w in own]
            outside, cycle = beside(a.beside, missed), a.cycle or cycle_of(time.time())
            got = dict(flow(rep, cycle, outside), not_read=missed)
            sys.stdout.write(json.dumps(got, indent=1, ensure_ascii=False) + "\n" if a.json else ("" if a.cycle else last_week(rep, cycle, outside, got, a.root)) + (text if a.all else page)(got, a.root))
    except (Refused, Failed, R.Invalid, ValueError) as e:
        print(PL.lines([f"REFUSED {e}"]), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
