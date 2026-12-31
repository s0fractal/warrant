"""A lens's contract, checked on the page it drew (P05 of the observer pack).

A lens card promises what a lineage page shows: each declared member of each version that has a value, and, with
`activity: shown`, every attest and challenge on it (`lens.visible`). The floor promises what no lens decides: the
state, the reliance, every counted challenge that stands, UNATTESTED, the lens's name. The renderer marks what it
drew (`data-f`, `data-a`, `data-c`, `data-floor`); `check` reads the marks back and names every promise the page
does not keep. A broken promise is replayable, so it is a fact about the page, not an opinion about the lens: anyone
with the same store, root and lens gets the same page and the same answer (`python -m warrant_agent.contract`).
What it does not establish: that the marks are where a reader looks, or that a kept promise reads well."""

import html
import re

from warrant import shapes as S
from warrant_agent import lens as LZ
from warrant_agent.space import is_machine

FLOOR = ("state", "reliance", "standing", "unattested", "lens")
_F = re.compile(r'data-f="([^" ]*) ([a-z][a-z_]{0,39})"')       # ids are read as text and kept only if S.hex64
_A = re.compile(r'data-a="([^"]*)"')
_C = re.compile(r'data-c="([^"]*)"')
_FLOOR = re.compile(r'data-floor="([a-z]+)"')
_N = re.compile(r'data-n="([^"]*)"')
_MAP = re.compile(r'data-map="\d"', re.ASCII)
_FOLDED = re.compile(r'data-folded="(\d{1,9})"', re.ASCII)
_R = re.compile(r'data-r="([^" ]*) ([^"]*)"')           # the record id, then the store's name
_OMIT = re.compile(r'data-omit="([a-z]+) (\d{1,9})"', re.ASCII)
_UNREAD = re.compile(r'data-unread="([^"]*)"')


def promise(d, card, standing):
    """What the page must show: (visible as lens.visible names it, the floor's keys, the standing challenge ids)."""
    return LZ.visible(d, card), set(FLOOR), {c for c, _ in standing}


def shown(page):
    """What the page marks as drawn, in the same three parts."""
    return ({(i, k) for i, k in _F.findall(page) if S.hex64(i)} | {(i, "") for i in _A.findall(page) if S.hex64(i)},
            set(_FLOOR.findall(page)), {i for i in _C.findall(page) if S.hex64(i)})


def check(d, card, standing, page):
    """[(part, item)] of every promise the page does not keep; empty when it keeps them all."""
    want, got = promise(d, card, standing), shown(page)
    out = []
    for part, w, g in zip(("visible", "floor", "standing"), want, got):
        out += [(part, x) for x in sorted(w - g)]
    return out


def map_check(standing_, nodes, page, maps=1):
    """[(part, item)] the map does not keep: the floor's and the standing challenges' promises as on the lineage page,
    and, for each of the `maps` maps the page must draw (marked `data-map`), every node of `nodes` that map neither
    draws nor counts in the fold it names. Each map is read alone: a second map never covers the first."""
    _, floor, held = shown(page)
    out = [("floor", x) for x in sorted(set(FLOOR) - floor)]
    out += [("standing", x) for x in sorted({c for c, _ in standing_} - held)]
    drawn_maps = _MAP.split(page)[1:]
    for j in range(maps):
        one = drawn_maps[j] if j < len(drawn_maps) else ""
        drawn = {i for i in _N.findall(one) if S.hex64(i)}
        folded = max([int(n) for n in _FOLDED.findall(one)] or [0])
        missing = sorted({n["id"] for n in nodes} - drawn)
        tag = "" if j == 0 else f"map{j + 1} "
        if len(missing) != folded:
            out += [(tag + "node", x) for x in missing] or [(tag + "folded", str(folded))]
    return out


def _left_out(r, machines, is_machine):
    """Why the feed must leave record `r` of its scope out ("transition", "machines"), or "" when it must draw it."""
    if r.get("schema") == "v2-transition@1":
        return "transition"
    if not machines and is_machine(r["actor"]):
        return "machines"
    return ""


def feed_promise(reports, store=None, actor=None, machines=False, limit=300):
    """(the (store, id) the feed must draw, {reason: how many it must say it left out}, the stores it must name as
    unread), computed from the records: the newest `limit` of every record in scope, newest first by `at`."""
    rows, omit, unread = [], {"machines": 0, "transition": 0, "limit": 0}, set()
    for n, rep in ((n, rep) for n, rep in reports.items() if not store or n == store):
        if "_error" in rep:
            unread.add(n)
            continue
        for i, r in rep["_recs"].items():
            if actor and r["actor"] != actor:
                continue
            why = _left_out(r, machines, is_machine)
            if why:
                omit[why] += 1
            else:
                rows.append((-r["at"], n, i))
    rows.sort()
    omit["limit"] = max(0, len(rows) - limit)
    return {(n, i) for _, n, i in rows[:limit]}, {k: v for k, v in omit.items() if v}, unread


def feed_check(reports, page, store=None, actor=None, machines=False, limit=300):
    """[(part, item)] of every promise the feed page does not keep; empty when it keeps them all."""
    want, omit, unread = feed_promise(reports, store, actor, machines, limit)
    got = {(html.unescape(n), i) for i, n in _R.findall(page) if S.hex64(i)}
    said = {k: int(v) for k, v in _OMIT.findall(page)}
    out = [("record", f"{n} {i}") for n, i in sorted(want - got)]
    out += [("extra", f"{n} {i}") for n, i in sorted(got - want)]
    out += [("omit", f"{k} {omit.get(k, 0)}") for k in sorted(set(omit) | set(said)) if said.get(k, 0) != omit.get(k, 0)]
    out += [("unread", n) for n in sorted(unread - {html.unescape(x) for x in _UNREAD.findall(page)})]
    return out
