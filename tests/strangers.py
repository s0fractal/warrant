"""Stores made at random by actors who hold roles, and what someone who holds none files into them: whatever a key alone
allows. tests/envelope_test.py SX1 to SX3 read each store before and after, with every reader of what others said."""
import copy
import json

from world import KEYS, ROLES, Repo, git

from warrant import bootstrap as B
from warrant import drift as D
from warrant import envelope as EV
from warrant import graph as G
from warrant import jcs as C
from warrant import keys as K
from warrant import records as R
from warrant import repo as RP
from warrant import roadmap as RM
from warrant import verify as VF
from warrant_agent import lean as LN

MALLORY = K.Key.from_seed_hex("77" * 32)                            # a key no trust binds
HONEST = ("alice", "bob", "carol", "dave")
STRANGERS = {"unbound": (MALLORY, ("mallory", "key:" + MALLORY.public, *HONEST)),      # it signs in any name it likes
             "eve": (KEYS["eve"], ("eve",))}                       # trusted, and in no role
ACCEPT = {"verdict": "accept"}
# what the readers here ask of a record's body (found by a dict that notes each member asked for, 2026-12-24)
MEMBERS = ("answers", "because", "closed", "commit", "do", "established", "evidence", "files", "id", "if_it_falls", "key", "let_go", "ok", "on",
           "opened", "pr", "reason", "refs", "residual", "seen", "sources", "state", "subject", "text", "title", "until", "verdict", "work")


def honest(rnd):
    """(repository, the entity versions, every record's id): goals under guards, resting on each other, accepted or not, with later
    versions, challenges and replays; one of two pinned files changes at times."""
    r = Repo(roles=dict(ROLES, migrator=["dave"], challenger=["dave"]), git_init=True)
    for p in ("a.txt", "b.txt"):
        (r.root / p).write_text(p)
    c = r.commit("files")
    oid = {p: git(r.root, "rev-parse", f"{c}:{p}") for p in ("a.txt", "b.txt")}
    made, ids = [], []                                              # made: (version, its root, its author)
    for n in range(20):
        what = rnd.random() if n > 3 else 0
        if what < .6:
            old = rnd.choice(made) if made and rnd.random() < .4 else None
            rests = sorted(v for v, _, _ in rnd.sample(made, min(len(made), rnd.choice([0, 0, 1, 2]))))
            guard = {"roles": ["roadmap/acceptor"], "quorum": 1, "match": rnd.choice([ACCEPT, dict(ACCEPT, ok=True)]), "requires": rests}
            who = old[2] if old else rnd.choice(["alice", "bob"])
            body = rnd.choice([{"state": "open"}, {"state": "met", "established": ["e"]}])
            v = r.put(who, "entity", {"key": "K", "text": f"{n}", **body}, "goal@1", old and old[0], rests, rnd.choice([None, guard, guard]))
            made.append((v, old[1] if old else v, who))
            ids.append(v)
            if rnd.random() < .8:
                p = rnd.choice(["a.txt", "b.txt"])
                ids.append(r.attest("bob", v, ok=True, **rnd.choice([{}, {"until": 4 * 10 ** 9}, {"files": {p: oid[p]}, "commit": c}])))
        elif what < .9:
            ids.append(r.attest(rnd.choice(["bob", "carol", "dave"]), rnd.choice(made)[0], verdict=rnd.choice(["accept", "accept", "reject"])))
        else:
            v = rnd.choice(made)[0]
            ids.append(r.put(rnd.choice(["bob", "carol", "dave"]), "challenge", {"target": v, "statement": "no"}, refs=[v]))
            if rnd.random() < .5:
                ids.append(r.attest("carol", ids[-1], verdict="reproduces", on=v))
    if rnd.random() < .5:
        (r.root / "a.txt").write_text("changed")
        r.commit("a file changes")
    return r, [v for v, _, _ in made], ids


def filed(rnd, r, made, ids, who):
    """The lines a stranger files: every way of speaking about another's record below, each once, in any order. `who` may also be one of
    the honest: what a role-holder's own oddities are worth is for every reader to say alike."""
    key, names = STRANGERS.get(who) or (KEYS[who], (who,))
    lines = r.store.snapshot(r.known).lines
    out = []

    def say(kind, body, schema=None, lineage=None, refs=(), guard=None, name=None, sign=True):
        at = rnd.choice([1, r.t, r.t + 50, 9 * 10 ** 9])
        i, line = R.line(R.record(kind, name or rnd.choice(names), at, body, schema, lineage, refs, guard, rnd.choice([None, *ids[:3]])),
                         key if sign else None)
        out.append(line)
        return i

    for v in made:
        say("attest", {"target": v, **ACCEPT, "until": 1}, refs=[v])
        say("attest", {"target": v, **ACCEPT, "seen": {"root": "0" * 64, "challenges": []}, "files": {"a.txt": "0" * 40}}, refs=[v])
        say("attest", {"target": v, "verdict": "stand", "answers": rnd.choice(ids), "reason": "so"}, refs=[v])
        no = say("challenge", {"target": v, "statement": "no"}, refs=[v])
        say("attest", {"target": no, "verdict": "reproduces", "on": v}, refs=[no])
        # a next version of another's work: an open one needs no guard, a closed one with none is refused for that already
        for state in ("open", "met"):
            say("entity", {"state": state, "key": "K", "text": "mine", "established": ["e"]}, "goal@1", v)
    for x in rnd.sample(ids, 3):
        say("attest", {"target": x, "verdict": rnd.choice(["reject", "reproduces", "does_not_reproduce", "retract", "merged"]), "on": x}, refs=[x])
    unsigned = [say("attest", {"target": v, **ACCEPT}, refs=[v], name=n, sign=False) for v in made for n in HONEST]
    unsigned += [say("challenge", {"target": v, "statement": "no"}, refs=[v], name="dave", sign=False) for v in made]
    h = r.blob(C.canon({"map": [[i, ["11" * 32], []] for i in sorted(unsigned)]}))         # and a map that vouches for them
    for name, sign in ((None, True), ("dave", False)):
        say("attest", {"target": h, "verdict": "migrated"}, R.MIGRATION, refs=[h], name=name, sign=sign)
    for s in rnd.sample(sorted(r.schemas), 2):
        say("schema", dict(next(e for i, (e, *_) in lines.items() if i == r.schemas[s])["record"]["body"], states={"open": None}), lineage=r.schemas[s])
    for s in sorted(r.schemas):                                     # a schema of a name in use, of no lineage, and one that pins its root
        body = dict(next(e for i, (e, *_) in lines.items() if i == r.schemas[s])["record"]["body"])
        say("schema", dict(body, states={"open": None}, closed=[]))
        say("schema", dict(body, name=f"{s}x", fields=dict(body["fields"], held="obj?"), pinned="held"))
    for v in made:                                                  # any member a reader asks for, with any value it might meet
        any_ = lambda: rnd.choice([v, rnd.choice(ids), rnd.choice(names), [v], [], {}, {"for": "alice", "by": "eve"}, 0, 5, True, None, "", "0" * 40])  # noqa: E731
        some = {k: any_() for k in rnd.sample(MEMBERS, 6)}
        say("attest", {**some, "target": v}, refs=[v])
        say("challenge", {**some, "target": v, "statement": "no"}, refs=[v])
        say("entity", {**some, "state": "open", "statement": "s", "serves": [v], "answers": v}, "obligation@1", refs=[v])
        say("entity", {"state": "open", "statement": "s", "serves": [], "opened": {"by": who, "for": rnd.choice(HONEST)}}, "obligation@1", refs=[v],
            guard={"roles": ["roadmap/acceptor"], "quorum": 1, "match": {}, "requires": [v]})
    for i in rnd.sample(ids, 4):                                    # another's record again: under this key, its signature off or spoilt
        env = lines[i][0]
        for sig in (json.loads(R.line(env["record"], key)[1])["sig"], None, dict(env["sig"], ed25519="00" * 64)):
            out.append(C.canon({"record": env["record"], "sig": sig}) + b"\n")
    return [x for x in out if rnd.random() < .9]


def spoken(rnd, r, made):
    """The lines of role-holders who speak in every form a card or a frontier reads: verdicts a guard matches or not, bounds and
    `seen` lists of any shape, questions to each other and what declines them, with a reason or none."""
    out, actors = [], sorted(KEYS)

    def say(who, kind, body, schema=None, refs=(), guard=None):
        r.t += 1
        i, line = R.line(R.record(kind, who, r.t, body, schema, None, refs, guard), KEYS[who])
        out.append(line)
        return i
    for v in rnd.sample(made, 3):
        for who in rnd.sample(actors, 3):
            say(who, "attest", {"target": v, "verdict": rnd.choice(["accept", "reject", "decline"]), "ok": rnd.choice([True, 1, None]),
                                "until": rnd.choice([5, 4 * 10 ** 9, True, "5", -1, 9 * 10 ** 12]), "reason": rnd.choice(["no", " ", "\u00a0", 4]),
                                "seen": rnd.choice([{"root": "0" * 64, "challenges": c} for c in ([], [1])] + [{"challenges": []}, [], None])}, refs=[v])
    for k, match in enumerate(({"ok": True}, {"ok": True}, {"verdict": "reject"}, {})):          # a guard that asks for no `accept`
        v = say("alice", "entity", {"state": "open", "key": f"R{k}", "text": "?"}, "goal@1",
                guard={"roles": ["roadmap/acceptor"], "quorum": 1, "match": match, "requires": []})
        say("bob", "attest", {"target": v, **match, "until": 5}, refs=[v])
        say("bob", "attest", {"target": v, "verdict": rnd.choice(["accept", "reject"]), "until": 4 * 10 ** 9}, refs=[v])
    for k in range(6):
        by, to = rnd.choice(HONEST[:2]), rnd.choice(HONEST)
        q = say(by, "entity", {"state": "open", "key": f"Q{k}", "text": "?", "opened": rnd.choice([{"by": by, "for": to}, {"for": [to]}, [to]])}, "goal@1")
        for who in rnd.sample(HONEST, 2):
            say(who, "attest", {"target": q, "verdict": rnd.choice(["decline", "decline", "accept"]),
                                "reason": rnd.choice(["no", " \t", "\u00a0", "\u2003", None, 7])}, refs=[q])
    return out


def readings(r, made):
    """{(reader, version or lineage): what it says} of the honest records: the engine, the freshness gate, the package's verifier and
    the card an action is gated by."""
    rep = RP.Repo(r.root).report()
    recs, out = rep["_recs"], {}
    gate = copy.deepcopy(rep)
    D.gate(gate, r.root)
    eff = {L: x["effective"] for L, x in rep["lineages"].items() if L in made}
    raw = json.dumps({"warrant": VF.PACKAGE, "roots": sorted(filter(None, eff.values())), "blobs": {},
                      "lines": [b.decode().strip() for b in r.store.snapshot(r.known).raw]}).encode()
    package = VF.verify(raw, r.trust, r.profile, checkout=VF.read_checkout(r.root))["roots"]
    for L, e in eff.items():
        out["engine", L], out["gate", L] = rep["lineages"][L], gate["lineages"][L]["reliance"]
        if e:
            out["verify", L] = package[e]["lineage"]["reliance"], package[e]["pins"]
    for v in (x for x in made if x in rep["versions"]):             # a version that breaks a rule is none
        out["version", v] = rep["versions"][v]
        out["card", v] = EV.envelope_of(rep, v, recs, r.profile, r.root, rep["_basis"])
        out["against", v], out["stood", v] = G.counted_against(rep, v), G.stood(rep, v, recs)
    return out


def planned(rnd, r):
    """(goals, obligations, pull requests, every id) filed into `r`: obligations under goals or none, pull requests that serve them or
    nothing, some seen merged, and a lean on each head."""
    goals = [r.entity("alice", "goal@1", {"state": "open", "key": f"G{n}", "text": "t"}) for n in range(3)]
    owed = [r.entity("alice", "obligation@1", {"state": "open", "statement": f"o{n}", "answers": rnd.choice(goals), "serves": []}) for n in range(5)]
    pulls, ids = [], [*goals, *owed]
    for n in range(5):
        pulls.append(r.entity("alice", "pr-head@1", {"state": "open", "repository": "o/r", "pr": n, "title": "t", "serves": rnd.sample(owed, rnd.choice([0, 1]))}))
        head = r.entity("alice", "pr-head@1", {"state": "head", "commit": "1" * 40, "tree": "2" * 40}, lineage=pulls[-1])
        ids += [pulls[-1], head, r.attest("alice", head, verdict=LN.LEAN, work=goals[0], do="go on", if_it_falls="take it back")]
        if rnd.random() < .4:
            r.attest("bob", head, verdict="merged")
    return goals, owed, pulls, ids


def meddled(r, plan, who):
    """What a stranger files into a plan: each record of it is said to be merged, and so is a pull request of its own that serves each."""
    key, names = STRANGERS[who]
    out, (_, owed, _, ids) = [], plan

    def say(kind, body, schema=None, lineage=None, refs=(), guard=None):
        i, line = R.line(R.record(kind, names[len(out) % len(names)], r.t + 1, body, schema, lineage, refs, guard), key)
        out.append(line)
        return i

    guard = next(s for s in B.SCHEMAS if s["name"] == "pr-head@1")["states"]["head"]
    for o in owed:
        p = say("entity", {"state": "open", "repository": "o/r", "pr": 99, "title": "mine", "serves": [o]}, "pr-head@1", refs=[o])
        h = say("entity", {"state": "head", "commit": "1" * 40, "tree": "2" * 40}, "pr-head@1", p, guard=guard)
        say("attest", {"target": h, "verdict": "merged"}, refs=[h])
    for i in ids:
        say("attest", {"target": i, "verdict": "merged"}, refs=[i])
    return out


def answers(r, plan):
    """{(answer, id): what it says} of the plan, by the views that go on from the engine's: where each version stands for one who leans
    on it, the leans, and what the sweep asks. Not GOAL, FORK and IDLE: a trusted actor's own open work moves those by design."""
    rep, ids, now = RP.Repo(r.root).report(), set(plan[3]), r.t + 86_400
    out = {("ground", v): LN.ground(rep, v) for v in ids if v in rep["versions"]}
    out |= {("lean", x["id"]): x for x in LN.leans({"here": rep}, now, every=True)["leans"] if x["id"] in ids}
    return out | {(x["kind"], x["id"]): x for x in RM.reconcile(rep, now) if x["id"] in ids and x["kind"] not in ("GOAL", "FORK", "IDLE")}
