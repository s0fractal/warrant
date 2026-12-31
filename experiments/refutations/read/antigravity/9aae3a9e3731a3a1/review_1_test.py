#!/usr/bin/env python3
"""Review test F1: deeply nested JSON bundles must be refused (exit 2), not crash (exit 3)."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def check_cli(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return proc.returncode, proc.stderr.strip().splitlines()[0] if proc.stderr.strip() else ""


def main() -> int:
    failures: list[str] = []
    node = shutil.which("node")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        py_cases = [
            ("arr-20000", b"[" * 20_000 + b"]" * 20_000),
            ("obj-20000", b'{"a":' * 20_000 + b"1" + b"}" * 20_000),
            ("arr-250000", b"[" * 250_000 + b"]" * 250_000),
        ]
        js_cases = [
            ("arr-5000", b"[" * 5_000 + b"]" * 5_000),
            ("obj-5000", b'{"a":' * 5_000 + b"1" + b"}" * 5_000),
            ("arr-20000", b"[" * 20_000 + b"]" * 20_000),
        ]
        files: dict[str, str] = {}
        for name, data in py_cases + js_cases:
            if name not in files:
                p = tmp_dir / f"{name}.json"
                p.write_bytes(data)
                files[name] = str(p)

        py_script = str(ROOT / "verify" / "minds_verify.py")
        js_script = str(ROOT / "verify" / "minds_verify.mjs")

        for name, _ in py_cases:
            path = files[name]
            for argv in (["inspect-projection", path], ["judge-fraud", path], ["verify-extends", path, path]):
                code, err = check_cli([sys.executable, "-B", py_script, *argv])
                if code != 2:
                    failures.append(f"minds_verify.py {argv[0]} {name}: exit {code} ({err[:80]})")

        if node is not None:
            for name, _ in js_cases:
                path = files[name]
                for argv in (["inspect-projection", path], ["judge-fraud", path], ["verify-extends", path, path]):
                    code, err = check_cli([node, js_script, *argv])
                    if code != 2:
                        failures.append(f"minds_verify.mjs {argv[0]} {name}: exit {code} ({err[:80]})")

    if failures:
        print(f"FAIL F1 {len(failures)} crash(es), first: {failures[0]}")
        return 1
    print("ok F1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
