#!/usr/bin/env python3
"""Review test F2: transitive supersession chain t1 <- t2 <- t3 retires t1 when t3 is admitted."""
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get("WARRANT_IMPL") or str(ROOT))
sys.path.insert(1, str(Path(__file__).resolve().parent))

from warrant import engine as E  # noqa: E402
from warrant import records as R  # noqa: E402
from world import HOLDER, OWNER, World  # noqa: E402


def main():
    w = World()
    try:
        d = w.duty()
        t1 = w.close(d)
        t2 = w.act(HOLDER, [R.item(d, "discharge", [w.evidence("v2")])], supersedes=[t1])
        t3 = w.act(HOLDER, [R.item(d, "discharge", [w.evidence("v3")])], supersedes=[t2])
        unrelated = w.act(HOLDER, [R.item(d, "discharge", [w.evidence("unrelated")])])
        w.accept(OWNER, t3, 0)
        rep = w.assess(prof=E.profile(results_by=()))
        offered = sorted(x["transition"] for x in E.frontier(rep, OWNER) if x.get("need") == "accept")
        ok = rep["duties"][d]["disposition"] == "DISCHARGED" and offered == [unrelated]
        if ok:
            print("ok F2 transitive supersession chain retires earlier pending closures while leaving unrelated ones")
            return 0
        print(f"FAIL F2 earlier pending closure in chain t1<-t2<-t3 stayed in frontier: offered={[x[:12] for x in offered]} expected={[unrelated[:12]]}")
        return 1
    finally:
        shutil.rmtree(w.dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
