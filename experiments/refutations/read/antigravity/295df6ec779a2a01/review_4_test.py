"""Review finding F4: among multiple stale acceptances, drift breaks ties by record id instead of the newest acceptance."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from world import KEYS, Repo, git  # noqa: E402
from warrant import claims as CL  # noqa: E402
from warrant import drift as D  # noqa: E402
from warrant import records as R  # noqa: E402
from warrant import repo as RP  # noqa: E402

CHECKER_KEY = KEYS["dave"]
TEST_V1 = 'def check(n): print("ok   " + n)\ncheck("Q1 held")\n# v1\n'
TEST_V2 = 'def check(n): print("ok   " + n)\ncheck("Q1 held")\n# v2\n'
HARNESS = (
    'import json, sys\n'
    'from pathlib import Path\n'
    'if "--list" in sys.argv:\n'
    '    print(json.dumps({"Z1": ["lib/code.py", "tests/q_test.py", ["Q1"]]}))\n'
    'else:\n'
    '    Path(sys.argv[sys.argv.index("--matrix") + 1]).write_text(json.dumps({"rows": [{"id": "Z1", "outcome": "KILLED"}]}))\n'
)


def accept_at(r, L, body, commit, at):
    known = CL.harness(r.root)
    files = CL.files_of(body, r.root, known, CL.blobs(r.root, commit))
    att = {
        "target": L, "verdict": "accept", "commit": commit,
        "tree": git(r.root, "rev-parse", f"{commit}^{{tree}}"),
        "code": "a" * 64, "env": {"python": "3.11.0", "cryptography": "46.0.0"},
        "witnesses": body["witnesses"], "mutants": body["mutants"], "files": files,
    }
    return r.store.append(R.record("attest", CL.CHECKER, at, att, refs=[L]), CHECKER_KEY, r.trust)


def main():
    # Find deterministic timestamps where the older acceptance's record id sorts before the newer acceptance's.
    r = Repo()
    r.trust["keys"][CL.CHECKER] = [CHECKER_KEY.public]
    r.profile["roles"]["claim/verifier"] = sorted(["carol", CL.CHECKER])
    r.write_config()
    (r.root / "docs").mkdir()
    (r.root / "docs" / "SPEC.md").write_text("A thing MUST hold.\n")
    (r.root / "tests").mkdir()
    (r.root / "tests" / "q_test.py").write_text(TEST_V1)
    (r.root / "tests" / "mutants.py").write_text(HARNESS)
    (r.dot / "claims.json").write_text(json.dumps({
        "warrant": CL.CONFIG, "source": "docs/SPEC.md", "retired": [],
        "witnesses": ["tests/*_test.py"], "mutants": "tests/mutants.py",
    }) + "\n")
    (r.root / "lib").mkdir()
    (r.root / "lib" / "code.py").write_text("X = 1\n")
    body = {
        "state": "backed", "id": "C-1", "source": "docs/SPEC.md", "section": "1",
        "text": "A thing MUST hold.", "witnesses": ["q_test:Q1"], "mutants": ["Z1"],
    }
    L = r.entity("alice", "claim@1", body)
    git(r.root, "init", "-q", "-b", "master")
    c0 = r.commit("v1")
    a0 = accept_at(r, L, body, c0, 1_800_000_001)
    r.commit("accepted at c0")

    (r.root / "lib" / "code.py").write_text("X = 2\n")
    (r.root / "tests" / "q_test.py").write_text(TEST_V2)
    c1 = r.commit("v2 changes both files")
    # Pick a strictly later timestamp whose chained record id sorts after a0 (deterministic search).
    t1 = 1_800_000_010
    while True:
        probe_files = CL.files_of(body, r.root, CL.harness(r.root), CL.blobs(r.root, c1))
        probe = R.record("attest", CL.CHECKER, t1, {
            "target": L, "verdict": "accept", "commit": c1,
            "tree": git(r.root, "rev-parse", f"{c1}^{{tree}}"),
            "code": "a" * 64, "env": {"python": "3.11.0", "cryptography": "46.0.0"},
            "witnesses": body["witnesses"], "mutants": body["mutants"], "files": probe_files,
        }, refs=[L], prev=a0)
        if R.rid(probe) > a0:
            break
        t1 += 1
    a1 = accept_at(r, L, body, c1, t1)
    assert a0 < a1
    r.commit("accepted at c1")

    (r.root / "lib" / "code.py").write_text("X = 3\n")
    c2 = r.commit("v3 changes only lib/code.py")

    d = D.drift(RP.Repo(r.root).report(), r.root)[L]
    by_path = {f["path"]: f for f in d["files"]}
    ok = (d["verdict"] == "CHANGED"
          and d["commit"] == c1
          and by_path.get("tests/q_test.py", {}).get("verdict") == "UNCHANGED"
          and by_path.get("lib/code.py", {}).get("verdict") == "CHANGED"
          and by_path.get("lib/code.py", {}).get("detail") == f"since {c2[:12]}")
    print(("ok F4" if ok else "FAIL F4") +
          f" expected latest acceptance {c1[:12]} and lib/code.py since {c2[:12]}, got commit={str(d['commit'])[:12]} files={d['files']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
