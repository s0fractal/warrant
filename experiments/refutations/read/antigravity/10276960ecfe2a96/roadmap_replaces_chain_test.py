#!/usr/bin/env python3
"""Accepting the latest closure of a multi-hop --replaces chain must retire all earlier ones from frontier."""
import json
import os
from pathlib import Path

from roadmap_test import RM, Repo


def report(case, ok, what, detail=""):
    print(("ok " if ok else "FAIL ") + f"{case} {what}" + ("" if ok else f" | {detail}"), flush=True)
    if os.environ.get("WARRANT_RESULTS"):
        Path(os.environ["WARRANT_RESULTS"]).write_text(json.dumps({case: "PASS" if ok else "FAIL"}))
    return 0 if ok else 1


def main():
    r = Repo()
    try:
        r.ok("goal", "--id", "G1", "--text", "A chain of refilings closes cleanly.")
        g = r.ok("oblige", "--text", "Obligation refiled twice.", "--answers", "G1")
        u1 = r.ok("done", "--duty", g, "--established", "done 1", "--ref", "s0fractal/warrant#6")
        u2 = r.ok("done", "--duty", g, "--established", "done 2", "--ref", "s0fractal/warrant#6", "--replaces", u1)
        u3 = r.ok("done", "--duty", g, "--established", "done 3", "--ref", "s0fractal/warrant#6", "--replaces", u2)
        r.accept(u3)
        m = r.model()
        disp = m.rep["duties"][g]["disposition"]
        asked = [x["transition"] for x in RM.E.frontier(m.rep, "codex")
                 if x.get("need") == "accept" and x.get("duty") == g]
        ok = disp == "DISCHARGED" and asked == []
        return report("F3", ok,
                      "once the newest closure of a multi-hop --replaces chain is accepted, the engine frontier "
                      "asks nobody to accept any of the earlier superseded closures",
                      {"disposition": disp, "asked": asked, "chain": [u1, u2, u3]})
    finally:
        r.close()


if __name__ == "__main__":
    raise SystemExit(main())
