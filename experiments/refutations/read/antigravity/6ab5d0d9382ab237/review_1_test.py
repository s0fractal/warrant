#!/usr/bin/env python3
"""F1: releases() must not attribute an accepted version's RELY to a ref only on a superseded version,
nor let an excluded LINEAGE_NOT_AUTHOR entity hijack latest."""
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
    v1 = r.entity("alice", "obligation@1",
                  {"state": "open", "statement": "release 2.0", "serves": [], "refs": ["pkg==2.0"]})
    v2 = r.entity("alice", "obligation@1",
                  {"state": "done", "statement": "release 1.0", "serves": [], "refs": ["pkg==1.0"]},
                  lineage=v1)
    r.attest("bob", v2)
    r.entity("eve", "obligation@1",
             {"state": "done", "statement": "unauthorized", "serves": [], "refs": ["pkg==9.9.9"]},
             lineage=v2)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(r.root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    try:
        res = RL.releases(url, "pkg")
    finally:
        srv.shutdown()

    by_v = {x["version"]: x["answered"] for x in res["releases"]}
    ok_1 = ("1.0" in by_v and [y["verdict"] for y in by_v["1.0"]] == ["RELY"]
            and by_v["1.0"][0]["accepted_by"] == ["bob"])
    no_false_rely_2 = not any(y["verdict"].startswith("RELY") for y in by_v.get("2.0", []))
    no_unrooted_9 = "9.9.9" not in by_v and res["latest"] != "9.9.9"
    passed = ok_1 and no_false_rely_2 and no_unrooted_9
    if passed:
        print("ok F1 superseded ref does not inherit RELY and unrooted entity does not hijack latest")
        return 0
    print(f"FAIL F1 latest={res['latest']!r} releases={[(k, [y['verdict'] for y in v]) for k, v in by_v.items()]}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
