#!/usr/bin/env python3
"""Warrant's in-toto envelopes read by tools that are not Warrant's (docs/INTOTO.md, "What verifies with what").

Not a CI suite: it needs packages and a binary CI does not install. It imports nothing of this repository, so what it
checks is what a stranger's tools see. Run it with an interpreter that has `securesystemslib` and `in-toto`
(`pip install in-toto securesystemslib in-toto-attestation`), and with these on PATH, each case skipped without its own: `cosign`; `cosign`
and `crane` (its registry runs on this machine alone, in memory, for the length of the case); `go` (tests/interop_go: in-toto-golang and
go-witness, versions and digests in its go.mod and go.sum; the first run downloads them); `witness`:

    python3 tests/intoto_interop.py docs/intoto/vectors/acceptance-v1.json      # or record-v1.json: a stored line as it stands

Each case prints `ok`, `FAIL` or `skip`; exit 1 on any FAIL. Nothing is sent to a log or a registry of anybody else's."""
import base64
import contextlib
import copy
import hashlib
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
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
    # under the signer's id: another id alone would be refused before the key is tried (IO16)
    other = SSlibKey(v["signer"]["keyid"], "ed25519", "ed25519", {"public": v["other_public"]})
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


def keyid_case(v):
    try:
        from securesystemslib.dsse import Envelope
        from securesystemslib.signer import SSlibKey
    except ImportError as e:
        print(f"skip IO16 securesystemslib not installed ({e})")
        return
    try:
        Envelope.from_dict(v["envelope"]).verify([SSlibKey("0" * 64, "ed25519", "ed25519", {"public": v["signer"]["public"]})], 1)
        said = "verified"
    except Exception as e:  # noqa: BLE001
        said = str(e)
    check("IO16 the bound: securesystemslib passes over a signature whose keyid is not the id the right key was given under",
          "do not match threshold" in said, said)


def intoto_case(v):
    try:
        from in_toto.models.metadata import Envelope as ITEnvelope
    except ImportError as e:
        print(f"skip IO4 in-toto not installed ({e})")
        return
    try:
        env = ITEnvelope.from_dict(v["envelope"])
        stmt = json.loads(env.payload)
        check("IO4 in-toto's Envelope reads it as an in-toto Statement v1 of its predicate type",
              stmt["_type"] == "https://in-toto.io/Statement/v1" and stmt["predicateType"] == PREDICATE
              and {"sha256": v["target_id"]} in [x["digest"] for x in stmt["subject"]], stmt.get("predicateType"))
    except Exception as e:  # noqa: BLE001
        check("IO4 in-toto's Envelope reads it as an in-toto Statement v1 of its predicate type", False, repr(e))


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


def files(d, v):
    """The interop part of the vectors as files a tool reads: two keys, two envelopes, two targets."""
    (d / "key.pub").write_text(pem_ed25519(v["signer"]["public"]))
    (d / "other.pub").write_text(pem_ed25519(v["other_public"]))
    (d / "env.json").write_text(json.dumps(v["envelope"]))
    (d / "bad.json").write_text(json.dumps(v["tampered"]["envelope"]))
    (d / "target.json").write_bytes(base64.b64decode(v["target_blob"]))
    (d / "other.json").write_bytes(b"{}")


def told(*args, **kw):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, timeout=600, **kw)
    return r.returncode, r.stdout + r.stderr


@contextlib.contextmanager
def registry(crane):
    """An OCI registry in memory on a free port of this machine; ends with the case."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([crane, "registry", "serve", "--address", f"localhost:{port}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            with contextlib.suppress(OSError):
                urllib.request.urlopen(f"http://localhost:{port}/v2/", timeout=2)
                break
            time.sleep(0.1)
        yield f"localhost:{port}"
    finally:
        p.terminate()
        p.wait()


def cosign_registry_case(v):
    """`cosign verify-attestation` reads what is attached to an image. The record's canonical bytes are put in the registry as a manifest, so
    the image's digest is the record's id, and the envelope is attached to it as it is."""
    cosign, crane = shutil.which("cosign"), shutil.which("crane")
    if not cosign or not crane:
        print("skip IO9 cosign or crane not on PATH")
        return
    with tempfile.TemporaryDirectory() as d, registry(crane) as host:
        d = Path(d)
        files(d, v)

        def put(repo, blob, env):
            data = (d / blob).read_bytes()
            image = f"{host}/{repo}@sha256:{hashlib.sha256(data).hexdigest()}"
            urllib.request.urlopen(urllib.request.Request(f"http://{host}/v2/{repo}/manifests/{image.split('@')[1]}", data=data, method="PUT",
                                                          headers={"Content-Type": "application/vnd.oci.image.manifest.v1+json"}), timeout=30)
            rc, out = told(cosign, "attach", "attestation", "--attestation", d / env, image)
            if rc:
                raise RuntimeError(f"cosign attach attestation: {out[-300:]}")
            return image

        def verify(image, key="key.pub", typ=PREDICATE):
            return told(cosign, "verify-attestation", "--key", d / key, "--type", typ, "--insecure-ignore-tlog=true", image)
        right = put("record", "target.json", "env.json")
        rc, out = verify(right)
        check("IO9 cosign verify-attestation verifies it on the image whose manifest is the target record, in a registry on this machine",
              rc == 0 and v["envelope"]["payload"] in out, (rc, out[-300:]))
        got = {"another key": verify(right, key="other.pub"), "another predicate type": verify(right, typ=PREDICATE[:-1] + "2"),
               "a changed payload": verify(put("changed", "target.json", "bad.json")), "another subject": verify(put("subject", "other.json", "env.json"))}
        why = {"another key": "accepted signatures do not match", "another predicate type": "none of the attestations matched the predicate type",
               "a changed payload": "accepted signatures do not match", "another subject": "no matching subject digest found"}
        check("IO10 ... and refuses it, each for its own reason, under another key, as another type, with a changed payload and on another image",
              all(rc != 0 and why[k] in said for k, (rc, said) in got.items()), {k: (rc, said[-120:]) for k, (rc, said) in got.items()})


def go_case(v):
    go = shutil.which("go")
    if not go:
        print("skip IO11 go not on PATH")
        return
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        files(d, v)
        rc, out = told(go, "build", "-mod=readonly", "-o", d / "reader", ".", cwd=Path(__file__).resolve().parent / "interop_go")
        if rc:
            check("IO11 the Go reader builds", False, out[-300:])
            return

        def run(env="env.json", key="key.pub", keyid=v["signer"]["keyid"], subject=v["target_id"]):
            rc, out = told(d / "reader", d / key, keyid, subject, d / env)
            return dict(x.split(": ", 1) for x in out.splitlines() if ": " in x) if rc == 0 else {"rc": rc, "said": out}
        libs = ("in-toto-golang", "go-witness")
        ok = run()
        check("IO11 in-toto-golang's verifier with in-toto's Go statement, and go-witness, each verify the envelope and find its subject",
              all(ok.get(x) == "verified" for x in libs), ok)
        got = {"another key": run(key="other.pub"), "a changed payload": run(env="bad.json"), "another subject": run(subject="0" * 64)}
        check("IO12 ... and each refuses it under another key, with a changed payload and for another subject",
              all(g.get(x, "").startswith("refused") for g in got.values() for x in libs), got)
        unnamed = run(keyid="")
        check("IO13 the bound: in-toto-golang passes over a signature whose keyid is not the key's own, so the key is given under Warrant's id",
              unnamed.get("in-toto-golang", "").startswith("refused") and unnamed.get("go-witness") == "verified", unnamed)
        check("IO14 the bound: in-toto-golang's LoadMetadata takes a link or a layout and no other statement",
              "not link or layout" in ok.get("in-toto-golang LoadMetadata", ""), ok)


def witness_case(v):
    """`witness verify` weighs a policy over collections of its own predicate type and takes no other statement, whoever wrote it. This case
    keeps the claim of docs/INTOTO.md honest: when a version of witness takes one, it fails and the page is due for a change."""
    witness, openssl = shutil.which("witness"), shutil.which("openssl")
    if not witness or not openssl:
        print("skip IO15 witness or openssl not on PATH")
        return
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        files(d, v)
        pem = (d / "key.pub").read_bytes()
        keyid = hashlib.sha256(pem).hexdigest()
        (d / "policy.json").write_text(json.dumps({
            "expires": "2099-01-01T00:00:00Z", "publickeys": {keyid: {"keyid": keyid, "key": base64.b64encode(pem).decode()}},
            "steps": {"accept": {"name": "accept", "functionaries": [{"type": "publickey", "publickeyid": keyid}], "attestations": []}}}))
        for args in ((openssl, "genpkey", "-algorithm", "ed25519", "-out", d / "policy.pem"),
                     (openssl, "pkey", "-in", d / "policy.pem", "-pubout", "-out", d / "policy.pub"),
                     (witness, "sign", "-f", d / "policy.json", "-k", d / "policy.pem", "-o", d / "policy.signed", "-t",
                      "https://witness.testifysec.com/policy/v0.1")):
            rc, out = told(*args, cwd=d)
            if rc:
                check("IO15 a witness policy can be signed", False, out[-300:])
                return
        rc, out = told(witness, "verify", "-p", d / "policy.signed", "-k", d / "policy.pub", "-a", d / "env.json", "-s", "sha256:" + v["target_id"], cwd=d)
        check("IO15 the bound: the command `witness verify` takes collections of witness's own type alone, and says so of an acceptance",
              rc != 0 and "not a collection predicate type" in out, (rc, out[-300:]))


def versions():
    """What these runs were made with, for the record."""
    out = [f"python {sys.version.split()[0]}"]
    for name, args in (("cosign", ["version"]), ("crane", ["version"]), ("go", ["version"]), ("witness", ["version"])):
        if shutil.which(name):
            said = told(name, *args)[1]
            out.append(next((" ".join(x.split()) for x in said.splitlines() if "GitVersion" in x), " ".join(said.split()[:4])) if name == "cosign"
                       else f"{name} {' '.join(said.split()[-2:] if name == 'go' else said.split()[-1:])}")
    from importlib import metadata
    for name in ("securesystemslib", "in-toto", "in-toto-attestation"):
        with contextlib.suppress(metadata.PackageNotFoundError):
            out.append(f"{name} {metadata.version(name)}")
    print("with " + "; ".join(out))


def main(argv):
    global PREDICATE
    v = json.loads(Path(argv[0] if argv else "docs/intoto/vectors/acceptance-v1.json").read_text())["interop"]
    PREDICATE = v.get("predicate_type", PREDICATE)
    versions()
    for case in (sslib_case, keyid_case, intoto_case, attestation_case, cosign_case, cosign_registry_case, go_case, witness_case):
        case(copy.deepcopy(v))            # securesystemslib's from_dict takes members out of the dict it reads
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
