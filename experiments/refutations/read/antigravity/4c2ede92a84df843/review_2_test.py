"""Review test F2: impl-js/warrant.mjs notChecked must match guard.match with Python equality (pyEq), as the engine and drift.counted do."""
import functools
import http.server
import json
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from warrant import drift as D          # noqa: E402
from warrant import engine as E         # noqa: E402
from warrant import store as ST         # noqa: E402
from world import Repo                  # noqa: E402


def _serve(directory):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(directory)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def _run_json(*cmd):
    p = subprocess.run(list(cmd), capture_output=True, text=True, check=False, timeout=120)
    if p.returncode != 0 or not p.stdout.strip():
        return {"_error": f"rc={p.returncode} stderr={p.stderr[-300:]}"}
    return json.loads(p.stdout)


def main():
    r = Repo()
    # Guard matches integer 1; bob accepts with boolean True and pins a file.
    # Both Python engine and JS engine (View.attested via pyEq) count this attest, and Python drift.not_checked
    # lowers reliance to PINS_NOT_CHECKED. Every JS no-checkout reader must agree.
    g = {"quorum": 1, "roles": ["roadmap/acceptor"], "match": {"verdict": "accept", "ok": 1}, "requires": []}
    v = r.put("alice", "entity", {"state": "done", "statement": "pinned with int/bool match", "serves": []},
              schema="obligation@1", guard=g)
    r.put("bob", "attest", {"target": v, "verdict": "accept", "ok": True, "files": {"a.py": "0" * 40}}, refs=[v])

    doc = json.loads((r.dot / "v3.json").read_text())
    view = E.View(ST.Store(r.dot).snapshot(), doc["trust"], doc["profile"])
    py = view.report()
    py["_recs"], py["_basis"] = view.recs, view.basis
    D.not_checked(py)
    py_rel = py["lineages"][v]["reliance"]

    raw_lines = [ln.decode() for ln in (r.dot / "records.jsonl").read_bytes().splitlines() if ln]
    pkg = {"warrant": "package/3", "roots": [v], "lines": raw_lines, "blobs": {}}

    js = str(ROOT / "impl-js" / "warrant.mjs")
    rd = str(ROOT / "impl-js" / "read.mjs")
    with tempfile.TemporaryDirectory() as d:
        pkg_path = Path(d) / "pkg.json"
        pkg_path.write_text(json.dumps(pkg))
        assess = _run_json("node", js, "assess", "--store", str(r.dot), "--config", str(r.dot / "v3.json"))
        verify = _run_json("node", js, "verify", str(pkg_path), "--config", str(r.dot / "v3.json"))
        srv, base = _serve(r.root)
        try:
            read_full = _run_json("node", rd, "--base", base)
            read_sum = _run_json("node", rd, "--base", base, "--summary")
        finally:
            srv.shutdown()

    got = {
        "python": py_rel,
        "assess": (assess.get("lineages") or {}).get(v, {}).get("reliance"),
        "verify": (((verify.get("roots") or {}).get(v) or {}).get("lineage") or {}).get("reliance"),
        "read": (read_full.get("lineages") or {}).get(v, {}).get("reliance"),
        "read --summary": ((read_sum.get("lineages") or {}).get(v) or [None, None])[1],
    }
    ok = all(val == "PINS_NOT_CHECKED" for val in got.values())
    if ok:
        print("ok F2 JS no-checkout readers agree with Python drift.not_checked on pyEq guard.match (PINS_NOT_CHECKED)")
        return 0
    print(f"FAIL F2 JS no-checkout readers missed pinned acceptance under pyEq guard.match: {got}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
