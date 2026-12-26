#!/usr/bin/env python3
"""F3: a claim version demoted from `backed` to `unbacked` is no strengthening, even when it lists one more witness."""
import sys

import agent_test  # noqa: F401  (sets the import path as the suite does)
from world import Repo
from warrant import repo as RP
from warrant_agent import rely as RL


def main():
    r = Repo()
    body = {"id": "C-1", "source": "SPEC.md", "section": "1", "text": "s", "mutants": ["m1"]}
    a = r.entity("alice", "claim@1", dict(body, state="backed", witnesses=["w1"]))
    r.entity("alice", "claim@1", dict(body, state="unbacked", witnesses=["w1", "w2"]), lineage=a)
    e = RL.selection_report(RP.Repo(r.root).report(), profile=r.profile)["evolution"]
    if e["strengthenings"] + e["weakenings_or_rewrites"] != 1:
        print("setup: the evolution was not read", e)
        return 2
    ok = e["strengthenings"] == 0
    print(("ok F3" if ok else "FAIL F3") + f" a demotion backed -> unbacked is not a strengthening: {e}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
