#!/usr/bin/env python3
"""Review finding F3: Store.append must refuse any record whose line Snapshot would reject."""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from warrant import keys as K  # noqa: E402
from warrant import records as R  # noqa: E402
from warrant.store import Refused, Store  # noqa: E402


def main():
    key = K.Key.from_seed_hex("01" * 32)
    trust = {"warrant": "trust/3", "keys": {"alice": [key.public]}}
    nested = {}
    for _ in range(253):
        nested = {"a": nested}
    rec = R.record(
        "attest", "alice", 10,
        {"target": "00" * 32, "x": nested, "pad": [{} for _ in range(800)]},
        refs=["00" * 32],
    )
    with tempfile.TemporaryDirectory() as d:
        st = Store(d).init()
        try:
            rid = st.append(rec, key, trust)
        except (Refused, R.Invalid, ValueError):
            snap = st.snapshot()
            ok = st.lines() == [] and not snap.rejected and snap.canonical
            detail = f"refused cleanly, lines={len(st.lines())}, rejected={snap.rejected}"
        else:
            snap = st.snapshot()
            ok = not snap.rejected and snap.canonical and rid in snap.lines
            detail = f"appended {rid[:12]}, canonical={snap.canonical}, rejected={snap.rejected}"

    if ok:
        print(f"ok F3 writer and reader agree on nested record ({detail})")
        return 0
    print(f"FAIL F3 writer wrote a line its reader rejects ({detail})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
