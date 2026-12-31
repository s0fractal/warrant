#!/usr/bin/env python3
"""Review test for store identity keying in site/reader.mjs overlay()."""
import functools
import http.server
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from world import KEYS, ROOT, Repo

from warrant import gate as GT
from warrant import graph as G
from warrant import repo as RP
from warrant_agent import overlay as OV

NODE = shutil.which("node")
READER = ROOT / "site" / "reader.mjs"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def _serve(root):
    handler = functools.partial(_QuietHandler, directory=str(root))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def _reader(base, *args):
    p = subprocess.run([NODE, str(READER), "--base", base, *args], capture_output=True, text=True, check=False)
    if p.returncode != 0:
        raise RuntimeError(f"reader.mjs failed ({p.returncode}): {p.stdout} {p.stderr}")
    return json.loads(p.stdout)


def test_f1():
    if not NODE:
        print("FAIL F1 node is not available on PATH", flush=True)
        return False

    # Part 1: main store has a valid self-signed rules@1 genesis under its own rules,
    # while the reader's own rules (--config) do not trust the publisher's schema/author or genesis author.
    pub = Repo()
    pub.put("alice", "schema", GT.RULES_SCHEMA)
    pub_doc = json.loads((pub.dot / "v3.json").read_text())
    g = pub.put("bob", "entity", dict(pub_doc, state="in force"), GT.RULES)
    pub_snap = pub.store.snapshot()
    gid = G.identity(RP.Repo(pub.root).report(), pub_snap)["identity"]
    assert gid == g

    reader_trust = {"warrant": "trust/3", "keys": {"dave": [KEYS["dave"].public], "eve": [KEYS["eve"].public]}}
    reader_profile = {"warrant": "profile/3", "roles": {"schema/author": ["dave"], "replayer": ["dave"], "challenger": ["eve"]}}
    rules_path = pub.home / "reader_rules.json"
    rules_path.write_text(json.dumps({"trust": reader_trust, "profile": reader_profile}))

    crit = Repo()
    crit_snap = crit.store.snapshot()

    # Part 2 (converse): a store with TWO self-signed rules@1 lineages has NO identity under its own rules,
    # while a reader who trusts only one of the two authors sees one rules@1 lineage under the reader's rules.
    two = Repo()
    two.put("alice", "schema", GT.RULES_SCHEMA)
    two_doc = json.loads((two.dot / "v3.json").read_text())
    two.put("bob", "entity", dict(two_doc, state="in force"), GT.RULES)
    two.put("carol", "entity", dict(two_doc, state="in force"), GT.RULES)
    two_snap = two.store.snapshot()
    assert G.identity(RP.Repo(two.root).report(), two_snap)["identity"] is None

    partial_trust = {"warrant": "trust/3", "keys": {"alice": [KEYS["alice"].public], "bob": [KEYS["bob"].public]}}
    partial_rules = two.home / "partial_rules.json"
    partial_rules.write_text(json.dumps({"trust": partial_trust, "profile": two.profile}))

    srvs = []
    try:
        s1, b1 = _serve(pub.root)
        s2, b2 = _serve(pub.root)
        s3, b_crit = _serve(crit.root)
        s4, b_two = _serve(two.root)
        srvs = [s1, s2, s3, s4]

        out_dup = _reader(b1, "--with", b2, "--config", str(rules_path))
        out_a = _reader(b1, "--with", b_crit, "--config", str(rules_path))
        out_b = _reader(b2, "--with", b_crit, "--config", str(rules_path))
        out_two = _reader(b_two, "--with", b_crit, "--config", str(partial_rules))
    finally:
        for s in srvs:
            s.shutdown()
            s.server_close()

    o_dup = (out_dup.get("summary") or {}).get("overlay") or {}
    t_dup, p_dup, _ = OV.receiver(reader_trust, reader_profile, {b1: pub.trust, b2: pub.trust})
    exp_dup = OV.identity({b1: pub_snap, b2: pub_snap}, t_dup, p_dup, o_dup.get("code"), {b1: gid, b2: gid})
    exp_one = OV.identity({"pub": pub_snap}, t_dup, p_dup, o_dup.get("code"), {"pub": gid})

    o_a = (out_a.get("summary") or {}).get("overlay") or {}
    o_b = (out_b.get("summary") or {}).get("overlay") or {}
    t_ac, p_ac, _ = OV.receiver(reader_trust, reader_profile, {b1: pub.trust, b_crit: crit.trust})
    exp_ac = OV.identity({"pub": pub_snap, b_crit: crit_snap}, t_ac, p_ac, o_a.get("code"), {"pub": gid, b_crit: None})

    o_two = (out_two.get("summary") or {}).get("overlay") or {}
    t_two, p_two, _ = OV.receiver(partial_trust, two.profile, {b_two: two.trust, b_crit: crit.trust})
    exp_two = OV.identity({b_two: two_snap, b_crit: crit_snap}, t_two, p_two, o_two.get("code"), {b_two: None, b_crit: None})

    ok = (
        o_dup.get("identity") == exp_dup == exp_one
        and o_a.get("identity") == o_b.get("identity") == exp_ac
        and o_two.get("identity") == exp_two
    )
    if ok:
        print("ok F1 browser overlay keys the main store by its own rules@1 identity regardless of the reader's rules", flush=True)
        return True
    detail = {
        "dup": (o_dup.get("identity"), exp_dup),
        "renamed": (o_a.get("identity"), o_b.get("identity"), exp_ac),
        "two_lineages": (o_two.get("identity"), exp_two),
    }
    print(f"FAIL F1 browser overlay used reader-rules identity instead of store-own identity: {detail}", flush=True)
    return False


if __name__ == "__main__":
    sys.exit(0 if test_f1() else 1)
