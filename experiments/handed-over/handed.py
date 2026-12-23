"""For the lineages of a real store: does a stranger handed the package come to the store's own word? (README.md)

    PYTHONPATH=. python experiments/handed-over/handed.py minds 999        # one of STORES, at most N of each kind"""
import collections
import json
import sys
from pathlib import Path

from warrant import drift as D
from warrant import repo as RP
from warrant import verify as V
from warrant_agent import api
from warrant_agent.config import Config

STORES = {n: Path.home() / "Projects" / n for n in ("minds", "myc", "interdict-mesh", "warrant")}


def main(name, most):
    root = STORES[name]
    rp = RP.Repo(root)
    rep = rp.report()
    D.reading(rep, root)
    trust, profile, _ = rp.config()
    cfg = Config({"agent_api": "warrant-agent/3", "workspaces": {"w": {"repo": str(root)}}})
    here = V.read_checkout(root)
    kinds, said, differ = collections.defaultdict(list), collections.Counter(), []
    for L, lin in sorted(rep["lineages"].items()):
        kinds[lin["schema"], lin["state"], lin["reliance"]].append((L, lin.get("effective") or lin["leaf"]))
    for (schema, _, reliance), rows in kinds.items():
        for L, v in [x for x in rows if x[1]][:most]:
            pkg = api.call(cfg, "handoff", {"workspace": "w", "op": "export", "targets": [v]})["ok"]["package"]
            raw = json.dumps(pkg).encode()
            beside, alone = (V.verify(raw, trust, profile, checkout=c)["rely"] for c in (here, None))
            said[f"{reliance}: rely {beside} beside the checkout, {alone} alone"] += 1
            if beside != (reliance == "ELIGIBLE"):
                differ.append((L[:12], schema, reliance))
    print(name, dict(said), "| differ from the store:", differ)


if __name__ == "__main__":
    main(next(n for n in STORES if n == sys.argv[1]), int(sys.argv[2]))
