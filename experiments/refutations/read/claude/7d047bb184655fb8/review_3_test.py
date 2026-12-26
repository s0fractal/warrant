"""F3: a provenance certificate must distinguish histories with different edge kinds or warrants."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import identity as ID  # noqa: E402



def cert(first, second, warrant="w"):
    dag = ID.LineageDAG()
    dag.genesis("a", invariants=["i"])
    for src, dst, kind in (("a", "b", first), ("b", "c", second)):
        if kind == "fork":
            dag.fork(src, dst, enabled_warrant=warrant)
        else:
            dag.continue_step(src, dst, enabled_warrant=warrant, continuation_warrant=warrant + ":cont")
    dag.fork("c", "d", enabled_warrant=warrant)
    assert ID.same_entity(dag, "a", "b") == (first == "step")
    return ID.identity_certificate(dag, "d")["digest"]


bad = []
if cert("fork", "step") == cert("step", "fork"):
    bad.append("swapping a fork and a step among the ancestors keeps the digest")
if cert("fork", "step", "w:1") == cert("fork", "step", "w:2"):
    bad.append("different authorizing warrants keep the digest")
print("FAIL F3: " + "; ".join(bad) if bad else "ok F3")
