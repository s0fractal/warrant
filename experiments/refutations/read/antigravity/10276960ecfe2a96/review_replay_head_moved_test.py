#!/usr/bin/env python3
"""An unfetched head (HEAD_MOVED) on a PR with a pending replay must not cover earlier failures."""
import json
import os
from pathlib import Path

from review_replay_test import WAKER, at_commit, due, flaky, git, pr_world, tip


def report(case, ok, what, detail=""):
    print(("ok " if ok else "FAIL ") + f"{case} {what}" + ("" if ok else f" | {detail}"), flush=True)
    if os.environ.get("WARRANT_RESULTS"):
        Path(os.environ["WARRANT_RESULTS"]).write_text(json.dumps({case: "PASS" if ok else "FAIL"}))
    return 0 if ok else 1


def main():
    f = pr_world(head_files={WAKER.CHECKER_FILE: "# checker\n"})
    try:
        # Give the base branch the same CHECKER_FILE as the PR, matching the real repository.
        f.git("checkout", "-q", "--detach", f.start)
        base_with_checker = f.commit("base with checker", {WAKER.CHECKER_FILE: "# checker\n"})
        git("-C", str(f.dir), "push", "-q", "-f", str(f.origin), f"{base_with_checker}:refs/heads/master")
        git("-C", str(f.w.mirror), "fetch", "-q", str(f.origin), "+refs/heads/master:refs/heads/master")
        f.start = base_with_checker
        f.git("checkout", "-q", "--detach", f.head)

        flaky(f, 1)
        f.w.due = lambda base: {"due": [due(f, tip(f))], "not_due": []}
        WAKER.tick(f.w, False)  # Attempt 1 at f.head exits 75.

        # Codex accepts head 2, moving pr1 to `reviewed`, and another commit `latest` lands on top.
        f.ok("accept", "--pr", "1", "--commit", f.h2, actor="codex")
        reviewed = f.save()
        latest = f.commit("concurrent empty commit after verdict")
        git("-C", str(f.dir), "push", "-q", str(f.origin), f"{latest}:refs/heads/pr1")
        # Simulate HEAD_MOVED during `review.py due`: `reviewed` is reported in not_due and is not in mirror.
        f.w.due = lambda base: {"due": [], "not_due": [dict(
            due(f, reviewed), head_repo=WAKER.REPO,
            not_due=[["HEAD_MOVED", f"#1 reads {reviewed[:12]} on GitHub and {latest[:12]} fetched"]])]}
        f.now[0] += WAKER.BACKOFF + 1
        second = WAKER.tick(f.w, False)
        pending_after_head_moved = f.w.pending(1)

        # Next tick: `latest` is fetched into the mirror and assessed REVIEWED (not_due).
        git("-C", str(f.w.mirror), "fetch", "-q", str(f.origin), "+refs/heads/pr1:refs/heads/pr1")
        f.w.due = lambda base: {"due": [], "not_due": [dict(
            due(f, tip(f)), head_repo=WAKER.REPO, not_due=[["REVIEWED", "accepted"]])]}
        third = WAKER.tick(f.w, False)
        observed = at_commit(f, tip(f)).findings[f.cid].observed
        ok = (pending_after_head_moved and sorted(observed) == sorted([f.h1, f.h2])
              and not f.w.pending(1) and len(f.codex.calls) == 0)
        return report("F1", ok,
                      "an unfetched HEAD_MOVED head does not falsely trigger the CHECKER_FILE skip or cover "
                      "earlier failed replays; the next fetched tip is replayed and carries the observations",
                      {"pending_after_head_moved": pending_after_head_moved, "observed": sorted(observed),
                       "pending_after_third": f.w.pending(1), "second": second, "third": third})
    finally:
        f.close()


if __name__ == "__main__":
    raise SystemExit(main())
