#!/usr/bin/env python3
"""Review test F1: warrant_graph op=envelope action=... must derive policy_gate provenance from actors named by operators/1."""
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from world import KEYS, Repo  # noqa: E402
from warrant import jcs as JCS  # noqa: E402
from warrant import keys as K3  # noqa: E402
from warrant import records as R  # noqa: E402
from warrant_agent import api  # noqa: E402
from warrant_agent.config import Config  # noqa: E402


def main():
    puppets = {f"reviewer-{i}": K3.Key.from_seed_hex(f"{i + 160:02x}" * 32) for i in range(3)}
    checker = "checker sha256:" + "c" * 64
    base = Path(tempfile.mkdtemp(prefix="warrant-review-f1-"))
    try:
        def make_store(acceptors, as_keys, vouched=False):
            r = Repo()
            keys = dict(KEYS, **as_keys)
            for a in acceptors:
                r.trust["keys"][a] = [keys[a].public]
            r.profile["roles"]["roadmap/acceptor"] = sorted(set(r.profile["roles"]["roadmap/acceptor"]) | set(acceptors))
            if checker in acceptors:
                r.profile["roles"]["replayer"] = sorted(set(r.profile["roles"].get("replayer", [])) | {checker})
            if vouched:
                r.profile["roles"]["migrator"] = ["alice"]
            r.write_config()
            o = r.entity("alice", "obligation@1", {"state": "done", "statement": "ship pkg", "serves": []})
            rows = []
            for a in acceptors:
                r.t += 1
                rec = R.record("attest", a, r.t, {"target": o, "verdict": "accept"}, None, None, [o], None)
                if vouched:
                    i, ln = R.line(rec, None)
                    rows.append([i, ["11" * 32], []])
                    (r.dot / "records.jsonl").write_bytes((r.dot / "records.jsonl").read_bytes() + ln)
                else:
                    r.store.append(rec, keys[a], r.trust)
            if vouched:
                h = r.blob(JCS.canon({"map": rows}))
                r.put("alice", "attest", {"target": h, "verdict": "migrated"}, R.MIGRATION, refs=[h])
            return r, o

        own = {"codex": KEYS["bob"], "qwen": KEYS["carol"], checker: KEYS["dave"]}
        theirs = {"codex": puppets["reviewer-0"], "qwen": puppets["reviewer-1"], checker: puppets["reviewer-2"]}

        stores = {
            "puppets": make_store(("reviewer-0",), puppets),
            "borrowed": make_store(("codex", "qwen"), theirs),
            "unsigned": make_store(("codex",), own, vouched=True),
            "borrowed-checker": make_store(("codex", checker), {"codex": KEYS["bob"], checker: puppets["reviewer-2"]}),
            "valid-retold": make_store(("codex",), own),
            "valid-replayed": make_store(("codex", checker), own),
        }

        ops = base / "operators.json"
        ops.write_text(json.dumps({"warrant": "operators/1", "actors": {
            "alice": {"operator": "ann", "keys": [KEYS["alice"].public]},
            "codex": {"operator": "ben", "family": "openai", "keys": [KEYS["bob"].public]},
            "qwen": {"operator": "cy", "family": "qwen", "keys": [KEYS["carol"].public]},
            checker: {"operator": "dan", "keys": [KEYS["dave"].public]},
        }}))
        pol = base / "policy.json"
        pol.write_text(json.dumps({"warrant": "action-policy/1", "actions": {
            "read": {"min_provenance": "retold"},
            "install": {"min_provenance": "replayed", "min_operators": 1},
        }}))

        cfg = Config({
            "agent_api": "warrant-agent/3",
            "gate": {"policy": str(pol), "operators": str(ops)},
            "workspaces": {name: {"repo": str(r.root)} for name, (r, _) in stores.items()},
        })

        cases = [
            ("puppets", "read", False),
            ("borrowed", "read", False),
            ("unsigned", "read", False),
            ("borrowed-checker", "install", False),
            ("valid-retold", "read", True),
            ("valid-replayed", "install", True),
        ]
        bad = {}
        for name, action, want_allowed in cases:
            _, target = stores[name]
            res = api.call(cfg, "graph", {"workspace": name, "op": "envelope", "target": target, "action": action})
            gate = ((res.get("ok") or {}).get("data") or {}).get("policy_gate") or {}
            if gate.get("allowed") is not want_allowed:
                bad[f"{name}/{action}"] = {"want_allowed": want_allowed, "got": gate or res}

        if not bad:
            print("ok F1 envelope action gate counts only operators/1-recognized acceptors and checkers")
            return 0
        print(f"FAIL F1 envelope action gate allowed unrecognized acceptors/checkers: {bad}")
        return 1
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
