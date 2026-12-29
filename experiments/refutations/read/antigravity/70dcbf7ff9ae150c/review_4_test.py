#!/usr/bin/env python3
"""Review test F4: a store path with an unencodable lone surrogate is refused at config time, not raised on resolve."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get("WARRANT_IMPL") or str(ROOT))

from warrant import pilot as PL  # noqa: E402


def main():
    tmp = Path(tempfile.mkdtemp(prefix="warrant-review-pilot-"))
    try:
        # Control: a valid store config resolves cleanly to MISSING on an absent object.
        base = {"receiver": PL.RECEIVER, "stores": [{"layout": "blobs", "path": str(tmp)}]}
        ctrl = PL.Receiver.from_config(base).resolve("sigma-state:" + "0" * 64)

        bad_path = str(tmp) + "/bad\ud800dir"
        results = {}
        for label, build in (
            ("from_config blobs", lambda: PL.Receiver.from_config(
                dict(base, stores=[{"layout": "blobs", "path": bad_path}]))),
            ("from_config fanout", lambda: PL.Receiver.from_config(
                dict(base, stores=[{"layout": "fanout", "path": bad_path}]))),
            ("BlobDir", lambda: PL.BlobDir(bad_path)),
            ("FanoutDir", lambda: PL.FanoutDir(bad_path)),
        ):
            try:
                build()
                results[label] = "accepted"
            except ValueError:
                results[label] = "refused"

        ok = ctrl.get("code") == "MISSING" and all(v == "refused" for v in results.values())
        if ok:
            print("ok F4 store paths with unencodable lone surrogates are refused as ValueError before use")
            return 0
        print(f"FAIL F4 unencodable surrogate store path accepted at config time: {results}")
        return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
