#!/usr/bin/env python3
"""F4: `rely ADDRESS --selection` reads the publisher's `actor_families` as the same command on its checkout does: two
acceptors of one model family are one family, not two."""
import contextlib
import functools
import http.server
import io
import json
import sys
import threading

import agent_test  # noqa: F401  (sets the import path as the suite does)
from world import ROLES, Repo
from warrant_agent import rely as RL


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def selection(address):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        RL.main([address, "--selection", "--json"])
    return json.loads(buf.getvalue()).get("families")


def main():
    r = Repo(roles=dict(ROLES, **{"roadmap/acceptor": ["bob", "carol"]}))
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    o2 = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
    r.attest("bob", o2)
    r.attest("carol", o2)
    (r.dot / "merge.json").write_text(json.dumps({
        "gate": "warrant-review/gate@1", "base": "master", "hold_label": "hold", "owner_paths": [".github/"],
        "required": [{"check": "test", "workflow": ".github/workflows/ci.yml"}],
        "actor_families": {"bob": "anthropic", "carol": "anthropic"}}))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(r.root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    RL.RM._checked = lambda url, allow: url          # the fixture's loopback address stands for a public one
    try:
        local, remote = selection(str(r.root)), selection(f"http://127.0.0.1:{srv.server_address[1]}/")
    finally:
        srv.shutdown()
    if not local or local["single_family"] != 1 or not remote:
        print("setup: the store was not read", local, remote)
        return 2
    ok = remote["single_family"] == 1 and remote["multi_family"] == 0
    print(("ok F4" if ok else "FAIL F4") + f" one family by address as in the checkout: local {local}, by address {remote}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
