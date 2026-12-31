#!/usr/bin/env python3
"""Review test F3: warrant_graph must refuse action on op=impact and op=delta with BAD_REQUEST."""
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
    base = Path(tempfile.mkdtemp(prefix="warrant-review-f3-"))
    try:
        r = Repo(git_init=True)
        o = r.entity("alice", "obligation@1", {"state": "open", "statement": "ship", "serves": []})
        r.commit("c1")
        r.entity("alice", "obligation@1", {"state": "done", "statement": "ship", "serves": []}, lineage=o)
        r.commit("c2")

        pol = base / "policy.json"
        ops = base / "operators.json"
        pol.write_text(json.dumps({"warrant": "action-policy/1", "actions": {"read": {"min_provenance": "retold"}}}))
        ops.write_text(json.dumps({"warrant": "operators/1", "actors": {"alice": {"operator": "ann"}}}))

        ungated = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(r.root)}}})
        gated = Config({
            "agent_api": "warrant-agent/3",
            "gate": {"policy": str(pol), "operators": str(ops)},
            "workspaces": {"w": {"repo": str(r.root)}},
        })

        bad = {}
        for label, cfg, op, act in [
            ("impact/gated", gated, "impact", "read"),
            ("delta/gated", gated, "delta", "read"),
            ("impact/ungated", ungated, "impact", "fly"),
            ("delta/ungated", ungated, "delta", "fly"),
        ]:
            res = api.call(cfg, "graph", {"workspace": "w", "op": op, "range": "HEAD~1..HEAD", "action": act})
            if res.get("error") != "BAD_REQUEST":
                bad[label] = "ok" if "ok" in res else res

        for op in ("impact", "delta"):
            res = api.call(gated, "graph", {"workspace": "w", "op": op, "range": "HEAD~1..HEAD"})
            if "ok" not in res:
                bad[f"{op}/plain"] = res

        if not bad:
            print("ok F3 graph refuses action on op=impact and op=delta with BAD_REQUEST")
            return 0
        print(f"FAIL F3 graph accepted action on op=impact/delta: {bad}")
        return 1
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
