#!/usr/bin/env python3
"""A legacy failed replay memo (without `attempts`) must be covered once a later head completes."""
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
    f = pr_world()
    try:
        flaky(f, 0)
        # Legacy memo format written by the previous waker (no `attempts` key, failed line).
        legacy = {"pr": 1, "head": f.head, "base": f.start, "replayer": f.replayer,
                  "at": WAKER.iso(f.now[0]), "pushed": False,
                  "line": "replay failed: the checker exited 75: transient checker failure"}
        (f.w.home / "replays" / f"1-{f.head}.json").write_text(json.dumps(legacy, indent=1))

        f.ok("accept", "--pr", "1", "--commit", f.h2, actor="codex")
        verdict = f.save()
        git("-C", str(f.dir), "push", "-q", str(f.origin), f"{verdict}:refs/heads/pr1")
        git("-C", str(f.w.mirror), "fetch", "-q", str(f.origin), "+refs/heads/pr1:refs/heads/pr1")

        f.w.due = lambda base: {"due": [], "not_due": [dict(
            due(f, tip(f)), head_repo=WAKER.REPO, not_due=[["REVIEWED", "accepted"]])]}
        first = WAKER.tick(f.w, False)
        pending_after_first = f.w.pending(1)
        runs_after_first = len(f.runs)

        # Fetch the pushed replay commit into the mirror (as review.py due does on the next tick) and tick again.
        git("-C", str(f.w.mirror), "fetch", "-q", str(f.origin), "+refs/heads/pr1:refs/heads/pr1")
        second = WAKER.tick(f.w, False)
        pending_after_second = f.w.pending(1)
        runs_after_second = len(f.runs)

        observed = at_commit(f, tip(f)).findings[f.cid].observed
        ok = (sorted(observed) == sorted([f.h1, f.h2]) and not pending_after_first and not pending_after_second
              and runs_after_first == 1 and runs_after_second == 1 and len(f.codex.calls) == 0)
        return report("F2", ok,
                      "completing a retry at a later head covers an earlier legacy failed memo so pending becomes "
                      "false and the pushed replay commit is not replayed again",
                      {"pending_after_first": pending_after_first, "pending_after_second": pending_after_second,
                       "runs_after_first": runs_after_first, "runs_after_second": runs_after_second,
                       "observed": sorted(observed), "first": first, "second": second})
    finally:
        f.close()


if __name__ == "__main__":
    raise SystemExit(main())
