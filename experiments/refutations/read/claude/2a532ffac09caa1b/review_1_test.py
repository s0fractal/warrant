import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import identity as ID


def report(case, bad, why):
    print(f"FAIL {case}: {why}" if bad else f"ok {case}")



# F1: a parent that gave its whole budget to a fork must not keep the certificate it had before the fork.
dag = ID.LineageDAG()
dag.genesis("a", atp=100)
before = ID.identity_certificate(dag, "a")
dag.fork("a", "b", enabled_warrant="w:f", child_atp=100)
after = ID.identity_certificate(dag, "a")
stale = after["digest"] == before["digest"] and after["certificate"].get("atp") != dag.available_atp("a")
report("F1", stale, "parent still certified with atp=%r while %r is available"
       % (after["certificate"].get("atp"), dag.available_atp("a")))
