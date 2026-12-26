"""Network client for external OpenTimestamps anchoring (`warrant_agent.public_anchor`, obligation 044f79ca item 4).

Submits a store's 32-byte SHA-256 `records` Merkle root to public OpenTimestamps calendars (`POST /digest`),
wraps and verifies the `.ots` response via `warrant.public_anchor`, and optionally records it into the store.

    python -m warrant_agent.public_anchor stamp   --ots FILE | --actor A --key K    # the records HEAD holds
    python -m warrant_agent.public_anchor upgrade --ots FILE | --actor A --key K    # some hours later: the block
    python -m warrant_agent.public_anchor confirm [--ots FILE]                      # is that block Bitcoin's
    python -m warrant_agent.public_anchor measure                                   # a stamp kept nowhere

What leaves this machine is one SHA-256 digest, and for `confirm` a block's height; what the digest is of,
`warrant.public_anchor check` tells from the clone."""
import argparse
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from warrant import merkle as M
from warrant import public_anchor as PA
from warrant import shapes as S
from warrant.repo import Failed, Repo, load_key
from warrant.snapshot import at_commit
from warrant.store import Args, Refused, confined, replace_file

DEFAULT_CALENDARS = (
    "https://a.pool.opentimestamps.org",
    "https://b.pool.opentimestamps.org",
    "https://alice.btc.calendar.opentimestamps.org",
)


def _read(opener, req, timeout, limit):
    """The first `limit` bytes of the answer; an answer that is no HTTP is an OSError, as an address that gives none is."""
    try:
        with opener(req, timeout=timeout) as resp:
            return resp.read(limit)
    except http.client.HTTPException as e:
        raise OSError(f"{type(e).__name__}: {e}") from None


def _post_digest(calendar_url: str, digest_bytes: bytes, timeout: int, opener=urllib.request.urlopen) -> bytes:
    at = urllib.parse.urlsplit(calendar_url)
    if not at.hostname or "@" in at.netloc or (at.scheme != "https" and (at.scheme, at.hostname) != ("http", "127.0.0.1")):
        raise ValueError(f"calendar URL must be HTTPS: {calendar_url!r}")
    url = calendar_url.rstrip("/") + "/digest"
    req = urllib.request.Request(
        url,
        data=digest_bytes,
        method="POST",
        headers={"Accept": "application/vnd.opentimestamps.v1", "User-Agent": "warrant-public-anchor/0.1"},
    )
    return _read(opener, req, timeout, PA.MAX_PROOF_BYTES + 1)


def stamp_digest(digest_hex: str, calendars=DEFAULT_CALENDARS, timeout: int = 15, opener=urllib.request.urlopen):
    """Submit `digest_hex` to `calendars` in order and return `{ots_bytes, calendar, elapsed_ms, verified}`."""
    if not S.hex64(digest_hex):
        raise PA.ProofError("digest_hex must be 64 lowercase hex characters")
    raw = bytes.fromhex(digest_hex)
    errors = []
    for cal in calendars:
        t0 = time.monotonic()
        try:
            body = _post_digest(cal, raw, timeout, opener=opener)
            ots = PA.build_ots_file(digest_hex, body)
            elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
            return {
                "ots_bytes": ots,
                "calendar": cal,
                "elapsed_ms": elapsed_ms,
                "verified": PA.verify_ots_proof(digest_hex, ots),
            }
        except (OSError, ValueError) as e:
            errors.append(f"{cal}: {e}")
    raise RuntimeError("all OpenTimestamps calendars failed: " + "; ".join(errors))


# The calendars whose commitments `upgrade` asks about. A proof names its calendar itself, and a proof may come from
# anyone: an address it names that is not one of these (or given by --calendar) is not read.
CALENDARS = frozenset((
    "https://alice.btc.calendar.opentimestamps.org",
    "https://bob.btc.calendar.opentimestamps.org",
    "https://finney.calendar.eternitywall.com",
    "https://btc.calendar.catallaxy.com",
))


def upgrade_proof(digest_hex, ots_bytes, calendars=CALENDARS, timeout: int = 15, opener=urllib.request.urlopen):
    """The proof with its calendar's Bitcoin attestation grafted in, or None while the calendar has none yet (a 404:
    its transaction waits for a block, some hours after the stamp)."""
    had = PA.verify_ots_proof(digest_hex, ots_bytes)
    if not had["pending"]:
        raise PA.ProofError("the proof holds no pending attestation")
    cal, commitment = had["pending"][-1]["calendar"].rstrip("/"), had["pending"][-1]["commitment"]
    if cal not in calendars:
        raise PA.ProofError(f"the proof names a calendar this reader does not ask: {cal[:80]!r}")
    req = urllib.request.Request(f"{cal}/timestamp/{commitment}", headers={
        "Accept": "application/vnd.opentimestamps.v1", "User-Agent": "warrant-public-anchor/0.1"})
    try:
        answer = _read(opener, req, timeout, PA.MAX_PROOF_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    return PA.upgrade_ots(digest_hex, ots_bytes, answer)


def stamp_store(repo, calendars=DEFAULT_CALENDARS, timeout: int = 15, opener=urllib.request.urlopen):
    """(report, proof) of a stamp of the records HEAD holds: a root in no commit could be found again by nobody."""
    commit = PA.head_commit(repo.root)
    r = M.roots(at_commit(repo.root, commit))
    res = stamp_digest(r["records"], calendars=calendars, timeout=timeout, opener=opener)
    return {
        "repository": repo.config()[2],
        "commit": commit,
        "records_root": r["records"],
        "records_count": r["size"]["records"],
        "calendar": res["calendar"],
        "proof_bytes": len(res["ots_bytes"]),
        "elapsed_ms": res["elapsed_ms"],
        "verified": res["verified"],
    }, res["ots_bytes"]


def upgrade_store(repo, actor, key, calendars=CALENDARS, timeout: int = 15, opener=urllib.request.urlopen):
    """File the next version of each of `actor`'s stamps whose calendar now has its block; [{lineage, filed, why,
    failed}]: `failed` is a stamp nobody could be asked about, not one that waits for its block."""
    rep, rows = repo.report(), []
    for L, lin in PA._lineages(rep).items():
        leaf = lin["leaf"]
        body = rep["_recs"][leaf]["body"] if leaf else None
        if body is None or rep["_recs"][L]["actor"] != actor or body.get("bitcoin_height") is not None:
            continue
        blob = repo.store.snapshot().blob(body["proof"])
        try:
            got = upgrade_proof(body["records"], blob, calendars, timeout, opener)
            filed = got and PA.record_anchor(repo, actor, key, got, after=leaf)
            rows.append({"lineage": L, "filed": filed, "why": None if got else "its calendar has no block for it yet", "failed": False})
        except (OSError, PA.ProofError) as e:
            rows.append({"lineage": L, "filed": None, "why": str(e), "failed": True})
    return rows


def upgrade_file(repo, path, calendars, timeout):
    """Upgrade a proof held as a file, in place; what `warrant.public_anchor check --ots` says of it, and whether it grew.
    The file is written where it may be read: inside the current directory, links followed first."""
    path = confined(path, os.getcwd())
    old = Path(path).read_bytes()
    digest = PA.digest_of(old)
    new = upgrade_proof(digest, old, calendars, timeout)
    if new:
        replace_file(path, new, os.path.dirname(path), ".ots.")
    return dict(PA.check_proof(repo, new or old), upgraded=bool(new))


# Who is asked for a block's header. Neither is trusted for it: the header carries its own work (PA.block_header).
EXPLORERS = ("https://blockstream.info/api", "https://mempool.space/api")


def fetch_header(height, explorers=EXPLORERS, timeout: int = 15, opener=urllib.request.urlopen):
    """The header, in hex, of the block at `height` from the first explorer that gives one with a block's work in it."""
    def read(url):
        req = urllib.request.Request(url, headers={"User-Agent": "warrant-public-anchor/0.1"})
        return _read(opener, req, timeout, 200).decode("ascii", "replace").strip()
    errors = []
    for base in explorers:
        try:
            block = read(f"{base}/block-height/{int(height)}")
            if not S.hex64(block):
                raise PA.ProofError("no block hash at that height")
            text = read(f"{base}/block/{block}/header")
            PA.block_header(text)
            return text
        except (OSError, ValueError) as e:
            errors.append(f"{base}: {e}")
    raise RuntimeError("no explorer gave the block's header: " + "; ".join(errors))


def confirm(repo, a, opener=urllib.request.urlopen):
    """`warrant.public_anchor check` with the header of every block its proofs name; `headers` are what to keep beside a
    proof so that the next reader needs no network."""
    ots = Path(confined(a.ots, os.getcwd())).read_bytes() if a.ots is not None else None

    def ask(headers):
        return PA.check_proof(repo, ots, headers) if a.ots is not None else PA.check(repo, headers)
    first = ask(())
    heights = {b["height"] for row in first.get("anchors", [first]) for b in row.get("look_up", ())}
    texts = [fetch_header(h, timeout=a.timeout, opener=opener) for h in sorted(heights)]
    return dict(ask([PA.block_header(t) for t in texts]), headers=texts)


def stamp(repo, a):
    """The `measure` and `stamp` commands: a stamp kept nowhere, in a file of the current directory, or as a record."""
    keep = confined(a.ots, os.getcwd()) if a.cmd == "stamp" and a.ots else None
    out, ots = stamp_store(repo, tuple(a.calendar) or DEFAULT_CALENDARS, a.timeout)
    if keep:
        with open(keep, "xb") as f:                # never over another stamp: an older one proves more
            f.write(ots)
    elif a.cmd == "stamp":
        out["public_anchor"] = PA.record_anchor(repo, a.actor, load_key(a.key, repo.root), ots, commit=out["commit"])
    return out


def upgrade(repo, a):
    """The `upgrade` command: of a proof in a file, or of the actor's stamps in the store."""
    calendars = frozenset(c.rstrip("/") for c in a.calendar) or CALENDARS
    if a.ots is not None:
        return upgrade_file(repo, a.ots, calendars, a.timeout)
    return {"stamps": upgrade_store(repo, a.actor, load_key(a.key, repo.root), calendars, a.timeout)}


def main(argv=None):
    ap = Args(prog="python -m warrant_agent.public_anchor", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="repository root directory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("measure", "stamp", "upgrade"):
        p = sub.add_parser(name)
        p.add_argument("--calendar", action="append", default=[], help="OpenTimestamps calendar URL (repeatable)")
        p.add_argument("--timeout", type=int, default=15)
        if name != "measure":
            p.add_argument("--ots", metavar="FILE", help="keep the proof in FILE and file no record")
            p.add_argument("--actor")
            p.add_argument("--key")
    p = sub.add_parser("confirm")
    p.add_argument("--timeout", type=int, default=15)
    p.add_argument("--ots", metavar="FILE", help="a proof held in no record")
    a = ap.parse_args(argv)
    if a.cmd in ("stamp", "upgrade") and bool(a.ots) == bool(a.actor and a.key):
        ap.error("give --ots FILE, or --actor and --key to file a record")
    try:
        repo = Repo(a.root)
        out = {"upgrade": upgrade, "confirm": confirm}.get(a.cmd, stamp)(repo, a)
        sys.stdout.write(json.dumps(out, indent=1, sort_keys=True) + "\n")
        failed = any(x["failed"] for x in out.get("stamps", ()))              # a run reads this code alone (anchor.yml)
        return 1 if failed or a.cmd == "confirm" and not out["holds"] else 0
    except (Failed, Refused, OSError, RuntimeError, PA.ProofError) as e:
        sys.stdout.write(json.dumps({"error": str(e)}, sort_keys=True) + "\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
