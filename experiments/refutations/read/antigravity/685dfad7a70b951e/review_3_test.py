#!/usr/bin/env python3
"""F3: a non-regular .warrant/v3.json (executable or symlink) at a PR head must refuse, never crash assess()."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from world import Repo, git  # noqa: E402
from warrant import gate as GT  # noqa: E402

REPO = "s0fractal/warrant"
RULES = getattr(GT, "RULES", "rules@1")
SCHEMA = getattr(
    GT,
    "RULES_SCHEMA",
    {
        "name": RULES,
        "fields": {"state": "str", "warrant": "str", "repository": "str", "trust": "obj", "profile": "obj"},
        "states": {"in force": None},
        "closed": [],
        "successors": {"in force": ["pr/acceptor"]},
    },
)
MERGE = {
    "gate": GT.GATE,
    "base": "master",
    "required": [{"check": "test", "workflow": ".github/workflows/ci.yml"}],
    "hold_label": "hold",
    "owner_paths": [".github/", ".warrant/merge.json", ".warrant/v3.json", "AGENTS.md", "tools/gate.py"],
}


def green(head):
    return {
        "check_runs": [
            {
                "name": "test",
                "head_sha": head,
                "app": {"slug": "github-actions"},
                "check_suite": {"id": 1},
                "status": "completed",
                "conclusion": "success",
                "id": 1,
            }
        ],
        "workflow_runs": [{"head_sha": head, "check_suite_id": 1, "path": ".github/workflows/ci.yml"}],
    }


def run_case(with_base_genesis, make_symlink=False):
    r = Repo(git_init=False)
    doc = json.loads((r.dot / "v3.json").read_text())
    if with_base_genesis:
        r.put("alice", "schema", SCHEMA)
        r.put("alice", "entity", dict(doc, state="in force"), RULES)
    (r.dot / "merge.json").write_text(json.dumps(MERGE))
    (r.root / "code.py").write_text("x = 1\n")
    git(r.root, "init", "-q", "-b", "master")
    base = r.commit("base")

    git(r.root, "checkout", "-q", "-b", "feature")
    if not with_base_genesis:
        r.put("alice", "schema", SCHEMA)
        r.put("alice", "entity", dict(doc, state="in force"), RULES)
    if make_symlink:
        (r.dot / "v3.json").unlink()
        (r.dot / "v3.json").symlink_to("../code.py")
    else:
        (r.dot / "v3.json").chmod(0o755)
    x = r.commit("non-regular v3.json")
    root_v = r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 7, "title": "t"})
    head_v = r.entity(
        "alice",
        "pr-head@1",
        {"state": "head", "commit": x, "tree": git(r.root, "rev-parse", f"{x}^{{tree}}")},
        lineage=root_v,
    )
    r.attest("bob", head_v)
    head = r.commit("verdict")

    pr = {
        "number": 7,
        "state": "open",
        "draft": False,
        "base": "master",
        "head": head,
        "labels": [],
        "branch": "feature",
        "head_repo": REPO,
    }
    try:
        a = GT.assess(r.root, base, pr, green(head))
    except Exception as e:
        return False, f"raised {type(e).__name__}: {e}"
    if a.eligible or a.due:
        return False, f"eligible={a.eligible} due={a.due} codes={a.codes()}"
    return True, a.codes()


def main():
    checks = [
        ("exec_after_genesis", run_case(with_base_genesis=True, make_symlink=False)),
        ("symlink_after_genesis", run_case(with_base_genesis=True, make_symlink=True)),
        ("exec_at_genesis", run_case(with_base_genesis=False, make_symlink=False)),
    ]
    bad = [(name, detail) for name, (ok, detail) in checks if not ok]
    if not bad:
        print("ok F3 non-regular .warrant/v3.json at PR head is refused cleanly without crashing assess()")
        return 0
    print(f"FAIL F3 non-regular .warrant/v3.json crashed or passed assess(): {bad}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
