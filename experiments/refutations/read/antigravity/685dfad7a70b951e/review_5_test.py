#!/usr/bin/env python3
"""F5: a genesis PR must contain only the root rules@1 version matching base v3.json, not a forged root plus a fix."""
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
    (r.dot / "merge.json").write_text(json.dumps(MERGE))
    (r.root / "code.py").write_text("x = 1\n")
    git(r.root, "init", "-q", "-b", "master")
    base = r.commit("base")

    # Genesis PR leaves .warrant/v3.json unchanged, but files a forged root (with mallory's key) followed by a successor restoring base v3.json.
    git(r.root, "checkout", "-q", "-b", "feature")
    r.put("alice", "schema", SCHEMA)
    forged = dict(doc, trust=dict(doc["trust"], keys=dict(doc["trust"]["keys"], mallory=["ab" * 32])))
    g = r.put("alice", "entity", dict(forged, state="in force"), RULES)
    r.put("bob", "entity", dict(doc, state="in force"), RULES, lineage=g)
    x = r.commit("forged genesis plus restoring successor")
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
    a = GT.assess(r.root, base, pr, green(head))
    ok = (not a.eligible) and any(c.startswith("RULES_") for c in a.codes())
    if ok:
        print("ok F5 genesis PR with forged root plus restoring successor is refused")
        return 0
    print(f"FAIL F5 genesis PR with forged root plus restoring successor was not refused: eligible={a.eligible} codes={a.codes()}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
