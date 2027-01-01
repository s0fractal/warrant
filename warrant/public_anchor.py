"""External public-log anchoring (`public-anchor@1`, obligation 044f79ca item 4): OpenTimestamps v1 offline verifier.

Commits a store's `records` Merkle root to an independent append-only public log (OpenTimestamps calendars / Bitcoin)
so external witnesses and readers do not rely on GitHub account custody alone. This module parses and verifies
OpenTimestamps v1 `.ots` proofs completely offline with stdlib hashlib only (zero network imports in `warrant/`).

A proof alone says that some digest is old. `check` says what the digest is of: it finds the commit of this clone whose
records have that root, and names each of those records the store no longer holds. So once a block holds a stamp,
history older than the block can be rewritten only in sight: the stamped root is then in no commit, or its records are
gone. What was added after the stamp, and what was rewritten before it, it does not show.

    python -m warrant.public_anchor check [--ots FILE] [--header HEX ...]     # exit 0: every proof holds and its
                                                           # records are still here; `block` says whether a header was read
    python -m warrant.public_anchor record --ots FILE --actor A --key K
    warrant-agent's half, the network: python -m warrant_agent.public_anchor stamp|upgrade"""
import hashlib
import os
import subprocess
import sys
from types import SimpleNamespace

from . import graph as G
from . import merkle as M
from . import ots as _ots
from . import records as R
from . import removed as RV
from . import shapes as S
from . import sources as SRC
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
    "upgrade_ots",
    "verify_ots_proof",
    "NAME",
    "SCHEMA",
    "record_anchor",
    "check",
    "run",
]
from .pins import git, linked, mended
from .repo import Failed, Repo, dump, env_root, load_key, main
from .snapshot import RECORDS, at_commit, seen_at
from .store import Args, Snapshot, read_inside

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


DOES_NOT = ("Offline `.ots` verification confirms the Merkle path from the anchored `records` root to its "
            "calendar or Bitcoin commitment; pending commitments still depend on calendar honesty until upgraded "
            "and checked against independent Bitcoin headers (`look_up`).")


def _lineages(rep):
    return {L: lin for L, lin in sorted(rep["lineages"].items()) if lin["schema"] == NAME}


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


def head_commit(root):
    """The commit a stamp is made of: the store as HEAD holds it. A root of records in no commit could be found again by
    nobody (`stamped`)."""
    try:
        return git(root, "rev-parse", "--verify", "HEAD^{commit}")
    except subprocess.CalledProcessError:
        raise Failed("PUBLIC_ANCHOR_COMMIT", "a stamp is of a commit's records; this store is in no commit") from None


def _id_of(line):
    """The id of the record a line holds, or "" when a snapshot rejects the line: the stamped root has no leaf for it."""
    return next(iter(Snapshot([line + b"\n"], {}).lines), "")


def _states(root):
    """(commit, {record id}) of every commit of HEAD's history that changed the records, or took a link out of the
    store and so made them readable, newest first; read by one `git cat-file --batch`, each distinct line's id computed once."""
    commits = git(root, "rev-list", "--full-history", "HEAD", "--", RECORDS).split()
    readable = mended(root, "HEAD", "--full-history")
    if readable:
        which = readable.keys() | commits
        commits = [c for c in git(root, "rev-list", "--full-history", "HEAD", "--", ".warrant").split() if c in which]
    ids = {}
    cat = subprocess.Popen(["git", "--no-replace-objects", "-C", str(root), "cat-file", "--batch"],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        for c in commits:
            cat.stdin.write(f"{c}:{RECORDS}\n".encode())
            cat.stdin.flush()
            head = cat.stdout.readline().split()
            if len(head) != 3:                      # `<name> missing`: a commit that removed the file
                continue
            lines = cat.stdout.read(int(head[2]) + 1)[:-1].split(b"\n")
            new = [ln for ln in lines if ln and ln not in ids]
            if new:
                ids.update((ln, _id_of(ln)) for ln in new)
            yield c, {ids[ln] for ln in lines if ln} - {""}
    finally:
        cat.stdin.close()
        cat.stdout.close()
        cat.wait()


def stamped(root, wanted):
    """{records root: (commit, {record id})} of each root in `wanted` ({root: size, or None when it is not known}) that
    some commit of HEAD's history held: the newest such commit. A root in no commit is left out, and a commit whose store
    is refused (a link in it, V3 §8) holds none."""
    out, left = {}, dict(wanted)
    for commit, ids in _states(root):
        if not left:
            break
        if any(size in (None, len(ids)) for size in left.values()):
            got = M.root([bytes.fromhex(i) for i in sorted(ids)])
            if got in left and linked(root, commit) is None:
                out[got] = (commit, ids)
                del left[got]
    return out


def as_stamped(root, ids):
    """The store as every commit that held exactly `ids` had it, their lines together. A root names no signature, so of the
    commits that hold its ids nobody can say which was stamped: what any of them held signed was signed (Codex 5f5d19bc)."""
    seen = [seen_at(root, commit) for commit, got in _states(root) if got == ids]
    return SimpleNamespace(raw=frozenset().union(*(s.raw for s in seen if s is not None)))


NO_COMMIT = ("no commit of this clone's history holds the stamped records: the history was rewritten, the clone is "
             "shallow, or another store was stamped")


def here(repo):
    """removed.Now for this repository's store as it lies in the checkout, its sources and their shelves with it."""
    trust, profile, _ = repo.config()
    own, doc = repo.store.snapshot(), SRC.config_doc(repo.root)
    whole, rows = SRC.with_sources(repo.root, own, doc, trust=trust, profile=profile)
    return RV.Now(whole, trust, repo.root, SRC.places(own, doc, rows, trust, profile), lambda: RV.own_archive(repo.root))


def against_history(repo, wanted):
    """{records root: {commit, moved, missing, problem}}: the commit whose records each root in `wanted` is the root of,
    and of them the ids the store holds signed no longer (removed.Now): `moved` counts those a declared source holds, `missing`
    names what is gone, or stands here without the signature it had at that commit. A proof alone says some digest is old; this says what it is of."""
    try:
        found = stamped(repo.root, wanted)
    except subprocess.CalledProcessError:
        found = {}
    out, now = {}, here(repo) if found else None
    for w in wanted:
        commit, ids = found.get(w, (None, set()))
        told = now.told(ids, lambda had=ids: as_stamped(repo.root, had)) if commit else {"moved": [], "missing": []}
        moved, gone = now.names(told["moved"]) if commit else {}, told["missing"]
        problem = None
        if commit is None:
            problem = NO_COMMIT
        elif gone:
            problem = f"{len(gone)} record(s) stamped are gone from the store and its sources: {', '.join(i[:12] for i in gone[:5])}"
        out[w] = {"commit": commit, "moved": {name: len(got) for name, got in moved.items()}, "missing": gone, "problem": problem}
    return out


def look_up(verified):
    """[{height, merkle_root}] as a block explorer or a node shows them (the root's bytes reversed): what a reader
    compares with the block's own header, the step this command does not take."""
    return [{"height": b["height"], "merkle_root": bytes.fromhex(b["merkle_root"])[::-1].hex()}
            for b in (verified or {}).get("bitcoin", ())]


# The easiest target a header may claim: a difficulty of 2^46, which Bitcoin's has been above since early 2024. A header
# that meets it was as dear to make as a block; one that only says it is a block costs nothing.
MAX_TARGET = 1 << 178


def block_header(text):
    """{hash, merkle_root (as the proof has it), time} of an 80-byte Bitcoin block header in hex: its double SHA-256 is under
    the target it claims, and that target is no easier than MAX_TARGET; ProofError otherwise. Which chain it is in, and at
    what height, it does not say."""
    text = text.strip()
    if len(text) != 160 or text.strip("0123456789abcdef"):
        raise ProofError("a block header is 160 lowercase hex characters")
    raw = bytes.fromhex(text)
    digest = hashlib.sha256(hashlib.sha256(raw).digest()).digest()
    bits = int.from_bytes(raw[72:76], "little")
    size, mantissa = bits >> 24, bits & 0xFFFFFF
    target = mantissa << 8 * (size - 3) if 3 <= size <= 32 else 0
    if target > MAX_TARGET:
        raise ProofError("the header claims less work than a Bitcoin block of 2024 took")
    if int.from_bytes(digest, "little") > target:
        raise ProofError("the header's hash does not meet the target it claims")
    return {"hash": digest[::-1].hex(), "merkle_root": raw[36:68].hex(), "time": int.from_bytes(raw[68:72], "little")}


def in_block(verified, headers):
    """(what the proof's block is to this reader, why not or None): {state: PENDING}, no block yet; NOT_COMPARED, the proof
    names one and no header was given: it may be damaged or made up; CONFIRMED with the block's hash and time, a header
    given holds the root the proof reaches. Headers given and none of them does: MISMATCH."""
    named = {b["merkle_root"]: b["height"] for b in (verified or {}).get("bitcoin", ())}
    if not named:
        return {"state": "PENDING"}, None
    if not headers:
        return {"state": "NOT_COMPARED"}, None
    for h in headers:
        if h["merkle_root"] in named:
            return {"state": "CONFIRMED", "height": named[h["merkle_root"]], "hash": h["hash"], "time": h["time"]}, None
    return {"state": "MISMATCH"}, "no header given holds the root this proof reaches: the proof is damaged or made up, or the header is another block's"


def digest_of(ots_bytes):
    """The digest a `.ots` file says it is of: after the magic, the version and the first operation, one byte each."""
    head = len(_ots.OTS_MAGIC) + 2
    return bytes(ots_bytes[head:head + 32]).hex()


def check_proof(repo, ots_bytes, headers=()):
    """What a `.ots` proof held as a file, in no record, establishes about this store: `check`'s answer for it alone."""
    digest = digest_of(ots_bytes)
    try:
        verified = verify_ots_proof(digest, ots_bytes)
    except ProofError as e:
        raise Failed("PUBLIC_ANCHOR_INVALID", str(e)) from None
    got = against_history(repo, {digest: None})[digest]
    block, why = in_block(verified, headers)
    got["problem"] = why or got["problem"]
    return {"repository": repo.config()[2], "records": digest, **got, "block": block, "holds": got["problem"] is None,
            "verified": verified, "look_up": look_up(verified), "does_not_establish": DOES_NOT}


def record_anchor(repo, actor, key, ots_bytes, *, commit=None, log="opentimestamps", after=None):
    """Verify `ots_bytes` against the `records` root at `commit` (HEAD by default), store the proof blob, and file
    `public-anchor@1`: a lineage of its own, or the next version of the one whose leaf is `after` (its upgraded proof,
    of the same records)."""
    was = repo.report()["_recs"][after]["body"] if after else None
    snap = at_commit(repo.root, commit or head_commit(repo.root)) if was is None else None
    rep = repo.report()
    ident = G.identity(rep, repo.store.snapshot())["identity"]
    if not ident:
        raise Failed("ANCHOR_IDENTITY", "repository has no self-signed rules@1 identity")
    if was is None:
        r = M.roots(snap)
        was = {"records": r["records"], "size": r["size"]["records"], "digest": snap.digest, "log": log}
    try:
        verified = verify_ots_proof(was["records"], ots_bytes)
    except ProofError as e:
        raise Failed("PUBLIC_ANCHOR_INVALID", str(e)) from None
    proof_id = repo.store.put_blob(bytes(ots_bytes))
    cal = verified["pending"][0]["calendar"] if verified["pending"] else None
    height = verified["bitcoin"][0]["height"] if verified["bitcoin"] else None
    body = {
        "state": "anchored",
        "store": ident,
        **{k: was[k] for k in ("records", "size", "digest", "log")},
        "proof": proof_id,
        "calendar": cal,
        "bitcoin_height": height,
    }
    return repo.file(actor, key, [R.record("entity", actor, 0, body, NAME, lineage=after, refs=[ident, proof_id])])[0]


def check(repo, headers=()):
    """Verify every `public-anchor@1` lineage's leaf in `repo` offline: its proof blob against the root it names, and that
    root against the history (`against_history`): the stamped records are some commit's, and the store holds them all."""
    snap = repo.store.snapshot()
    rep, blobs = repo.report(), repo.read()                      # a stamp of a source has its proof there
    current = M.roots(snap)["records"]
    rows, lins = [], _lineages(rep)
    leaves = [rep["_recs"][lin["leaf"]]["body"] for lin in lins.values() if lin["leaf"]]
    told = against_history(repo, {b["records"]: b["size"] for b in leaves}) if leaves else {}
    for L, lin in lins.items():
        leaf = lin["leaf"]
        if not leaf:
            rows.append({"lineage": L, "actor": rep["_recs"][L]["actor"], "problem": "the lineage is forked: it has no leaf"})
            continue
        rec = rep["_recs"][leaf]
        body = rec["body"]
        blob = blobs.blob(body["proof"]) if S.hex64(body.get("proof")) else None
        problem = None
        verified = None
        if blob is None:
            problem = "proof blob missing"
        else:
            try:
                verified = verify_ots_proof(body["records"], blob)
            except ProofError as e:
                problem = str(e)
        history = told[body["records"]]
        block, why = in_block(verified, headers)
        problem = problem or why or _ots.beyond(body, verified)
        problem = problem or history["problem"]
        rows.append({
            "lineage": L,
            "actor": rec["actor"],
            "records": body.get("records"),
            "matches_current": body.get("records") == current,
            "commit": history["commit"],
            "moved": history["moved"],
            "missing": history["missing"],
            "block": block,
            "look_up": look_up(verified),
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
        "does_not_establish": DOES_NOT,
    }


def run(argv=None):
    root, argv = env_root(list(sys.argv[1:] if argv is None else argv))
    ap = Args(prog="warrant public-anchor")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_sch = sub.add_parser("schema")
    p_sch.add_argument("--actor", required=True)
    p_sch.add_argument("--key", required=True)
    p_rec = sub.add_parser("record")
    p_rec.add_argument("--ots", required=True, help="path to `.ots` proof file")
    p_rec.add_argument("--actor", required=True)
    p_rec.add_argument("--key", required=True)
    p_rec.add_argument("--commit")
    p_chk = sub.add_parser("check")
    p_chk.add_argument("--json", action="store_true")
    p_chk.add_argument("--ots", help="a `.ots` file held in no record: find the commit whose records it stamps")
    p_chk.add_argument("--header", action="append", default=[], metavar="HEX",
                       help="a Bitcoin block header (80 bytes in hex) to hold the proofs to; repeatable")
    a = ap.parse_args(argv)
    repo = Repo(root)
    if a.cmd == "schema":
        dump({"schema": repo.file(a.actor, load_key(a.key, root), [R.record("schema", a.actor, 0, SCHEMA)])[0]})
        return 0
    if a.cmd == "record":
        ots_bytes = read_inside(a.ots, os.getcwd())
        dump({"public_anchor": record_anchor(repo, a.actor, load_key(a.key, root), ots_bytes, commit=a.commit)})
        return 0
    try:
        headers = [block_header(h) for h in a.header]
    except ProofError as e:
        raise Failed("BLOCK_HEADER_INVALID", str(e)) from None
    out = check_proof(repo, read_inside(a.ots, os.getcwd()), headers) if a.ots is not None else check(repo, headers)
    dump(out)
    return 0 if out["holds"] else 1


if __name__ == "__main__":
    sys.exit(main(run))
