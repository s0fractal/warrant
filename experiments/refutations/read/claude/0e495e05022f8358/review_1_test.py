"""F1: `roadmap reconcile` prints the accepted release reason of a released obligation, not the statement and residual of
a later version nobody has accepted."""
import subprocess
import sys

from world import ROOT, Repo

r = Repo()
g = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "work goes on"})
base = {"answers": g, "serves": []}
o = r.entity("alice", "obligation@1", dict(base, state="open", statement="honest statement"))
rel = r.entity("dave", "obligation@1", dict(base, state="released", statement="honest statement",
                                            residual=["accepted reason"]), lineage=o)
r.entity("alice", "obligation@1", dict(base, state="done", statement="unaccepted statement", evidence=[],
                                       residual=["unaccepted residual"]), lineage=rel)
lin = r.report()["lineages"][o]
assert lin["state"] == "released" and lin["effective"] == rel, lin      # the done version waits for an acceptor

p = subprocess.run([sys.executable, "-B", "-m", "warrant.roadmap", "--root", str(r.root), "reconcile"],
                   cwd=ROOT, capture_output=True, text=True, check=False)
ok = (p.returncode == 0 and "honest statement" in p.stdout and "accepted reason" in p.stdout
      and f"DEFERRED {o[:12]} G1: unaccepted statement" not in p.stdout and "— unaccepted residual" not in p.stdout)
print(("ok F1" if ok else "FAIL F1") + " reconcile shows the accepted release reason, not a pending version's residual")
if not ok:
    print(p.stdout + p.stderr)
sys.exit(0 if ok else 1)
