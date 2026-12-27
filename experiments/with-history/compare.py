#!/usr/bin/env python3
"""Whether readings of one kind share more faults than readings of different kinds (WAR-27; PLAN.md).

    compare.py order ITEMS              # the readings still to be made, in the order of a hash
    compare.py power                    # how often a difference of a given size would be seen
    compare.py say FOUND                # FOUND: {HEAD: {FAULT: [found by cold 1, cold 2, history 1, history 2]}}
"""
import hashlib
import json
import math
import random
import sys

READINGS = ("cold 1", "cold 2", "history 1", "history 2")
SPLITS = (((0, 1), (2, 3)), ((0, 2), (1, 3)), ((0, 3), (1, 2)))              # the first is the true one


def shared(faults, split):
    return sum(bool(f[a] and f[b]) for f in faults for a, b in split)


def compare(found):
    """T, p by all the ways to split each head's four readings in two pairs, and who found what."""
    heads = [[shared(h.values(), s) for s in SPLITS] for h in found.values()]
    ways = {0: 1}
    for h in heads:
        more = {}
        for t, n in ways.items():
            for x in h:
                more[t + x] = more.get(t + x, 0) + n
        ways = more
    t = sum(h[0] for h in heads)
    faults = [f for h in found.values() for f in h.values()]
    return {"heads": len(heads), "T": t, "p": sum(n for x, n in ways.items() if x >= t) / 3 ** len(heads), "faults": len(faults),
            "found": {r: sum(bool(f[i]) for f in faults) for i, r in enumerate(READINGS)},
            "only_cold": sum(any(f[:2]) and not any(f[2:]) for f in faults), "only_history": sum(any(f[2:]) and not any(f[:2]) for f in faults),
            "both": sum(any(f[:2]) and any(f[2:]) for f in faults)}


def order(items):
    """Every reading but the first cold one, which was made for ACC-3."""
    todo = [(i, r) for i in items for r in READINGS[1:]]
    return sorted(todo, key=lambda x: hashlib.sha256(f"WAR-27 {x[0]} {x[1]}".encode()).hexdigest())


def power(shift, heads=9, faults=8, trials=400):
    """The share of made-up trials with p <= 0.05, where each fault is easier for one kind by `shift` in the logarithm of its odds and as much harder for the other."""
    rng, seen = random.Random(1), 0
    for _ in range(trials):
        found = {}
        for h in range(heads):
            found[h] = {}
            for n in range(faults):
                ease, to = rng.gauss(-0.6, 1.2), rng.choice((-shift, shift))
                found[h][n] = [rng.random() < 1 / (1 + math.exp(-(ease + x))) for x in (to, to, -to, -to)]
        seen += compare(found)["p"] <= 0.05
    return seen / trials


def main(argv):
    if argv == ["power"]:
        for shift in (0, 0.4, 0.7, 1, 1.5):
            a, b = (round(100 / (1 + math.exp(0.6 - x))) for x in (shift, -shift))
            print(f"{a} % against {b} %: seen in {power(shift):.2f}")
        return 0
    if len(argv) != 2 or argv[0] not in ("order", "say"):
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as f:
        if argv[0] == "say":
            print(json.dumps(compare(json.load(f)), indent=1))
            return 0
        for i, r in order([x["id"] for x in map(json.loads, f) if x["kind"] == "faulty"]):
            print(i, r)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
