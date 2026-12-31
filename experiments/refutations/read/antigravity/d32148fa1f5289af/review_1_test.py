#!/usr/bin/env python3
"""Review finding F1: coverage must require the whole keyword span to lie inside a live claim's sentence."""
import json
import sys

from world import Repo

from warrant import claims as CL
from warrant import repo as RP

SOURCE = "docs/V3.md"
TEST = 'def check(name, ok):\n    print(("ok   " if ok else "FAIL ") + name)\n\ncheck("Q1", True)\n'
HARNESS = (
    'import json, sys\n'
    'M = {"Z1": ["warrant/engine.py", "tests/q_test.py", ["Q1"]]}\n'
    'print(json.dumps(M))\n'
)


def make_repo(spec, coverage, texts):
    r = Repo()
    (r.root / "docs").mkdir()
    (r.root / SOURCE).write_text(spec)
    (r.root / "tests").mkdir()
    (r.root / "tests" / "q_test.py").write_text(TEST)
    (r.root / "tests" / "mutants.py").write_text(HARNESS)
    cfg = {
        "warrant": "claims/1",
        "source": SOURCE,
        "retired": [],
        "witnesses": ["tests/*_test.py"],
        "mutants": "tests/mutants.py",
        "coverage": coverage,
    }
    (r.root / ".warrant" / "claims.json").write_text(json.dumps(cfg))
    for i, text in enumerate(texts, 1):
        body = {
            "state": "backed",
            "id": f"V3-1-{i}",
            "source": SOURCE,
            "section": "1",
            "text": text,
            "witnesses": ["q_test:Q1"],
            "mutants": ["Z1"],
        }
        r.put("alice", "entity", body, "claim@1", guard=CL.schema_guard(RP.Repo(r.root).report(), "backed"))
    return CL.check(RP.Repo(r.root))[1]


def main():
    single_prefix = make_repo(
        "Every record MUST be signed.\n",
        ["MUST"],
        ["Every record M"],
    )
    multi_prefix = make_repo(
        "A record MUST:\n- be canonical.\n\nA record MUST NOT be forged.\n",
        ["MUST", "MUST NOT"],
        ["A record MUST"],
    )
    covered = make_repo(
        "A record MUST:\n- be canonical.\n\nA record MUST NOT be forged.\n",
        ["MUST", "MUST NOT"],
        ["A record MUST", "A record MUST NOT be forged."],
    )
    ok = (
        any(c == "UNCLAIMED_KEYWORD" for c, _ in single_prefix)
        and any(c == "UNCLAIMED_KEYWORD" for c, _ in multi_prefix)
        and covered == []
    )
    if ok:
        print("ok F1 a claim whose sentence only overlaps a keyword prefix does not cover that keyword")
        return 0
    print(
        "FAIL F1 a claim whose sentence only overlaps a keyword prefix does not cover that keyword: "
        f"single_prefix={single_prefix!r} multi_prefix={multi_prefix!r} covered={covered!r}"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
