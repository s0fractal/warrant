"""External public-log anchoring (`public-anchor@1`, obligation 044f79ca item 4): OpenTimestamps v1 offline verifier.

Commits a store's `records` Merkle root to an independent append-only public log (OpenTimestamps calendars / Bitcoin)
so external witnesses and readers do not rely on GitHub account custody alone. This module parses and verifies
OpenTimestamps v1 `.ots` proofs completely offline with stdlib hashlib only (zero network imports in `warrant/`)."""
import argparse
import hashlib
import os
import sys

from . import graph as G
from . import merkle as M
from . import records as R
from . import shapes as S
from .repo import Failed, Repo, dump, env_root, load_key, main
from .snapshot import at_commit
from .store import read_inside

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

OTS_MAGIC = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94"
OTS_VERSION = 1
OP_ATTEST = 0x00
OP_SHA256 = 0x08
OP_APPEND = 0xF0
OP_PREPEND = 0xF1
OP_FORK = 0xFF
TAG_PENDING = bytes.fromhex("83dfe30d2ef90c8e")
TAG_BITCOIN = bytes.fromhex("0588960d73d71901")

MAX_PROOF_BYTES = 65536
MAX_OPS = 256
MAX_DEPTH = 64
MAX_ARG_BYTES = 4096


class ProofError(ValueError):
    """Malformed or mismatched OpenTimestamps v1 proof."""


class _Reader:
    """Bounded cursor over `.ots` bytes."""

    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def remaining(self) -> int:
        return len(self.data) - self.pos

    def read_exact(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.data):
            raise ProofError("unexpected end of proof")
        chunk = self.data[self.pos:self.pos + n]
        self.pos += n
        return chunk

    def read_byte(self) -> int:
        return self.read_exact(1)[0]

    def read_varint(self) -> int:
        val, shift = 0, 0
        for _ in range(10):
            b = self.read_byte()
            val |= (b & 0x7F) << shift
            if not (b & 0x80):
                return val
            shift += 7
        raise ProofError("varint overflow")

    def read_varbytes(self, limit: int = MAX_ARG_BYTES) -> bytes:
        n = self.read_varint()
        if n > limit:
            raise ProofError(f"varbytes length {n} exceeds limit {limit}")
        return self.read_exact(n)


def encode_varint(n: int) -> bytes:
    """Encode a non-negative integer as an OpenTimestamps unsigned LEB128 varint."""
    if n < 0:
        raise ValueError("varint requires non-negative int")
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def encode_varbytes(data: bytes) -> bytes:
    return encode_varint(len(data)) + data


def _parse_attestation(cur: _Reader, commitment: bytes, out: dict) -> None:
    tag = cur.read_exact(8)
    payload = cur.read_varbytes(MAX_ARG_BYTES)
    sub = _Reader(payload)
    if tag == TAG_PENDING:
        uri_bytes = sub.read_varbytes(1024)
        if sub.remaining() != 0:
            raise ProofError("trailing bytes in pending attestation")
        try:
            uri = uri_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raise ProofError("pending attestation URI is not UTF-8") from None
        out["pending"].append({"calendar": uri, "commitment": commitment.hex()})
        return
    if tag == TAG_BITCOIN:
        height = sub.read_varint()
        if sub.remaining() != 0:
            raise ProofError("trailing bytes in bitcoin attestation")
        out["bitcoin"].append({"height": height, "merkle_root": commitment.hex()})
        return
    out["unknown"].append({"tag": tag.hex(), "commitment": commitment.hex()})


def _step_op(op: int, msg: bytes, cur: _Reader) -> bytes:
    if op == OP_SHA256:
        return hashlib.sha256(msg).digest()
    if op == OP_APPEND:
        nxt = msg + cur.read_varbytes(MAX_ARG_BYTES)
    elif op == OP_PREPEND:
        nxt = cur.read_varbytes(MAX_ARG_BYTES) + msg
    else:
        raise ProofError(f"unsupported ots op 0x{op:02x}")
    if len(nxt) > MAX_ARG_BYTES:
        raise ProofError("intermediate message exceeds MAX_ARG_BYTES")
    return nxt


def _walk_timestamp(cur: _Reader, msg: bytes, out: dict, ops: list[int], depth: int) -> None:
    if depth > MAX_DEPTH:
        raise ProofError("proof nesting exceeds MAX_DEPTH")
    cur_msg = msg
    while True:
        ops[0] += 1
        if ops[0] > MAX_OPS:
            raise ProofError("proof op count exceeds MAX_OPS")
        tag = cur.read_byte()
        if tag == OP_FORK:
            _walk_timestamp(cur, cur_msg, out, ops, depth + 1)
            continue
        if tag == OP_ATTEST:
            _parse_attestation(cur, cur_msg, out)
            return
        cur_msg = _step_op(tag, cur_msg, cur)


def verify_ots_proof(expected_digest_hex: str, ots_bytes: bytes) -> dict:
    """Verify an OpenTimestamps v1 `.ots` proof offline against SHA-256 hex digest `expected_digest_hex`.

    Returns `{ok, digest, pending, bitcoin, unknown, does_not_establish}` or raises `ProofError`."""
    if not S.hex64(expected_digest_hex):
        raise ProofError("expected_digest_hex must be 64 lowercase hex characters")
    if not isinstance(ots_bytes, (bytes, bytearray)) or len(ots_bytes) > MAX_PROOF_BYTES:
        raise ProofError(f"proof must be bytes of at most {MAX_PROOF_BYTES} bytes")
    data = bytes(ots_bytes)
    if not data.startswith(OTS_MAGIC):
        raise ProofError("missing OpenTimestamps v1 magic header")
    cur = _Reader(data[len(OTS_MAGIC):])
    if cur.read_varint() != OTS_VERSION:
        raise ProofError("unsupported OpenTimestamps version")
    if cur.read_byte() != OP_SHA256:
        raise ProofError("only SHA-256 initial digest is supported")
    initial = cur.read_exact(32)
    if initial != bytes.fromhex(expected_digest_hex):
        raise ProofError("proof initial digest does not match expected root")
    out = {"pending": [], "bitcoin": [], "unknown": []}
    _walk_timestamp(cur, initial, out, [0], 0)
    if cur.remaining() != 0:
        raise ProofError(f"{cur.remaining()} trailing byte(s) after proof")
    if not out["pending"] and not out["bitcoin"]:
        raise ProofError("proof contains no recognized pending or bitcoin attestation")
    return {
        "ok": True,
        "digest": expected_digest_hex,
        **out,
        "does_not_establish": (
            "A pending calendar commitment only proves calendar receipt of this digest; even a Bitcoin attestation "
            "requires an external Bitcoin block-header check for independent finality."
        ),
    }


def build_ots_file(digest_hex: str, calendar_response: bytes) -> bytes:
    """Wrap raw OpenTimestamps calendar `/digest` body into a complete v1 `.ots` file and verify it."""
    if not S.hex64(digest_hex):
        raise ProofError("digest_hex must be 64 lowercase hex characters")
    ots = OTS_MAGIC + encode_varint(OTS_VERSION) + bytes([OP_SHA256]) + bytes.fromhex(digest_hex) + bytes(calendar_response)
    verify_ots_proof(digest_hex, ots)
    return ots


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
