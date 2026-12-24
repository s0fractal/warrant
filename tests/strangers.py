"""Stores made at random by actors who hold roles, and what someone who holds none files into them: whatever a key alone
allows. tests/envelope_test.py SX1 and SX2 read each store before and after, with every reader of what others said."""
import copy
import json

from world import KEYS, ROLES, Repo, git

from warrant import drift as D
from warrant import envelope as EV
from warrant import graph as G
from warrant import jcs as C
from warrant import keys as K
from warrant import records as R
from warrant import repo as RP
from warrant import verify as VF

MALLORY = K.Key.from_seed_hex("77" * 32)                            # a key no trust binds
HONEST = ("alice", "bob", "carol", "dave")
STRANGERS = {"unbound": (MALLORY, ("mallory", "key:" + MALLORY.public, *HONEST)),      # it signs in any name it likes
             "eve": (KEYS["eve"], ("eve",))}                       # trusted, and in no role
ACCEPT = {"verdict": "accept"}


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
    """The lines a stranger files: every way of speaking about another's record below, each once, in any order."""
    key, names = STRANGERS[who]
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
    for i in rnd.sample(ids, 4):                                    # another's record again: under this key, its signature off or spoilt
        env = lines[i][0]
        for sig in (json.loads(R.line(env["record"], key)[1])["sig"], None, dict(env["sig"], ed25519="00" * 64)):
            out.append(C.canon({"record": env["record"], "sig": sig}) + b"\n")
    return [x for x in out if rnd.random() < .9]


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
