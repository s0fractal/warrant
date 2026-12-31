#!/usr/bin/env python3
"""Review test for F1: shadow-bridge.py must not write the schema on a refused run."""
import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("shadow_bridge", ROOT / "scripts/shadow-bridge.py")
bridge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bridge)

HEAD = "ab" * 32
FAKE_MONITOR = """#!/usr/bin/env python3
import sys
from pathlib import Path
audit = Path(sys.argv[2])
sys.stdout.write(audit.read_text())
"""


def _ensure_warrant():
    """Use real warrant-graph when installed; otherwise install a faithful Warrant 3 shim."""
    try:
        from warrant import keys as K, records as R  # noqa: F401
        from warrant.repo import Repo, Failed  # noqa: F401
        from warrant.store import Store  # noqa: F401
        return K, R, Repo, Store
    except ModuleNotFoundError:
        pass

    def canon(obj):
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()

    def rid(rec):
        return hashlib.sha256(canon(rec)).hexdigest()

    class Failed(Exception):
        pass

    class Key:
        def __init__(self, seed_hex):
            self._seed = seed_hex
            self.public = hashlib.sha256(bytes.fromhex(seed_hex)).hexdigest()

        @classmethod
        def generate(cls):
            return cls(hashlib.sha256(f"{time.time_ns()}:{id(object())}".encode()).hexdigest())

        def seed_hex(self):
            return self._seed

    class Store:
        def __init__(self, dot):
            self.dot = Path(dot)

        def init(self):
            self.dot.mkdir(parents=True, exist_ok=True)
            (self.dot / "records.jsonl").touch()

    def make_record(kind, actor, at, body, schema=None, lineage=None, refs=None):
        rec = {"warrant": "3", "kind": kind, "actor": actor, "at": at, "prev": None, "body": body}
        if schema is not None:
            rec["schema"] = schema
        if lineage is not None:
            rec["lineage"] = lineage
        if refs is not None:
            rec["refs"] = refs
        return rec

    def load_key(path, root):
        p = Path(path).resolve()
        r = Path(root).resolve()
        if r == p or r in p.parents:
            raise Failed("a seed lives outside the store")
        return p.read_text().strip()

    class Repo:
        def __init__(self, store):
            self.root = Path(store).resolve()
            self.dot = self.root / ".warrant"

        def config(self):
            doc = json.loads((self.dot / "v3.json").read_text())
            return doc["trust"], doc["profile"], doc

        def _lines(self):
            p = self.dot / "records.jsonl"
            if not p.exists():
                return []
            return [json.loads(line)["record"] for line in p.read_text().splitlines() if line.strip()]

        def report(self):
            trust, profile, _ = self.config()
            recs = {}
            schemas = {}
            authors = set(profile.get("roles", {}).get("schema/author", []))
            for rec in self._lines():
                i = rid(rec)
                recs[i] = rec
                if rec["kind"] == "schema" and rec["actor"] in authors:
                    schemas[rec["body"]["name"]] = rec["body"]
            entities = {i: r for i, r in recs.items() if r["kind"] == "entity" and r.get("schema") in schemas}
            children = {}
            for i, r in entities.items():
                if r.get("lineage") is not None:
                    children.setdefault(r["lineage"], []).append(i)
            lineages = {}
            for root_id, r in entities.items():
                if r.get("lineage") is not None:
                    continue
                versions = []
                stack = [root_id]
                while stack:
                    cur = stack.pop()
                    versions.append(cur)
                    stack.extend(children.get(cur, []))
                leaves = [v for v in versions if not children.get(v)]
                leaf = leaves[0] if len(leaves) == 1 else None
                lineages[root_id] = {"schema": r["schema"], "versions": versions, "leaf": leaf}
            return {"schemas": schemas, "lineages": lineages, "_recs": recs,
                    "problems": [], "rejected": {}, "canonical": True}

        def file(self, actor, seed, records):
            if not records:
                return []
            trust, _, _ = self.config()
            pub = Key(seed).public
            if pub not in trust.get("keys", {}).get(actor, []):
                raise Failed(f"key is not one the store binds to {actor!r}")
            prev = None
            for rec in self._lines():
                if rec["actor"] == actor:
                    prev = rid(rec)
            now = int(time.time())
            out = []
            with (self.dot / "records.jsonl").open("a") as f:
                for rec in records:
                    r = dict(rec)
                    if not r.get("at"):
                        r["at"] = now
                    r["prev"] = prev
                    prev = rid(r)
                    f.write(json.dumps({"record": r, "sig": hashlib.sha256(seed.encode() + canon(r)).hexdigest()},
                                       sort_keys=True) + "\n")
                    out.append(prev)
            return out

    warrant_mod = types.ModuleType("warrant")
    keys_mod = types.ModuleType("warrant.keys")
    keys_mod.Key = Key
    records_mod = types.ModuleType("warrant.records")
    records_mod.record = make_record
    records_mod.rid = rid
    repo_mod = types.ModuleType("warrant.repo")
    repo_mod.Repo = Repo
    repo_mod.load_key = load_key
    repo_mod.Failed = Failed
    store_mod = types.ModuleType("warrant.store")
    store_mod.Store = Store
    warrant_mod.keys = keys_mod
    warrant_mod.records = records_mod
    warrant_mod.repo = repo_mod
    warrant_mod.store = store_mod
    for name, mod in [("warrant", warrant_mod), ("warrant.keys", keys_mod),
                      ("warrant.records", records_mod), ("warrant.repo", repo_mod),
                      ("warrant.store", store_mod)]:
        sys.modules[name] = mod
    return keys_mod, records_mod, Repo, Store


def sb_source(name):
    return {"source": name, "verdict": "ELIGIBLE", "blocks": 10, "useful": 9,
            "regret": 1, "unknown": 0, "observed": 10}


def sb_doc(sources):
    return {"format": bridge.FORMAT,
            "audit": {"head": HEAD, "first_seq": 0, "next_seq": 20, "segments": 1},
            "policy": {"min_decisions": 1, "min_useful": 1, "max_regret_num": 1, "max_regret_den": 5},
            "gaps": 0, "sources": sources}


def check_fresh_store_refusal(K, Repo, Store, label, doc):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        store = base / "node"
        dot = store / ".warrant"
        dot.mkdir(parents=True)
        key = K.Key.generate()
        (dot / "v3.json").write_text(json.dumps({
            "warrant": "repository/3", "repository": "node",
            "trust": {"warrant": "trust/3", "keys": {"shadow-bridge": [key.public]}},
            "profile": {"warrant": "profile/3", "roles": {"schema/author": ["shadow-bridge"]}},
        }))
        Store(dot).init()
        seed = base / "bridge.seed"
        seed.write_text(key.seed_hex())
        monitor = base / "monitor"
        monitor.write_text(FAKE_MONITOR)
        monitor.chmod(0o755)
        audit = base / "verdicts.json"
        audit.write_text(json.dumps(doc))

        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            status = bridge.main([
                "file", "--store", str(store), "--actor", "shadow-bridge",
                "--key", str(seed), "--gate", "1", "1", "1/5",
                "--audit", str(audit), "--monitor", str(monitor), "--node", "n1",
            ])
        recs = Repo(store).report()["_recs"]
        lines = [ln for ln in (dot / "records.jsonl").read_text().splitlines() if ln.strip()]
        if status == 0:
            return f"{label}: accepted invalid monitor output (exit 0)"
        if recs or lines:
            return f"{label}: refused run still wrote {len(lines)} record(s) to the store ({[r['kind'] for r in recs.values()]})"
    return None


def main():
    K, _, Repo, Store = _ensure_warrant()
    cases = [
        ("duplicate source", sb_doc([sb_source("suricata"), sb_source("suricata")])),
        ("too many sources", sb_doc([sb_source(f"d{i}") for i in range(bridge.MAX_SOURCES + 1)])),
    ]
    for label, doc in cases:
        err = check_fresh_store_refusal(K, Repo, Store, label, doc)
        if err is not None:
            print(f"FAIL F1 {err}")
            return 1
    print("ok F1 refused runs write nothing to a fresh store")
    return 0


if __name__ == "__main__":
    sys.exit(main())
