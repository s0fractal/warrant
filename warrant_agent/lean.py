"""Going on before it is settled, said aloud: a lean names what an actor's work rests on, what they do because of it,
until when, and what they do if it falls (G19).

    warrant-agent lean --work ID --on ID --do TEXT --if-it-falls TEXT [--until 2027-01-05T00:00:00Z] [--root DIR]
                       [--from DIR ...] --actor A --key SEED
    warrant-agent lean --work ID --on ID --let-go TEXT ... --actor A --key SEED     # I rest on it no longer, and why
    warrant-agent leans [--by ACTOR] [--all] [--json] [--root DIR ...]              # each with how its ground stands now

A lean is an attest of the actor's in the store of their work, {verdict: "lean", target: the version leaned on, work,
do, if_it_falls, until?}, so it adds no schema. The version leaned on may lie in another store: `--from` names a
checkout of it, and `leans` finds it among the stores it reads. No guard counts a lean: it accepts nothing, blocks
nothing and asks nobody to wait. It is a bet its author can lose, written down before the answer is known, with the
way back beside it.

How it stands is computed from the records each time, never stated by anyone:

    fell      the last version of what it rests on is challenged and its author has not stood by it, or that work was
              given up (released, withdrawn, retired): do what `if_it_falls` says, or lean again and say why you go on;
    late      nothing is settled and `until` has passed;
    waits     nothing is settled yet;
    unseen    no store read here holds it;
    stands    it is in force: accepted as its guard asks, and done; a pull request also once it is merged;
    answered  it fell, and the leaner has filed a version of the work since;
    let go, over    the leaner said so; the work itself is closed, or merged.

`falls` lists every challenge a version of it met since the lean, also when it was answered later: most closings here
that fell were accepted in the end, so one fall says little of the end. `reworded` says that what stands there now calls
itself otherwise than the version leaned on: read it again. The newest lean of an actor's work on one
lineage replaces the earlier ones.

What this does not establish: that the work rests on nothing else, that `do` was done, or that the leaner saw the fall.
No total and no rate is given: a lean lost is experience, not a mark (owner: no metrics to aim at). A lean in a public
store tells every reader what its author counts on."""
import argparse
import sys
import time

from warrant import across as A
from warrant import engine as E
from warrant import graph as G
from warrant import plain as PL
from warrant import records as R
from warrant import roadmap as RM
from warrant import shapes as S
from warrant.repo import Failed, Repo, dump, load_key, main as run_main
from warrant.store import Args

from .questions import _full, _space, _text, instant

LEAN = "lean"
GIVEN_UP = ("released", "withdrawn", "retired")
OPEN = ("open", "unbacked", None)                         # nothing is settled in these, though no guard asks for more
CLOSED = ("done", "met", "reformulated", *GIVEN_UP)          # a work in these is over; any other state is work under way
NOW = ("fell", "late", "waits", "unseen", "stands")          # what `leans` shows, in this order; the rest with --all
WORDS = {"fell": "впало", "late": "термін минув", "waits": "чекає", "unseen": "не видно звідси", "stands": "тримається",
         "answered": "впало, автор уже відповів", "let go": "автор більше не спирається", "over": "роботу закрито"}


def _signed(rep, i):
    return rep["_basis"].get(i) == "SIGNED"


def _falls(rep, versions, since):
    """The counted challenges of `versions` filed after `since`, oldest first; also those a later version has answered."""
    return [c for _, c in sorted((rep["_recs"][c]["at"], c) for c, x in rep["challenges"].items()
                                 if x["counted"] and x["target"] in versions and rep["_recs"][c]["at"] > since)]


def _merged(rep, L):
    """Whether the pull request lineage `L` was observed merged by one who may say so (roadmap.merges_seen)."""
    return rep["lineages"][L]["schema"] == RM.PR_HEAD and L in RM.merges_seen(rep)


def ground(rep, v):
    """{"state", "since", "on", "why"} of what a lean on version `v` of this store rests on now: read at the last version
    of its lineage, for the author of a challenged version answers by filing the next."""
    L = G.lineage_of(rep, v)
    lin, recs = rep["lineages"][L], rep["_recs"]
    leaf = lin["leaf"]
    if not leaf:
        return {"state": "waits", "since": None, "on": v, "why": "its lineage forks"}
    row, said = rep["versions"][leaf], recs[leaf]["body"].get("state")
    stood = G.stood(rep, leaf, recs)
    live = sorted((recs[c]["at"], c) for c in row["challenged_by"] if c not in stood)
    if live:
        at, c = live[0]
        return {"state": "fell", "since": at, "on": leaf, "why": f"challenged by {recs[c]['actor']}: {c}"}
    if said in GIVEN_UP and row["guard"] != "PENDING":
        return {"state": "fell", "since": recs[leaf]["at"], "on": leaf, "why": said}
    merged = _merged(rep, L)
    done = said not in OPEN and row["guard"] != "PENDING" and lin["reliance"] != "CHALLENGED"
    if done or merged:
        return {"state": "stands", "since": None, "on": leaf, "why": "merged" if merged and not done else said}
    return {"state": "waits", "since": None, "on": leaf, "why": "; ".join(row["waiting"]) or said or "open"}


def _held(reports, home, v):
    """The store that holds version `v`: the lean's own first."""
    return next((n for n in [home, *sorted(set(reports) - {home})] if G.lineage_of(reports[n], v)), None)


def _row(reports, name, i, r, now):
    rep, b = reports[name], r["body"]
    W = G.lineage_of(rep, b["work"])
    work, far = rep["lineages"][W], _held(reports, name, b["target"])
    out = {"id": i, "store": name, "by": r["actor"], "at": r["at"], "work": W, "target": b["target"], "in": far,
           **{k: b.get(k) for k in ("do", "if_it_falls", "until", "let_go")}, "falls": [], "now": None, "reworded": False}
    if far:
        out["now"] = ground(reports[far], b["target"])
        versions = reports[far]["lineages"][G.lineage_of(reports[far], b["target"])]["versions"]
        out["reworded"] = title(reports[far], out["now"]["on"], None) != title(reports[far], b["target"], None)
        out["falls"] = _falls(reports[far], versions, r["at"])
    state = out["now"]["state"] if far else "unseen"
    if state == "waits" and b.get("until") and now >= instant(b["until"]):
        state = "late"
    if state == "fell" and any(rep["_recs"][v]["actor"] == r["actor"] and rep["_recs"][v]["at"] > out["now"]["since"] for v in work["versions"]):
        state = "answered"
    leaf = work["leaf"] and rep["_recs"][work["leaf"]]["body"].get("state")
    out["state"] = "let go" if b.get("let_go") else "over" if leaf in CLOSED or _merged(rep, W) else state
    return out


def _is_lean(rep, i, r):
    b = r["body"]
    return (r["kind"] == "attest" and b.get("verdict") == LEAN and _signed(rep, i) and isinstance(b.get("work"), str)
            and G.lineage_of(rep, b["work"]) is not None and (_text(b.get("let_go")) if b.get("let_go") is not None else _text(b.get("do")) and _text(b.get("if_it_falls")))
            and (b.get("until") is None or instant(b["until"]) is not None))


def leans(reports, now, by=None, every=False):
    """{"leans": [...], "unread": {store: why}} over `reports` ({store: report with `_recs` and `_basis`}): the newest lean
    of each actor's work on each lineage, what fell first."""
    good, last = {n: r for n, r in reports.items() if "_error" not in r}, {}
    for n, rep in sorted(good.items()):
        place = G.places(rep["_recs"])
        for i, r in rep["_recs"].items():
            if _is_lean(rep, i, r) and (by is None or r["actor"] == by):
                far = _held(good, n, r["body"]["target"])
                on = G.lineage_of(good[far], r["body"]["target"]) if far else r["body"]["target"]
                k = (n, r["actor"], G.lineage_of(rep, r["body"]["work"]), on)
                if k not in last or (last[k][1]["at"], place[last[k][0]], last[k][0]) < (r["at"], place[i], i):
                    last[k] = (i, r)
    rows = [_row(good, k[0], i, r, now) for k, (i, r) in last.items()]
    order = [*NOW, *(s for s in WORDS if s not in NOW)]
    return {"leans": sorted((x for x in rows if every or x["state"] in NOW), key=lambda x: (order.index(x["state"]), x["at"], x["id"])),
            "unread": {n: r["_error"] for n, r in sorted(reports.items()) if "_error" in r}}


def answer(readings, q, now, budget, adapter):
    """The leans over `readings` (warrant.across.Reading) for `across` query=leans {actor?, offset?, max_bytes?}: one page of
    rows, each with the titles of the work and of its ground. The hour of `now` is in the query, so in the lens: a lean
    turns late by the clock, and the same lens over the same root gives the same rows."""
    if set(q) - {"query", "actor", "offset", "max_bytes"} or "actor" in q and not S.is_actor(q["actor"]):
        raise A.Refusal("BAD_REQUEST", "leans takes actor, offset and max_bytes")
    if any(k in q and (type(q[k]) is not int or q[k] < least) for k, least in (("offset", 0), ("max_bytes", 1))):
        raise A.Refusal("BAD_REQUEST", "offset is an integer of at least 0, max_bytes of at least 1")
    now, start, budget = now - now % 3600, q.get("offset", 0), min(budget, q.get("max_bytes", budget))
    xs = sorted(A.united(readings), key=lambda x: x.name)
    read = [x for x in xs if x.why is None]
    unavailable = [{"store": x.name, "why": str(x.why)[:A.TEXT]} for x in xs if x.why is not None]
    reports = {x.name: dict(x.rep, _recs=x.view.recs, _basis=x.view.basis, _profile=x.view.profile) for x in read}
    rows = [dict(x, statement=title(reports[x["store"]], x["work"]), on=title(reports[x["in"]], x["now"]["on"]) if x["in"] else None)
            for x in leans(reports, now, q.get("actor"))["leans"]]
    query = {"query": "leans", "now": now, **({"actor": q["actor"]} if "actor" in q else {})}
    root, lens = A.identity({x.key: x.rep for x in read}, unavailable, read[0].rep["code"] if read else E.code_identity(), adapter,
                            dict(query, page={"offset": start, "budget": budget}), {x.key: x.shown() for x in read})
    out = {"warrant": A.FORMAT, "completeness": "UNATTESTED", "untrusted": True, "query": query, "stores": [x.header() for x in read],
           "unavailable": unavailable, "total": len(rows), "offset": start, "next": len(rows), "leans": [], "root": root, "lens": lens}
    used = A._dumped(out)
    for k, row in enumerate(rows[start:], start):
        used += A._dumped(row) + 2
        if used > budget:
            if not out["leans"]:
                raise A.Refusal("RESOURCE_LIMIT", f"one lean and the header are {used} bytes; {budget} are allowed")
            break
        out["leans"].append(row)
        out["next"] = k + 1
    out["next"] = None if out["next"] >= len(rows) else out["next"]
    return out


def leaning(rep, others, actor, work, on, do=None, if_it_falls=None, until=None, let_go=None, now=0):
    """The record `lean` files: `work` a version or lineage of this store the actor has filed in, `on` one held here or
    in one of `others` ({name: report})."""
    W = G.lineage_of(rep, _full(rep, work))
    if W is None or actor not in {rep["_recs"][v]["actor"] for v in rep["lineages"][W]["versions"]}:
        raise Failed("WORK", f"{work} is no work of {actor}'s here: a lean is its author's own bet")
    hits = {}
    for name, r in {"": rep, **others}.items():
        try:
            hits[name] = _full(r, on)
        except Failed:
            continue
    v = next(iter(hits.values()), None)
    held = next((r for name, r in {"": rep, **others}.items() if name in hits), None)
    if v is None or len(set(hits.values())) != 1 or G.lineage_of(held, v) is None:
        raise Failed("ON", f"{on} names no one version in the stores read: --from names a checkout of the store that holds it")
    if held is rep and G.lineage_of(rep, v) == W:
        raise Failed("ON", "a work does not lean on itself")
    if v == G.lineage_of(held, v):                         # named by its root: the version that stands there now
        v = held["lineages"][v]["leaf"] or v
    body = {"target": v, "verdict": LEAN, "work": W}
    if let_go is not None:
        if not _text(let_go) or do or if_it_falls or until:
            raise Failed("LET_GO", "--let-go says why, and stands alone")
        return R.record("attest", actor, 0, dict(body, let_go=let_go), refs=[v, W])
    if not (_text(do) and _text(if_it_falls)) or do.strip() == if_it_falls.strip():
        raise Failed("STAKES", "say what you do because of it (--do) and what you do if it falls (--if-it-falls): two different things")
    if until is not None and (instant(until) is None or instant(until) <= now):
        raise Failed("UNTIL", "--until is a UTC time to come, 2027-01-05T00:00:00Z")
    return R.record("attest", actor, 0, dict(body, do=do, if_it_falls=if_it_falls, **({"until": until} if until else {})), refs=[v, W])


# ---------------------------------------------------------------- the command line

def title(rep, v, size=110):
    """What a version calls itself, in one line."""
    r = rep["_recs"].get(v)
    b = r["body"] if r else {}
    lin = rep["lineages"].get(G.lineage_of(rep, v)) if r else None
    if not (b.get("statement") or b.get("text") or b.get("title")) and lin:       # a pull request's head: its root names it
        b = rep["_recs"][lin["versions"][0]]["body"]
    s = " ".join(str(b.get("statement") or b.get("text") or b.get("title") or v[:12]).split())
    return s if size is None or len(s) <= size else s[:size - 1] + "…"


def _line(reports, x):
    on = title(reports[x["in"]], x["now"]["on"]) if x["in"] else "(його немає в прочитаних сховищах)"
    out = [f"### {WORDS[x['state']]}: {on}",
           f"{x['by']} · {x['store']} · робота {x['work'][:12]}: {title(reports[x['store']], x['work'], 80)}"]
    if x["let_go"]:
        return PL.lines([*out, f"- чому: {x['let_go']}"])
    out += [f"- спирається на {x['target'][:12]}" + (f" ({x['in']})" if x["in"] and x["in"] != x["store"] else "")
            + (f": {x['now']['why']}" if x["now"] else ""),
            f"- робить: {x['do']}", f"- якщо впаде: {x['if_it_falls']}"]
    out += ["- слова опори відтоді змінилися: перечитай її"] if x["reworded"] else []
    out += [f"- до {x['until']}"] if x["until"] else []
    out += [f"- заперечень відтоді: {len(x['falls'])}"] if x["falls"] else []
    return PL.lines(out)


def text(reports, got):
    out = ["\n\n".join(_line(reports, x) for x in got["leans"]) or "Ніхто ні на що не спирається наперед."]
    return "\n\n".join(out + [f"Не прочитано {n}: {e}" for n, e in got["unread"].items()])


def run(argv):
    ap = Args(prog="warrant-agent", description=__doc__, allow_abbrev=False,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p, q = (sub.add_parser(x, allow_abbrev=False) for x in ("lean", "leans"))
    for name in ("work", "on", "actor"):
        p.add_argument("--" + name, required=True)
    for name in ("do", "if-it-falls", "until", "let-go", "root", "key"):
        p.add_argument("--" + name)
    p.add_argument("--from", dest="others", action="append", default=[], metavar="DIR")
    q.add_argument("--by")
    q.add_argument("--all", action="store_true")
    q.add_argument("--json", action="store_true")
    q.add_argument("--root", action="append")
    a = ap.parse_args(argv)
    now = int(time.time())
    if a.cmd == "leans":
        space = _space(a.root)
        reports = {n: space.report(n) for n in space.roots}
        got = leans(reports, now, a.by, a.all)
        if a.json:
            dump(got)
        else:
            print(text(reports, got))
        return 0
    repo = Repo(a.root)
    rec = leaning(repo.report(), {r: Repo(r).report() for r in a.others}, a.actor, a.work, a.on, a.do, a.if_it_falls, a.until, a.let_go, now)
    if not a.key:
        raise Failed("SEED", "--key names the seed that signs it")
    dump({"filed": repo.file(a.actor, load_key(a.key, repo.root), [rec])})
    return 0


def main(argv=None):
    return run_main(run, sys.argv[1:] if argv is None else argv)
