#!/usr/bin/env python3
"""F1: a veto that was live and in the base before its brake ended is still enforced by a later run (its revert failed),
though `fuse_hours` have passed since the veto was signed by the time of the retry."""
import os
import subprocess
import sys

import gate_test as T
from world import ROLES, git
from warrant import gate as GT

FUSE = 24
UNTIL = 1793062800          # an hour after world.git's commit time


class Hub:
    def pull(self, n):
        return {"labels": []}

    def api(self, path, method="GET", body=None, pages=False):
        return [] if pages else {"sha": "d" * 40}

    def dispatch(self, workflow, branch):
        pass


def main():
    T.PRES = dict(T.PRES, **{t: dict(T.PRES[t], fuse_hours=FUSE) for t in ("watched", "constitutional") if t in T.PRES})
    r, v = T.braked_world(UNTIL, dict(ROLES, challenger=["dave"]))
    r.put("dave", "challenge", {"target": v, "statement": "Veto the changed rules"}, refs=[v], at=UNTIL - 1800)
    git(r.root, "add", "-A")
    when = f"@{UNTIL - 60} +0000"
    subprocess.run(["git", "-C", str(r.root), "commit", "-q", "-m", "the owner's veto"], check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                            GIT_COMMITTER_EMAIL="t@t", GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when))
    b = GT.Base(r.root, git(r.root, "rev-parse", "HEAD"))
    first = GT.enforce_brakes(r.root, b, Hub(), [], now=UNTIL + 1)
    retry = GT.enforce_brakes(r.root, b, Hub(), [], now=UNTIL + (FUSE + 6) * 3600)
    if len(first) != 1:
        print("setup: the live veto was not enforced at the brake's end", first)
        return 2
    ok = len(retry) == 1
    print(("ok F1" if ok else "FAIL F1") + f" a timely veto's revert is retried after fuse_hours: first {first}, retry {retry}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
