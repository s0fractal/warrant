"""A node is not its own ancestor: `require_ancestor` must not be met by the certificate's own node_id."""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from warrant import witness as W  # noqa: E402
from warrant.store import Snapshot  # noqa: E402


def run(kind, prov, ancestor):
    node = prov[-1]
    raw = W.canonical_json_bytes({
        "schema": "vars1-identity-lineage@1", "node_id": node, "entity_root": node,
        "birth_kind": kind, "atp": 40, "invariants": [], "relations": [],
        "provenance_chain": prov, "entity_lineage": [node]})
    dig = hashlib.sha256(raw).hexdigest()
    spec = {"verifier": "vars1-identity-lineage@1", "params": {"require_ancestor": ancestor}}
    return W.verify_witness(spec, dig, Snapshot([], {dig: raw}), {}, 20)


control = run("fork", ["a0", "b0"], "a0")
bad = [run("genesis", ["a0"], "a0"), run("fork", ["a0", "b0"], "b0")]
good = control[0] is True and all(r[0] is False for r in bad)
print("ok F4" if good else "FAIL F4", control, bad)
sys.exit(0 if good else 1)
