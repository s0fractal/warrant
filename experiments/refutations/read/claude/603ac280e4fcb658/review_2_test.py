"""An act whose own origin is `forked` or `retold` must not count as verified mass."""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from warrant import witness as W  # noqa: E402
from warrant.store import Snapshot  # noqa: E402


def run(extra):
    act = {"act_id": "a1", "step_idx": 0, "weight": 10, **extra}
    raw = W.canonical_json_bytes({
        "schema": "vars1-trajectory-mass@1", "label": "x", "trajectory_safe": True,
        "step_count": 2, "horizon": 5, "verified_mass": 10, "total_weight": 10,
        "verified_acts": [act], "refuted_ids": [], "non_counting_acts": []})
    dig = hashlib.sha256(raw).hexdigest()
    spec = {"verifier": "vars1-trajectory-mass@1", "params": {"min_mass": 10}}
    return W.verify_witness(spec, dig, Snapshot([], {dig: raw}), {}, 20)


control = run({})
bad = [run({"origin": "forked"}), run({"origin": "retold"})]
good = control[0] is True and all(r[0] is False for r in bad)
print("ok F2" if good else "FAIL F2", control, bad)
sys.exit(0 if good else 1)
