#!/usr/bin/env python3
"""F4: when multiple lineages name the latest release, releases_text() must not hide a standing challenge
behind an accepted lineage's why."""
import functools
import http.server
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from warrant_agent import rely as RL
from world import Repo


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    # Find two statement strings such that the RELY lineage's closing record id sorts before the challenged one's.
    r = Repo()
    o1 = r.entity("alice", "obligation@1", {"state": "open", "statement": "release duty", "serves": []})
    d1 = r.entity("alice", "obligation@1",
                  {"state": "done", "statement": "release duty", "serves": [], "refs": ["pkg==1.0"]},
                  lineage=o1)
    o2 = r.entity("alice", "obligation@1", {"state": "open", "statement": "second duty", "serves": []})
    d2 = r.entity("alice", "obligation@1",
                  {"state": "done", "statement": "second duty", "serves": [], "refs": ["pkg==1.0"]},
                  lineage=o2)
    # Whichever closing version id sorts first becomes RELY; the second becomes DO NOT RELY (challenged).
    first, second = (d1, d2) if d1 < d2 else (d2, d1)
    r.attest("bob", first)
    ch = r.put("bob", "challenge", {"statement": "regression in 1.0", "target": second}, refs=[second])
    r.attest("bob", second)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(r.root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    try:
        res = RL.releases(url, "pkg")
        page = RL.releases_text(res, "github.com/o/n")
    finally:
        srv.shutdown()

    top = res["releases"][0]["answered"]
    verdicts = {x["verdict"] for x in top}
    if verdicts == {"RELY", "DO NOT RELY"} and ch[:12] in page:
        print("ok F4 releases_text shows standing challenge even when an accepted lineage sorts first")
        return 0
    print(f"FAIL F4 verdicts={[x['verdict'] for x in top]} challenge_shown={ch[:12] in page}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
