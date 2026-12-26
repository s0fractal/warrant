#!/usr/bin/env python3
"""Faults that happened, with their repairs, drawn from the stores of our repositories (ACC-2).

A finding is a challenge that carries its own test: one new file and a case that prints FAIL where the fault is.
Its pair is the commit it was found at and the commit of the first later head that says it answers it. A pair
holds when that test fails on the first and passes on the second; `warrant.review.run_test` is the judge, the
one the store's own replay checker uses.

    corpus.py draw NAME=CLONE ...                                  # the pairs, one JSON line each
    corpus.py run PAIRS NAME=CLONE[,PYTHON] ... [--jobs N] [--cargo]  # each test run on both commits
    corpus.py say RESULTS ...                                      # the counts; two files are compared

The clones must hold both commits (`git fetch origin 'refs/pull/*/head:refs/pull/*'` when they do not). Tests are code
of whoever filed the finding: run them where you would run a pull request's.
"""
import argparse
import collections
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
HOLDS = ("reproduces", "does_not_reproduce")


def record_id(r):
    return hashlib.sha256(json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def records(clone):
    out = {}
    with open(Path(clone) / ".warrant" / "records.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)["record"]
            out[record_id(r)] = r
    return out


def draw(name, clone):
    """The pairs of one store, and why the other findings with a test give none."""
    sys.path.insert(0, str(ROOT))
    from warrant.review import finding_test
    recs, answered, left = records(clone), collections.defaultdict(list), collections.Counter()
    for i, r in recs.items():
        if r["kind"] == "entity" and r["schema"] == "pr-head@1" and r["body"].get("commit"):
            for a in r["body"].get("answers") or []:
                answered[a].append((r["at"], r["body"]["commit"], r["actor"]))
    pairs = []
    for i, r in sorted(recs.items()):
        if r["kind"] != "challenge" or not r["body"].get("test"):
            continue
        if finding_test(r["body"]) is None:
            left["its test is not one new file"] += 1
        elif not answered[i]:
            left["no head answers it"] += 1
        else:
            _, repair, author = min(answered[i])
            pairs.append({"finding": i, "repository": name, "by": r["actor"], "author": author, "severity": r["body"].get("severity"),
                          "faulty": r["body"]["commit"], "repair": repair, "case": r["body"]["test"]["case"],
                          "file": r["body"]["test"]["file"], "cargo": "cargo" in r["body"]["test"]["patch"]})
    return pairs, left


ONE = """import json, sys
sys.path.insert(0, sys.argv[1])
from warrant.review import run_test
sys.executable = sys.argv[3]         # what the test runs under; the judge itself needs its own modules
print("\\n" + json.dumps([run_test(sys.argv[2], *t) for t in json.load(sys.stdin)]))"""


def judge(clone, python, commit, tests):
    """The verdicts of `tests` in a fresh checkout of `commit`; nothing is written into the clone."""
    with tempfile.TemporaryDirectory(prefix="refutation-") as tmp:
        at, home = Path(tmp).resolve() / "repo", Path(tmp).resolve() / "state"
        home.mkdir()
        for a in (["clone", "-q", "--shared", "--no-checkout", str(clone), str(at)],
                  ["-C", str(at), "checkout", "-q", "--detach", commit]):
            if subprocess.run(["git", *a], capture_output=True).returncode:
                return ["no_commit"] * len(tests)
        (at / "tests").mkdir(exist_ok=True)
        # a node's keys and a Warrant Home of whoever runs this are not the test's
        env = dict(os.environ, MYC_FED_HOME=str(home / "myc"), WARRANT_HOME=str(home / "warrant"), PYTHONPATH=str(at))
        env.setdefault("REVIEW_WORK", str(Path(tempfile.gettempdir()) / "refutation-work"))      # one build for all cargo tests
        r = subprocess.run([sys.executable, "-B", "-c", ONE, str(ROOT), str(at), python], input=json.dumps(tests), capture_output=True,
                           text=True, env=env, cwd=at)
        try:
            return json.loads(r.stdout.splitlines()[-1])
        except (IndexError, ValueError):
            return ["no_judge"] * len(tests)


def places(args):
    out = {}
    for a in args:
        name, _, rest = a.partition("=")
        clone, _, python = rest.partition(",")
        out[name] = (Path(clone).expanduser().resolve(), os.path.abspath(os.path.expanduser(python)) if python else sys.executable)
    return out


def run(pairs, where, jobs):
    tests = {n: records(c) for n, (c, _) in where.items()}
    todo = collections.defaultdict(list)
    for p in pairs:
        for side in ("faulty", "repair"):
            todo[p["repository"], p[side]].append((p, side))

    def one(item):
        (name, commit), wanted = item
        t = [[p["file"], p["case"], tests[name][p["finding"]]["body"]["test"]["patch"]] for p, _ in wanted]
        return [(p["finding"], side, v) for (p, side), v in zip(wanted, judge(*where[name], commit, t))]
    got = collections.defaultdict(dict)
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        for part in pool.map(one, todo.items()):
            for finding, side, verdict in part:
                got[finding][side] = verdict
    return [dict(p, on_faulty=got[p["finding"]]["faulty"], on_repair=got[p["finding"]]["repair"]) for p in pairs]


def holds(p):
    return (p["on_faulty"], p["on_repair"]) == HOLDS


def say(files):
    runs = [{p["finding"]: p for p in map(json.loads, open(f, encoding="utf-8"))} for f in files]
    first = runs[0]
    for name in sorted({p["repository"] for p in first.values()}):
        of = [p for p in first.values() if p["repository"] == name]
        why = collections.Counter((p["on_faulty"], p["on_repair"]) for p in of if not holds(p))
        print(f"{name}: {sum(map(holds, of))} of {len(of)} hold", *(f"{a}/{b} {n}" for (a, b), n in why.most_common()), sep="; ")
    good = [p for p in first.values() if all(p["finding"] in r and holds(r[p["finding"]]) for r in runs)]
    print(f"all: {len(good)} of {len(first)} hold" + (f" in each of {len(runs)} runs" if len(runs) > 1 else ""),
          f"{len({(p['repository'], p['faulty'], p['repair']) for p in good})} distinct pairs of commits", sep="; ")
    for k in ("severity", "by", "author"):
        print(f"  by {k}:", dict(collections.Counter(p[k] for p in good).most_common()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("draw", "run", "say"))
    ap.add_argument("args", nargs="+")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--cargo", action="store_true", help="only the pairs whose test builds with cargo (else only the others)")
    a = ap.parse_args()
    if a.what == "say":
        return say(a.args)
    if a.what == "draw":
        for name, (clone, _) in places(a.args).items():
            pairs, left = draw(name, clone)
            print(f"{name}: {len(pairs)} pairs", *(f"{v} left out, {k}" for k, v in left.items()), sep="; ", file=sys.stderr)
            for p in pairs:
                print(json.dumps(p, sort_keys=True))
        return
    where = places(a.args[1:])
    pairs = [p for p in map(json.loads, open(a.args[0], encoding="utf-8")) if p["repository"] in where and p["cargo"] == a.cargo]
    for p in run(pairs, where, a.jobs):
        print(json.dumps(p, sort_keys=True))


if __name__ == "__main__":
    main()
