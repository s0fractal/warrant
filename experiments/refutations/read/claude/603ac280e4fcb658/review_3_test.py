"""A malformed `require_empty_relations` must fail closed, as every other malformed parameter does."""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from warrant import witness as W  # noqa: E402
from warrant.store import Snapshot  # noqa: E402


def run(value):
    raw = W.canonical_json_bytes({
        "schema": "vars1-identity-lineage@1", "node_id": "a1", "entity_root": "a0",
        "birth_kind": "step", "atp": 40, "invariants": [], "relations": [["str", "owned"]],
        "provenance_chain": ["a0", "a1"], "entity_lineage": ["a0", "a1"]})
    dig = hashlib.sha256(raw).hexdigest()
    spec = {"verifier": "vars1-identity-lineage@1", "params": {"require_empty_relations": value}}
    return W.verify_witness(spec, dig, Snapshot([], {dig: raw}), {}, 20)


control = run(True)
bad = [run("true"), run(1)]
good = control[0] is False and all(r[0] is False for r in bad)
print("ok F3" if good else "FAIL F3", control, bad)
sys.exit(0 if good else 1)
