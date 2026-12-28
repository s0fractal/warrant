"""Review finding F3: a pending guarded retired leaf hides a stale effective backed claim from drift and the STALE gate."""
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
    body = {
        "state": "backed", "id": "C-1", "source": "docs/SPEC.md", "section": "1",
        "text": "A thing MUST hold.", "witnesses": ["q_test:Q1"], "mutants": ["Z1"],
    }
    L = r.entity("alice", "claim@1", body)
    git(r.root, "init", "-q", "-b", "master")
    r.commit("claim")
    CL.replay(RP.Repo(r.root), CHECKER_KEY)
    r.commit("accepted")

    (r.root / "lib" / "code.py").write_text("X = 2\n")
    r.commit("change code so effective backed version is stale")

    # File a retired successor with a pending guard so the backed version stays effective.
    r.entity("alice", "claim@1", dict(body, state="retired"), lineage=L,
             guard=R.guard(1, ["claim/verifier"], {"verdict": "accept"}))
    r.commit("pending retired leaf")

    rep = RP.Repo(r.root).report()
    D.gate(rep, r.root)
    lin = rep["lineages"][L]
    cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(r.root), "operations": ["context", "graph"]}}})
    ctx = api.call(cfg, "context", {"workspace": "w", "targets": [L]})["ok"]["targets"][L]["lineage"]
    gr = api.call(cfg, "graph", {"workspace": "w", "op": "around", "target": L})["ok"]["data"]["node"]["lineage"]

    ok = (lin["effective"] == L and lin["state"] == "backed"
          and lin["reliance"] == D.STALE and ctx["reliance"] == D.STALE and gr["reliance"] == D.STALE)
    print(("ok F3" if ok else "FAIL F3") +
          f" pending retired leaf left effective backed claim at gate={lin['reliance']} context={ctx['reliance']} graph={gr['reliance']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
