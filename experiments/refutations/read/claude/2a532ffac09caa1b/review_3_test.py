import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import identity as ID


def report(case, bad, why):
    print(f"FAIL {case}: {why}" if bad else f"ok {case}")



# F3: histories authorized by different warrants must not share one provenance certificate.
def digest(enabled, continuation):
    dag = ID.LineageDAG()
    dag.genesis("a")
    dag.continue_step("a", "b", enabled_warrant=enabled, continuation_warrant=continuation)
    return ID.identity_certificate(dag, "b")["digest"]


report("F3", digest("w:e1", "w:c1") == digest("w:e2", "w:c2"), "certificate does not depend on the warrants")
