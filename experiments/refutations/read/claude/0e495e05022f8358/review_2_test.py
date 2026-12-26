"""F2: `roadmap reconcile` shows the reopen trigger AGENTS.md rule 8 puts at the end of a release reason, also when the
explanation before it is an ordinary sentence or two long."""
import subprocess
import sys

from world import ROOT, Repo

REASON = ("Deferred: git already carries the whole store between machines, and no user has asked for another transport "
          "since the pilot began. Take up again when an air-gapped site adopts it.")
r = Repo()
g = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "work goes on"})
o = r.entity("alice", "obligation@1", {"state": "open", "statement": "mesh sync", "answers": g, "serves": []})


def cli(*argv):
    return subprocess.run([sys.executable, "-B", "-m", "warrant.roadmap", "--root", str(r.root), *argv],
                          cwd=ROOT, capture_output=True, text=True, check=False)


f = cli("release", "--obligation", o, "--reason", REASON, "--actor", "dave", "--key", str(r.seed("dave")))
assert f.returncode == 0, f.stderr
p = cli("reconcile")
ok = p.returncode == 0 and "Take up again when an air-gapped site adopts it." in " ".join(p.stdout.split())
print(("ok F2" if ok else "FAIL F2") + " reconcile shows a deferred item's reopen trigger")
if not ok:
    print(p.stdout + p.stderr)
sys.exit(0 if ok else 1)
