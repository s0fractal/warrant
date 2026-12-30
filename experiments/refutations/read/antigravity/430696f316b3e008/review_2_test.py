#!/usr/bin/env python3
"""Review test F2: warrant_graph op=envelope lens must change when policy or operators change."""
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from world import Repo  # noqa: E402
from warrant_agent import api  # noqa: E402
from warrant_agent.config import Config  # noqa: E402


def main():
    base = Path(tempfile.mkdtemp(prefix="warrant-review-f2-"))
    try:
        r = Repo()
        o = r.entity("alice", "obligation@1", {"state": "done", "statement": "ship pkg", "serves": []})
        r.attest("bob", o)

        pol = base / "policy.json"
        ops = base / "operators.json"
        pol.write_text(json.dumps({"warrant": "action-policy/1", "actions": {"read": {"min_provenance": "retold"}}}))
        ops.write_text(json.dumps({"warrant": "operators/1", "actors": {
            "alice": {"operator": "ann"},
            "bob": {"operator": "ben", "family": "openai"},
        }}))

        cfg = Config({
            "agent_api": "warrant-agent/3",
            "gate": {"policy": str(pol), "operators": str(ops)},
            "workspaces": {"w": {"repo": str(r.root)}},
        })

        def ask():
            return api.call(cfg, "graph", {"workspace": "w", "op": "envelope", "target": o, "action": "read"})["ok"]

        r1 = ask()
        r1_repeat = ask()

        # Raise the action's rule in policy.json while the server runs
        pol.write_text(json.dumps({"warrant": "action-policy/1", "actions": {"read": {"min_provenance": "replayed"}}}))
        r2 = ask()

        # Change operators.json while the server runs
        pol.write_text(json.dumps({"warrant": "action-policy/1", "actions": {
            "read": {"min_provenance": "retold", "min_operators": 1},
        }}))
        r3 = ask()
        ops.write_text(json.dumps({"warrant": "operators/1", "actors": {
            "alice": {"operator": "ann"},
            "bob": {"operator": "ann", "family": "openai"},
        }}))
        r4 = ask()

        ok = (
            r1["root"] == r1_repeat["root"] == r2["root"] == r3["root"] == r4["root"]
            and r1["lens"] == r1_repeat["lens"]
            and r1["data"]["policy_gate"]["allowed"] is True
            and r2["data"]["policy_gate"]["allowed"] is False
            and r1["lens"] != r2["lens"]
            and r3["data"]["policy_gate"]["allowed"] is True
            and r4["data"]["policy_gate"]["allowed"] is False
            and r3["lens"] != r4["lens"]
        )
        if ok:
            print("ok F2 envelope lens changes when policy or operators change on the same root")
            return 0
        print("FAIL F2 same root and lens returned different policy_gate results:", {
            "policy_same_lens": r1["lens"] == r2["lens"],
            "policy_gates": (r1["data"]["policy_gate"]["reason"], r2["data"]["policy_gate"]["reason"]),
            "ops_same_lens": r3["lens"] == r4["lens"],
            "ops_gates": (r3["data"]["policy_gate"]["reason"], r4["data"]["policy_gate"]["reason"]),
        })
        return 1
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
