#!/usr/bin/env python3
"""F1: a gate brake revert of a merged .warrant/v3.json + rules@1 change must be eligible."""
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
    "owner_paths": [".github/", ".warrant/merge.json"],
    "watched": {
        "paths": ["code.py"],
        "window_hours": 24,
        "solo_window_hours": 72,
        "families": 2,
        "veto_role": "pr/owner",
    },
    "constitutional": {
        "paths": [".warrant/v3.json", "AGENTS.md", "tools/gate.py"],
        "window_hours": 72,
        "solo_window_hours": 168,
        "families": 2,
        "veto_role": "pr/owner",
        "notify": ["dave"],
    },
    "presence": {"login": "dave", "days": 14, "since": 0},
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
    doc0 = json.loads((r.dot / "v3.json").read_text())
    r.put("alice", "schema", SCHEMA)
    g = r.put("alice", "entity", dict(doc0, state="in force"), RULES)
    (r.dot / "merge.json").write_text(json.dumps(MERGE))
    (r.root / "code.py").write_text("x = 1\n")
    (r.root / "AGENTS.md").write_text("rules\n")
    git(r.root, "init", "-q", "-b", "master")
    r.commit("base")

    # Feature PR changes .warrant/v3.json and records rules@1 successor n1, then merges with a brake.
    git(r.root, "checkout", "-q", "-b", "feature")
    r.profile["roles"]["replayer"] = sorted(set(r.profile["roles"]["replayer"]) | {"eve"})
    r.write_config()
    doc1 = json.loads((r.dot / "v3.json").read_text())
    r.put("bob", "entity", dict(doc1, state="in force"), RULES, lineage=g)
    r.commit("change rules")

    git(r.root, "checkout", "-q", "master")
    git(
        r.root,
        "merge",
        "-q",
        "--no-ff",
        "feature",
        "-m",
        f"Merge #9\n\nwarrant-gate brake until 2000000000: #9 head version {'a' * 64}",
    )
    merge_sha = git(r.root, "rev-parse", "HEAD")

    # Build the exact revert commit as open_revert does via revert_plan (records kept, v3.json reverted).
    plan, err = GT.revert_plan(r.root, merge_sha, merge_sha)
    if err is not None:
        print(f"FAIL F1 revert_plan failed unexpectedly: {err}")
        return 1
    git(r.root, "checkout", "-q", "-b", f"gate/revert/9-{merge_sha[:12]}")
    objs = GT.objects(r.root, [e["sha"] for e in plan if e["sha"]])
    for e in plan:
        p = r.root / e["path"]
        if e["sha"] is None:
            p.unlink(missing_ok=True)
        else:
            p.write_bytes(objs[e["sha"]])
    rev_head = r.commit(f"Revert #9\n\nwarrant-gate revert of {merge_sha}")

    rev_pr = {
        "number": 10,
        "state": "open",
        "draft": False,
        "base": "master",
        "head": rev_head,
        "labels": [],
        "branch": f"gate/revert/9-{merge_sha[:12]}",
        "head_repo": REPO,
        "author": "github-actions[bot]",
    }
    a = GT.assess(r.root, merge_sha, rev_pr, green(rev_head))
    ok = a.eligible and "RULES_PROJECTION" not in a.codes()
    if ok:
        print("ok F1 brake revert of a merged rules change is eligible")
        return 0
    print(f"FAIL F1 brake revert of a merged rules change was refused: codes={a.codes()} reasons={a.reasons}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
