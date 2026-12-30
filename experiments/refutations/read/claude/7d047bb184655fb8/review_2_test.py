"""F2: certificates must not attest more ATP than the budget that was split by a fork."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import identity as ID  # noqa: E402


dag = ID.LineageDAG()
dag.genesis("a0", invariants=["i"], atp=100)
before = ID.identity_certificate(dag, "a0")
dag.fork("a0", "b0", enabled_warrant="w:f", child_atp=100)
assert dag.available_atp("a0") == 0
parent = ID.identity_certificate(dag, "a0")
child = ID.identity_certificate(dag, "b0")
total = parent["certificate"].get("atp", 0) + child["certificate"].get("atp", 0)
# A repair may debit `atp`, or keep the birth amount and state the remaining one beside it.
if total > 100 and parent["certificate"] == before["certificate"]:
    print("FAIL F2: after a fork gave away all 100 ATP the two certificates attest %d, nothing in the parent\x27s shows the debit" % total)
else:
    print("ok F2")
