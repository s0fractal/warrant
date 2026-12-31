#!/usr/bin/env python3
"""F2: non-canonical JSON (e.g. a float) in .warrant/v3.json at a PR head must refuse, never crash assess()."""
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


def main():
    r = Repo(git_init=False)
    doc = json.loads((r.dot / "v3.json").read_text())
    r.put("alice", "schema", SCHEMA)
    r.put("alice", "entity", dict(doc, state="in force"), RULES)
    (r.dot / "merge.json").write_text(json.dumps(MERGE))
    (r.root / "code.py").write_text("x = 1\n")
    git(r.root, "init", "-q", "-b", "master")
    base = r.commit("base")

    git(r.root, "checkout", "-q", "-b", "feature")
    (r.dot / "v3.json").write_text('{"warrant": "repository/3", "bad": 1.5}\n')
    x = r.commit("non-canonical v3.json")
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
        print(f"FAIL F2 assess() crashed on non-canonical JSON in head .warrant/v3.json: {type(e).__name__}: {e}")
        return 1
    ok = (not a.eligible) and (not a.due) and ("RULES_PROJECTION" in a.codes())
    if ok:
        print("ok F2 non-canonical JSON in head .warrant/v3.json is refused cleanly without crashing assess()")
        return 0
    print(f"FAIL F2 unexpected assessment on non-canonical JSON in head .warrant/v3.json: eligible={a.eligible} due={a.due} codes={a.codes()}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
