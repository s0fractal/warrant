#!/usr/bin/env python3
"""Review test F1: a non-closing admitted item (delegate) must not retire a pending closure."""
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get("WARRANT_IMPL") or str(ROOT))
sys.path.insert(1, str(Path(__file__).resolve().parent))

from warrant import engine as E  # noqa: E402
from warrant import records as R  # noqa: E402
from world import CODEX, HOLDER, OWNER, World  # noqa: E402


def main():
    worlds = []
    try:
        # Fault case: d is discharged by t2 (which does NOT supersede t1); HOLDER files a
        # delegate item t3 (to CODEX, accepted only by CODEX) that lists t1 in supersedes.
        # OWNER never accepted t3 (item or results) and t3 did not close d, so t1 must stay
        # offered to OWNER.
        w = World()
        worlds.append(w)
        d = w.duty()
        t1 = w.close(d)
        t2 = w.act(HOLDER, [R.item(d, "discharge", [w.evidence("v2")])])
        w.accept(OWNER, t2, 0)
        t3 = w.act(HOLDER, [R.item(d, "delegate", to=CODEX)], supersedes=[t1])
        w.accept(CODEX, t3, 0)
        rep = w.assess(prof=E.profile(results_by=()))
        offered = [x["transition"] for x in E.frontier(rep, OWNER) if x.get("need") == "accept"]

        # Positive control: when the admitted closing transition itself supersedes t1, t1 is retired.
        wc = World()
        worlds.append(wc)
        dc = wc.duty()
        tc1 = wc.close(dc)
        tc2 = wc.act(HOLDER, [R.item(dc, "discharge", [wc.evidence("v2")])], supersedes=[tc1])
        wc.accept(OWNER, tc2, 0)
        repc = wc.assess(prof=E.profile(results_by=()))
        offered_c = [x["transition"] for x in E.frontier(repc, OWNER) if x.get("need") == "accept"]

        ok = (
            rep["duties"][d]["disposition"] == "DISCHARGED"
            and t3 not in rep["duties"][d]["closed_by"]
            and offered == [t1]
            and repc["duties"][dc]["disposition"] == "DISCHARGED"
            and offered_c == []
        )
        if ok:
            print("ok F1 non-closing admitted delegate item does not retire an un-superseded pending closure")
            return 0
        print(f"FAIL F1 admitted delegate with supersedes retired pending closure from OWNER frontier: offered={offered}")
        return 1
    finally:
        for w in worlds:
            shutil.rmtree(w.dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
