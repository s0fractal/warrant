#!/usr/bin/env python3
"""Review finding F2: multi-word coverage keywords wrapped across a line break must still be detected."""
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
            "id": f"V3-9-{i}",
            "source": SOURCE,
            "section": "9",
            "text": text,
            "witnesses": ["q_test:Q1"],
            "mutants": ["Z1"],
        }
        r.put("alice", "entity", body, "claim@1", guard=CL.schema_guard(RP.Repo(r.root).report(), "backed"))
    return CL.check(RP.Repo(r.root))[1]


def main():
    spec = (
        "## 9. Migration\n\n"
        "A record whose `lineage` is L **succeeds** L.\n\n"
        "- A v2 signature covers a v2 id; the migrator MUST\n"
        "  NOT sign as the v2 actors.\n"
    )
    unclaimed_wrap = make_repo(
        spec,
        ["MUST NOT"],
        ["A record whose `lineage` is L **succeeds** L."],
    )
    claimed_wrap = make_repo(
        spec,
        ["MUST NOT"],
        [
            "A record whose `lineage` is L **succeeds** L.",
            "the migrator MUST\n  NOT sign as the v2 actors.",
        ],
    )
    ok = any(c == "UNCLAIMED_KEYWORD" for c, _ in unclaimed_wrap) and claimed_wrap == []
    if ok:
        print("ok F2 a multi-word coverage keyword wrapped across a line break is detected when unclaimed")
        return 0
    print(
        "FAIL F2 a multi-word coverage keyword wrapped across a line break is detected when unclaimed: "
        f"unclaimed_wrap={unclaimed_wrap!r} claimed_wrap={claimed_wrap!r}"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
