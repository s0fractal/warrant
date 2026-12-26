"""An act at a step far beyond the trajectory's own step_count must not count as verified mass."""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from warrant import witness as W  # noqa: E402
from warrant.store import Snapshot  # noqa: E402


def run(steps, idx):
    raw = W.canonical_json_bytes({
        "schema": "vars1-trajectory-mass@1", "label": "x", "trajectory_safe": True,
        "step_count": steps, "horizon": 100, "verified_mass": 10, "total_weight": 10,
        "verified_acts": [{"act_id": "a1", "step_idx": idx, "weight": 10}],
        "refuted_ids": [], "non_counting_acts": []})
    dig = hashlib.sha256(raw).hexdigest()
    spec = {"verifier": "vars1-trajectory-mass@1", "params": {"min_mass": 10}}
    return W.verify_witness(spec, dig, Snapshot([], {dig: raw}), {}, 20)


control = run(2, 1)
bad = [run(2, 90), run(0, 50)]
good = control[0] is True and all(r[0] is False for r in bad)
print("ok F5" if good else "FAIL F5", control, bad)
sys.exit(0 if good else 1)
