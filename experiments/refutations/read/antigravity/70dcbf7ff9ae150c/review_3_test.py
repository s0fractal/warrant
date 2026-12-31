#!/usr/bin/env python3
"""Review test F3: roadmap.py accept must refuse an already-discharged duty instead of accepting a superseded closure."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get("WARRANT_IMPL") or str(ROOT))
sys.path.insert(1, str(Path(__file__).resolve().parent))

from roadmap_test import Repo  # noqa: E402


def main():
    r = Repo()
    try:
        r.ok("goal", "--id", "G1", "--text", "A test goal.")
        d = r.ok("oblige", "--text", "A test obligation.", "--answers", "G1")
        t1 = r.ok("done", "--duty", d, "--established", "first attempt", "--ref", "s0fractal/warrant#1")
        t2 = r.ok("done", "--duty", d, "--established", "second attempt", "--ref", "s0fractal/warrant#1",
                  "--ref", "a" * 40, "--replaces", t1)
        r.ok("accept", "--duty", d, "--transition", t2, actor="codex")
        before = r.files()
        rc, out, err = r.run("accept", "--duty", d, actor="codex")
        after = r.files()
        verdicts = {c["transition"]: c["verdict"] for c in r.model().rep["duties"][d]["candidates"]}
        ok = rc != 0 and after == before and verdicts.get(t1) == "PENDING" and verdicts.get(t2) == "ADMITTED"
        if ok:
            print("ok F3 roadmap accept refuses an already-discharged duty without admitting its superseded closure")
            return 0
        print(f"FAIL F3 roadmap accept on discharged duty returned rc={rc} and verdicts={verdicts}")
        return 1
    finally:
        r.close()


if __name__ == "__main__":
    sys.exit(main())
