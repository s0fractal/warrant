"""Which of a writer's chain forks the writer itself took in (docs/V3.md §7 lists every fork and excludes none).

A writer that files on two Git branches forks its own chain: each branch chains from the head it had where the
branches parted, and the merge holds both. That is not a writer showing two histories to two readers, but §7
cannot tell the two apart, so every fork reads alike, and a real one is lost among them. A writer takes a branch
in by an attest of its own, on its own line, with body {"verdict": "joined"} and the branch's tip as target.

Taken in by an actor: the records its head reaches through `prev` (§7's head, the same rule as engine.head),
and, for every `joined` attest by that actor among them, the records its target reaches, until nothing is added.
A fork is joined iff every record naming its `prev` is taken in by its actor; otherwise it is open. A joined fork
stays a fork (§7 lists it): this says only that its writer, on the line it continues, named every branch. Nothing
here is read by a guard or the gate."""
from . import engine as E
from . import records as R

JOINED = "joined"
VIEWS = object()            # the head of the view, where no record is given for it: None says that there is none


def _mine(view, actor):
    """The actor's signed records as §7 reads them: authenticated, before any schema or body check drops one (the set
    engine.head and the view's chain forks read; view.recs has lost a record its schema refuses: Codex F1 on #346)."""
    recs, basis, _, _ = E._authentic(view.snap, view.trust, view.as_of, only=actor)
    return {i: r for i, r in recs.items() if basis[i] == "SIGNED"}


def tips(view, actor, mine=None):
    """[(at, id)] of the actor's chained records no other of its records names, oldest first; the last is its head."""
    return E.tips_of(_mine(view, actor) if mine is None else mine)


def taken_in(view, actor, head=VIEWS):
    """The ids the actor's head, or the record given for it, reaches: through `prev` and through the targets of its own
    `joined` attests. A head that is none reaches nothing."""
    mine = _mine(view, actor)
    ts = tips(view, actor, mine)
    if head is VIEWS:
        head = ts[-1][1] if ts else None
    seen, todo = set(), [head] if ts and head else []
    while todo:
        i = todo.pop()
        while i in mine and i not in seen:
            seen.add(i)
            r = mine[i]
            if r["kind"] == "attest" and r["body"].get("verdict") == JOINED and r["body"].get("target") in mine:
                todo.append(r["body"]["target"])
            i = r["prev"]
    return seen


def forks(view):
    """{"open": [[actor, prev, ids]], "joined": [...]}: §7's forks (engine order), split by whether their writer took
    every branch in."""
    taken, out = {}, {"open": [], "joined": []}
    for f in view.chain_forks:
        a = f[0]
        if a not in taken:
            taken[a] = taken_in(view, a)
        out["joined" if all(i in taken[a] for i in f[2]) else "open"].append(f)
    return out


def loose(view, actor, head=VIEWS):
    """The actor's tips its head, or the record given for it, does not take in, oldest first."""
    t = taken_in(view, actor, head)
    return [i for _, i in tips(view, actor) if i not in t]


def join_records(view, actor, head, adds=False):
    """One `joined` attest per loose tip of the actor (records.record dicts, chained by the filer), when it has any.
    `adds`: whether other records are filed after these. One tip that a source alone holds is no loose one until then, and is one the moment
    the actor's chain here goes on beside it (Codex on #906).
    `head`: the id the filer chains them on, the actor's head in the store it files in, or None where that store holds nothing of the actor's
    and a source holds all of it: every tip is then to be named (Codex on #906). Where a source holds a branch
    this store does not, that is not the head of the view, and the tips to name are those `head` does not reach: a join
    that named its own `prev` left the source's branch out (Codex 9512115f6cc9). Dated a second after its latest tip at least. The filer may date them later, never earlier: of tips of one second the head is
    the one with the greatest id, so a join of that second could leave a branch as head, and be filed for ever again."""
    names = loose(view, actor, head) if adds or loose(view, actor) else []
    after = tips(view, actor)[-1][0] + 1 if names else 0
    return [R.record("attest", actor, after, {"verdict": JOINED, "target": i}, refs=[i]) for i in names]
