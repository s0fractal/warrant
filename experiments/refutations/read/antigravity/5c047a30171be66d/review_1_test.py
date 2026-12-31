"""F1: Non-object JSON bundles must be refused by minds_verify.py with exit 2, not crash with exit 3."""
from __future__ import annotations

import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
VERIFIER = ROOT / "verify" / "minds_verify.py"
DUMMY_PK = "11" * 32


def main() -> int:
    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        bundle_path = pathlib.Path(tmp) / "bundle.json"
        cases = [
            ("inspect-attestation", [], b"[]"),
            ("verify-attestation", ["--require", DUMMY_PK], b"[]"),
            ("inspect-projection", [], b"[]"),
            ("verify-projection", ["--require", DUMMY_PK], b"[]"),
            ("inspect-attestation", [], b"null"),
            ("inspect-projection", [], b"123"),
        ]
        for cmd, extra, raw in cases:
            bundle_path.write_bytes(raw)
            r = subprocess.run(
                [sys.executable, "-I", str(VERIFIER), cmd, str(bundle_path), *extra],
                capture_output=True,
                text=True,
            )
            if r.returncode != 2 or r.stdout.strip():
                failures.append(
                    f"{cmd} on {raw.decode()}: expected exit 2 with empty stdout, "
                    f"got exit {r.returncode} stdout={r.stdout.strip()!r} stderr={r.stderr.strip()!r}"
                )
    if failures:
        print(f"FAIL F1 {failures[0]}")
        return 1
    print("ok F1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
