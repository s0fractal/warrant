#!/usr/bin/env python3
"""An OVERCLAIMED candidate naming a waiting closure in supersedes must not hide it from roadmap done."""
import json
import os
from pathlib import Path

from roadmap_test import C, R, RM, Repo


def report(case, ok, what, detail=""):
    print(("ok " if ok else "FAIL ") + f"{case} {what}" + ("" if ok else f" | {detail}"), flush=True)
    if os.environ.get("WARRANT_RESULTS"):
        Path(os.environ["WARRANT_RESULTS"]).write_text(json.dumps({case: "PASS" if ok else "FAIL"}))
    return 0 if ok else 1


def main():
    r = Repo()
    try:
        r.ok("goal", "--id", "G1", "--text", "Only valid closures supersede waiting ones.")
        g = r.ok("oblige", "--text", "Obligation held by claude.", "--answers", "G1")
        u1 = r.ok("done", "--duty", g, "--established", "done 1", "--ref", "s0fractal/warrant#6")
        # An unauthorized actor files an OVERCLAIMED discharge claiming to supersede u1.
        ev = {"schema": RM.EVIDENCE, "duty": g, "refs": ["s0fractal/warrant#99"]}
        h = C.digest(C.canon(ev))
        bad = r.file("stranger", "transition",
                     R.transition("ATTESTED", [h], closes=[R.item(g, "discharge", [h])],
                                  established=["spoofed"], supersedes=[u1]), [ev])
        verdicts = {c["transition"]: c["verdict"] for c in r.model().rep["duties"][g]["candidates"]}

        before = r.files()
        blind = r.run("done", "--duty", g, "--established", "done 2", "--ref", "s0fractal/warrant#6")[0]
        unchanged = r.files() == before
        rc, out, err = r.run("done", "--duty", g, "--established", "done 2", "--ref", "s0fractal/warrant#6",
                             "--replaces", u1)
        u2 = out.strip()
        sup = r.model().recs[u2]["body"]["supersedes"] if rc == 0 and u2 in r.model().recs else []
        ok = (verdicts.get(bad) == "OVERCLAIMED" and verdicts.get(u1) == "PENDING"
              and blind == 2 and unchanged and rc == 0 and u1 in sup)
        return report("F4", ok,
                      "an OVERCLAIMED candidate cannot hide a waiting closure from roadmap done: filing without "
                      "--replaces is refused and filing with --replaces names the waiting closure",
                      {"verdicts": verdicts, "blind_rc": blind, "unchanged": unchanged,
                       "replace_rc": rc, "replace_err": err.strip(), "supersedes": sup})
    finally:
        r.close()


if __name__ == "__main__":
    raise SystemExit(main())
