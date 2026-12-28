#!/usr/bin/env python3
"""F5: releases_text() must not tell readers to pip-install the queried package to run warrant-agent rely
when the queried package is not warrant-graph."""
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
    r = Repo()
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "release 1.0", "serves": []})
    d = r.entity("alice", "obligation@1",
                 {"state": "done", "statement": "release 1.0", "serves": [], "refs": ["acme-widget==1.0"]},
                 lineage=o)
    r.attest("bob", d)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(r.root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    try:
        res = RL.releases(url, "acme-widget")
        page = RL.releases_text(res, "github.com/o/n")
    finally:
        srv.shutdown()

    bad_cmd = 'pip install --pre "acme-widget>=' in page
    if not bad_cmd:
        print("ok F5 releases_text does not direct pip install of queried non-warrant package")
        return 0
    print("FAIL F5 releases_text tells reader to pip install acme-widget to run warrant-agent rely")
    return 1


if __name__ == "__main__":
    sys.exit(main())
