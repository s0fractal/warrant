#!/usr/bin/env python3
"""Warrant's in-toto envelopes read by tools that are not Warrant's (docs/INTOTO.md, "What verifies with what").

Not a CI suite: it needs packages and a binary CI does not install. It imports nothing of this repository, so what it
checks is what a stranger's tools see. Run it with an interpreter that has `securesystemslib` and `in-toto`
(`pip install in-toto securesystemslib in-toto-attestation`), and with `cosign` on PATH for the cosign case (skipped otherwise):

    python3 tests/intoto_interop.py docs/intoto/vectors/acceptance-v1.json

Each case prints `ok`, `FAIL` or `skip`; exit 1 on any FAIL."""
import base64
import copy
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PREDICATE = "https://github.com/s0fractal/warrant/blob/master/docs/INTOTO.md#acceptance-v1"
FAILED = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": {str(detail)[:300]}"), flush=True)
    if not ok:
        FAILED.append(name)


def pem_ed25519(public_hex):
    """The SubjectPublicKeyInfo PEM of a raw Ed25519 public key (RFC 8410), written by hand: no library of ours."""
    der = bytes.fromhex("302a300506032b6570032100") + bytes.fromhex(public_hex)
    b = base64.b64encode(der).decode()
    return f"-----BEGIN PUBLIC KEY-----\n{b}\n-----END PUBLIC KEY-----\n"


def sslib_case(v):
    try:
        from securesystemslib.dsse import Envelope
        from securesystemslib.signer import SSlibKey
    except ImportError as e:
        print(f"skip IO1 securesystemslib not installed ({e})")
        return
    key = SSlibKey(v["signer"]["keyid"], "ed25519", "ed25519", {"public": v["signer"]["public"]})
    env = Envelope.from_dict(v["envelope"])
    try:
        got = env.verify([key], 1)
        check("IO1 securesystemslib's DSSE verifies the envelope under the exporter's Ed25519 key", key.keyid in got, got)
    except Exception as e:  # noqa: BLE001 - any refusal is the finding
        check("IO1 securesystemslib's DSSE verifies the envelope under the exporter's Ed25519 key", False, repr(e))
    other = SSlibKey("0" * 64, "ed25519", "ed25519", {"public": v["other_public"]})
    try:
        env.verify([other], 1)
        check("IO2 ... and refuses it under another key", False, "verified")
    except Exception:  # noqa: BLE001
        check("IO2 ... and refuses it under another key", True)
    bad = Envelope.from_dict(v["tampered"]["envelope"])
    try:
        bad.verify([key], 1)
        check("IO3 ... and refuses a payload changed after signing", False, "verified")
    except Exception:  # noqa: BLE001
        check("IO3 ... and refuses a payload changed after signing", True)


def intoto_case(v):
    try:
        from in_toto.models.metadata import Envelope as ITEnvelope
    except ImportError as e:
        print(f"skip IO4 in-toto not installed ({e})")
        return
    try:
        env = ITEnvelope.from_dict(v["envelope"])
        stmt = json.loads(env.payload)
        check("IO4 in-toto's Envelope reads it as an in-toto Statement v1 of the acceptance-v1 predicate",
              stmt["_type"] == "https://in-toto.io/Statement/v1" and stmt["predicateType"] == PREDICATE
              and {"sha256": v["target_id"]} in [x["digest"] for x in stmt["subject"]], stmt.get("predicateType"))
    except Exception as e:  # noqa: BLE001
        check("IO4 in-toto's Envelope reads it as an in-toto Statement v1 of the acceptance-v1 predicate", False, repr(e))


def attestation_case(v):
    try:
        from google.protobuf import json_format
        from in_toto_attestation.v1 import statement_pb2
        from in_toto_attestation.v1.statement import Statement
    except ImportError as e:
        print(f"skip IO8 in-toto-attestation not installed ({e})")
        return
    payload = base64.b64decode(v["envelope"]["payload"])
    try:
        Statement.copy_from_pb(json_format.Parse(payload, statement_pb2.Statement())).validate()
        check("IO8 in-toto-attestation's Statement v1 validates the payload, its subjects' digests included", True)
    except Exception as e:  # noqa: BLE001
        check("IO8 in-toto-attestation's Statement v1 validates the payload, its subjects' digests included", False, repr(e))


def cosign_case(v):
    cosign = shutil.which("cosign")
    if not cosign:
        print("skip IO5 cosign not on PATH")
        return
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "key.pub").write_text(pem_ed25519(v["signer"]["public"]))
        (d / "env.json").write_text(json.dumps(v["envelope"]))
        (d / "target.json").write_bytes(base64.b64decode(v["target_blob"]))
        (d / "other.json").write_bytes(b"{}")
        (d / "bad.json").write_text(json.dumps(v["tampered"]["envelope"]))

        def run(env, blob, typ=PREDICATE):
            return subprocess.run([cosign, "verify-blob-attestation", "--key", str(d / "key.pub"), "--signature", str(d / env),
                                   "--type", typ, "--insecure-ignore-tlog=true", str(d / blob)],
                                  capture_output=True, text=True, timeout=120)
        r = run("env.json", "target.json")
        check("IO5 cosign verify-blob-attestation verifies it, offline, with the exporter's key and the target record's "
              "canonical bytes as the blob", r.returncode == 0, r.stderr or r.stdout)
        r = run("env.json", "other.json")
        check("IO6 ... and refuses it for a blob that is not the target record", r.returncode != 0, r.stdout)
        r = run("bad.json", "target.json")
        check("IO7 ... and refuses a payload changed after signing", r.returncode != 0, r.stdout)


def main(argv):
    v = json.loads(Path(argv[0] if argv else "docs/intoto/vectors/acceptance-v1.json").read_text())["interop"]
    for case in (sslib_case, intoto_case, attestation_case, cosign_case):
        case(copy.deepcopy(v))            # securesystemslib's from_dict takes members out of the dict it reads
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
