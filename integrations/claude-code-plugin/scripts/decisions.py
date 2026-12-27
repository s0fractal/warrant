#!/usr/bin/env python3
"""What the witness recorded: refusals, asked-then-executed calls, open asks.

Reads the month stores written by witness.py, and asks the Warrant 3 command to
verify them, so the listing never shows a record the verifier would not stand
behind without saying so.

USAGE
    python3 decisions.py [--hours N] [--json]
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from witness import ASKED, DENIED, UNASKED, cli, home, read_store, run, stores  # noqa: E402


SAID = {DENIED: "denied", UNASKED: "executed, no prompt", ASKED: "asked, then executed"}


def gaps(store):
    """How many records name one before them that the file lacks: one taken out, but for the last, which nothing names."""
    ids, before = set(), set()
    for raw in (store / "records.jsonl").read_bytes().split(b"\n"):
        try:
            r = json.loads(raw)["record"]
            before.add(r["prev"])
            ids.add(hashlib.sha256(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest())
        except (ValueError, KeyError, TypeError):
            continue
    return len(before - ids - {None})


def verify(h, since, argv):
    if argv is None:
        return {"status": "UNRUN", "detail": "no `warrant` command (pipx install --pip-args=--pre warrant-graph)"}
    found = stores(h, since)
    if not found:
        # Reported apart from ERRORS, so a fresh install does not read as a
        # damaged store. A missing command is reported first, above: without
        # it nothing will ever be filed.
        return {"status": "EMPTY", "detail": "nothing has been witnessed in this time"}
    out = {"status": "OK", "records": 0, "rejected": 0, "missing": 0}
    for store in found:
        try:
            rep = json.loads(run(h, argv, "status", "--store", store, "--trust", h / "trust.json", "--profile", h / "profile.json", "--json"))
            out["records"] += rep["records"]
            out["rejected"] += rep["rejected"]
            wrong = rep["problems"]
        except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as e:
            return {"status": "UNRUN", "detail": f"{store.name}: {e}"[:300]}
        out["missing"] += gaps(store)
        if wrong or out["rejected"] or out["missing"]:
            out["status"] = "ERRORS"
    return out


def decision_rows(h, since):
    rows = [{"record": i, "ts": r["at"], "outcome": SAID.get(r["body"]["state"], r["body"]["state"]), "tool": r["body"]["tool"],
             "tool_use_id": r["body"].get("tool_use_id"), "input": r["body"]["input"][:160], "reason": r["body"]["reason"]}
            for store in stores(h, since) for i, r in read_store(store) if r["at"] >= since]
    return sorted(rows, key=lambda r: r["ts"], reverse=True)


def open_asks(pending, since):
    out = []
    for p in pending.glob("*.json"):
        try:
            n = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if n.get("asked_at", 0) >= since:
            out.append({"asked_at": n.get("asked_at"), "tool": n.get("tool_name"),
                        "input": n.get("summary"),
                        "outcome": "asked, no execution observed (denied by hand, "
                                   "interrupted or still open)"})
    return sorted(out, key=lambda r: r["asked_at"] or 0, reverse=True)


def report(hours):
    h = home()
    since = time.time() - hours * 3600
    return {"store": str(h / "v3"), "hours": hours, "verify": verify(h, since, cli()),
            "earlier": str(h / "store") if (h / "store" / "records").is_dir() else None,
            "decisions": decision_rows(h, since), "open_asks": open_asks(h / "pending", since)}


def fmt_ts(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "?"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--hours", type=float, default=24.0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rep = report(a.hours)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return
    v = rep["verify"]
    print(f"store: {rep['store']}")
    if v["status"] == "UNRUN":
        print(f"verify: NOT RUN -- {v['detail']}")
    elif v["status"] == "EMPTY":
        print(f"verify: nothing to verify -- {v['detail']}")
    else:
        print(f"verify: {v['records']} records, {v['rejected']} rejected, {v['missing']} missing from the chain")
    if rep["earlier"]:
        print(f"earlier: {rep['earlier']} holds records of the retired 0.x format, not read here (README, Earlier records)")
    print(f"\nlast {a.hours:g} h: {len(rep['decisions'])} witnessed decisions, "
          f"{len(rep['open_asks'])} open asks")
    for r in rep["decisions"]:
        print(f"  {fmt_ts(r['ts'])}  {r['outcome']:<22} {r['tool']}  {r['input']}")
        print(f"      {r['reason']}")
        print(f"      record {r['record'][:16]}  tool_use_id {r['tool_use_id']}")
    for r in rep["open_asks"]:
        print(f"  {fmt_ts(r['asked_at'])}  {r['outcome']}")
        print(f"      {r['tool']}  {r['input']}")


if __name__ == "__main__":
    main()
