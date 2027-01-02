"""Nobody who holds a key of this store is left. Can others carry it on? (STEW-1)  try.py, of the commit checked out

A clone in a temporary directory with a home of its own, so no key of this machine is in reach. Two new actors, north and
south, get keys; a reader binds them beside the old actors and gives them the roles. Then they try what the work asks."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d).resolve()
        home, store = d / "home", d / "home" / "store"
        home.mkdir()
        env = {"PATH": os.environ["PATH"], "HOME": str(home), "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
               "GIT_CONFIG_GLOBAL": os.devnull}
        sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        subprocess.run(["git", "clone", "-q", "-n", str(ROOT), str(store)], check=True, env=env)
        subprocess.run(["git", "-C", str(store), "checkout", "-q", sha], check=True, env=env)
        v3 = store / ".warrant" / "v3.json"

        def w(*a):
            r = subprocess.run([sys.executable, "-P", "-m", "warrant", *map(str, a)], cwd=store, env=env, text=True, capture_output=True)
            return (r.stdout + r.stderr).replace(str(d), "")

        def ask(code):
            head = "from warrant.repo import Repo\nrep = Repo('.').report()\nR, Ls = rep['_recs'], rep['lineages']\n"
            r = subprocess.run([sys.executable, "-P", "-c", head + code], cwd=store, env=env, text=True, capture_output=True, check=True)
            return json.loads(r.stdout)

        def tell(what, out, n=2):
            print(f"{what}\n" + "\n".join("    " + x[:230] for x in out.strip().splitlines()[-n:]))

        state = lambda L: ask(f"import json; l = Ls[{L!r}]; print(json.dumps([l['state'], l['reliance'], R[l['effective']]['actor']]))")  # noqa: E731
        counts = ("import json, collections as c; print(json.dumps([c.Counter(l['reliance'] for l in Ls.values()),"
                  " c.Counter(R[L]['actor'] for L, l in Ls.items() if l['schema'].startswith('obligation') and l['state'] == 'open')]))")
        print("commit", sha[:12])
        before = ask(counts)
        print("1. read with no key at all, under the published rules:", json.dumps(before))
        for a in ("north", "south"):
            w("key", "--out", home / f"{a}.seed")
        print("2. a reader binds two new actors and gives them the roles")
        roles = ["roadmap/acceptor", "pr/acceptor", "roadmap/owner", "schema/author", "claim/verifier"]
        tell("", w("trust", *[x for a in ("north", "south") for x in ("--bind", f"{a}={home / (a + '.seed')}")],
                   *[x for r in roles for a in ("north", "south") for x in ("--role", f"{r}={a}")]))
        w("trust", "--trust", "two.json", *[x for a in ("north", "south") for x in ("--bind", f"{a}={home / (a + '.seed')}")])
        cfg = json.loads(v3.read_text())
        cfg["trust"]["keys"].update(json.loads((store / "two.json").read_text())["keys"])
        for r in roles:
            cfg["profile"]["roles"][r] = sorted({*cfg["profile"]["roles"][r], "north", "south"})
        v3.write_text(json.dumps(cfg, indent=1))
        print("   the same by hand in .warrant/v3.json; what stood still stands:", ask(counts) == before)
        north, south = (["--actor", a, "--key", home / f"{a}.seed"] for a in ("north", "south"))
        old = ask("import json; print(json.dumps(next(L for L, l in Ls.items() if l['schema'] == 'obligation@2' and l['state'] == 'open'"
                  " and R[L]['actor'] == 'claude' and l['leaf'] == l['effective'])))")
        tell("3. go on in a silent author's own obligation", w("roadmap", "revise", "--obligation", old, "--statement", "gone on", *north))
        out = w("roadmap", "oblige", "--goal", "G10", "--serves", old, "--statement", "Taken up from a silent author.", *north)
        new = re.search(r"[0-9a-f]{64}", out)[0]
        w("roadmap", "close", "--obligation", new, "--established", "done", *north)
        leaf = ask(f"import json; print(json.dumps(Ls[{new!r}]['leaf']))")
        w("attest", leaf, *south)
        print("4. take it up in one of their own, close it, the other accepts:", state(new))
        print("   and the old one stays:", state(old))
        wait = ask("import json; print(json.dumps(next(L for L, l in Ls.items() if l['schema'] == 'obligation@2' and l['state'] == 'open'"
                   " and R[L]['actor'] == 'claude' and l['leaf'] != l['effective']"
                   " and not any(x['target'] in l['versions'] and x['counted'] for x in rep['challenges'].values()))))")
        w("attest", ask(f"import json; print(json.dumps(Ls[{wait!r}]['leaf']))"), *south)
        print("5. accept what a silent author left waiting:", state(wait))
        held = ask("import json; print(json.dumps(next(L for L, l in Ls.items() if l['schema'].startswith('obligation') and"
                   " any(x['target'] == l['leaf'] and x['counted'] and x['stands'] for x in rep['challenges'].values()))))")
        w("attest", ask(f"import json; print(json.dumps(Ls[{held!r}]['leaf']))"), *south)
        print("6. accept what a silent reviewer objected to:", state(held))
        old_rules = ask("import json; print(json.dumps(next(l['leaf'] for l in Ls.values() if l['schema'] == 'rules@1')))")
        body = dict(json.loads(v3.read_text()), state="in force")
        tell("7. file the new rules as the next version of the published ones",
             w("put", "--kind", "entity", "--schema", "rules@1", "--lineage", old_rules, *north, json.dumps(body)), 3)
        rules = "import json; print(json.dumps([[l['state'], R[l['effective']]['actor'], len(l['versions'])] for l in Ls.values() if l['schema'] == 'rules@1']))"
        mine, text = ask(rules), v3.read_text()
        subprocess.run(["git", "-C", str(store), "checkout", "-q", "--", ".warrant/v3.json"], check=True, env=env)
        print("   under the new rules:", mine, "| under the published ones:", ask(rules))
        v3.write_text(text)
        said = w("status").splitlines()
        tell("   what Warrant says of a store that is read under them:", "\n".join(x for x in said if x.startswith("rules ")))
        tell("   its own list of work:", w("roadmap", "due", "--actor", "north"))
        keys = {a: k[0] for a, k in json.loads(text)["trust"]["keys"].items()}
        tell("8. end a silent key in the reader's own file, so that a thief of it says nothing new", w("end", keys["antigravity"]), 3)
        records = store / ".warrant" / "records.jsonl"
        kept = [x for x in records.read_text().splitlines() if json.loads(x)["record"].get("schema") != "rules@1"]
        records.write_text("\n".join(kept) + "\n")
        body["repository"] = "successor"
        v3.write_text(json.dumps({k: x for k, x in body.items() if k != "state"}, indent=1))
        w("put", "--kind", "entity", "--schema", "rules@1", *north, json.dumps(body))
        print("9. the same records without the old rules, under a first version of their own:", ask(counts)[0])
        said = w("status").splitlines()
        tell("   what Warrant says of it:", "\n".join(x for x in said if x.startswith(("identity ", "rules "))))
        due = w("roadmap", "due", "--actor", "north").splitlines()
        print("   its own list of work:", len([x for x in due if x.startswith("DUE ")]), "due for north")


if __name__ == "__main__":
    main()
