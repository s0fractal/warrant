import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import identity as ID


def report(case, bad, why):
    print(f"FAIL {case}: {why}" if bad else f"ok {case}")



# F2: two different strings must not be one invariant (refusing the lone surrogates is a repair too).
ASTRAL, PAIR = "\U0001F600", "\ud83d\ude00"
assert ASTRAL != PAIR
dag = ID.LineageDAG()
dag.genesis("a", invariants=[ASTRAL])
try:
    dag.continue_step("a", "b", enabled_warrant="w:e", continuation_warrant="w:c", invariants=[PAIR])
    bad = True
except ID.IdentityError:
    bad = False
report("F2", bad, "a step replaced an invariant by a different string and inv_ok held")
