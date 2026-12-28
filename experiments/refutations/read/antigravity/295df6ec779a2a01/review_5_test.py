"""Review finding F5: an acceptance whose files contain a NUL byte in a path key crashes drift, gate, context, and graph."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from world import KEYS, Repo, git  # noqa: E402
from warrant import claims as CL  # noqa: E402
from warrant import drift as D  # noqa: E402
from warrant import records as R  # noqa: E402
from warrant import repo as RP  # noqa: E402
from warrant_agent import api  # noqa: E402
from warrant_agent.config import Config  # noqa: E402

CHECKER_KEY = KEYS["dave"]
TEST = 'def check(n): print("ok   " + n)\ncheck("Q1 held")\n'
HARNESS = (
    'import json, sys\n'
    'from pathlib import Path\n'
    'if "--list" in sys.argv:\n'
    '    print(json.dumps({"Z1": ["lib/code.py", "tests/q_test.py", ["Q1"]]}))\n'
    'else:\n'
    '    Path(sys.argv[sys.argv.index("--matrix") + 1]).write_text(json.dumps({"rows": [{"id": "Z1", "outcome": "KILLED"}]}))\n'
)


def main():
    r = Repo()
    r.trust["keys"][CL.CHECKER] = [CHECKER_KEY.public]
    r.profile["roles"]["claim/verifier"] = sorted(["carol", CL.CHECKER])
    r.write_config()
    (r.root / "docs").mkdir()
    (r.root / "docs" / "SPEC.md").write_text("A thing MUST hold.\n")
    (r.root / "tests").mkdir()
    (r.root / "tests" / "q_test.py").write_text(TEST)
    (r.root / "tests" / "mutants.py").write_text(HARNESS)
    (r.dot / "claims.json").write_text(json.dumps({
        "warrant": CL.CONFIG, "source": "docs/SPEC.md", "retired": [],
        "witnesses": ["tests/*_test.py"], "mutants": "tests/mutants.py",
    }) + "\n")
    (r.root / "lib").mkdir()
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    L = r.entity("alice", "claim@1", {
        "state": "backed", "id": "C-1", "source": "docs/SPEC.md", "section": "1",
        "text": "A thing MUST hold.", "witnesses": ["q_test:Q1"], "mutants": ["Z1"],
    })
    git(r.root, "init", "-q", "-b", "master")
    c0 = r.commit("claim")
    r.store.append(R.record("attest", CL.CHECKER, 1_800_000_001, {
        "target": L, "verdict": "accept", "commit": c0,
        "witnesses": ["q_test:Q1"], "mutants": ["Z1"],
        "files": {"a\x00b": "0" * 40},
    }, refs=[L]), CHECKER_KEY, r.trust)
    r.commit("acceptance with NUL byte in files path")

    cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(r.root), "operations": ["context", "graph"]}}})
    try:
        rep = RP.Repo(r.root).report()
        D.gate(rep, r.root)
        rel = rep["lineages"][L]["reliance"]
        ctx = api.call(cfg, "context", {"workspace": "w", "targets": [L]})
        gr = api.call(cfg, "graph", {"workspace": "w", "op": "around", "target": L})
        ctx_rel = ctx.get("ok", {}).get("targets", {}).get(L, {}).get("lineage", {}).get("reliance")
        gr_rel = gr.get("ok", {}).get("data", {}).get("node", {}).get("lineage", {}).get("reliance")
    except Exception as e:
        print(f"FAIL F5 crashed with {type(e).__name__}: {e}")
        return 1

    ok = rel == D.STALE and ctx_rel == D.STALE and gr_rel == D.STALE
    print(("ok F5" if ok else "FAIL F5") + f" gate={rel} context={ctx_rel} graph={gr_rel}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
