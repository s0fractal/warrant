"""F2: Non-JSON constants (NaN, Infinity, -Infinity) in a bundle must be refused by minds_verify.py (exit 2)."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
VERIFIER = ROOT / "verify" / "minds_verify.py"
sys.path.insert(0, str(ROOT / "verify"))
import minds_verify as MV  # noqa: E402


def make_projection_bundle() -> tuple[dict[str, object], str]:
    sk = b"\x07" * 32
    pk = MV.ed25519_pubkey(sk)
    hvec = MV.atom_hvec([pk])
    pol = MV.atom_pol1(1, MV.sha256(hvec))
    tip = MV.atom_utf8("a" * 40)
    slot = MV.atom_utf8("minds/proj/1")
    pcell = MV.Cell(
        h_schema=MV.H_SCHEMA["projection"],
        h_slot_name=MV.sha256(slot),
        h_payload=MV.H_EMPTY,
        slots=(MV.sha256(tip), MV.H_LENS_KERNEL, MV.H_EMPTY, MV.H_EMPTY, MV.sha256(pol)),
    )
    seal = MV.Seal.sign(sk, pcell.id, MV.H_EMPTY)
    bundle: dict[str, object] = {
        "format": MV.BUNDLE_FORMAT,
        "cell": pcell.encode().hex(),
        "atoms": [tip.hex(), pol.hex(), hvec.hex()],
        "seals": [seal.encode().hex()],
    }
    return bundle, pk.hex()


def main() -> int:
    bundle, pk_hex = make_projection_bundle()
    base = json.dumps(bundle)
    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        bundle_path = pathlib.Path(tmp) / "bundle.json"

        # Sanity check: valid JSON bundle is accepted by inspect-projection (exit 0)
        bundle_path.write_bytes(base.encode("utf-8"))
        ok_run = subprocess.run(
            [sys.executable, "-I", str(VERIFIER), "inspect-projection", str(bundle_path)],
            capture_output=True,
            text=True,
        )
        if ok_run.returncode != 0:
            print(f"FAIL F2 baseline valid projection bundle did not exit 0: {ok_run.returncode} {ok_run.stderr.strip()}")
            return 1

        for tok in ("NaN", "Infinity", "-Infinity"):
            raw = (base[:-1] + f', "extra": {tok}}}').encode("utf-8")
            bundle_path.write_bytes(raw)
            for cmd, extra in (
                ("inspect-projection", []),
                ("verify-projection", ["--require", pk_hex]),
            ):
                r = subprocess.run(
                    [sys.executable, "-I", str(VERIFIER), cmd, str(bundle_path), *extra],
                    capture_output=True,
                    text=True,
                )
                if r.returncode != 2 or r.stdout.strip():
                    failures.append(
                        f"{cmd} with {tok}: expected exit 2 with empty stdout, "
                        f"got exit {r.returncode} stdout={r.stdout.strip()[:80]!r} stderr={r.stderr.strip()!r}"
                    )
    if failures:
        print(f"FAIL F2 {failures[0]}")
        return 1
    print("ok F2")
    return 0


if __name__ == "__main__":
    sys.exit(main())
