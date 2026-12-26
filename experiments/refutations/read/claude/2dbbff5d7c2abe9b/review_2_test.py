#!/usr/bin/env python3
"""F2: a model that holds `claim/verifier` (as `codex` does in this repository's .warrant/v3.json) accepting an ordinary
obligation is a model's acceptance, not an external anchor of the selection audit."""
import sys

import agent_test  # noqa: F401  (sets the import path as the suite does)
from world import ROLES, Repo
from warrant import repo as RP
from warrant_agent import rely as RL


def main():
    r = Repo(roles=dict(ROLES, **{"claim/verifier": ["bob"], "roadmap/acceptor": ["bob", "carol"]}))
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    o2 = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
    r.attest("bob", o2)
    r.attest("carol", o2)
    g = RL.selection_report(RP.Repo(r.root).report(), profile=r.profile,
                            merge_cfg={"actor_families": {"bob": "openai", "carol": "anthropic"}})["grounding"]
    if g["total"] != 1:
        print("setup: the obligation does not stand", g)
        return 2
    ok = g["external_anchored"] == 0 and g["model_only"] == 1
    print(("ok F2" if ok else "FAIL F2") + f" an obligation only models accepted is model_only: {g}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
