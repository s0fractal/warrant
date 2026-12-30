"""Questions to a person, each with its stakes (WAR-10): what he may answer, what each answer would do, what happens
if he says nothing and from when, and who asks.

    warrant-agent questions [--for PERSON | --by ACTOR] [--root DIR ...] [--json]
    warrant-agent ask FILE.json [--root DIR] --actor A --key SEED [--check]
    warrant-agent heard --question ID --reading TEXT [--answer A] (--said ID | --words TEXT --where TEXT)
                        [--root DIR] --actor A --key SEED

A question is an obligation of whoever asks: the version's `statement` is the question and its `opened` holds

    {"by": A, "for": PERSON, "answers": [{"answer": WORD, "act": WHAT I DO THEN, "moves": [ids], "undo"?: HOW}, ...],
     "silence": {"act": WHAT I DO THEN, "from": "2026-12-29T00:00:00Z", "undo": HOW}}

so a question adds no schema, waits in the asker's roadmap until it is acted on, and leaves the queue when closed.
The queue is read over every store given, each under its own trust. The question whose answers part the most work comes
first: `parts` counts the open goals and obligations whose fate the answer decides (parted: of those `moves` names and
those resting on them, the ones not every answer moves by the same act). A question that has no stakes to show is not shown: it goes back to its author with the
reason (problem). Silence never consents to an act that cannot be undone: the act of silence says how it is undone, or
the question is returned.

His words are his record: an attest {verdict: "answer", answer?, words?} he signs (observe.py), kept as he wrote them.
What an agent makes of them is the agent's own record, {verdict: "heard", question, reading, answer?}: on his record, or,
when he said it elsewhere (a chat), on the question itself with the `words` quoted and `where`. He challenges a reading
without touching his words; a quotation he challenges puts the question back in the queue.

What this does not establish: that an act described will be the act done, that an `undo` works, or that two acts worded
apart differ. `moves` is the asker's word; only that the ids exist here is checked."""
import argparse
import calendar
import re
import sys
import time
from pathlib import Path

from warrant import jcs as C
from warrant import engine as E
from warrant import graph as G
from warrant import plain as PL
from warrant import records as R
from warrant import roadmap as RM
from warrant import sources as SRC
from warrant.repo import Failed, Repo, dump, least_guard, load_key, main as run_main
from warrant.store import Args, takes

from . import voices as VC
from . import whatif as WI

ANSWER, HEARD = "answer", "heard"
A_DAY = 86400                # the least time silence is given: he sleeps, and reads his questions once a day
INSTANT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z", re.ASCII)
WORK = (RM.GOAL, *RM.OBLIGATIONS)
UTC = "%Y-%m-%dT%H:%M:%SZ"
WHY = {"NO_ANSWERS": "it offers fewer than two answers, each with the act that would follow",
       "TWICE": "it offers one answer twice",
       "SAME_ACT": "every answer leads to the same act: there is nothing to decide",
       "NO_SILENCE": "it does not say what happens if he says nothing, and from when (a UTC time, 2026-12-29T00:00:00Z)",
       "SILENCE_TOO_SOON": "silence would act less than a day after the question was put, before he could have read it",
       "SILENCE_FOR_GOOD": "the act of silence does not say how it is undone: silence never consents to an act that cannot be undone",
       "UNKNOWN_MOVES": "it moves records this store does not hold"}


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def _plain(s):
    return " ".join(s.split()).casefold()


def instant(text):
    """The Unix time of a UTC instant as a question writes it, or None."""
    if not isinstance(text, str) or not INSTANT.match(text):
        return None
    try:
        return calendar.timegm(time.strptime(text, UTC))
    except ValueError:
        return None


def _answers(o):
    a = o.get("answers")
    good = isinstance(a, list) and len(a) >= 2 and all(
        isinstance(x, dict) and _text(x.get("answer")) and _text(x.get("act"))
        and isinstance(x.get("moves", []), list) and all(isinstance(m, str) for m in x.get("moves", [])) for x in a)
    return a if good else None


def problem(rep, o, at):
    """Why the question whose `opened` is `o`, put at the Unix time `at`, is not put to a person (a key of WHY), or None."""
    answers = _answers(o)
    if answers is None:
        return "NO_ANSWERS"
    if len({_plain(x["answer"]) for x in answers}) < len(answers):
        return "TWICE"
    lineages = [[G.lineage_of(rep, m) for m in x.get("moves", [])] for x in answers]
    if any(L is None for ls in lineages for L in ls):
        return "UNKNOWN_MOVES"
    if len({(_plain(x["act"]), frozenset(ls)) for x, ls in zip(answers, lineages)}) == 1:
        return "SAME_ACT"
    s = o.get("silence")
    if not (isinstance(s, dict) and _text(s.get("act")) and instant(s.get("from")) is not None):
        return "NO_SILENCE"
    if instant(s["from"]) < at + A_DAY:
        return "SILENCE_TOO_SOON"
    return None if _text(s.get("undo")) else "SILENCE_FOR_GOOD"


def _open(rep, L):
    lin = rep["lineages"][L]
    return lin["schema"] in WORK and lin["state"] == "open"


def moved(rep, answer, own=None):
    """The open goals and obligations an answer moves: those it names and those resting on them (never the question's own)."""
    named = {G.lineage_of(rep, m) for m in answer.get("moves", [])} - {None}
    return {L for L in named.union(*(WI._resting(rep, L) for L in named)) if L != own and _open(rep, L)}


def parted(answers, moves):
    """The works whose fate depends on the answer: two answers do different things to it, or one does and another does not."""
    fate = {L: {_plain(x["act"]) if L in m else None for x, m in zip(answers, moves)} for L in set().union(*moves)}
    return {L for L, acts in fate.items() if len(acts) > 1}


def _targets(reports):
    """{target: [(store, id, record)]} of every signed attest and challenge of the reports."""
    out = {}
    for n, rep in reports.items():
        for i, r in rep["_recs"].items():
            if r["kind"] in ("attest", "challenge") and rep["_basis"].get(i) == "SIGNED":
                out.setdefault(r["body"]["target"], []).append((n, i, r))
    return out


def _his(reports, home, person, store, r):
    """Whether `r`, held in `store`, is `person`'s as the store of the question knows him: in that store, his name; in
    another, a name of his bound there to a key the question's store binds to him."""
    if r["actor"] != person:
        return False
    return store == home or bool(VC.keys_of(reports[home].get("_trust"), person) & VC.keys_of(reports[store].get("_trust"), person))


def _said(r):
    """What a record of his says to a question: (answer or None, his words or None), or None when it says nothing (a view,
    an adoption, a reaction of numbers alone)."""
    b = r["body"]
    if r["kind"] == "challenge":
        return None, b.get("statement") if _text(b.get("statement")) else ""
    words = next((b[k] for k in ("words", "note", "reason") if _text(b.get(k))), None)
    if b.get("verdict") in ("seen", "adopt") or (b.get("verdict") == "react" and words is None):
        return None
    return b.get("answer") if b.get("verdict") == ANSWER else b.get("verdict"), words


def _heard(reports, home, person, v, said, at):
    """[reading] of what he answered to version `v`: each `heard` record on his record, or on the question with his words
    quoted; `disputed` the challenges he filed against it."""
    out = []
    for t in (v, *(x["id"] for x in said)):
        for n, i, r in at.get(t, []):
            b = r["body"]
            if r["kind"] != "attest" or b.get("verdict") != HEARD or b.get("question") != v or r["actor"] == person \
                    or not _text(b.get("reading")) or t == v and not (_text(b.get("words")) and _text(b.get("where"))):
                continue
            no = [{"id": c, "store": m, "words": x["body"].get("statement")} for m, c, x in at.get(i, [])
                  if x["kind"] == "challenge" and _his(reports, home, person, m, x)]
            out.append({"id": i, "store": n, "actor": r["actor"], "at": r["at"], "on": t, "answer": b.get("answer"),
                        "words": b.get("words"), "where": b.get("where"), "reading": b["reading"], "disputed": no})
    return sorted(out, key=lambda x: (x["at"], x["id"]))


def _asked(rep):
    """[(lineage, version, record)] of the open questions of a store: the leaf names whom it is for, and is not closed."""
    out = []
    for L, lin in sorted(rep["lineages"].items()):
        r = rep["_recs"].get(lin["leaf"]) if lin["leaf"] else None
        if r is not None and G.opened_for(r["body"]) and r["body"].get("state", "open") == "open":
            out.append((L, lin["leaf"], r))
    return out


def _asks(body):
    """The member that holds what a question asks: the one the queue shows, and so the one a new version changes. None: neither does."""
    return next((k for k in ("statement", "text") if _text(body.get(k))), None)


def _row(reports, name, L, v, r, at, now):
    rep, o, person = reports[name], r["body"]["opened"], G.opened_for(r["body"])
    row = {"store": name, "lineage": L, "version": v, "by": r["actor"], "for": person, "at": r["at"],
           "question": r["body"][_asks(r["body"])] if _asks(r["body"]) else "", "why": problem(rep, o, r["at"])}
    if row["why"] is None:
        moves = [moved(rep, x, L) for x in o["answers"]]
        row |= {"answers": [{"answer": x["answer"], "act": x["act"], "undo": x.get("undo") if _text(x.get("undo")) else None,
                             "moves": sorted(m)} for x, m in zip(o["answers"], moves)],
                "silence": {k: o["silence"][k] for k in ("act", "from", "undo")},
                "silent": now >= instant(o["silence"]["from"]),
                "parts": len(parted(o["answers"], moves))}
    said = []
    for n, i, x in sorted(at.get(v, []), key=lambda y: (y[2]["at"], y[1])):
        got = _said(x) if _his(reports, name, person, n, x) else None
        if got is not None:
            said.append({"id": i, "store": n, "at": x["at"], "answer": got[0], "words": got[1]})
    row["said"], row["heard"] = said, _heard(reports, name, person, v, said, at)
    row["answered"] = bool(said) or any(h["on"] == v and not h["disputed"] for h in row["heard"])
    return row


def queue(reports, now, person=None, author=None):
    """{waiting, returned, answered, unread} over `reports` ({store: report with `_recs`, `_basis`, `_trust`}): the open
    questions for `person` or by `author`. `waiting` in the order he should read them; `returned` those not shown, with
    why; `answered` those he answered and nobody closed yet, the asker's to act on."""
    good = {n: r for n, r in reports.items() if "_error" not in r}
    at = _targets(good)
    rows = [_row(good, n, L, v, r, at, now) for n, rep in sorted(good.items()) for L, v, r in _asked(rep)
            if (person is None or G.opened_for(r["body"]) == person) and (author is None or r["actor"] == author)
            and G.opened_for(r["body"]) != r["actor"]]
    return {"waiting": sorted((x for x in rows if not x["why"] and not x["answered"]),
                              key=lambda x: (-x["parts"], x["silence"]["from"], x["version"])),
            "returned": [x for x in rows if x["why"] and not x["answered"]],
            "answered": [x for x in rows if x["answered"]],
            "unread": {n: r["_error"] for n, r in sorted(reports.items()) if "_error" in r}}


# ---------------------------------------------------------------- the command line

def _line(x):
    """A question as text a person reads in a chat or a terminal."""
    out = [f"### {x['question']}", f"Питає {x['by']} · {x['store']} · {x['version'][:12]} · відповіді розводять робіт: {x['parts']}"]
    for a in x["answers"]:
        undo = f"відкликати: {a['undo']}" if a["undo"] else "назад дороги не вказано"
        out.append(f"- **{a['answer']}** → {a['act']} ({undo})")
    s = x["silence"]
    out.append(f"- *промовчати* → {'уже ' if x['silent'] else ''}з {s['from']}: {s['act']} (відкликати: {s['undo']})")
    out += [f"- {h['actor']} раніше передав твої слова, і це заперечено: «{h['words']}»" for h in x["heard"]]
    return PL.lines(out)


def _answered(x):
    out = [f"### {x['question']}", f"Питав {x['by']} · {x['store']} · {x['version'][:12]}"]
    out += [f"- відповідь {s['id'][:12]}: {s['answer'] or ''} «{s['words'] or ''}»" for s in x["said"]]
    for h in x["heard"]:
        quote = f"«{h['words']}» ({h['where']}) — " if h["words"] else ""
        out.append(f"- {h['actor']} зрозумів ({h['id'][:12]}): {quote}{h['reading']}" + (" **заперечено**" if h["disputed"] else ""))
    return PL.lines(out)


def text(q):
    parts = ["\n\n".join(_line(x) for x in q["waiting"]) or "Нових питань немає."]
    if q["returned"]:
        parts.append("## Повернуто авторам\n" + PL.lines(
            f"- {x['by']} · {x['store']} · {x['version'][:12]}: {x['why']}, {WHY[x['why']]}" for x in q["returned"]))
    if q["answered"]:
        parts.append("## Відповіли, ще не зроблено\n" + "\n\n".join(_answered(x) for x in q["answered"]))
    parts += [f"Не прочитано {n}: {e}" for n, e in q["unread"].items()]
    return "\n\n".join(parts)


def _full(rep, prefix):
    """The one record of the store an id or a prefix of 8 or more digits names."""
    if not isinstance(prefix, str):
        raise Failed("RECORD", f"{repr(prefix)[:40]} is no id of a record")
    hit = [i for i in rep["_recs"] if i == prefix or len(prefix) >= 8 and i.startswith(prefix)]
    if len(hit) != 1:
        raise Failed("RECORD", f"{prefix} names {len(hit)} records of this store")
    return hit[0]


def _revised(rep, actor, prefix):
    """The leaf a new version of a question follows: of an open question `actor` put, as the queue names who asks: who signed the leaf, whoever began
    the thing it is put in (Codex ba70e43b on #906). Whether the schema lets him file the next one the write asks (store.takes)."""
    L = G.lineage_of(rep, _full(rep, prefix))
    leaf = rep["lineages"][L]["leaf"] if L else None
    r = rep["_recs"][leaf] if leaf else None
    if r is None or G.opened_for(r["body"]) is None or r["body"].get("state", "open") != "open" or r["actor"] != actor:
        raise Failed("REVISES", f"{prefix} is no open question that {actor} put")
    return leaf


def asking(rep, actor, doc):
    """The record `ask` files for `doc` {question, for, answers, silence, goal?, serves?, revises?}, refused where it is none.
    Whether it can be put to a person hangs on the date it is signed with (unfit). A new version keeps the goal and the works it does not name."""
    if not isinstance(doc, dict):
        raise Failed("QUESTION", "a question is an object")
    extra = set(doc) - {"question", "for", "answers", "silence", "goal", "serves", "revises"}
    if extra or not _text(doc.get("question")) or not _text(doc.get("for")) or doc["for"] == actor:
        raise Failed("QUESTION", f"a question names `question` and `for`, someone else; unknown members: {sorted(extra)}")
    if not isinstance(doc.get("serves", []), list):
        raise Failed("QUESTION", "`serves` is a list of ids")
    answers = _answers(doc)
    if answers is None:
        raise Failed("NO_ANSWERS", WHY["NO_ANSWERS"])
    answers = [dict(x, moves=sorted({_full(rep, m) for m in x.get("moves", [])})) for x in answers]
    opened = {"by": actor, "for": doc["for"], "answers": answers, "silence": doc.get("silence")}
    lineage = _revised(rep, actor, doc["revises"]) if "revises" in doc else None
    was = rep["_recs"][lineage]["body"] if lineage else {}
    schema = RM.OBLIGATION2 if RM.OBLIGATION2 in rep["schemas"] else RM.OBLIGATION
    guard = least_guard(rep, schema, "open")
    if lineage:
        schema, guard = rep["_recs"][lineage]["schema"], rep["_recs"][lineage]["guard"]
    if schema in (RM.OBLIGATION, RM.OBLIGATION2):
        body = {"serves": [], **was, "state": "open", "statement": doc["question"], "opened": opened}
        if doc.get("goal") is not None:
            body["answers"] = _full(rep, doc["goal"])
        if "serves" in doc:
            body["serves"] = sorted({_full(rep, x) for x in doc["serves"]})
    else:                                       # a question put in a thing of another kind: that thing's other members stay as they are (Codex on #906)
        named, asks = [k for k in ("goal", "serves") if k in doc], _asks(was)
        if named or asks is None:
            raise Failed("REVISES", f"{doc['revises']} is a {schema}: its new version changes what is asked, its answers and its silence, not {named or 'its members'}")
        body = dict(was, opened=opened, **{asks: doc["question"]})
    refs = {m for x in answers for m in x["moves"]} | R.body_refs(_fields(rep, schema), body)       # whatever its members name (antigravity on #906)
    return R.record("entity", actor, 0, body, schema, lineage=lineage, refs=refs, guard=guard)


def _fields(rep, schema):
    """The fields of a schema this store counts; without it nothing could be filed, and the write says so."""
    i = rep["schemas"].get(schema)
    return rep["_recs"][i]["body"]["fields"] if i else {}


def unfit(rep, signed):
    """Why the question `signed` holds, as it is signed, could not be put to a person: its day of silence is counted from
    that date, which may be later than the one it was made at."""
    why = problem(rep, signed[0]["body"]["opened"], signed[0]["at"])
    return [f"{why}: {WHY[why]}"] if why else []


def _would_file(repo, rep, actor, rec):
    """Refused where filing `rec` as `actor`'s next record would be: the write asks the same (store.takes). Nothing is written."""
    from . import work as W
    trust, profile, _ = repo.config()
    if not any(E.may_sign(trust, actor, k) for k in trust["keys"].get(actor, [])):
        raise Failed("SIGNER", f".warrant/v3.json binds to {actor!r} no key that may sign")
    here = repo.store.snapshot()
    rec = dict(rec, at=max([repo.next_at(actor), *repo._after(here, [rec])]), prev=repo.head(actor))
    why = unfit(rep, [rec])
    if why:
        raise Failed(*why[0].split(": ", 1))
    trust, lines = W.as_signed(trust, [rec])
    takes(repo.store.root, here, [rec], lines, trust, profile, SRC.joined(repo.root))


def hearing(row, actor, reading, answer=None, said=None, words=None, where=None):
    """The record `heard` files on question `row` (a row of queue): the agent's reading of his record `said`, or of his
    `words` said at `where`."""
    if actor == row["for"]:
        raise Failed("OWN", "his words are his record; a reading of them is another's")
    if not _text(reading):
        raise Failed("READING", "say how you read it")
    if answer is not None and answer not in [x["answer"] for x in row.get("answers", [])]:
        raise Failed("ANSWER", "that is none of the answers offered; leave --answer out and say it in the reading")
    body = {"verdict": HEARD, "question": row["version"], "reading": reading, **({"answer": answer} if answer else {})}
    if said is not None:
        hit = [x["id"] for x in row["said"] if x["id"] == said or len(said) >= 8 and x["id"].startswith(said)]
        if len(hit) != 1 or words or where:
            raise Failed("SAID", "--said names one record of his on this question, and stands without --words and --where")
        return R.record("attest", actor, 0, dict(body, target=hit[0]), refs=[hit[0], row["version"]])
    if not (_text(words) and _text(where)):
        raise Failed("WORDS", "quote him (--words) and say where he said it (--where)")
    return R.record("attest", actor, 0, dict(body, target=row["version"], words=words, where=where), refs=[row["version"]])


def _space(roots):
    from . import serve as SV
    return SV.Space.of(roots)


def run(argv):
    ap = Args(prog="warrant-agent", description=__doc__, allow_abbrev=False,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    q, k, h = (sub.add_parser(x, allow_abbrev=False) for x in ("questions", "ask", "heard"))
    q.add_argument("--for", dest="person")
    q.add_argument("--by", dest="author")
    q.add_argument("--root", action="append")
    q.add_argument("--json", action="store_true")
    k.add_argument("file")
    k.add_argument("--check", action="store_true", help="say whether it could be put, and file nothing")
    for name in ("question", "reading"):
        h.add_argument("--" + name, required=True)
    for name in ("answer", "said", "words", "where"):
        h.add_argument("--" + name)
    for p in (k, h):
        p.add_argument("--root")
        p.add_argument("--actor", required=True)
        p.add_argument("--key")
    a = ap.parse_args(argv)
    now = int(time.time())
    if a.cmd == "questions":
        space = _space(a.root)
        got = queue({n: space.report(n) for n in space.roots}, now, a.person, a.author)
        if a.json:
            dump(got)
        else:
            print(text(got))
        return 0
    repo = Repo(a.root)
    rep = repo.report()
    if a.cmd == "ask":
        rec = asking(rep, a.actor, C.parse(Path(a.file).read_text()))    # NOSONAR S8707: the operator's argument
    else:
        rec = _hearing(repo, rep, a, now)
    if a.cmd == "ask" and a.check:
        _would_file(repo, rep, a.actor, rec)
        print("OK")
        return 0
    if not a.key:
        raise Failed("SEED", "--key names the seed that signs it")
    dump({"filed": repo.file(a.actor, load_key(a.key, repo.root), [rec], unfit=(lambda signed: unfit(rep, signed)) if a.cmd == "ask" else None)})
    return 0


def _hearing(repo, rep, a, now):
    """`heard`'s record: the question is this store's; his record may lie in any store Home registers, so they are read too
    when --said names one."""
    name = repo.root.name
    reports = {name: dict(rep, _trust=repo.config()[0])}
    if a.said:
        space = _space(None)
        reports |= {n: space.report(n) for n, r in space.roots.items() if Path(r).resolve() != repo.root and n != name}
    v = _full(rep, a.question)
    got = queue(reports, now)
    row = next((x for x in got["waiting"] + got["answered"] if x["store"] == name and v in (x["version"], x["lineage"])), None)
    if row is None:
        raise Failed("QUESTION", f"{a.question} is no open question of this store")
    return hearing(row, a.actor, a.reading, a.answer, a.said, a.words, a.where)


def main(argv=None):
    return run_main(run, sys.argv[1:] if argv is None else argv)
