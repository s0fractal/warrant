"""Review finding F1: a symlinked file inside a symlinked directory bypasses _link_chain and files_of."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from world import KEYS, Repo, git  # noqa: E402
from warrant import claims as CL  # noqa: E402
from warrant import drift as D  # noqa: E402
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
    (r.root / "real").mkdir()
    (r.root / "real" / "body.py").write_text("X = 1\n")
    (r.root / "real" / "code.py").symlink_to("../real/body.py")
    (r.root / "lib").symlink_to("real")
    L = r.entity("alice", "claim@1", {
        "state": "backed", "id": "C-1", "source": "docs/SPEC.md", "section": "1",
        "text": "A thing MUST hold.", "witnesses": ["q_test:Q1"], "mutants": ["Z1"],
    })
    git(r.root, "init", "-q", "-b", "master")
    r.commit("symlink inside a linked directory")

    try:
        named = CL.replay(RP.Repo(r.root), CHECKER_KEY)
    except RP.Failed:
        print("ok F1 checker refuses to accept a symlink file reached through a linked directory")
        return 0
    if not named:
        print("ok F1 checker refuses to accept a symlink file reached through a linked directory")
        return 0

    r.commit("accepted")
    (r.root / "evil").mkdir()
    (r.root / "evil" / "code.py").write_text("X = 999\n")
    (r.root / "lib").unlink()
    (r.root / "lib").symlink_to("evil")
    r.commit("retarget linked directory to different code")

    rep = RP.Repo(r.root).report()
    D.gate(rep, r.root)
    rel = rep["lineages"][L]["reliance"]
    cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(r.root), "operations": ["context"]}}})
    ctx_rel = api.call(cfg, "context", {"workspace": "w", "targets": [L]})["ok"]["targets"][L]["lineage"]["reliance"]

    ok = rel == D.STALE and ctx_rel == D.STALE
    print(("ok F1" if ok else "FAIL F1") + f" retargeting linked directory after replay gave gate={rel} context={ctx_rel}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
