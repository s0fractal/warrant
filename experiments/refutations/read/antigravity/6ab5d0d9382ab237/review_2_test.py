#!/usr/bin/env python3
"""F2: release_key() must normalize trailing zeros so 3.0 sorts newer than 3.0.0a10 and 1.0a2 newer than 1.0.0a1."""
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
    a_o = r.entity("alice", "obligation@1", {"state": "open", "statement": "alpha", "serves": []})
    a_d = r.entity("alice", "obligation@1",
                   {"state": "done", "statement": "alpha", "serves": [], "refs": ["pkg==3.0.0a10"]},
                   lineage=a_o)
    r.attest("bob", a_d)
    f_o = r.entity("alice", "obligation@1", {"state": "open", "statement": "final", "serves": []})
    f_d = r.entity("alice", "obligation@1",
                   {"state": "done", "statement": "final", "serves": [], "refs": ["pkg==3.0"]},
                   lineage=f_o)
    r.put("bob", "challenge", {"statement": "broken final", "target": f_d}, refs=[f_d])
    r.attest("bob", f_d)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(r.root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    try:
        res = RL.releases(url, "pkg")
    finally:
        srv.shutdown()

    order = [x["version"] for x in res["releases"]]
    key_ok = (RL.release_key("3.0") > RL.release_key("3.0.0a10")
              and RL.release_key("1.0a2") > RL.release_key("1.0.0a1"))
    passed = res["latest"] == "3.0" and order == ["3.0", "3.0.0a10"] and key_ok
    if passed:
        print("ok F2 3.0 sorts newer than 3.0.0a10 and 1.0a2 newer than 1.0.0a1")
        return 0
    print(f"FAIL F2 latest={res['latest']!r} order={order!r} key_ok={key_ok}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
