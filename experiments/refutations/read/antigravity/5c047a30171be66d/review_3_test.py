"""F3: Non-JSON constants (NaN, Infinity, -Infinity) in a witness term must be refused as FORMAT by check.py."""
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHECKER = ROOT / "experiments" / "witness" / "check.py"
sys.path.insert(0, str(ROOT / "verify"))
import minds_verify as MV  # noqa: E402


def make_chain_and_term(repo: pathlib.Path) -> dict[str, object]:
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for k, v in (("user.name", "review"), ("user.email", "review@invalid")):
        subprocess.run(["git", "-C", str(repo), "config", k, v], check=True)
    sk = hashlib.sha256(b"review-witness-key").digest()
    pk = MV.ed25519_pubkey(sk)
    atoms = dict(MV.STD_SCHEMA_ATOMS)

    def put(raw: bytes) -> bytes:
        h = MV.sha256(raw)
        atoms[h] = raw
        return h

    hvec_pk = put(MV.atom_hvec([pk]))
    pol = put(MV.atom_pol1(1, hvec_pk))
    scope = MV.Cell(
        MV.H_SCHEMA["scope"],
        put(MV.atom_utf8("proj/SCOPE")),
        put(MV.atom_utf8("proj")),
        slots=(pol, pol, MV.H_LENS_KERNEL),
    )
    decision = MV.Cell(
        MV.H_SCHEMA["decision"],
        put(MV.atom_utf8("proj/decision/d")),
        put(MV.atom_utf8("d")),
        slots=(MV.H_PROVISIONAL, MV.H_EMPTY, MV.H_EMPTY, pol),
    )
    verdict = MV.Cell(
        MV.H_SCHEMA["verdict"],
        put(MV.atom_utf8("proj/v/1")),
        decision.id,
        h_attests=put(MV.atom_hvec([decision.id])),
        slots=(MV.H_EMPTY, MV.H_ATTESTED, put(MV.atom_utf8("ver1"))),
    )
    s_sc = MV.Seal.sign(sk, scope.id, scope.id)
    s_d = MV.Seal.sign(sk, decision.id, scope.id)
    s_v = MV.Seal.sign(sk, verdict.id, scope.id)
    cells = [*MV.STD_SCHEMAS.values(), scope, decision, verdict]
    seals = [s_sc, s_d, s_v]

    lines: list[str] = []
    for kind, objs in (
        ("atoms", list(atoms.items())),
        ("cells", [(c.id, c.encode()) for c in cells]),
        ("seals", [(s.id, s.encode()) for s in seals]),
    ):
        for h, raw in objs:
            oid = subprocess.run(
                ["git", "-C", str(repo), "hash-object", "-w", "--stdin"],
                input=raw,
                capture_output=True,
                check=True,
            ).stdout.decode().strip()
            hx = h.hex()
            lines.append(f"100644 {oid}\tcas/{kind}/{hx[:2]}/{hx[2:]}\n")
    subprocess.run(
        ["git", "-C", str(repo), "update-index", "--add", "--index-info"],
        input="".join(lines).encode(),
        check=True,
    )
    tree = subprocess.run(
        ["git", "-C", str(repo), "write-tree"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    tip = subprocess.run(
        ["git", "-C", str(repo), "commit-tree", tree, "-m", "init"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return {
        "format": "minds.witness.held@1",
        "scope": "proj",
        "tip": tip,
        "decision": decision.id.hex(),
        "cone": [decision.id.hex(), verdict.id.hex()],
        "endorsements": [{"verdict": verdict.id.hex(), "seal": s_v.id.hex()}],
    }


def main() -> int:
    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        repo = pathlib.Path(tmp) / "repo"
        term = make_chain_and_term(repo)
        term_path = pathlib.Path(tmp) / "term.json"
        base = json.dumps(term)

        # Sanity check: valid JSON witness term is HELD (exit 0)
        term_path.write_bytes(base.encode("utf-8"))
        ok_run = subprocess.run(
            [sys.executable, "-I", str(CHECKER), str(repo), str(term_path)],
            capture_output=True,
            text=True,
        )
        if ok_run.returncode != 0 or json.loads(ok_run.stdout).get("result") != "HELD":
            print(f"FAIL F3 baseline valid term was not HELD: rc={ok_run.returncode} out={ok_run.stdout!r}")
            return 1

        for tok in ("NaN", "Infinity", "-Infinity"):
            raw = (base[:-1] + f', "extra": {tok}}}').encode("utf-8")
            term_path.write_bytes(raw)
            r = subprocess.run(
                [sys.executable, "-I", str(CHECKER), str(repo), str(term_path)],
                capture_output=True,
                text=True,
            )
            out = json.loads(r.stdout) if r.stdout.strip() else {}
            if r.returncode != 1 or out.get("result") != "REFUSED" or out.get("code") != "FORMAT":
                failures.append(
                    f"term with {tok}: expected exit 1 REFUSED/FORMAT, "
                    f"got exit {r.returncode} out={out!r} stderr={r.stderr.strip()!r}"
                )
    if failures:
        print(f"FAIL F3 {failures[0]}")
        return 1
    print("ok F3")
    return 0


if __name__ == "__main__":
    sys.exit(main())
