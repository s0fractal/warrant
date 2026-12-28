#!/usr/bin/env python3
"""Review test F1: CIDR prefix signals that contain a known-good network must be challenged and reproduced."""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, relpath):
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def signal_text(source, target, reason="range ban"):
    return f"SIGNAL|Source:{source}|Src:{target}|Dst:-|Target:{target}|Reason:{reason}"


def check_pure(sc):
    cases = [
        ("ipv4 supernet /24 covering /29", "crowdsec", "10.251.0.0/24", ["10.251.0.40/29"], "reproduces"),
        ("ipv4 /29 covering narrower replayer /30", "crowdsec", "10.251.0.40/29", ["10.251.0.40/30"], "reproduces"),
        ("ipv4 /29 covering single-host /32", "crowdsec", "10.251.0.40/29", ["10.251.0.42/32"], "reproduces"),
        ("ipv6 /48 covering /64", "crowdsec", "2001:db8:1::/48", ["2001:db8:1:2::/64"], "reproduces"),
        ("host inside /29 control", "crowdsec", "10.251.0.42", ["10.251.0.40/29"], "reproduces"),
        ("disjoint ipv4 prefix control", "crowdsec", "10.251.0.48/29", ["10.251.0.40/29"], "does_not_reproduce"),
        ("different address family control", "crowdsec", "2001:db8:1::/48", ["10.251.0.40/29"], "does_not_reproduce"),
    ]
    for label, source, target, good_args, expected in cases:
        good = sc.networks(good_args)
        text = signal_text(source, target)
        if hasattr(sc, "signal_on_good"):
            got_match = sc.signal_on_good(text, source, good)
            want_match = expected == "reproduces"
            if got_match != want_match:
                return f"{label}: signal_on_good({target!r}, {good_args!r}) returned {got_match!r}, expected {want_match!r}"
        body = {
            "target": "verdict-v1",
            "source": source,
            "statement": f"{source} signalled {target}",
            "records": [{"seq": 0, "text": text}],
            "good": good_args,
        }
        got = sc.judge(body, {"source": source}, {0: text}, good)
        if got != expected:
            return f"{label}: judge returned {got!r}, expected {expected!r}"
    return None


def check_cli_with_warrant(sc):
    try:
        from warrant import keys as K
        from warrant import records as R
        from warrant.repo import Repo
        from warrant.store import Store
    except ImportError:
        return None

    bridge = load("shadow_bridge_review1", "scripts/shadow-bridge.py")
    fake_monitor = (
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "from pathlib import Path\n"
        "flag, path = sys.argv[1], Path(sys.argv[2])\n"
        "if flag == '--verify':\n"
        "    print('OK')\n"
        "    sys.exit(0)\n"
        "if flag == '--dump':\n"
        "    sys.stdout.write(path.with_suffix('.dump').read_text())\n"
        "    sys.exit(0)\n"
        "sys.exit(2)\n"
    )
    with tempfile.TemporaryDirectory() as td:
        base = Path(td).resolve()
        store = base / "node"
        dot = store / ".warrant"
        dot.mkdir(parents=True)
        actors = ("shadow-bridge", "alice", "replayer1")
        keys = {a: K.Key.generate() for a in actors}
        seeds = {}
        for a, k in keys.items():
            seeds[a] = base / f"{a}.seed"
            seeds[a].write_text(k.seed_hex() + "\n")
        (dot / "v3.json").write_text(json.dumps({
            "warrant": "repository/3",
            "repository": "node",
            "trust": {"warrant": "trust/3", "keys": {a: [k.public] for a, k in keys.items()}},
            "profile": {"warrant": "profile/3", "roles": {"schema/author": ["shadow-bridge"], "replayer": ["replayer1"]}},
        }))
        Store(dot).init()
        trust = Repo(store).config()[0]
        Store(dot).extend([R.record("schema", "shadow-bridge", 1_700_000_000, bridge.SCHEMA_BODY)],
                          keys["shadow-bridge"], trust)
        verdict_body = {
            "state": bridge.STATE,
            "source": "crowdsec",
            "verdict": "ELIGIBLE",
            "blocks": 3,
            "useful": 3,
            "regret": 0,
            "unknown": 0,
            "observed": 3,
            "policy": {"min_decisions": 1, "min_useful": 1, "max_regret_num": 1, "max_regret_den": 5},
            "audit": {"head": "ab" * 32, "first_seq": 0, "next_seq": 1, "segments": 1},
            "node": "sensor",
        }
        Store(dot).extend([R.record("entity", "shadow-bridge", 1_700_000_060, verdict_body, bridge.SCHEMA)],
                          keys["shadow-bridge"], trust)
        audit = base / "audit.log"
        sig = signal_text("crowdsec", "10.251.0.0/24")
        audit.with_suffix(".dump").write_text(f"0\t1700000000000\t{sig}\n")
        mon = base / "monitor"
        mon.write_text(fake_monitor)
        mon.chmod(0o755)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = sc.main([
                "file", "--store", str(store), "--actor", "alice", "--key", str(seeds["alice"]),
                "--verdicts-by", "shadow-bridge", "--source", "crowdsec",
                "--good", "10.251.0.40/29", "--audit", str(audit), "--monitor", str(mon),
            ])
        if rc != 0:
            return f"CLI file exited {rc}: {buf.getvalue().strip()}"
        filed = json.loads(buf.getvalue())
        if filed.get("filed") != 1:
            return f"CLI file did not challenge covering /24 prefix: {filed!r}"

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = sc.main([
                "replay", "--store", str(store), "--actor", "replayer1", "--key", str(seeds["replayer1"]),
                "--challenger", "alice", "--good", "10.251.0.40/30", "--audit", str(audit), "--monitor", str(mon),
            ])
        if rc != 0:
            return f"CLI replay exited {rc}: {buf.getvalue().strip()}"
        recs = Repo(store).report()["_recs"]
        verdicts = [r["body"]["verdict"] for r in recs.values()
                    if r["kind"] == "attest" and r["actor"] == "replayer1"]
        if verdicts != ["reproduces"]:
            return f"CLI replay attested {verdicts!r}, expected ['reproduces']"
    return None


def main():
    sc = load("source_challenge_review1", "scripts/source-challenge.py")
    err = check_pure(sc) or check_cli_with_warrant(sc)
    if err is not None:
        print(f"FAIL F1 {err}")
        return 1
    print("ok F1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
