#!/usr/bin/env python3
"""Regression test for jcs.canon recursion-depth regression (F1)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from warrant import jcs as C      # noqa: E402
from warrant import keys as K     # noqa: E402
from warrant import records as R  # noqa: E402
from warrant import store as ST   # noqa: E402


def at_depth(n, fn):
    if n <= 0:
        return fn()
    return at_depth(n - 1, fn)


def nest(depth, leaf=0):
    v = leaf
    for _ in range(depth):
        v = [v]
    return v


def main():
    v_ok = nest(C.MAX_DEPTH, 0)
    raw_ok = b"[" * C.MAX_DEPTH + b"0" + b"]" * C.MAX_DEPTH
    v_deep = nest(C.MAX_DEPTH + 1, 0)

    k = K.Key.from_seed_hex("11" * 32)
    rec = R.record("attest", "alice", 10, {"target": "a" * 64, "data": nest(C.MAX_DEPTH - 10, 0)}, refs=["a" * 64])
    rid, line = R.line(rec, k)

    # Leave ~450 frames of Python call stack available under the interpreter's recursion limit.
    # Iterative jcs.canon uses O(1) frames; a recursive check that uses 2 frames per level exceeds 450 at MAX_DEPTH.
    call_depth = max(0, sys.getrecursionlimit() - 450)
    errors = []

    try:
        got = at_depth(call_depth, lambda: C.canon(v_ok))
        if got != raw_ok:
            errors.append("canon(MAX_DEPTH) returned wrong bytes")
    except Exception as e:
        errors.append(f"canon(MAX_DEPTH) raised {type(e).__name__}: {e}")

    try:
        at_depth(call_depth, lambda: C.canon(v_deep))
        errors.append("canon(MAX_DEPTH + 1) did not raise NotCanonical")
    except C.NotCanonical:
        pass
    except Exception as e:
        errors.append(f"canon(MAX_DEPTH + 1) raised {type(e).__name__}: {e}")

    try:
        got = at_depth(call_depth, lambda: C.loads(raw_ok))
        if got != v_ok:
            errors.append("loads(MAX_DEPTH) returned wrong value")
    except Exception as e:
        errors.append(f"loads(MAX_DEPTH) raised {type(e).__name__}: {e}")

    try:
        snap = at_depth(call_depth, lambda: ST.Snapshot([line], {}))
        if rid not in snap.lines or snap.rejected:
            errors.append(f"Snapshot rejected valid nested record: {snap.rejected}")
    except Exception as e:
        errors.append(f"Snapshot raised {type(e).__name__}: {e}")

    if errors:
        print(f"FAIL F1 {'; '.join(errors)}")
        return 1
    print("ok F1 jcs.canon, jcs.loads, and Snapshot remain bounded by MAX_DEPTH rather than the interpreter stack")
    return 0


if __name__ == "__main__":
    sys.exit(main())
