#!/usr/bin/env python3
"""Review test F2: impact retains the statement of a removed duty even when a surviving record in head still
references that duty (making the duty a `missing` node in the head graph)."""
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_impl = os.environ.get("WARRANT_IMPL")
sys.path.insert(0, _impl or str(ROOT))
sys.path.insert(1, str(ROOT / "tests"))

from agent_world import R, views, world  # noqa: E402
from warrant_agent import graph as G     # noqa: E402


def main():
    src, _ = world()
    try:
        v1 = src.file("transition", "producer", 90,
                      R.transition("ATTESTED", opened=[{"text": "Goal 1.", "scope": "roadmap:G1"}],
                                   established=["vision"]))
        q1 = f"{v1}:0"
        o1 = src.file("duty", "producer", 100,
                      R.duty("producer", "First obligation.", ["reviewer"], {"attest": {}},
                             accept_by=["reviewer"], answers=q1))
        src.file("duty", "producer", 101,
                 R.duty("producer", "Second obligation.", ["reviewer"], {"attest": {}},
                        accept_by=["reviewer"], requires=[o1], answers=q1))

        tok0 = views.capture(src.ws)["token"]
        _, rep0, view0 = views.load(src.ws, tok0)
        g0 = G.build(view0.snapshot(), rep0)

        (src.store.root / "records" / f"{o1}.json").unlink()
        tok1 = views.capture(src.ws)["token"]
        _, rep1, view1 = views.load(src.ws, tok1)
        g1 = G.build(view1.snapshot(), rep1)

        im_core = G.impact(g0, g1)
        d_core = {d["duty"]: d for d in im_core["duties"]}.get(o1)

        api_res = src.call("graph", {"workspace": src.name, "op": "impact",
                                     "base_view_token": tok0, "view_token": tok1})
        d_api = next((x for x in api_res.get("ok", {}).get("data", {}).get("items", [])
                      if x.get("section") == "duty" and x.get("duty") == o1), None)

        ok = (
            d_core is not None and d_core.get("statement") == "First obligation."
            and d_api is not None and d_api.get("statement") == "First obligation."
        )
        if ok:
            print("ok F2 impact keeps the base statement of a removed duty still referenced in head")
            return 0
        print(f"FAIL F2 impact dropped statement for removed duty {o1}: core={d_core} api={d_api}")
        return 1
    finally:
        shutil.rmtree(src.base.parent, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
