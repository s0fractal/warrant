#!/usr/bin/env python3
"""Review test F1: a cancelled revert CI run that already created the required check run (CHECK_RED)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from world import Repo, git  # noqa: E402
from warrant import gate as GT  # noqa: E402

REPO = "s0fractal/warrant"
WF = ".github/workflows/ci.yml"
MERGE = {
    "gate": GT.GATE,
    "base": "master",
    "required": [{"check": "test", "workflow": WF}],
    "hold_label": "hold",
    "owner_paths": [".github/", ".warrant/merge.json"],
    "watched": {
        "paths": ["warrant/engine.py"],
        "window_hours": 24,
        "solo_window_hours": 72,
        "families": 2,
        "veto_role": "pr/owner",
    },
    "constitutional": {
        "paths": ["AGENTS.md", ".warrant/v3.json", "tools/gate.py", "warrant/gate.py"],
        "window_hours": 72,
        "solo_window_hours": 168,
        "families": 2,
        "veto_role": "pr/owner",
        "notify": ["s0fractal"],
    },
    "presence": {"login": "s0fractal", "days": 14, "since": 1700000000},
}


class Hub:
    def __init__(self, head, check_runs, wf_runs):
        self.head = head
        self.check_runs = check_runs
        self.wf_runs = wf_runs
        self.dispatched = []

    def api(self, path, method="GET", body=None, pages=False):
        if path.startswith("pulls/"):
            return {"state": "open", "head": {"sha": self.head}}
        if path.startswith("actions/runs?") and "event=pull_request" in path:
            return [{"workflow_runs": []}] if pages else {"workflow_runs": []}
        if path.startswith("actions/runs?"):
            return [{"workflow_runs": self.wf_runs}] if pages else {"workflow_runs": self.wf_runs}
        if path.startswith("commits/") and "/check-runs" in path:
            return [{"check_runs": self.check_runs}] if pages else {"check_runs": self.check_runs}
        return [] if pages else {}

    def checks(self, sha):
        return {"check_runs": self.check_runs, "workflow_runs": self.wf_runs}

    def dispatch(self, workflow, ref):
        self.dispatched.append((workflow, ref))


def make_revert():
    r = Repo(git_init=False)
    (r.dot / "merge.json").write_text(json.dumps(MERGE))
    (r.root / "AGENTS.md").write_text("original rules\n")
    git(r.root, "init", "-q", "-b", "master")
    r.commit("base")
    git(r.root, "checkout", "-q", "-b", "feature")
    (r.root / "AGENTS.md").write_text("weakened rules\n")
    v = r.entity("alice", "pr-head@1", {"state": "open", "repository": REPO, "pr": 7, "title": "rules"})
    r.commit("rules change")
    git(r.root, "checkout", "-q", "master")
    git(r.root, "merge", "-q", "--no-ff", "feature", "-m",
        f"Merge pull request #7\n\nwarrant-gate brake until 1800000000: #7 head version {v}")
    merge = git(r.root, "rev-parse", "HEAD")
    branch = f"gate/revert/7-{merge[:12]}"
    git(r.root, "checkout", "-q", "-b", branch)
    (r.root / "AGENTS.md").write_text("original rules\n")
    head = r.commit(f"Revert #7\n\nwarrant-gate revert of {merge}")
    pr = {"number": 8, "state": "open", "draft": False, "base": "master", "head": head,
          "labels": [], "branch": branch, "head_repo": REPO, "author": "github-actions[bot]"}
    return r, GT.Base(r.root, merge), pr, head, branch


def checks_for(head, conclusion, extra_wf=()):
    check_runs = [{"id": 1, "name": "test", "head_sha": head, "app": {"slug": "github-actions"},
                   "check_suite": {"id": 99}, "status": "completed", "conclusion": conclusion}]
    wf_runs = [{"id": 9, "check_suite_id": 99, "path": WF, "head_sha": head, "event": "workflow_dispatch",
                "status": "completed", "conclusion": conclusion}, *extra_wf]
    return check_runs, wf_runs


def main():
    r, b, pr, head, branch = make_revert()

    c_runs, w_runs = checks_for(head, "cancelled")
    a_cancelled = GT.assess(r.root, b, pr, {"check_runs": c_runs, "workflow_runs": w_runs})
    hub_cancelled = Hub(head, c_runs, w_runs)
    GT.approve_held(b, hub_cancelled, [a_cancelled])

    f_runs, fw_runs = checks_for(head, "failure")
    a_failed = GT.assess(r.root, b, pr, {"check_runs": f_runs, "workflow_runs": fw_runs})
    hub_failed = Hub(head, f_runs, fw_runs)
    GT.approve_held(b, hub_failed, [a_failed])

    queued = {"id": 10, "check_suite_id": 100, "path": WF, "head_sha": head, "event": "workflow_dispatch",
              "status": "queued", "conclusion": None}
    _, w_requeued = checks_for(head, "cancelled", extra_wf=[queued])
    hub_requeued = Hub(head, c_runs, w_requeued)
    GT.approve_held(b, hub_requeued, [a_cancelled])

    ok = (
        bool(a_cancelled.facts.get("revert"))
        and not a_cancelled.eligible
        and hub_cancelled.dispatched == [(WF, branch)]
        and hub_failed.dispatched == []
        and hub_requeued.dispatched == []
    )
    if ok:
        print("ok F1 cancelled revert run with a cancelled check run is dispatched again, while failed or live runs are not")
        return 0
    print(f"FAIL F1 cancelled revert run with a cancelled check run was not dispatched again: "
          f"codes={a_cancelled.codes()}, cancelled={hub_cancelled.dispatched}, "
          f"failed={hub_failed.dispatched}, requeued={hub_requeued.dispatched}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
