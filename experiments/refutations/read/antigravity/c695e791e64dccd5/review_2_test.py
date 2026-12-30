#!/usr/bin/env python3
"""Review finding F2: warrant_agent commit must refuse a backdated schema successor under quorum >= 2."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from world import ROLES, Repo  # noqa: E402

from warrant import engine as E  # noqa: E402
from warrant import jcs as C  # noqa: E402
from warrant import records as R  # noqa: E402
from warrant_agent import api  # noqa: E402
from warrant_agent.config import Config  # noqa: E402


def cfg_of(repo, actor="alice"):
    return Config({
        "agent_api": "warrant-agent/3",
        "workspaces": {
            "w": {"repo": str(repo.root), "signer": {"actor": actor, "key": str(repo.seed(actor))}}
        },
    })


def main():
    repo = Repo(roles=dict(ROLES, **{"schema/author": ["alice", "bob"], "migrator": ["carol"]}))
    repo.profile["quorum"] = {"schema/author": 2}
    repo.write_config()
    for sid in repo.schemas.values():
        repo.attest("bob", sid)

    note = {"name": "note@1", "fields": {"text": "str"}, "states": None, "closed": [], "successors": {}}
    parent_at = repo.t + 100_000
    mig_rec = R.record("schema", "alice", parent_at, note)
    mid, mline = R.line(mig_rec, None)
    repo.store.add_lines([mline])
    mh = repo.store.put_blob(C.canon({"map": [[mid, ["11" * 32], []]]}))
    repo.put("carol", "attest", {"target": mh, "verdict": "migrated"}, R.MIGRATION, refs=[mh])
    repo.attest("bob", mid)

    rep = repo.report()
    assert "note@1" in rep["schemas"] and not rep["problems"], rep["problems"]

    lines_before = len(repo.store.lines())
    h = E.head(repo.store.snapshot(), repo.trust, "alice")
    back_at = (h["at"] or 0) + 1
    assert back_at < parent_at
    back_schema = R.record(
        "schema", "alice", back_at,
        dict(note, fields={"text": "str", "tag": "str?"}),
        lineage=mid, prev=h["id"],
    )
    c = api.call(cfg_of(repo, "alice"), "commit", {"workspace": "w", "record": back_schema})
    lines_after = len(repo.store.lines())

    ok = c.get("error") == "INVALID_RECORD" and lines_after == lines_before
    if ok:
        print("ok F2 backdated schema successor under quorum 2 is refused as INVALID_RECORD")
        return 0
    print(f"FAIL F2 backdated schema successor under quorum 2 was not refused: commit={c.get('error')!r} "
          f"lines={lines_before}->{lines_after}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
