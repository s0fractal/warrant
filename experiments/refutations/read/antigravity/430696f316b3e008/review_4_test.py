#!/usr/bin/env python3
"""Review test F4: non-hashable attest verdict must not crash warrant_graph op=envelope or warrant_remote op=rely."""
import functools
import http.server
import json
import shutil
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from world import KEYS, Repo  # noqa: E402
from warrant_agent import api  # noqa: E402
from warrant_agent.config import Config  # noqa: E402


def main():
    base = Path(tempfile.mkdtemp(prefix="warrant-review-f4-"))
    srv = None
    try:
        # Store A: valid acceptance by bob, plus an unprivileged actor's attest with a list verdict
        ra = Repo()
        oa = ra.entity("alice", "obligation@1", {"state": "done", "statement": "ship a", "serves": [], "refs": ["pkg==1.0"]})
        ra.attest("bob", oa)
        ra.put("eve", "attest", {"target": oa, "verdict": ["note"]}, refs=[oa])
        shutil.copytree(ra.dot, base / "a" / ".warrant")

        # Store B: acceptor bob filed both "accept" and a dict verdict on the same version
        rb = Repo()
        ob = rb.entity("alice", "obligation@1", {"state": "done", "statement": "ship b", "serves": [], "refs": ["pkg==1.0"]})
        rb.attest("bob", ob)
        rb.put("bob", "attest", {"target": ob, "verdict": {"note": "reject"}}, refs=[ob])
        shutil.copytree(rb.dot, base / "b" / ".warrant")

        pol = base / "policy.json"
        ops = base / "operators.json"
        pol.write_text(json.dumps({"warrant": "action-policy/1", "actions": {"read": {"min_provenance": "retold"}}}))
        ops.write_text(json.dumps({"warrant": "operators/1", "actors": {
            "alice": {"operator": "ann", "keys": [KEYS["alice"].public]},
            "bob": {"operator": "ben", "family": "openai", "keys": [KEYS["bob"].public]},
        }}))

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(base)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]

        cfg = Config({
            "agent_api": "warrant-agent/3",
            "remote": {"allow_hosts": ["127.0.0.1"]},
            "gate": {"policy": str(pol), "operators": str(ops)},
            "workspaces": {"a": {"repo": str(ra.root)}, "b": {"repo": str(rb.root)}},
        })

        def safe(op, req):
            try:
                return api.call(cfg, op, req)
            except Exception as e:
                return {"crash": f"{type(e).__name__}: {e}"}

        ga = safe("graph", {"workspace": "a", "op": "envelope", "target": oa, "action": "read"})
        ra_res = safe("remote", {"url": f"http://127.0.0.1:{port}/a/", "op": "rely", "text": "pkg==1.0", "action": "read"})
        gb = safe("graph", {"workspace": "b", "op": "envelope", "target": ob, "action": "read"})
        rb_res = safe("remote", {"url": f"http://127.0.0.1:{port}/b/", "op": "rely", "text": "pkg==1.0", "action": "read"})

        bad = {}
        if (((ga.get("ok") or {}).get("data") or {}).get("policy_gate") or {}).get("allowed") is not True:
            bad["graph/a"] = ga
        if (ra_res.get("ok") or {}).get("may") is not True:
            bad["remote/a"] = ra_res
        if (((gb.get("ok") or {}).get("data") or {}).get("policy_gate") or {}).get("allowed") is not False:
            bad["graph/b"] = gb
        if (rb_res.get("ok") or {}).get("may") is not False:
            bad["remote/b"] = rb_res

        if not bad:
            print("ok F4 non-hashable attest verdicts are handled without crashing policy gate")
            return 0
        print(f"FAIL F4 non-hashable attest verdict crashed or misgated: {bad}")
        return 1
    finally:
        if srv is not None:
            srv.shutdown()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
