#!/usr/bin/env python3
"""Review finding F1: warrant_agent prepare and commit must refuse an attest of migration@1."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from world import Repo  # noqa: E402

from warrant import engine as E  # noqa: E402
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
    repo = Repo()
    obl = repo.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    cfg = cfg_of(repo, "alice")
    lines_before = len(repo.store.lines())

    p = api.call(cfg, "prepare", {
        "workspace": "w",
        "kind": "attest",
        "schema": R.MIGRATION,
        "target": obl,
        "body": {"verdict": "accept"},
    })
    head_id = E.head(repo.store.snapshot(), repo.trust, "alice")["id"]
    hand = R.record(
        "attest", "alice", repo.t + 100, {"target": obl, "verdict": "accept"},
        schema=R.MIGRATION, refs=[obl], prev=head_id,
    )
    c = api.call(cfg, "commit", {"workspace": "w", "record": hand})
    lines_after = len(repo.store.lines())

    ok = (
        p.get("error") == "INVALID_RECORD"
        and c.get("error") == "INVALID_RECORD"
        and lines_after == lines_before
    )
    if ok:
        print("ok F1 migration@1 attest is refused at prepare and commit")
        return 0
    print(f"FAIL F1 migration@1 attest was not refused: prepare={p.get('error')!r} commit={c.get('error')!r} "
          f"lines={lines_before}->{lines_after}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
