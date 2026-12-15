"""Offline OpenTimestamps v1 `.ots` Merkle-proof parser and verifier (stdlib + shapes only).

Separated from `warrant.public_anchor` so `warrant.verify` and the standalone `warrant_verify.py` bundle stay free
of store/CLI/repository imports."""
import hashlib

from . import shapes as S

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


def upgrade_ots(digest_hex: str, ots_bytes: bytes, timestamp: bytes) -> bytes:
    """`ots_bytes` with what its last calendar answers for its pending commitment (`GET /timestamp/<commitment>`, once
    the calendar's own transaction is in a block) grafted beside that pending attestation; nothing of it is dropped.
    Refused unless the answer leads the commitment to a Bitcoin attestation the proof had not."""
    had = verify_ots_proof(digest_hex, ots_bytes)
    uri = had["pending"][-1]["calendar"].encode("utf-8") if had["pending"] else b""
    last = bytes([OP_ATTEST]) + TAG_PENDING + encode_varbytes(encode_varbytes(uri))
    if not had["pending"] or not bytes(ots_bytes).endswith(last):
        raise ProofError("the proof does not end in a pending attestation: nothing to upgrade")
    out = bytes(ots_bytes[:-len(last)]) + bytes([OP_FORK]) + last + bytes(timestamp)
    if len(verify_ots_proof(digest_hex, out)["bitcoin"]) <= len(had["bitcoin"]):
        raise ProofError("the calendar's answer holds no Bitcoin attestation")
    return out


def build_ots_file(digest_hex: str, calendar_response: bytes) -> bytes:
    """Wrap raw OpenTimestamps calendar `/digest` body into a complete v1 `.ots` file and verify it."""
    if not S.hex64(digest_hex):
        raise ProofError("digest_hex must be 64 lowercase hex characters")
    ots = OTS_MAGIC + encode_varint(OTS_VERSION) + bytes([OP_SHA256]) + bytes.fromhex(digest_hex) + bytes(calendar_response)
    verify_ots_proof(digest_hex, ots)
    return ots
