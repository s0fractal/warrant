"""Network client for external OpenTimestamps anchoring (`warrant_agent.public_anchor`, obligation 044f79ca item 4).

Submits a store's 32-byte SHA-256 `records` Merkle root to public OpenTimestamps calendars (`POST /digest`),
wraps and verifies the `.ots` response via `warrant.public_anchor`, and optionally records it into the store."""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request

from warrant import merkle as M
from warrant import public_anchor as PA
from warrant import shapes as S
from warrant.repo import Failed, Repo, load_key

DEFAULT_CALENDARS = (
    "https://a.pool.opentimestamps.org",
    "https://b.pool.opentimestamps.org",
    "https://alice.btc.calendar.opentimestamps.org",
)


def _post_digest(calendar_url: str, digest_bytes: bytes, timeout: int, opener=urllib.request.urlopen) -> bytes:
    if not (calendar_url.startswith("https://") or calendar_url.startswith("http://127.0.0.1")):
        raise ValueError(f"calendar URL must be HTTPS: {calendar_url!r}")
    url = calendar_url.rstrip("/") + "/digest"
    req = urllib.request.Request(
        url,
        data=digest_bytes,
        method="POST",
        headers={"Accept": "application/vnd.opentimestamps.v1", "User-Agent": "warrant-public-anchor/0.1"},
    )
    with opener(req, timeout=timeout) as resp:
        return resp.read(PA.MAX_PROOF_BYTES + 1)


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
        except (OSError, ValueError, urllib.error.URLError) as e:
            errors.append(f"{cal}: {e}")
    raise RuntimeError("all OpenTimestamps calendars failed: " + "; ".join(errors))


def measure_store(root=None, calendars=DEFAULT_CALENDARS, timeout: int = 15, opener=urllib.request.urlopen) -> dict:
    """Dry-run measurement: stamp current `records` root against OpenTimestamps without writing any record or blob."""
    repo = Repo(root)
    snap = repo.store.snapshot()
    r = M.roots(snap)
    res = stamp_digest(r["records"], calendars=calendars, timeout=timeout, opener=opener)
    return {
        "repository": repo.config()[2],
        "records_root": r["records"],
        "records_count": r["size"]["records"],
        "calendar": res["calendar"],
        "proof_bytes": len(res["ots_bytes"]),
        "elapsed_ms": res["elapsed_ms"],
        "verified": res["verified"],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(prog="warrant-agent public-anchor")
    ap.add_argument("--root", help="repository root directory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("measure", "stamp"):
        p = sub.add_parser(name)
        p.add_argument("--calendar", action="append", default=[], help="OpenTimestamps calendar URL (repeatable)")
        p.add_argument("--timeout", type=int, default=15)
        if name == "stamp":
            p.add_argument("--actor", required=True)
            p.add_argument("--key", required=True)
    a = ap.parse_args(argv)
    calendars = tuple(a.calendar) if a.calendar else DEFAULT_CALENDARS
    try:
        repo = Repo(a.root)
        snap = repo.store.snapshot()
        r = M.roots(snap)
        res = stamp_digest(r["records"], calendars=calendars, timeout=a.timeout)
        out = {
            "repository": repo.config()[2],
            "records_root": r["records"],
            "records_count": r["size"]["records"],
            "calendar": res["calendar"],
            "proof_bytes": len(res["ots_bytes"]),
            "elapsed_ms": res["elapsed_ms"],
            "verified": res["verified"],
        }
        if a.cmd == "stamp":
            out["public_anchor"] = PA.record_anchor(repo, a.actor, load_key(a.key, repo.root), res["ots_bytes"])
        sys.stdout.write(json.dumps(out, indent=1, sort_keys=True) + "\n")
        return 0
    except (Failed, RuntimeError, PA.ProofError) as e:
        sys.stdout.write(json.dumps({"error": str(e)}, sort_keys=True) + "\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
