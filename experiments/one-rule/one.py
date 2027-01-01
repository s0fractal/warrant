"""The gate's one waiting rule (`_waits`) beside the three functions it replaced, on every situation of the policies in
policies.json (.warrant/merge.json of seven repositories, 2026-12-31), each as it is and with a veto role and a fuse.

    python experiments/one-rule/one.py        (from the repository's root, whose history holds OLD)

The old gate is read from Git at OLD. Both get the same stand-ins for a store: this compares the rule and not a whole pull
request (tests/gate_test.py does that). What is compared: the reasons with their words, and every fact the gate leaves."""
import collections
import concurrent.futures
import copy
import itertools
import json
import subprocess
import sys
import types
from pathlib import Path

from warrant import gate as NEW

OLD = "7d1e9a87b59b"
FAMILY = {"a1": "anthropic", "a2": "anthropic", "b1": "openai", "c1": "google", "x": "nobody"}
HOLD, VETO = {"a1", "a2", "b1", "c1"}, {"v"}
NOW = 1_000_000_000


def old_gate():
    m = types.ModuleType("warrant.gate_before")
    m.__package__ = "warrant"
    sys.modules[m.__name__] = m
    exec(compile(subprocess.run(["git", "show", f"{OLD}:warrant/gate.py"], capture_output=True, check=True).stdout, "gate_before", "exec"), m.__dict__)
    return m


class Base:
    def __init__(self, gate):
        self.gate = gate

    def holders(self, role):
        return {"pr/acceptor": HOLD, "veto": VETO}.get(role, set())


def ask(G, gate, touched, author, by, met, said, hours, present):
    """What gate module `G` says: (reasons, facts, who accepted)."""
    b, a = Base(gate), G.Assessment({"number": 1, "head": "h"}, "b")
    a.facts["present"] = present
    who, age, counted, shown = said or (None, 0, False, False)
    challenge = {"target": "v", "counted": counted, "stands": True, "replays": [("v", "reproduces", "r")] if shown else []}
    rep = {"_recs": {"v": {"actor": author, "body": {"commit": "x"}}, "f": {"actor": who, "at": NOW - age * 3600, "body": {}}},
           "versions": {"v": {"accepted_by": by, "challenged_by": ["f"] if counted else [], "guard": "MET" if met else "PENDING", "waiting": []}},
           "challenges": {"f": challenge} if said else {}}
    lin, of = {"leaf": "v"}, lambda t: [t + ".py"]
    G.checks_completed = lambda *_: None if hours is None else NOW - hours * 3600
    G._verdict(a, b, rep, lin, "x")
    if hasattr(G, "_waits"):
        if touched or "solo" in gate:
            G._waits(a, b, rep, lin, {t: of(t) for t in touched}, {}, "h", NOW)
    else:
        ready = [G._watched(a, b, rep, lin, gate[t], of(t), {}, "h", NOW, t) for t in touched]
        if ready:
            a.facts["solo_ready"] = all(r for r, _ in ready)
            a.facts["solo_from"] = None if any(f is None for _, f in ready) else max(f for _, f in ready)
        elif "solo" in gate:
            a.facts["solo_ready"], a.facts["solo_from"] = G._solo_window(a, b, rep, lin, gate["solo"], {}, "h", NOW)
    if a.facts.get("solo_ready") and any(c in ("NO_ACCEPT", "WATCHED_FAMILIES") for c, _ in a.reasons):
        if hasattr(G, "_waits"):                 # as _review does
            a.reasons = [r for r in a.reasons if r[0] not in G.SILENCE_WAIVES]
            a.facts["solo"], a.accept = True, a.accept or (author, "v", "x")
        else:
            G._solo(a, rep, lin, "x")
    facts = {{"waited": "waited_hours"}.get(k, k): v for k, v in a.facts.items()}
    return a.reasons, {k: v for k, v in facts.items() if v or k not in ("waited_hours", "brake_hours")}, a.accept


def situations(gate):
    tiers = [t for t in NEW.TIERS if t in gate]
    limits = {gate[t][k] for t in (*tiers, "solo") if t in gate for k in ("window_hours", "solo_window_hours") if k in gate[t]}
    hours = [None, 0, *sorted({x for n in limits for x in (n, max(0, n - 0.01))} - {0})]
    says = [None, ("b1", 0, True, False), ("x", 0, False, False)]
    if any("veto_role" in gate.get(t, {}) and "fuse_hours" in gate[t] for t in (*tiers, "solo")):
        says += [("v", 0, False, False), ("v", 23.9, False, False), ("v", 24, False, False), ("v", 99, False, True)]
    people = [c for n in range(3) for c in itertools.combinations(sorted(FAMILY), n)]
    for n in range(len(tiers) + 1):
        for touched in itertools.combinations(tiers, n):
            for author, by, met, said, h in itertools.product(FAMILY, people, (True, False), says, hours):
                if author not in by:
                    yield touched, author, list(by), met, said, h


def compare(job):
    name, gate, present = job
    before, count, differ = old_gate(), 0, collections.Counter()
    for s in situations(gate):
        count += 1
        old, new = ask(before, gate, *s, present), ask(NEW, gate, *s, present)
        if old != new:
            touched, author, by, met, _, h = s
            fam = {FAMILY[p] for p in {author, *by} & HOLD}
            kept = new[1].get("brake_hours", 0) >= old[1].get("brake_hours", 0)          # more is asked before the merge, and no less is left after it
            stricter = kept and touched and len(fam) >= 2 and not met and gate.get("brake") == "after"   # E132: more was asked than was there
            differ["the guard asks for more, two families stand behind it, under the brake `after`" if stricter else f"OTHER {s}: {old} -> {new}"] += 1
    return name, present, count, differ


def jobs():
    for name, doc in sorted(json.loads((Path(__file__).parent / "policies.json").read_text()).items()):
        gate = dict(doc["merge"], actor_families=FAMILY)
        fused = copy.deepcopy(gate)
        for t in (*NEW.TIERS, "solo"):
            if t in fused:
                fused[t].update(veto_role="veto", fuse_hours=24)
        for label, g in ((name, gate), (name + ", a veto and a fuse", fused)):
            for present in (True,) if g.get("brake") == "after" else (False, True) if "presence" in g else (False,):
                yield label, g, present


if __name__ == "__main__":
    total, kinds = 0, collections.Counter()
    with concurrent.futures.ProcessPoolExecutor(6) as pool:
        for name, present, count, differ in pool.map(compare, jobs()):
            total += count
            kinds += differ
            print(f"{name}{', no window before' if present else ''}: {count} situations, {sum(differ.values())} differ")
    print(f"{total} situations; {sum(kinds.values())} differ")
    for kind, n in kinds.most_common(6):
        print(f"  {n}  {kind}"[:900])
    sys.exit(any(k.startswith("OTHER") for k in kinds))
