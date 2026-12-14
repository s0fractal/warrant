"""External public-log anchoring (`public-anchor@1`, obligation 044f79ca item 4): OpenTimestamps v1 offline verifier.

Commits a store's `records` Merkle root to an independent append-only public log (OpenTimestamps calendars / Bitcoin)
so external witnesses and readers do not rely on GitHub account custody alone. This module parses and verifies
OpenTimestamps v1 `.ots` proofs completely offline with stdlib hashlib only (zero network imports in `warrant/`)."""
import argparse
import os
import sys

from . import graph as G
from . import merkle as M
from . import ots as _ots
from . import records as R
from . import shapes as S
from .ots import (
    MAX_ARG_BYTES as MAX_ARG_BYTES,
    MAX_DEPTH as MAX_DEPTH,
    MAX_OPS as MAX_OPS,
    MAX_PROOF_BYTES as MAX_PROOF_BYTES,
    OP_APPEND as OP_APPEND,
    OP_ATTEST as OP_ATTEST,
    OP_FORK as OP_FORK,
    OP_PREPEND as OP_PREPEND,
    OP_SHA256 as OP_SHA256,
    OTS_MAGIC as OTS_MAGIC,
    OTS_VERSION as OTS_VERSION,
    ProofError as ProofError,
    TAG_BITCOIN as TAG_BITCOIN,
    TAG_PENDING as TAG_PENDING,
    build_ots_file as build_ots_file,
    encode_varbytes as encode_varbytes,
    encode_varint as encode_varint,
    verify_ots_proof as verify_ots_proof,
)

__all__ = [
    "MAX_ARG_BYTES",
    "MAX_DEPTH",
    "MAX_OPS",
    "MAX_PROOF_BYTES",
    "OP_APPEND",
    "OP_ATTEST",
    "OP_FORK",
    "OP_PREPEND",
    "OP_SHA256",
    "OTS_MAGIC",
    "OTS_VERSION",
    "ProofError",
    "TAG_BITCOIN",
    "TAG_PENDING",
    "build_ots_file",
    "encode_varbytes",
    "encode_varint",
    "verify_ots_proof",
    "NAME",
    "SCHEMA",
    "record_anchor",
    "check",
    "run",
]
from .repo import Failed, Repo, dump, env_root, load_key, main
from .snapshot import at_commit
from .store import read_inside

_Reader = _ots._Reader
_parse_attestation = _ots._parse_attestation
_step_op = _ots._step_op
_walk_timestamp = _ots._walk_timestamp

NAME = "public-anchor@1"
SCHEMA = {
    "name": NAME,
    "fields": {
        "state": "str",
        "store": "ref",
        "records": "str",
        "size": "int",
        "digest": "str",
        "log": "str",
        "proof": "ref",
        "calendar": "str?",
        "bitcoin_height": "int?",
    },
    "states": {"anchored": None},
    "closed": [],
    "successors": {},
}


def _lineages(rep):
    return {L: lin for L, lin in sorted(rep["lineages"].items()) if lin["schema"] == NAME}


def record_anchor(repo, actor, key, ots_bytes, *, commit=None, log="opentimestamps"):
    """Verify `ots_bytes` against the repository's `records` root, store the proof blob, and file `public-anchor@1`."""
    snap = at_commit(repo.root, commit) if commit else repo.store.snapshot()
    rep = repo.report()
    ident = G.identity(rep, repo.store.snapshot())["identity"]
    if not ident:
        raise Failed("ANCHOR_IDENTITY", "repository has no self-signed rules@1 identity")
    r = M.roots(snap)
    try:
        verified = verify_ots_proof(r["records"], ots_bytes)
    except ProofError as e:
        raise Failed("PUBLIC_ANCHOR_INVALID", str(e)) from None
    proof_id = repo.store.put_blob(bytes(ots_bytes))
    cal = verified["pending"][0]["calendar"] if verified["pending"] else None
    height = verified["bitcoin"][0]["height"] if verified["bitcoin"] else None
    body = {
        "state": "anchored",
        "store": ident,
        "records": r["records"],
        "size": r["size"]["records"],
        "digest": snap.digest,
        "log": log,
        "proof": proof_id,
        "calendar": cal,
        "bitcoin_height": height,
    }
    return repo.file(actor, key, [R.record("entity", actor, 0, body, NAME, refs=[ident, proof_id])])[0]


def check(repo):
    """Verify every `public-anchor@1` record in `repo` offline against its proof blob and the current records root."""
    snap = repo.store.snapshot()
    rep = repo.report()
    current = M.roots(snap)["records"]
    rows = []
    for L, lin in _lineages(rep).items():
        leaf = lin["leaf"]
        rec = rep["_recs"][leaf]
        body = rec["body"]
        blob = snap.blob(body["proof"]) if S.hex64(body.get("proof")) else None
        problem = None
        verified = None
        if blob is None:
            problem = "proof blob missing"
        else:
            try:
                verified = verify_ots_proof(body["records"], blob)
            except ProofError as e:
                problem = str(e)
        rows.append({
            "lineage": L,
            "actor": rec["actor"],
            "records": body.get("records"),
            "matches_current": body.get("records") == current,
            "log": body.get("log"),
            "calendar": body.get("calendar"),
            "bitcoin_height": body.get("bitcoin_height"),
            "verified": verified,
            "problem": problem,
        })
    holds = bool(rows) and all(r["problem"] is None for r in rows)
    return {
        "repository": repo.config()[2],
        "current_records": current,
        "anchors": rows,
        "holds": holds,
        "does_not_establish": (
            "Offline `.ots` verification confirms the Merkle path from the anchored `records` root to its "
            "calendar or Bitcoin commitment; pending commitments still depend on calendar honesty until upgraded "
            "and checked against independent Bitcoin headers."
        ),
    }


def run(argv=None):
    root, argv = env_root(list(sys.argv[1:] if argv is None else argv))
    ap = argparse.ArgumentParser(prog="warrant public-anchor")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_sch = sub.add_parser("schema")
    p_sch.add_argument("--actor", required=True)
    p_sch.add_argument("--key", required=True)
    p_rec = sub.add_parser("record")
    p_rec.add_argument("--ots", required=True, help="path to `.ots` proof file")
    p_rec.add_argument("--actor", required=True)
    p_rec.add_argument("--key", required=True)
    p_rec.add_argument("--commit")
    sub.add_parser("check").add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    repo = Repo(root)
    if a.cmd == "schema":
        dump({"schema": repo.file(a.actor, load_key(a.key, root), [R.record("schema", a.actor, 0, SCHEMA)])[0]})
        return 0
    if a.cmd == "record":
        ots_bytes = read_inside(a.ots, os.getcwd())
        dump({"public_anchor": record_anchor(repo, a.actor, load_key(a.key, root), ots_bytes, commit=a.commit)})
        return 0
    out = check(repo)
    dump(out)
    return 0 if out["holds"] else 1


if __name__ == "__main__":
    sys.exit(main(run))
