"""Show records to a transparency log and keep its answers (SIG-3; warrant/tlog.py reads them, docs/TLOG.md).

    python -m warrant_agent.tlog show ID... --log URL --logs LOGS --out PROOFS [--irrevocable]
    python -m warrant_agent.tlog show --accepts --log URL --logs LOGS --out PROOFS [--irrevocable]

Nothing in Warrant calls this by itself, and no log has a default: what a public log has taken nobody can take back. A log that is not on this
machine is asked only over https and with --irrevocable.

What the log is given: the SHA-256 of what a DSSE signature of the record signs, signed by a P-256 key made for this one entry and thrown
away. So the log learns no text, no actor and no key of ours; who holds the record can tell that it is the one. (Rekor 2 takes no plain
Ed25519 signature, which is what the record's own signature is.) Each answer is checked under the logs LOGS names before it is kept, and is appended to PROOFS
with the stored line it is about; a record PROOFS already has from that log is not shown again. Keep PROOFS where whoever can cut
the store cannot cut it too."""
import argparse
import base64
import http.client
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from warrant import engine as E
from warrant import tlog as T
from warrant.repo import Failed, Repo
from warrant.store import Args, confined

ANSWER_MAX = 1 << 20
AT_ONCE = 8                 # a log answers when its next checkpoint is signed, seconds later: entries wait side by side
HERE = ("127.0.0.1", "::1", "localhost")


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None                                      # an answer from another address is no answer of the log asked


def endpoint(url, irrevocable):
    """The address entries are posted to, or Failed: a log elsewhere is asked over https, and only by who says that it stays."""
    at = urllib.parse.urlsplit(url)
    if at.scheme not in ("http", "https") or not at.hostname or "@" in at.netloc or at.query or at.fragment:
        raise Failed("LOG", f"{url!r} is not the address of a log")
    if at.hostname not in HERE:
        if at.scheme != "https":
            raise Failed("LOG", f"{at.hostname} is not this machine: https alone")
        if not irrevocable:
            raise Failed("IRREVOCABLE", f"{at.hostname} is not this machine, and what a log has taken stays in it for good: --irrevocable says that you mean it")
    return url.rstrip("/") + "/api/v2/log/entries"


def request(r):
    """What the log is asked to take for record `r`."""
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    text = lambda b: base64.b64encode(b).decode()        # noqa: E731
    return {"hashedRekordRequestV002": {"digest": text(T.digest(r)), "signature": {
        "content": text(key.sign(T.message(r), ec.ECDSA(hashes.SHA256()))),
        "verifier": {"publicKey": {"rawBytes": text(public)}, "keyDetails": "PKIX_ECDSA_P256_SHA_256"}}}}


def show(r, address, logs, timeout=30, opener=None):
    """(the log's answer about record `r`, what warrant.tlog.check says of it); Failed when it gives none that holds."""
    opener = opener or urllib.request.build_opener(_Stay).open
    req = urllib.request.Request(address, json.dumps(request(r)).encode(), {"Content-Type": "application/json", "User-Agent": "warrant-tlog/0.1"})
    try:
        with opener(req, timeout=timeout) as resp:
            raw = resp.read(ANSWER_MAX + 1)
        T.need(len(raw) <= ANSWER_MAX, "ENTRY", f"the answer is longer than {ANSWER_MAX} bytes")
        entry = T.the_object(raw, "ENTRY", "the answer")
        return entry, T.check(entry, T.digest(r), logs)
    except urllib.error.HTTPError as e:
        raise Failed("LOG", f"the log answered {e.code}: {e.read(300).decode('utf-8', 'replace')}") from None
    except T.Bad as e:
        raise Failed("PROOF", f"the log's answer does not hold: {e}") from None
    except (OSError, http.client.HTTPException, ValueError) as e:
        raise Failed("LOG", f"{type(e).__name__}: {e}") from None


def wanted(repo, ids, accepts):
    """{id: the stored line} of the records asked for: signed under the store's trust, each in the store."""
    trust, _, _ = repo.config()
    snap = repo.store.snapshot()
    recs, basis, _, _ = E._authentic(snap, trust, None)
    ids = list(ids) or [i for i, r in recs.items() if basis[i] == "SIGNED" and r["kind"] == "attest" and r["body"].get("verdict") == "accept"] if accepts or ids else []
    out = {}
    for i in sorted(ids, key=lambda i: (recs[i]["at"], i) if i in recs else (0, i)):
        if basis.get(i) != "SIGNED":
            raise Failed("RECORD", f"{i[:64]}: no record of this store signed under its trust")
        r = recs[i]
        keys = E.signers(trust, r, i)                      # a record signed again after its key ended is shown by the line that counts
        raw = next(T.C.canon(e) + b"\n" for e in snap.lines[i] if e["sig"] is not None and any(snap.reading.verifies(r, i, e["sig"], k) for k in keys))
        out[i] = r, raw
    return out


def run(a):
    if bool(a.ids) == a.accepts:
        raise Failed("RECORD", "name the records, or --accepts for every acceptance of the store")
    try:
        logs = T.logs_of(Path(confined(a.logs, os.getcwd())).read_bytes())
    except T.Bad as e:
        raise Failed("LOG", f"{a.logs}: {e}") from None
    address, out = endpoint(a.log, a.irrevocable), Path(confined(a.out, os.getcwd()))
    before = out.read_bytes() if out.exists() else b""
    repo = Repo(a.root)
    trust, texts = repo.config()[0], before.split(b"\n")
    taken = {(g["record"], g["log"]): g for g in sorted((g for g in T.read(before, logs) if g["problem"] is None), key=lambda g: T.signed(g, trust))}
    had = {k for k, g in taken.items() if T.signed(g, trust)}
    todo = wanted(repo, a.ids, a.accepts)
    name = urllib.parse.urlsplit(a.log).hostname if a.name is None else a.name
    if name not in logs:
        raise Failed("LOG", f"{a.logs} names no log {name!r}: its answers could not be checked, and an entry cannot be taken back")
    todo = {i: x for i, x in todo.items() if (i, name) not in had}
    done, failed = [], []

    def one(item):
        i, (r, raw) = item
        g = taken.get((i, name))
        if g is not None:                   # the log took this record, and only the key that signs it here is another: its answer holds for the new line
            return i, T.row(json.loads(texts[g["at"] - 1])["entry"], raw), {"index": g["index"]}, None
        try:
            entry, got = show(r, address, {name: logs[name]}, a.timeout)
            return i, T.row(entry, raw), got, None
        except Failed as e:
            return i, None, None, str(e)
    with ThreadPoolExecutor(AT_ONCE) as pool, open(out, "ab") as f:
        if before and not before.endswith(b"\n"):       # a last line left open: the next proof is a line of its own
            f.write(b"\n")
        for i, line, got, why in pool.map(one, todo.items()):
            if why is None:                              # kept as it comes: what the log has taken is not asked for twice
                f.write(line)
                f.flush()
                done.append({"record": i, "index": got["index"]})
            else:
                failed.append({"record": i, "problem": why})
        os.fsync(f.fileno())
    return {"log": name, "shown": done, "failed": failed, "had": len(had)}


def main(argv=None):
    ap = Args(prog="python -m warrant_agent.tlog", description=__doc__, allow_abbrev=False, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="repository root directory")
    p = ap.add_subparsers(dest="cmd", required=True).add_parser("show", allow_abbrev=False)
    p.add_argument("ids", nargs="*", metavar="ID", help="record ids, whole")
    p.add_argument("--accepts", action="store_true", help="every signed acceptance of the store")
    p.add_argument("--log", required=True, metavar="URL", help="the log's address")
    p.add_argument("--name", help="the name it signs its checkpoints with (default: the host of URL)")
    p.add_argument("--logs", required=True, help="a logs/1 file that holds the log's public key")
    p.add_argument("--out", required=True, metavar="PROOFS", help="the file its answers are appended to")
    p.add_argument("--irrevocable", action="store_true", help="the log is not on this machine, and I mean it: an entry cannot be taken back")
    p.add_argument("--timeout", type=int, default=30)
    a = ap.parse_args(argv)
    try:
        out = run(a)
    except (Failed, OSError, ValueError) as e:
        print(f"REFUSED {e}", file=sys.stderr)
        return 2
    print(json.dumps(out, sort_keys=True))
    return 1 if out["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
