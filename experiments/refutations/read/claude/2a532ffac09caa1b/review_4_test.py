import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import identity as ID


def report(case, bad, why):
    print(f"FAIL {case}: {why}" if bad else f"ok {case}")



# F4: a value the encoder cannot take is refused as IdentityError, never by another exception.
bad = False
try:
    ID.LineageDAG().genesis("a", invariants=[10 ** 5000])
except ID.IdentityError:
    pass
except ValueError:
    bad = True
report("F4", bad, "a large int escapes as a bare ValueError")
