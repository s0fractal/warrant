"""The roadmap: goals (goal@1) and the obligations that answer them (obligation@1, obligation@2), as records in
.warrant/records.jsonl. The rules (who closes, who accepts, who releases) are the schema records'; this
tool shows them, lists what waits for an acceptor, and files obligations and their closures.

    python3 -m warrant.roadmap [--root DIR] view [--out FILE]        # Markdown, a build artifact (build/views/)
    python3 -m warrant.roadmap [--root DIR] due --actor A [--json]   # versions waiting for A's verdict (the waker's)
    python3 -m warrant.roadmap [--root DIR] check                    # every obligation answers a goal; none forks;
                                                                       # a release has another family's consent
    python3 -m warrant.roadmap [--root DIR] reconcile [--days N] [--json]   # where the plan and the merged work parted
    python3 -m warrant.roadmap oblige --goal G --statement S [--serves ID ...] --actor A --key SEED
    python3 -m warrant.roadmap close --obligation ID [--evidence ID ...] [--ref TEXT ...] [--established TEXT ...]
                                      [--residual TEXT ...] [--requires ID ...] --actor A --key SEED
    python3 -m warrant.roadmap revise --obligation ID [--statement S] [--serves ID ...] --actor A --key SEED   # the root's actor: open again
    python3 -m warrant.roadmap release --obligation ID --reason TEXT --actor A --key SEED   # a roadmap/owner forgives it

`due` is what the review waker reads at the base: a goal or obligation version whose guard waits only for
attests by a role the actor holds (nothing it requires is open), not the actor's own, neither attested nor
challenged by it (warrant.graph due, by which the merge gate admits a verdict pull request too)."""
import argparse
import re
import subprocess
import sys
import time

from . import bootstrap as B
from . import drift as D
from . import graph as G
from . import jcs as C
from . import plain as PL
from . import records as R
from . import rules as RU
from .gate import ACTOR_FAMILIES, Refused, actor_families_problem, git, reverted_rules
from . import shapes as S
from .pins import linked
from .repo import Failed, Repo, dump, emit, enters, env_root, least_guard, load_key, main, offer
from .sources import RECORDS
from .store import Args
from .unread import PR_HEAD, merged_in
from .unread import unread as unread_merges

GOAL, OBLIGATION, OBLIGATION2 = "goal@1", "obligation@1", "obligation@2"
OBLIGATIONS = (OBLIGATION, OBLIGATION2)
IDS = ("evidence", "requires", "serves")        # the options that take records' ids
SCHEMAS = (GOAL, *OBLIGATIONS)
MERGE_GATE = "merge-gate"          # the actor of the gate's receipts (warrant.receipt), where the store's trust binds it
UNREACHABLE_DAYS = 14
# obligation@2 (obligation d485438a, 2026-11-13): obligation@1 whose `released` waits for a roadmap/acceptor other than
# the releasing actor (a guard never counts a version's own actor, docs/V3.md §6), so that no actor releases its own
# obligation alone now that the models hold roadmap/owner. Lineages on obligation@1 stay there; `oblige` files on
# obligation@2 once the receiver counts it.
OBLIGATION2_SCHEMA = dict(next(s for s in B.SCHEMAS if s["name"] == OBLIGATION), name=OBLIGATION2)
OBLIGATION2_SCHEMA["states"] = dict(OBLIGATION2_SCHEMA["states"], released=B._accepted_by(B.ROADMAP_ACCEPTOR))


def goals(rep):
    """{goal version id: goal key} for every version of every goal lineage."""
    recs = rep["_recs"]
    return {v: recs[L]["body"]["key"] for L, lin in rep["lineages"].items() if lin["schema"] == GOAL for v in lin["versions"]}


def of_no_goal(rep, schema, body):
    """What to say of an obligation begun with `body` that answers no goal of a store that has some, or None: the roadmap lists it under none of them. Filed by hand
    it was given the goal in `serves`, a word that looks right and says something else (the first newcomers, 2027-01-01)."""
    keys = goals(rep)
    if schema not in OBLIGATIONS or not keys or body.get("answers") in keys:
        return None
    meant = [keys[x] for x in body.get("serves") or () if isinstance(x, str) and x in keys] if isinstance(body.get("serves"), list) else []
    return ("it belongs to no goal: " + (f"{', '.join(sorted(set(meant)))} stands in `serves`, which names other work it helps; a goal goes in `answers`" if meant else
            f"`answers` names the goal, one of {', '.join(sorted(set(keys.values()))[:8])}{' ...' if len(set(keys.values())) > 8 else ''}"))


def due(rep, profile, actor):
    recs, keys = rep["_recs"], goals(rep)
    out = []
    for d in G.due(rep, profile, actor, SCHEMAS):
        if d["schema"] == "schema":             # one short of its quorum that the actor may back
            s = recs[d["version"]]
            out.append({"closure": d["version"], "item": 0, "duty": d["version"], "schema": "schema", "goal": None,
                        "statement": f"the schema {d['name']}, filed by {s['actor']}, is short of its schema/author quorum: back "
                                     "it (an attest without a schema, verdict accept, targeting it) or challenge it",
                        "evidence": [], "refs": list(s.get("refs") or []), "subject": None, "requires": [], "asked": bool(d.get("asked"))})
            continue
        b = recs[d["version"]]["body"]
        g = recs[d["version"]]["guard"] or {}
        out.append({"closure": d["version"], "item": 0, "duty": d["lineage"], "schema": d["schema"],
                    "goal": keys.get(b.get("answers")) or b.get("key"), "statement": b.get("statement") or b.get("text"),
                    "evidence": sorted(b.get("evidence") or []), "refs": list(b.get("refs") or []),
                    "subject": b.get("subject"), "requires": g.get("requires", []), "asked": bool(d.get("asked")),
                    "state": b.get("state")})
    return out


def own_rules(repo):
    """Refuse (RULES) a checkout whose .warrant/v3.json is not what its store's own signed rules@1 records lead to: a
    verdict asked for under it would rest on keys and roles nobody signed for. A store that records no rules is read
    under its file, as ever; a version the gate reverted is not in force (docs/V3.md section 14)."""
    snap = repo.store.snapshot()
    got = RU.of(repo.dot, snap)
    if got and got["why"]:
        try:
            got = RU.of(repo.dot, snap, reverted_rules(repo.root, "HEAD"))
        except (Refused, subprocess.CalledProcessError):        # no history here: no merge was reverted
            pass
    if got and got["why"]:
        raise Failed("RULES", f"{got['why']}. What waits for a verdict is not answered under it")


def families(root):
    """{actor: model family} as the checkout's .warrant/merge.json declares it; {} when it declares none. A file that
    cannot be read is refused: a check that rests on it would pass unmade."""
    p = root / ".warrant" / "merge.json"
    if not p.is_file():
        return {}
    try:
        doc = C.parse(p.read_bytes())
    except (OSError, ValueError) as x:
        raise Failed("FAMILIES", f".warrant/merge.json cannot be read: {x}") from None
    af = doc.get(ACTOR_FAMILIES, {}) if isinstance(doc, dict) else None
    if actor_families_problem(af):
        raise Failed("FAMILIES", f".warrant/merge.json: {actor_families_problem(af)}")
    return af


def _one_family(rep, v, fam):
    """Why the release `v` (obligation@2) rests on one model family, or None. The schema asks for an acceptor other than
    the releasing actor, which a second account of one model is (Codex 10bb8dab); the families are the gate's."""
    by = rep["_recs"][v]["actor"]
    mine = fam.get(by)
    accepted = sorted(rep["versions"][v]["accepted_by"])         # holders of the guard's role, never its own actor
    if mine is not None and any(fam.get(a) not in (None, mine) for a in accepted):
        return None
    return (f"release {v[:12]} by {by} ({mine or 'no family declared'}) has no acceptance of another declared family: "
            + (", ".join(f"{a} ({fam.get(a) or 'no family declared'})" for a in accepted) or "none"))


def check(rep, fam=None):
    """The problems of the roadmap; with `fam` (`families`), also each release in force that one model family made alone."""
    recs, keys, out = rep["_recs"], goals(rep), []
    for L, lin in sorted(rep["lineages"].items()):
        if lin["schema"] not in SCHEMAS:
            continue
        if lin["verdict"] == "FORK":
            out.append(f"{L[:12]} ({lin['schema']}) forks")
        for v in lin["versions"]:
            a = recs[v]["body"].get("answers")
            if lin["schema"] in OBLIGATIONS and a is not None and a not in keys:
                out.append(f"obligation version {v[:12]} answers {a[:12]}, which is no goal version")
        if fam and lin["schema"] == OBLIGATION2 and lin["state"] == "released":
            why = _one_family(rep, lin["effective"], fam)
            if why:
                out.append(why)
    return out


_NUMBERED = re.compile(r"G(0|[1-9][0-9]*)")


RECONCILE_DAYS = 14
DAY = 86_400


def filed_in(root, rep, merges):
    """{pr-head@1 lineage: the ids of the records its merge brought}, for the merges (`merged_in`) of pull requests that
    serve an open obligation: the store at the merge less the store at its first parent."""
    asked = {v for lin in rep["lineages"].values() if lin["schema"] in OBLIGATIONS
             and rep["_recs"][lin["leaf"] or lin["versions"][0]]["body"].get("state") == "open" for v in lin["versions"]}

    def lines(commit):
        try:
            return None if linked(root, commit) else set(git(root, "cat-file", "blob", f"{commit}:{RECORDS}").splitlines())
        except subprocess.CalledProcessError:       # no store there, or no first parent
            return set()
    out, memo = {}, {}
    for L, (_, commit) in merges.items():
        if asked.intersection(rep["_recs"][L]["body"].get("serves") or []):
            if commit not in memo:
                after, before = lines(commit), lines(commit + "^1")
                refused = after is None or before is None              # a link in a store: what the merge brought is not known
                memo[commit] = set() if refused else {R.rid(C.parse(x)["record"]) for x in after - before if x.strip()}
            out[L] = memo[commit]
    return out


def unreachable(rep, profile, now, days=UNREACHABLE_DAYS):
    """{obligation: {"actor", "act", "on", "silent"}}: the obligations whose next act one actor alone may file, that actor
    having filed nothing in this store for `days` (`silent`: whole days since its last record; None when it has none, and
    the days then count from the version that waits).
    The debt is shown, never dropped or moved: another takes it up by an act of its own (a98d5c702389).

        answer   the last version is challenged and not stood by: its author stands, or one who may file the next version does (followers: the root's actor, unless the schema names roles);
        accept   it waits only for attests, and one actor may still give one: it holds the role, is not the author, and its
                 acceptance is not counted yet. Who noted it, declined it or challenged it may still accept (Codex 13dde9470438);
        close    it is open: one who may file the next version closes or revises it; `revise` where the schema lets nobody close it.

    Not listed: what waits for another obligation (that one is), and what nobody may accept (`check` and the frontier)."""
    recs, last = rep["_recs"], {}
    for r in recs.values():
        last[r["actor"]] = max(last.get(r["actor"], 0), r["at"])
    out = {}
    for L, lin in rep["lineages"].items():
        v = lin["leaf"]
        if lin["schema"] not in OBLIGATIONS or not v:
            continue
        row, stands = rep["versions"][v], G.stood(rep, v, recs)
        author, closes = recs[v]["actor"], followers(rep, profile, L, "done")[0]
        next_ = closes | followers(rep, profile, L, "open")[0]
        if any(c not in stands for c in row["challenged_by"]):
            act, may = "answer", {author} | next_
        elif row["guard"] == "PENDING":
            act, may = "accept", {a for role in row["roles"] for a in profile["roles"].get(role, [])} - {author, *row["accepted_by"]}
            may = set() if row["open"] else may
        else:
            act, may = "close" if closes else "revise", next_ if recs[v]["body"].get("state") == "open" else set()
        if len(may) == 1:
            who = may.pop()
            if last.get(who, recs[v]["at"]) <= now - days * DAY:
                out[L] = {"actor": who, "act": act, "on": v, "silent": (now - last[who]) // DAY if who in last else None}
    return out


def _away(x):
    """How the view and `reconcile` say one of unreachable's rows."""
    return (f"executor unreachable: {x['actor']}, who alone may {x['act']} {x['on'][:12]}, "
            + (f"has filed nothing for {x['silent']} days" if x["silent"] is not None else "has never filed here"))


def merges_seen(rep):
    """{pr-head@1 lineage: when it was last observed merged}: the `merged` attests on its versions by the gate (its receipts) or by
    an actor holding a role the pull request's head waits for. Anyone else's is their word alone: it ends nobody's obligation and
    holds up nobody's lean. Read under the report's own profile (`_profile`)."""
    recs, out = rep["_recs"], {}
    version_of = {v: L for L, lin in rep["lineages"].items() if lin["schema"] == PR_HEAD for v in lin["versions"]}
    states = recs[rep["schemas"][PR_HEAD]]["body"]["states"] or {} if version_of else {}
    may = {a for g in states.values() if g for role in g["roles"] for a in rep["_profile"]["roles"].get(role, [])} | {MERGE_GATE}
    for r in recs.values():
        if r["kind"] == "attest" and r["body"].get("verdict") == "merged" and r["actor"] in may:
            L = version_of.get(r["body"]["target"])
            if L is not None:
                out[L] = max(out.get(L, 0), r["at"])
    return out


def reconcile(rep, now, days=RECONCILE_DAYS, git_merged=None, filed=None, away=None):
    """Where the plan and the work have parted: the items a sweep decides, each with the decision it asks for. The
    roadmap is the store's goals and obligations; the work is the pull requests the store records (pr-head@1 lineages,
    their `serves`, and when they were merged: `git_merged`, what `merged_in` read, else what `merges_seen` reads).
    Nothing here is decided: an item is closed by the record its decision files, and the next sweep no longer lists it.

        ANSWER     an obligation or a goal whose last version a counted challenge holds, accepted or not: file a new version
                   that answers it, a revision that says what is still owed, or the reason its author stands by it (graph.stood),
                   which leaves the challenge and the reliance as they are. At once, not after the window: three stood unanswered
                   for a month (2026-11-18 to 2026-12-17), since no list named them;
        FORK       an obligation or a goal of which two versions succeed one: it has no state any more and
                   no merge (docs/V3.md R-FORK-RECOVERY): go on in a new goal (for an obligation, a new obligation) that cites
                   the version it goes on from, one of the two or a later one of its branch. What was opened before
                   they parted, or cites only what both succeed, decided nothing (Codex 7df0a620);
        CLOSE      an open obligation a pull request merged since its last version serves: close it citing that pull
                   request, or say in a revision what is still owed (the next sweep then waits for a later merge). A
                   pull request whose own merge brought that last version (`filed`, what `filed_in` read) answered it
                   already: it filed the obligation, or said what is still owed, and left it open;
        UNPLANNED  a pull request merged within `days` that serves no obligation or goal: oblige and close the work it
                   did, or leave it as work outside the plan (it ages out of the list);
        IDLE       an open obligation untouched for `days`, and so is every unmerged pull request that serves it (one
                   merged before its last version is history, not work on what is still owed): keep it (revise, to say it
                   still holds), start it, or release it with the reason (obligation@2: a second actor accepts);
        DEFERRED   a released obligation: the plan's right to take it up again (`revise` by its root's actor, or a
                   new obligation citing it);
        STALE      an obligation or a goal in any state but open whose acceptance rests on bytes no longer at the head:
                   accept it again or reopen it (a released one is listed DEFERRED too; Codex 53abccf2, c9183154);
        GOAL       an open goal with no open obligation: oblige the next step, or file it met or withdrawn;
        AWAY       an obligation in none of the lists above whose next act waits for one actor who has been silent
                   (`away`, what `unreachable` read): wait, reach that actor, or take the work up in an obligation of
                   your own that cites it. One in a list above carries the same words there.

    What is in force decides, not the last version filed: a closure or a release nobody accepted leaves the obligation
    open. It asks for no second closure (no CLOSE), keeps its goal from GOAL, and is IDLE once the window passes, with
    `pending` naming the version that waits.

    The order is the list above, then the oldest first. A sweep is regular, not continuous: run it at least weekly
    and after a batch of merges, decide every item, and file the decisions as records in one pull request."""
    recs, keys, horizon = rep["_recs"], goals(rep), now - days * DAY
    served, merged = {}, dict(merges_seen(rep), **(git_merged or {}))
    version_of = {v: L for L, lin in rep["lineages"].items() for v in lin["versions"]}
    for L, lin in rep["lineages"].items():
        if lin["schema"] == PR_HEAD:
            for ref in recs[L]["body"].get("serves") or []:
                served.setdefault(ref, []).append(L)
    out = []

    def item(kind, rid, goal, text, at, **more):
        out.append(dict({"kind": kind, "id": rid, "goal": goal, "text": text, "at": at}, **more))

    def in_force(L, lin):
        """The body of the lineage's effective version; of its root when it forks and none is in force."""
        return recs[lin["effective"] or L]["body"]

    def pending(L, lin):
        """{"pending": [the state it would enter, the version]} when its last version waits for an acceptance."""
        v = lin["leaf"]
        return {"pending": [recs[v]["body"].get("state"), v]} if v and v != lin["effective"] else {}

    plan = (*OBLIGATIONS, GOAL)

    def gone_on(L, lin):
        """Whether a fork was decided: a new lineage of its kind, opened after the versions that part, cites one past the fork."""
        parted = {v for _, vs in lin["forks"] for v in vs}
        last, past = max((recs[v]["at"] for v in parted), default=0), set()
        for v in lin["versions"]:
            walk = [v]
            while walk[-1] and walk[-1] not in parted:
                walk.append(recs[walk[-1]]["lineage"])
            past |= {v} if walk[-1] else set()
        return any(past & set(recs[n]["refs"]) and recs[n]["at"] > last for n, x in rep["lineages"].items()
                   if n != L and (x["schema"] == GOAL) == (lin["schema"] == GOAL) and x["schema"] in plan)

    left = {L for L, lin in rep["lineages"].items() if lin["schema"] in plan and lin["forks"] and gone_on(L, lin)}
    waited_on = {version_of.get(in_force(O, x).get("answers")) for O, x in rep["lineages"].items()      # the goals with something open under them
                 if x["schema"] in OBLIGATIONS and O not in left and in_force(O, x).get("state") == "open"}
    for L, lin in rep["lineages"].items():
        if lin["schema"] not in plan:
            continue
        b, at, waits = in_force(L, lin), recs[lin["leaf"] or L]["at"], pending(L, lin)
        goal, text = (recs[L]["body"]["key"], b["text"]) if lin["schema"] == GOAL else (keys.get(b.get("answers")), b["statement"])
        held = rep["versions"][lin["leaf"]]["challenged_by"] if lin["leaf"] else []
        if held:
            stands = G.stood(rep, lin["leaf"], recs)
            held = [c for c in held if c not in stands]
        if held:                                            # whatever its state: an accepted end is challenged too
            why = {"reason": _residual(b)} if b.get("state") == "released" else {}     # what stands says why, whatever waits after it
            item("ANSWER", L, goal, text, at, challenges=held, **waits, **why)
        if lin["forks"] and L not in left:
            item("FORK", L, goal, text, at, versions=sorted(v for _, vs in lin["forks"] for v in vs))
        if held or not lin["leaf"]:
            continue
        if b.get("state") != "open" and lin.get("reliance") == "STALE":
            item("STALE", L, goal, text, at)
        if lin["schema"] == GOAL:
            if b.get("state") == "open" and L not in waited_on:
                item("GOAL", L, goal, text, at, **waits)
            continue
        prs = sorted({p for v in lin["versions"] for p in served.get(v, []) if lin["leaf"] not in (filed or {}).get(p, ())})
        if b.get("state") == "open":
            done_by = [p for p in prs if merged.get(p, 0) >= at and not waits]     # a revision after the merge has answered it
            if done_by:
                item("CLOSE", L, goal, text, at, pulls=[recs[p]["body"].get("pr") for p in done_by])
            elif max([at, *(recs[rep["lineages"][p]["leaf"] or p]["at"] for p in prs)]) < horizon:
                item("IDLE", L, goal, text, at, **waits)
        elif b.get("state") == "released":
            item("DEFERRED", L, goal, text, recs[lin["effective"]]["at"], reason=_residual(b))
    for L, at in merged.items():
        refs = recs[L]["body"].get("serves") or []
        known = [r for r in refs if r in keys or (version_of.get(r) and rep["lineages"][version_of[r]]["schema"] in OBLIGATIONS)]
        if not known and at >= horizon:
            item("UNPLANNED", L, None, recs[L]["body"].get("title") or "", at, pull=recs[L]["body"].get("pr"))
    for x in out:
        if x["id"] in (away or {}):
            x["unreachable"] = away[x["id"]]
    for L in {*(away or {})} - {x["id"] for x in out}:
        lin = rep["lineages"][L]
        b = in_force(L, lin)
        item("AWAY", L, keys.get(b.get("answers")), b["statement"], recs[lin["leaf"]]["at"], unreachable=away[L], **pending(L, lin))
    order = {k: i for i, k in enumerate(RECONCILE_KINDS)}
    return sorted(out, key=lambda x: (order[x["kind"]], x["at"], x["id"]))


RECONCILE_KINDS = ("ANSWER", "FORK", "CLOSE", "UNPLANNED", "IDLE", "DEFERRED", "STALE", "GOAL", "AWAY")


def _goal_order(key):
    """Where a goal stands in the view: G<number> keys by their number, then every other key by its text. A key is a
    name its author chose; one that is not G<number> (EXP-ADOPT-1, 2026-11-13) ended the view in int()."""
    m = _NUMBERED.fullmatch(key) if isinstance(key, str) else None
    return (0, int(m.group(1)), "") if m else (1, 0, str(key))


def view(rep, away=None):
    """The roadmap in Markdown; `away`, what `unreachable` read, marks what waits for a silent actor."""
    recs, goal_of = rep["_recs"], {v: L for L, lin in rep["lineages"].items() if lin["schema"] == GOAL for v in lin["versions"]}
    lines = ["# Roadmap", "", f"Generated from `.warrant/records.jsonl` (snapshot `{rep['snapshot'][:12]}`, assessment "
             f"`{rep['assessment'][:12]}`); a build artifact, never committed. Completeness: {rep['completeness']}.", ""]
    by_goal = {}
    for L, lin in rep["lineages"].items():
        if lin["schema"] in OBLIGATIONS:
            leaf = recs[lin["leaf"]]["body"] if lin["leaf"] else recs[L]["body"]
            stands = recs[lin["effective"] or L]["body"]        # an unaccepted version moves it under no other goal
            by_goal.setdefault(goal_of.get(stands.get("answers")), []).append((L, lin, leaf))
    for L, lin in sorted(((L, lin) for L, lin in rep["lineages"].items() if lin["schema"] == GOAL),
                         key=lambda x: _goal_order(recs[x[0]]["body"].get("key"))):
        g = recs[lin["effective"] or L]["body"]
        lines += [f"## {g['key']} ({lin['state']}): {g['text']}", ""]
        lines += [_obligation_view(rep, O, olin, b, away)
                  for O, olin, b in sorted(by_goal.get(L, []), key=lambda x: (x[1]["state"] or "", recs[x[0]]["at"]))]
        lines.append("")
    loose = by_goal.get(None, [])
    if loose:
        lines += ["## Obligations that answer no goal", ""]
        lines += [_obligation_view(rep, O, olin, b, away)
                  for O, olin, b in sorted(loose, key=lambda x: (x[1]["state"] or "", recs[x[0]]["at"]))]
    return PL.lines(lines) + "\n"


def _residual(b):
    """All that a version says is left, or why it was put off and until when: `residual` is a list."""
    return "; ".join(r for r in (b.get("residual") or []) if isinstance(r, str) and r)


def _obligation_view(rep, o, olin, b, away=None):
    eff = rep["_recs"][olin["effective"]]["body"] if olin.get("effective") else b
    v = rep["versions"][olin["leaf"]] if olin["leaf"] else {"guard": "FORK", "waiting": []}
    leaf_state = b.get("state")
    kind = f" {leaf_state}" if leaf_state and leaf_state != olin["state"] else ""
    p_res = _residual(b)
    p_note = f" [{p_res}]" if leaf_state == "released" and p_res else ""
    wait = f"; leaf{kind} {v['guard']}: {'; '.join(v['waiting'])}{p_note}" if v["guard"] == "PENDING" else ""
    eff_res = _residual(eff)
    tail = f" — {eff_res}" if olin["state"] in ("released", "done") and eff_res else ""
    against = v.get("challenged_by") or []
    stands = G.stood(rep, olin["leaf"]) if against else {}
    said = "".join(f"; {rep['_recs'][olin['leaf']]['actor']} stands against {c[:12]}: {' '.join(stands[c][1].split())}" for c in against if c in stands)
    late = f"; {_away(away[o])}" if o in (away or {}) else ""
    return f"- `{o[:12]}` **{olin['state']}** ({olin['reliance']}{wait}{said}{late}) {eff['statement']}{tail}"


def run(argv=None):
    root, argv = env_root(list(sys.argv[1:] if argv is None else argv))
    ap = Args(prog="warrant.roadmap")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("view")
    v.add_argument("--out")
    v.add_argument("--now", type=int, help=argparse.SUPPRESS)
    d = sub.add_parser("due")
    d.add_argument("--actor", required=True)
    d.add_argument("--json", action="store_true")
    sub.add_parser("check")
    rc = sub.add_parser("reconcile")
    rc.add_argument("--days", type=int, default=RECONCILE_DAYS)
    rc.add_argument("--now", type=int, help=argparse.SUPPRESS)
    rc.add_argument("--json", action="store_true")
    o = sub.add_parser("oblige")
    o.add_argument("--goal", required=True, help="the goal's key, or its id where two goals carry one key")
    o.add_argument("--statement", required=True)
    o.add_argument("--serves", action="append", default=[], metavar="ID", help="the whole id of a record it serves")
    c = sub.add_parser("close")
    c.add_argument("--obligation", required=True)
    for f, what in (("evidence", "the whole id of a record that shows it"), ("ref", "a place in words: a pull request, a version, an address"),
                    ("established", "a sentence: what is shown now"), ("residual", "a sentence: what is not"),
                    ("requires", "the whole id of a lineage that must stand for this closure to stand")):
        c.add_argument(f"--{f}", action="append", default=[], help=what, **({"metavar": "ID"} if f in IDS else {}))
    rv = sub.add_parser("revise")
    rv.add_argument("--obligation", required=True)
    rv.add_argument("--statement", help="the words owed from now on; left out, they stay")
    rv.add_argument("--serves", action="append", default=[], metavar="ID", help="the whole id of a record it serves too, beside those it named")
    rl = sub.add_parser("release")
    rl.add_argument("--obligation", required=True)
    rl.add_argument("--reason", required=True)
    for p in (o, c, rv, rl):
        p.add_argument("--actor", required=True)
        p.add_argument("--key", required=True)
    a = ap.parse_args(argv)
    repo = Repo(root)
    rep = repo.report()
    _whole(a, rep)
    D.reading(rep, repo.root)        # reliance as status reads it: the gate beside a checkout, else PINS_NOT_CHECKED (Codex 2e8f6421)
    trust, profile, _ = repo.config()
    if a.cmd == "due":
        own_rules(repo)
        if why := G.stranger(rep, trust, profile, a.actor):      # beside the answer: a waker asks many stores, some of which do not know its reviewer
            print(f"NOTE {PL.line(why)}", file=sys.stderr)
        _print_due(due(rep, profile, a.actor), a.json)
        for x in D.again(rep, a.actor):
            b = rep["_recs"][x["version"]]["body"]
            print(f"NOTE accepted by {a.actor}, and {PL.line(', '.join(x['files']) or 'what it names')} changed since: {x['schema']} {PL.cut(PL.line(str(b.get('statement') or b.get('text') or '')), 100)}. "
                  f"Read it again, then: {PL.line(D.read_again(x))}", file=sys.stderr)
        if met := sorted(L for L, lin in rep["lineages"].items() if lin["schema"] in SCHEMAS and lin["actor"] == a.actor and lin["reliance"] == "CHALLENGED"):
            print(f"NOTE objected to, and {a.actor}'s to answer: {', '.join(x[:12] for x in met)} (`warrant show ID` says why)", file=sys.stderr)
        return 0
    if a.cmd == "check":
        bad = check(rep, families(repo.root))
        for x in bad:
            print(f"PROBLEM {PL.line(x)}")
        print(f"roadmap: {sum(1 for x in rep['lineages'].values() if x['schema'] in SCHEMAS)} lineages, {len(bad)} problem(s)")
        return 1 if bad else 0
    if a.cmd == "reconcile":
        if a.days < 1:
            raise Failed("DAYS", "--days counts whole days, at least 1")
        merges = merged_in(repo.root, rep)
        now = int(time.time()) if a.now is None else a.now
        got = reconcile(rep, now, a.days, {L: at for L, (at, _) in merges.items()},
                        filed_in(repo.root, rep, merges), unreachable(rep, profile, now))
        last = max((at for at, _ in merges.values()), default=None)
        owed = len(unread_merges(repo.root, rep))
        if a.json:
            dump({"reconcile": got, "merges": {"git": len(merges), "newest": last, "unread": owed}})
        for x in [] if a.json else got:
            reason = " — " + " ".join(x["reason"].split()) if x.get("reason") else ""
            waits = [*x.get("pending", [])[:1], *(v[:12] for v in x.get("pending", [])[1:]),
                     *(["challenged by " + ", ".join(c[:12] for c in x["challenges"])] if x.get("challenges") else
                       ["waits for an acceptance"] if x.get("pending") else []),
                     *(["two versions: " + ", ".join(v[:12] for v in x["versions"])] if x.get("versions") else []),
                     *([_away(x["unreachable"])] if x.get("unreachable") else [])]
            print(PL.line(f"{x['kind']} {x['id'][:12]} {x['goal'] or '-'}: {PL.cut(x['text'], 100)}{reason}{' [' + ' '.join(waits) + ']' if waits else ''}"))
        if not a.json:
            seen = f"newest {time.strftime('%Y-%m-%d', time.gmtime(last))}" if merges else "none: only filed observations count"
            print(f"reconcile: {len(got)} item(s) to decide; {len(merges)} merge(s) read from Git, {seen}")
            if owed:
                print(f"{owed} of them on one model family's word: `warrant unread` says what to read first")
        return 0
    if a.cmd == "view":
        away = unreachable(rep, profile, int(time.time()) if a.now is None else a.now)
        from . import views as VW         # the view's full root and lens under its title (Codex e283140f)
        emit(VW.bound(rep, repo.root, {"ROADMAP.md": view(rep, away)})["ROADMAP.md"], a.out, root)
        return 0
    key = load_key(a.key, root)
    rec = _obligation(rep, a) if a.cmd == "oblige" else {"close": _closure, "revise": _revision, "release": _release}[a.cmd](rep, a, profile)
    filed = repo.file(a.actor, key, [rec])
    dump({"filed": filed})
    if a.cmd == "oblige":
        offer(rep, a.actor, a.serves, f"warrant roadmap revise --obligation {filed[0]} --serves ID")
    return 0


def _print_due(got, as_json):
    if as_json:
        dump({"due": got})
    for x in [] if as_json else got:
        print(PL.line(f"DUE {x['closure']} {x['schema']} {x['goal']}: {PL.cut(x['statement'], 100)}"))


def _obligation(rep, a):
    """The obligation `oblige` files: the root of a lineage answering the goal's leaf."""
    named = [L for L, lin in rep["lineages"].items() if lin["schema"] == GOAL
             and (a.goal in (rep["_recs"][v]["body"]["key"] for v in lin["versions"]) or len(a.goal) >= 8 and L.startswith(a.goal))]
    if len(named) > 1:                                       # a key is a name its author chose: two goals may carry one
        raise Failed("GOAL", f"{a.goal} names {len(named)} goals; give the id of one: {', '.join(L[:12] for L in sorted(named))}")
    g = rep["lineages"][named[0]]["leaf"] if named else None
    if g is None:
        raise Failed("GOAL", f"{a.goal} is forked: no version of it is the last" if named else f"no goal {a.goal}; a goal is a record: warrant put --kind entity --schema {GOAL} "
                     """'{"key": "G1", "state": "open", "text": "what is to be reached"}' --actor ACTOR --key SEED""")
    schema = OBLIGATION2 if OBLIGATION2 in rep["schemas"] else OBLIGATION
    return R.record("entity", a.actor, 0, {"state": "open", "statement": a.statement, "answers": g, "serves": sorted(a.serves)},
                    schema, refs=[g, *a.serves], guard=least_guard(rep, schema, "open"))


def _whole(a, rep):
    """Refused where an option that takes ids was given a sentence or a prefix: the store would say it of `refs`, which nobody wrote."""
    for f in IDS:
        for x in getattr(a, f, None) or []:
            if not S.hex64(x):
                raise Failed("ID", f"--{f} takes the whole id of a record, 64 hex digits, not {x[:40]!r}" + S.whole_of(x, rep["_recs"])
                             + (". What is shown is said with --established, a place with --ref" if f == "evidence" else ""))


def _lineage(rep, a):
    """(lineage id, its leaf's body) of the obligation --obligation names; refused unless it is one without a fork."""
    L = a.obligation if a.obligation in rep["lineages"] else None
    if L is None or rep["lineages"][L]["schema"] not in OBLIGATIONS or not rep["lineages"][L]["leaf"]:
        if not S.hex64(a.obligation):
            raise Failed("OBLIGATION", f"--obligation takes the whole id of an obligation, 64 hex digits, not {a.obligation[:40]!r}" + S.whole_of(a.obligation, rep["lineages"]))
        raise Failed("OBLIGATION", f"{a.obligation[:12]} is not an obligation lineage without a fork")
    return L, rep["_recs"][rep["lineages"][L]["leaf"]]["body"]


def followers(rep, profile, L, state):
    """(who may file the next version of L in `state`, how to say it): the holders of the roles its schema's `successors` names for the state, and where it
    names none the root's actor alone (docs/V3.md §3). Anyone else's the assessment excludes (LINEAGE_NOT_AUTHOR), so a tool refuses it before it is signed."""
    schema, opener = rep["lineages"][L]["schema"], rep["_recs"][L]["actor"]
    b = rep["_recs"][rep["schemas"][schema]]["body"] if schema in rep["schemas"] else {"states": None, "successors": {}}
    may, roles = enters(b, opener, profile, state)
    if b["states"] is not None and state not in b["states"]:
        return may, f"{L[:12]}: {schema} has no state {state!r}, so nobody"
    if roles is None:
        return may, f"{L[:12]} was opened by {opener}: only that actor"
    return may, f"{L[:12]}: only a holder of {' or '.join(roles) or 'no role at all'}"


def _successor(rep, a, L, prev, state, **notes):
    """A successor of L's leaf in `state`, carrying the leaf's statement, answers and serves (docs/V3.md §3), on the
    lineage's own schema, with that schema's guard for the state when it has one (obligation@2's `released`)."""
    body = {"state": state, "statement": prev["statement"], "answers": prev.get("answers"), "serves": prev.get("serves", []),
            **notes}
    schema = rep["lineages"][L]["schema"]
    return R.record("entity", a.actor, 0, {k: v for k, v in body.items() if v is not None}, schema, lineage=rep["lineages"][L]["leaf"],
                    refs=([body["answers"]] if body["answers"] else []) + body["serves"], guard=least_guard(rep, schema, state))


def _revision(rep, a, profile):
    """The `open` version `revise` files: a new statement, or more that it serves, by who may file one there (followers)."""
    if a.statement is None and not a.serves:
        raise Failed("REVISE", "say what changes: --statement, --serves or both")
    L, prev = _lineage(rep, a)
    may, only = followers(rep, profile, L, "open")
    if a.actor not in may:
        raise Failed("AUTHOR", f"{only} revises it")
    return _successor(rep, a, L, dict(prev, statement=prev["statement"] if a.statement is None else a.statement,
                                                serves=sorted({*(prev.get("serves") or ()), *a.serves})), "open")


def _release(rep, a, profile):
    """The `released` version `release` files: the obligation forgiven, its reason as the residual, by who may file one there (followers; a
    roadmap/owner, in the schemas `warrant init` files). On obligation@2 it waits
    for a roadmap/acceptor other than the releasing actor."""
    L, prev = _lineage(rep, a)
    may, only = followers(rep, profile, L, "released")
    if a.actor not in may:
        raise Failed("ROLE", f"{only} releases it, and {a.actor} is none")
    return _successor(rep, a, L, prev, "released", residual=[a.reason])


def _closure(rep, a, profile):
    """The `done` version `close` files on an obligation's leaf, with the schema's guard and what it requires, by who may file one there (followers)."""
    L, prev = _lineage(rep, a)
    may, only = followers(rep, profile, L, "done")
    if a.actor not in may:
        raise Failed("AUTHOR", f"{only} closes it. Say what is done in a pull request that serves it")
    body = {"state": "done", "statement": prev["statement"], "answers": prev.get("answers"), "serves": prev.get("serves", []),
            "evidence": sorted(a.evidence), "refs": a.ref, "established": a.established, "residual": a.residual}
    schema = rep["lineages"][L]["schema"]
    g = least_guard(rep, schema, "done")
    if a.requires:
        g = dict(g or R.guard(), requires=sorted({*(g["requires"] if g else ()), *a.requires}))
    return R.record("entity", a.actor, 0, {k: v for k, v in body.items() if v is not None}, schema,
                    lineage=rep["lineages"][L]["leaf"], refs=[*a.evidence, *a.requires] + ([body["answers"]] if body["answers"] else [])
                    + body["serves"], guard=g)


def entry():
    """The console script `warrant-roadmap`."""
    return main(run)


if __name__ == "__main__":
    sys.exit(main(run))
