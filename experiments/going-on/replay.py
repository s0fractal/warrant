#!/usr/bin/env python3
"""The replay PLAN.md states: python3 experiments/going-on/replay.py CHECKOUT ... (each with a .warrant store), JSON out."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from warrant import repo as RP  # noqa: E402

DIRECTIONS = ("serves", "answers")


def named(r):
    """{id: "ground" | "direction"} of what one record names."""
    body = dict(r["body"])
    aims = set()
    for k in DIRECTIONS:
        v = body.pop(k, None)
        aims.update([v] if isinstance(v, str) else v or [])
    text = json.dumps(body)
    requires = set((r["guard"] or {}).get("requires", []))
    return {i: "ground" if i in requires or i in text or i not in aims else "direction" for i in set(r["refs"]) | requires | aims}


def pairs(root, deep=False, by_version=False):
    repo = RP.Repo(root)
    view = repo.view()
    rep, recs = view.report(), view.recs
    lineage = {v: L for L, lin in rep["lineages"].items() for v in lin["versions"]}
    versions = {L: sorted(lin["versions"], key=lambda v: (recs[v]["at"], v)) for L, lin in rep["lineages"].items()}
    names = {v: named(recs[v]) for v in lineage}
    at_of = (lambda v: v) if by_version else lineage.get           # what a reference stands for: the version, or its lineage
    citing = {}
    for x, ns in names.items():
        for v, how in ns.items():
            if v in lineage and lineage[v] != lineage[x]:
                citing.setdefault(at_of(v), []).append((x, how))
    out = []
    for c, ch in sorted(rep["challenges"].items()):
        v, at = ch["target"], recs[c]["at"]
        if not ch["counted"] or v not in lineage:
            continue
        reached, front = {}, [v]
        while front:
            y = front.pop()
            for x, how in citing.get(at_of(y), []):
                if recs[x]["at"] >= at or lineage[x] == lineage[v]:
                    continue
                was = reached.get(lineage[x])
                if was is None or was == "direction" and how == "ground":
                    reached[lineage[x]] = how
                    if deep and how == "ground":
                        front.append(x)
        for X, how in sorted(reached.items()):
            before = [x for x in versions[X] if recs[x]["at"] < at]
            later = [x for x in versions[X] if recs[x]["at"] >= at]
            last = before[-1]
            schema = recs[X]["schema"]
            nxt = recs[later[0]] if later else None
            if schema == "pr-head@1":
                kind = "pull request"
            elif how == "direction":
                kind = "direction"
            elif recs[last]["actor"] == recs[v]["actor"]:
                kind = "own"
            elif not deep and "ground" not in {h for i, h in names[last].items() if i in lineage and at_of(i) == at_of(v)}:
                kind = "dropped"
            elif nxt is None:
                kind = "late"
            elif c in nxt["refs"] or c[:8] in json.dumps(nxt["body"]):
                kind = "knew"
            else:
                kind = "in time"
            out.append({"kind": kind, "challenge": c, "by": recs[c]["actor"], "target": v, "target_schema": recs[v]["schema"],
                        "lineage": X, "schema": schema, "author": recs[last]["actor"], "version": last,
                        "next": later[0] if later else None, "hours": round((nxt["at"] - at) / 3600, 1) if nxt else None})
    return out


def main(roots):
    out = {}
    for root in roots:
        direct = pairs(root)
        n = Counter(p["kind"] for p in direct)
        base = n["late"] + n["knew"] + n["in time"]
        hit = [p for p in direct if p["kind"] == "in time"]
        out[Path(root).resolve().name] = {
            "pairs": len(direct), "challenges": len({p["challenge"] for p in direct}), "kinds": dict(sorted(n.items())),
            "in_time": len(hit), "authors": sorted({p["author"] for p in hit}), "share": round(len(hit) / base, 3) if base else None,
            "build": len(hit) >= 10 and len({p["author"] for p in hit}) >= 2 and len(hit) >= 0.3 * base,
            "by_version": dict(sorted(Counter(p["kind"] for p in pairs(root, by_version=True)).items())),
            "any_depth": dict(sorted(Counter(p["kind"] for p in pairs(root, deep=True)).items())), "rows": hit}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:] or ["."])
