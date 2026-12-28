#!/usr/bin/env python3
"""F3: releases_text() must report unread declared sources (sources_not_read) and anchor check results."""
import functools
import http.server
import json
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
    r = Repo()
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "release 1.0", "serves": []})
    d = r.entity("alice", "obligation@1",
                 {"state": "done", "statement": "release 1.0", "serves": [], "refs": ["pkg==1.0"]},
                 lineage=o)
    r.attest("bob", d)
    (r.dot / "sources.json").write_text(json.dumps({
        "warrant": "sources/1",
        "sources": [{"name": "claims-checker", "ref": "refs/heads/stores/claims-checker", "actors": ["carol"]}],
    }))

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(r.root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    bad_anchor = "http://127.0.0.1:1/"
    try:
        res = RL.releases(url, "pkg", anchors=[bad_anchor], allow={"127.0.0.1"})
        page = RL.releases_text(res, "github.com/o/n")
    finally:
        srv.shutdown()

    has_unread_source = "claims-checker" in res["store"]["sources_not_read"] and "claims-checker" in page
    has_anchor = bad_anchor in page
    if has_unread_source and has_anchor:
        print("ok F3 releases_text reports unread sources and anchor results")
        return 0
    print(f"FAIL F3 has_unread_source={has_unread_source} has_anchor={has_anchor}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
