"""warrant.graph.due beside the gate's own statement of who is waited for (due_for and schemas_due, read from Git at OLD).

    python experiments/one-rule/due.py N [CLONE ...]       (from the repository's root)

N random stores (guards, required lineages, forks, questions, verdicts, schemas short of a quorum), and the store of each
clone, for every actor and three choices of schemas: the whole answers, their order too."""
import collections
import json
import random
import subprocess
import sys
import types
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, "tests")
from world import Repo as World  # noqa: E402

from warrant import graph as G  # noqa: E402
from warrant import records as R  # noqa: E402
from warrant.repo import Repo  # noqa: E402

OLD = "7d1e9a87b59b"
WHO = ("alice", "bob", "carol", "dave")


def before():
    m = types.ModuleType("warrant.gate_before")
    m.__package__ = "warrant"
    exec(subprocess.run(["git", "show", f"{OLD}:warrant/gate.py"], capture_output=True, check=True).stdout, m.__dict__)
    return m


def compare(rep, profile, actors, seen):
    old, every = before(), tuple(sorted({x["schema"] for x in rep["lineages"].values()}))
    for actor in actors:
        for schemas in (("goal@1", "obligation@1", "obligation@2"), every, ()):
            a = old.due_for(rep, profile, actor, schemas) + old.schemas_due(rep, profile, actor)
            b = G.due(rep, profile, actor, schemas)
            if a != b:
                raise SystemExit(f"DIFFER {actor} {schemas}: {a[:4]} | {b[:4]}")
            seen["questions"] += 1
            for x in b:
                seen["schema" if x["schema"] == "schema" else "asked" if x.get("asked") else "attest"] += 1


def store(seed):
    g, seen = random.Random(seed), collections.Counter()
    w = World(roles={r: sorted(g.sample(WHO, g.randint(1, 3))) for r in ("roadmap/acceptor", "schema/author", "pr/acceptor")})
    w.profile["quorum"] = {"schema/author": g.choice((1, 2))}
    w.write_config()
    roots, all_, by = [], [], {}
    for k in range(g.randint(4, 14)):
        what, actor = g.random(), g.choice(WHO)
        try:
            if what < .55 or not all_:
                old = g.choice(all_) if all_ and g.random() < .5 else None
                actor = by[old] if old and g.random() < .9 else actor       # a new version is its author's to file
                body = {"state": g.choice(("open", "met") if old else ("open",)), "key": f"K{k}", "text": "t"}
                if g.random() < .5:
                    body["opened"] = g.choice(({"for": g.choice(WHO)}, {"for": ""}, {"for": [actor]}, {"by": actor}))
                guard = g.choice((None, "default", R.guard(quorum=g.randint(1, 2), roles=g.sample(sorted(w.profile["roles"]), g.randint(1, 2)),
                                                          match={"verdict": "accept"}, requires=g.sample(roots, min(len(roots), g.randint(0, 1))))))
                i = w.entity(actor, "goal@1", body, lineage=old, guard=guard)
                all_.append(i)
                by[i] = actor
                roots += [] if old else [i]
            elif what < .75:
                w.attest(actor, g.choice(all_), verdict=g.choice(("accept", "decline", "answered")))
            elif what < .9:
                t = g.choice(all_)
                w.put(actor, "challenge", {"target": t, "statement": "no"}, refs=[t])
            else:
                w.put(actor, "schema", {"name": f"s{k}@1", "fields": {"state": "str"}, "states": {"open": None}, "closed": [], "successors": {}})
        except R.Invalid:
            seen["refused"] += 1
    rep = Repo(w.root).report()
    seen["forks"] += sum(x["verdict"] == "FORK" for x in rep["lineages"].values())
    compare(rep, w.profile, (*WHO, "nobody"), seen)
    return seen


def clone(path):
    seen, rep = collections.Counter(), Repo(Path(path).resolve()).report()
    profile = json.loads((Path(path) / ".warrant" / "v3.json").read_text())["profile"]
    compare(rep, profile, sorted({r["actor"] for r in rep["_recs"].values()} | {a for x in profile["roles"].values() for a in x}), seen)
    return Path(path).resolve().name, seen


if __name__ == "__main__":
    with ProcessPoolExecutor(6) as pool:
        total = sum(pool.map(store, range(int(sys.argv[1])), chunksize=5), collections.Counter())
        print(sys.argv[1], "random stores, no answer differs:", dict(sorted(total.items())))
        for name, seen in pool.map(clone, sys.argv[2:]):
            print(name, "no answer differs:", dict(sorted(seen.items())))
