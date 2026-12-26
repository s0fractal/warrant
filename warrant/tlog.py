"""Proofs that a record was shown to a transparency log (SIG-3, goal G21; docs/TLOG.md): read offline, against the logs a receiver
names.

A store says nothing of what was taken out of it. A log run by somebody else does: it only grows, it signs its size and root, and
whoever keeps the log's answer can show later that a record had been there. The log is Rekor 2 (sigstore/rekor-tiles). It
takes no envelope and no plain Ed25519 signature, only a digest signed by some key (`hashedrekord` 0.0.2), so what it is given is the
SHA-256 of what a DSSE signature of the record signs: the pre-authentication encoding of the statement the record is (`record-v1`,
docs/INTOTO.md), which anyone computes from the record alone. Whose key signed the digest for the log says nothing here and is not read.

A file of proofs holds one JSON object to a line, {"entry", "line"}: the log's own answer as it gave it, and the stored line it is
about, whole, so that a record the store lost is still at hand. `read` says of each line which record it is and why its proof does not hold:

    LINE         the line is not {entry, line} with a signed Warrant line in it
    ENTRY        the entry is not one this reader knows (hashedrekord 0.0.2 over a SHA-256)
    DIGEST       the entry is of something else than this record
    LOG          its checkpoint names no log the receiver names, or none of that name with this key
    CHECKPOINT   the log's signature is not over this checkpoint, or the checkpoint does not read
    INCLUSION    the entry is not in the tree the checkpoint signs, at the index it claims

What a proof does not show: when (Rekor 2 gives no time: a time is an anchor's, docs/V3.md §16); that the log shows everybody the same tree
(its witnesses' cosignatures are not read here); that the record counts, or is true."""
import base64
import binascii
import hashlib
import json
import math
import re

from . import engine as E
from . import jcs as C
from . import keys as K
from . import merkle as M
from . import records as R
from . import shapes as S
from .store import Snapshot

LOGS = "logs/1"
KIND = ("hashedrekord", "0.0.2")
_NAME = re.compile(r"[^\s+\ud800-\udfff]{1,200}\Z")          # a signed note's key name: UTF-8, no space, no plus (C2SP signed-note)
_SIZE = re.compile(r"(0|[1-9][0-9]{0,15})\Z", re.ASCII)
_SIGNED = "\u2014 "                                          # what a signature's line of a note begins with


class Bad(ValueError):
    """Why a proof does not hold: `code` is one of the words above."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def need(ok, code, detail=""):
    if not ok:
        raise Bad(code, detail)


def logs_problem(doc):
    """Why `doc` is not a receiver's logs/1 {"warrant": "logs/1", "logs": {name: Ed25519 public key in hex}}, or None."""
    if not (isinstance(doc, dict) and set(doc) == {"warrant", "logs"} and doc["warrant"] == LOGS and isinstance(doc["logs"], dict)):
        return "not a logs/1 document {warrant, logs}"
    for name, key in doc["logs"].items():
        if not _NAME.match(name):
            return f"{name!r} is not the name of a log"
        if not S.hex64(key) or K.weak_public_key(bytes.fromhex(key)):
            return f"the key of {name} is not an Ed25519 public key"
    return None


def logs_of(raw):
    """{name: key} of the bytes of a receiver's logs/1 file; Bad where they are none."""
    doc = the_object(raw, "LOGS", "the file")
    need(logs_problem(doc) is None, "LOGS", logs_problem(doc))
    return doc["logs"]


def number(text):
    """The number `text` writes in decimal, or None: also for one past what an answer here can say (jcs.MAX_INT)."""
    return int(text) if isinstance(text, str) and _SIZE.match(text) and int(text) <= C.MAX_INT else None


def digest(r):
    """What is shown to a log for record `r`: the SHA-256 of what a DSSE signature of it signs."""
    return hashlib.sha256(message(r)).digest()


def message(r):
    return R.pae(R.PAYLOAD_TYPE, R.statement(r, R.rid(r)))


def _b64(text, code, what):
    try:
        raw = base64.b64decode(text, validate=True) if isinstance(text, str) else None
    except (binascii.Error, ValueError):
        raw = None
    need(raw is not None and base64.b64encode(raw).decode() == text, code, f"{what} is not base64")
    return raw


def the_object(raw, code, what):
    """The object in `raw`: no member of it named twice, two readers would take two values; no half of a surrogate pair, which has no
    bytes; and no number that JSON does not have."""
    def one(pairs):
        d = dict(pairs)
        need(len(d) == len(pairs), code, f"{what} names a member twice")
        return d

    def none(text):
        raise ValueError(text)

    def real(text):
        return none(text) if math.isinf(float(text)) else float(text)
    try:
        v = json.loads(raw.decode("utf-8"), object_pairs_hook=one, parse_constant=none, parse_float=real)
        if b"\\u" in raw:
            json.dumps(v, ensure_ascii=False).encode()
    except Bad:
        raise
    except (ValueError, RecursionError):
        v = None
    need(isinstance(v, dict), code, f"{what} is not a JSON object")
    return v


def _at(doc, *path):
    """The member at `path` of nested objects, None where there is none."""
    for name in path:
        doc = doc.get(name) if isinstance(doc, dict) else None
    return doc


def _checkpoint(note, logs):
    """(name, size, root in hex) of a checkpoint (C2SP tlog-checkpoint) that a log of `logs` signed. Lines of other signers, its witnesses
    among them, are passed over."""
    need(isinstance(note, str) and "\n\n" in note and note.endswith("\n"), "CHECKPOINT", "not a signed note")
    text, _, sigs = note.rpartition("\n\n")
    lines = text.split("\n")
    need(len(lines) >= 3 and number(lines[1]) is not None, "CHECKPOINT", "no name, size and root")
    name, root = lines[0], _b64(lines[2], "CHECKPOINT", "the root")
    need(len(root) == 32, "CHECKPOINT", "the root is not 32 bytes")
    need(name in logs, "LOG", f"{name[:80]!r} is no log the receiver names")
    public = bytes.fromhex(logs[name])
    hint = hashlib.sha256(name.encode() + b"\n\x01" + public).digest()[:4]
    mine = []
    for row in sigs[:-1].split("\n"):
        need(row.startswith(_SIGNED) and row.count(" ") == 2, "CHECKPOINT", "a signature line does not read")
        who, sig = row[len(_SIGNED):].split(" ")
        raw = _b64(sig, "CHECKPOINT", "a signature")
        if who == name and raw[:4] == hint:
            mine.append(raw[4:])
    need(mine, "LOG", f"no signature by the key the receiver has for {name}")
    need(any(K.verify(logs[name], s.hex(), text.encode() + b"\n") for s in mine), "CHECKPOINT", f"the signature is not {name}'s of this checkpoint")
    return name, number(lines[1]), root.hex()


def check(entry, wanted, logs):
    """{"log", "index", "size", "root"} of a log's answer `entry` about the digest `wanted` (32 bytes); Bad otherwise. Of the answer, only what is
    in the tree or signed is believed: the entry's own bytes and the checkpoint. The index is believed since the path leads from it."""
    body = _b64(_at(entry, "canonicalizedBody"), "ENTRY", "the entry's body")
    doc = the_object(body, "ENTRY", "the entry's body")
    data = _at(doc, "spec", "hashedRekordV002", "data")
    need((doc.get("kind"), doc.get("apiVersion")) == KIND and _at(data, "algorithm") == "SHA2_256", "ENTRY", "not a hashedrekord 0.0.2 over a SHA-256")
    need(_b64(_at(data, "digest"), "ENTRY", "the digest") == wanted, "DIGEST", "the entry is of something else")
    name, size, root = _checkpoint(_at(entry, "inclusionProof", "checkpoint", "envelope"), logs)
    index, path = _at(entry, "logIndex"), _at(entry, "inclusionProof", "hashes")
    index = number("0" if index is None else index)          # protobuf's JSON may leave a zero out
    need(index is not None, "INCLUSION", "the index does not read")
    need(path is None or isinstance(path, list), "INCLUSION", "the path does not read")
    audit = [_b64(h, "INCLUSION", "a hash of the path").hex() for h in path or []]
    need(M.included(root, size, index, body, audit), "INCLUSION", f"not entry {index} of the {size} the checkpoint signs")
    return {"log": name, "index": index, "size": size, "root": root}


def row(entry, raw):
    """A line of a file of proofs: the log's answer and the stored line `raw` it is about."""
    return json.dumps({"entry": entry, "line": json.loads(raw)}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def read(raw, logs):
    """[{"at", "record", "raw", "env", "problem", and what check says}] of a file of proofs, in its order; `at` is the line's number in the file,
    blank ones counted; `record`, `raw` and `env` are None where the line holds no record. `logs`: {name: key}."""
    out = []
    for at, text in enumerate(raw.split(b"\n"), 1):
        if not text.strip():
            continue
        got = {"at": at, "record": None, "raw": None, "env": None, "problem": None}
        try:
            doc = the_object(text, "LINE", "the line")
            need(set(doc) == {"entry", "line"}, "LINE", "not {entry, line}")
            try:
                stored = C.canon(doc["line"]) + b"\n"
            except C.NotCanonical as e:
                raise Bad("LINE", str(e)) from None
            snap = Snapshot([stored], {})
            need(not snap.rejected and doc["line"]["sig"] is not None, "LINE", "no signed Warrant line")
            got.update(record=next(iter(snap.lines)), raw=stored, env=doc["line"])
            got.update(check(doc["entry"], digest(doc["line"]["record"]), logs))
        except Bad as e:
            got["problem"] = str(e)
        out.append(got)
    return out


def signed(got, trust):
    """Whether the line of a read proof is signed by a key whose signature `trust` counts under its record (engine.signers): bound to its
    actor, or the one a challenge names itself by, and not ended without naming the record."""
    if got["record"] is None:
        return False
    r = got["env"]["record"]
    return any(R.verifies(r, got["record"], got["env"]["sig"], k) for k in E.signers(trust, r, got["record"]))
