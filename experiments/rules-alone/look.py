"""Which lineages did a change of the rules move, with no record added? (WAR-24)

  look.py CLONE [BRANCH]     each first-parent commit of BRANCH (origin/HEAD) that changed .warrant/v3.json

For each: the store of its parent, assessed under the parent's rules and under the commit's own, by today's engine. A lineage whose
state, reliance or effective version differs was moved by the rules alone. `control` is the same count when, instead, one role that
someone holds is taken from everyone (the role that moves the most; not schema/author, without which nothing is read at all): that the count can move. The store is read alone: no sources, no checkout."""
import json
import subprocess
import sys

from warrant import engine as E, gate as GT


def git(root, *a):
    p = subprocess.run(["git", "-C", root, *a], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


def read(snap, rules, roles=None):
    profile = dict(rules["profile"], roles={r: [] if r == roles else a for r, a in rules["profile"]["roles"].items()})
    return {i: (x["state"], x["reliance"], x["effective"]) for i, x in E.assess(snap, rules["trust"], profile)["lineages"].items()}


def moved(a, b):
    return sum(a.get(i) != b.get(i) for i in set(a) | set(b))


def main(argv):
    root, branch = argv[0], argv[1] if len(argv) > 1 else "origin/HEAD"
    for c in reversed(git(root, "log", "--first-parent", "--format=%H", branch, "--", ".warrant/v3.json").split()):
        day = git(root, "show", "-s", "--format=%cs", c)
        old, new = (json.loads(x) if x else {} for x in (git(root, "show", f"{c}^1:.warrant/v3.json"), git(root, "show", f"{c}:.warrant/v3.json")))
        if "trust" not in old:
            print(c[:12], day, "the first rules of Warrant 3: nothing to compare")
            continue
        snap = GT.store_at(root, git(root, "rev-parse", f"{c}^1"))[0]
        was = read(snap, old)
        control = {r: moved(was, read(snap, old, r)) for r, held in old["profile"]["roles"].items() if held and r != "schema/author"}
        same = {k: old[k] == new[k] for k in ("trust", "profile")}
        print(c[:12], day, f"{len(was)} lineages, moved by the rules alone: {moved(was, read(snap, new))};",
              "changed:", ", ".join(k for k, v in same.items() if not v) or "neither trust nor profile", "; control:", *(max(control.items(), key=lambda x: x[1]) if control else ("no role to take", 0)))


if __name__ == "__main__":
    main(sys.argv[1:] or sys.exit(__doc__))
