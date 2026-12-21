#!/usr/bin/env python3
"""The control of replay.py: a small store in which a warning would have come in time once, too late once, and once
only an aim was cited. Prints what the replay finds and fails when it finds anything else."""
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tests")]
import replay  # noqa: E402
from world import ROLES, Repo  # noqa: E402

r = Repo(roles=dict(ROLES, challenger=["bob"]))


def duty(actor, text, serves=(), **more):
    return r.entity(actor, "obligation@1", {"state": "open", "statement": text, "serves": list(serves)}, **more)


base = duty("alice", "the ground")
work = duty("dave", "rests on it", refs=[base])
duty("dave", "rests on it, never touched again", refs=[base])
duty("dave", "aims at it", serves=[base])
r.put("bob", "challenge", {"target": base, "statement": "no"}, refs=[base])
duty("dave", "came after the challenge", refs=[base])
duty("dave", "rests on it still", lineage=work, refs=[base])
got = Counter(p["kind"] for p in replay.pairs(r.root))
print(dict(got))
sys.exit(got != {"in time": 1, "late": 1, "direction": 1})
