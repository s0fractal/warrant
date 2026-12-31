#!/usr/bin/env python3
"""Review test F2: read_chain must not split monitor --dump lines on Unicode U+2028/U+2029."""
import importlib.util
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, relpath):
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FAKE_MONITOR = """#!/usr/bin/env python3
import sys
from pathlib import Path
flag, path = sys.argv[1], Path(sys.argv[2])
if flag == "--verify":
    print("OK")
    sys.exit(0)
if flag == "--dump":
    sys.stdout.buffer.write(path.with_suffix(".dump").read_bytes())
    sys.exit(0)
sys.exit(2)
"""


def main():
    sc = load("source_challenge_review2", "scripts/source-challenge.py")
    rec0 = "SIGNAL|Source:stand-ids|Src:10.251.0.42|Dst:-|Target:10.251.0.42|Reason:line\u2028sep"
    rec1 = "CLIENT_LOG|Message:para\u2029sep"
    rec2 = "SIGNAL|Source:stand-ids|Src:10.251.0.41|Dst:-|Target:10.251.0.41|Reason:plain"

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        mon = base / "monitor"
        mon.write_text(FAKE_MONITOR)
        mon.chmod(0o755)
        audit = base / "audit.log"
        dump_text = (
            f"0\t1700000000000\t{rec0}\n"
            f"1\t1700000000001\t{rec1}\n"
            f"2\t1700000000002\t{rec2}\n"
        )
        audit.with_suffix(".dump").write_bytes(dump_text.encode("utf-8"))
        try:
            chain = sc.read_chain(str(mon), str(audit))
        except sc.Refused as e:
            print(f"FAIL F2 read_chain refused valid dump containing U+2028/U+2029: {e}")
            return 1
        expected = {0: rec0, 1: rec1, 2: rec2}
        if chain != expected:
            print(f"FAIL F2 read_chain returned {chain!r}, expected {expected!r}")
            return 1

        # Negative control: an actually malformed line must still be refused.
        audit.with_suffix(".dump").write_bytes(b"not-a-dump-line\n")
        try:
            sc.read_chain(str(mon), str(audit))
        except sc.Refused:
            pass
        else:
            print("FAIL F2 read_chain accepted a malformed dump line")
            return 1

    print("ok F2")
    return 0


if __name__ == "__main__":
    sys.exit(main())
