"""F1: two different strings must not be one invariant (canonical encoding claimed collision-free)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import identity as ID  # noqa: E402


ASTRAL = chr(0x1F600)                    # one code point
PAIR = chr(0xD83D) + chr(0xDE00)         # two lone surrogates: another Python string
assert ASTRAL != PAIR

bad = []
try:
    if len(ID.TypedSet([ASTRAL, PAIR])) != 2:
        bad.append("TypedSet merges two different strings")
except ID.IdentityError:
    pass  # refusing lone surrogates is a repair too

dag = ID.LineageDAG()
dag.genesis("p", invariants=[ASTRAL])
try:
    dag.continue_step("p", "q", enabled_warrant="w:e", continuation_warrant="w:c", invariants=[PAIR])
    bad.append("a step replaced the invariant by another string and inv_ok passed")
except ID.IdentityError:
    pass

print("FAIL F1: " + "; ".join(bad) if bad else "ok F1")
