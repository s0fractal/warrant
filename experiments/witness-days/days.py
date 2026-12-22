"""A witness that signs a real repository's store as it was at the end of each day, in a temporary clone with scratch
keys (README.md here). The repository, a checkout beside this one, is only read.

    PYTHONPATH=. python experiments/witness-days/days.py minds 2        # one of STORES, every 2nd day"""
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from warrant import engine as E
from warrant import keys as K
from warrant import records as R
from warrant import repo as RP
from warrant import snapshot as SN
from warrant import verify as V
from warrant.store import Snapshot

PROJECTS = Path.home() / "Projects"
# name: (branch, the first day). warrant's checkers' records moved to a store of their own on 2026-11-18.
STORES = {"minds": ("origin/main", ""), "myc": ("origin/main", ""), "interdict-mesh": ("origin/main", ""),
          "warrant": ("origin/master", "2026-11-18")}
LINES = ".warrant/records.jsonl"
W, X = K.Key.from_seed_hex("a1" * 32), K.Key.from_seed_hex("b2" * 32)


def git(root, *a):
    return subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True).stdout


def days_of(src, branch, since, every):
    """[(day, the last commit of that day that changed the store)], every nth and the last."""
    last = {}
    for ln in git(src, "log", "--first-parent", "--format=%H %cs", branch, "--", LINES).decode().splitlines():
        commit, day = ln.split()
        last.setdefault(day, commit)
    days = [(d, last[d]) for d in sorted(last) if d >= since]
    return days[::every] + ([days[-1]] if (len(days) - 1) % every else [])


def sign_days(src, root, branch, days):
    """The clone's repository, and [(day, snapshot)] the witness `w` filed there."""
    dot = root / ".warrant"
    git(root, "checkout", "-q", "--orphan", "days")
    dot.mkdir(exist_ok=True)
    cfg = json.loads(git(src, "show", f"{branch}:.warrant/v3.json"))
    cfg["trust"]["keys"].update(w=[W.public], x=[X.public])
    cfg["profile"]["roles"]["schema/author"] = [*cfg["profile"]["roles"].get("schema/author", []), "w", "x"]
    cfg["profile"]["roles"]["witness"] = ["w"]
    (dot / "v3.json").write_text(json.dumps(cfg))
    for name in git(src, "ls-tree", "--name-only", branch, ".warrant/blobs/").decode().split():
        (dot / "blobs").mkdir(exist_ok=True)
        (root / name).write_bytes(git(src, "show", f"{branch}:{name}"))
    store, rp, chain, mine = root / LINES, RP.Repo(root), [], set()
    for day, commit in days:
        store.write_bytes(b"".join(sorted(set(git(src, "show", f"{commit}:{LINES}").splitlines(True)) | mine)))
        if not chain:
            s = rp.file("w", W, [R.record("schema", "w", 0, SN.SCHEMA)])[0]
            rp.file("x", X, [R.record("attest", "x", 0, {"target": s, "verdict": "accept"}, None, refs=[s])])
        git(root, "add", "-A", ".warrant")
        git(root, "commit", "-qm", day)
        try:
            chain.append((day, SN.witness(rp, "w", W)))
        except RP.Failed as e:
            print(day, "REFUSED", e.code, str(e)[:200])
            break
        mine = {ln for ln in store.read_bytes().splitlines(True) if json.loads(ln)["record"]["actor"] in ("w", "x")}
    git(root, "commit", "-qam", "the last snapshot")
    return rp, chain


def ask(rp, chain):
    rep, snap = rp.report(), rp.store.snapshot()
    trust, profile, _ = rp.config()
    (_, first), (_, mid), (_, last) = chain[0], chain[len(chain) // 2], chain[-1]
    root_of = {v: L for L, lin in rep["lineages"].items() for v in lin["versions"]}
    against = {}
    for i, r in sorted(rep["_recs"].items()):
        L = root_of.get(r["body"]["target"]) if r["kind"] == "challenge" else None
        if L and i in snap.lines:
            against.setdefault(L, i)
    # ids are hashes: the first of them, sorted, are a sample nobody chose
    challenged = sorted(against)[:6]
    picks = sorted(L for L in rep["lineages"] if L in snap.lines and rep["lineages"][L]["schema"] != SN.NAME)[:12] + challenged
    lineages = [lin for lin in rep["lineages"].values() if lin["schema"] == SN.NAME]
    print("snapshots", len(chain), "| lineages", len(lineages), "| forks", sum(len(lin["forks"]) for lin in lineages))
    print("snapshot check, not held:", [d for d, s in chain[::max(1, len(chain) // 8)] if SN.check_snapshot(rp, s)])
    held = {L: V.absence(SN.prove(rp, last, [L]), snap, rep, [L], trust, profile, extends=first) for L in picks}
    print("a whole package,", len(held), "roots, not held:", [(L[:12], a["why"]) for L, a in held.items() if not a["holds"]])
    print("an older snapshot:", V.absence(SN.prove(rp, mid, picks[:1]), snap, rep, picks[:1], trust, profile, extends=last)["why"])
    silent = []
    for L in challenged:
        cut = Snapshot([ln for ln in snap.raw if R.rid(json.loads(ln)["record"]) != against[L]], snap.blobs)
        a = V.absence(SN.prove(rp, last, [L]), cut, E.View(cut, trust, profile).report(), [L], trust, profile)
        silent += [L[:12]] if against[L] not in a["missing"] else []
    print("a challenge left out,", len(challenged), "tried, not named:", silent)


def main(name, every):
    branch, since = STORES[name]
    src, start, tmp = PROJECTS / name, time.time(), Path(tempfile.mkdtemp(prefix="witness-days-"))
    try:
        git(tmp, "clone", "-q", "--shared", "--no-checkout", str(src), "clone")
        rp, chain = sign_days(src, tmp / "clone", branch, days_of(src, branch, since, every))
        ask(rp, chain)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(name, f"{time.time() - start:.0f} s")


if __name__ == "__main__":
    main(next(n for n in STORES if n == sys.argv[1]), max(1, int(sys.argv[2])))
