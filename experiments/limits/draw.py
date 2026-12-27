"""The objections PLAN.md reads, drawn from the store at one commit, and the count of the readings.

  draw.py list          the sample, one id a line, in the order it is read
  draw.py text ID       one objection, with what it was made against
  draw.py count FILE    how many of each class in FILE (jsonl: {"id", "class", "limit", "why"}), with the 95 % interval (Wilson)
"""
import collections
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

from warrant import records as R

COMMIT, SIZE = "2149dc9f02dbdaee47aec1a30a450925ebb4cd8a", 160          # PLAN.md: the first 80, and the next 80 once, when the interval holds 0.10
CLASSES = ("LIMIT", "DEFECT", "UNSHOWN", "OTHER")


def store():
    root = Path(__file__).resolve().parents[2]
    raw = subprocess.run(["git", "-C", str(root), "show", f"{COMMIT}:.warrant/records.jsonl"], capture_output=True, check=True).stdout
    return {R.rid(r): r for r in (json.loads(x)["record"] for x in raw.splitlines() if x.strip())}


def sample(recs):
    of = [i for i, r in recs.items() if r["kind"] == "challenge"]
    return sorted(of, key=lambda i: hashlib.sha256(b"limits/1 " + i.encode()).digest())[:SIZE], len(of)


def wilson(k, n, z=1.96):
    p, d = k / n, 1 + z * z / n
    m, h = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(m - h, 3), round(m + h, 3)


def main(argv):
    recs = store()
    ids, total = sample(recs)
    if argv == ["list"]:
        print("\n".join(ids))
    elif argv[:1] == ["text"] and len(argv) == 2:
        r = recs[argv[1]]
        t = recs[r["body"]["target"]]
        print(json.dumps({"id": argv[1], "actor": r["actor"], "against": {"schema": t["schema"], "actor": t["actor"], **t["body"]}, "objection": r["body"]}, indent=1, ensure_ascii=False))
    elif argv[:1] == ["count"] and len(argv) == 2:
        rows = [json.loads(x) for x in Path(argv[1]).read_text().splitlines() if x.strip()]
        if [x["id"] for x in rows] != ids[:len(rows)] or any(x["class"] not in CLASSES for x in rows):
            sys.exit("REFUSED: the readings are not the sample in its order, or name a class there is not")
        n = collections.Counter(x["class"] for x in rows)
        print(f"{len(rows)} read of {total}")
        for c in CLASSES:
            print(f"{c:8} {n[c]:3}  {n[c] / len(rows):.3f}  {wilson(n[c], len(rows))}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
