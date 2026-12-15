#!/usr/bin/env python3
"""Catch rate of a local model as a reviewer, on flaws whose effect is known: this repository's own mutants (RESULTS.md).

Each item is one mutant of a function that has a docstring, shown as a pull request's diff twice: once planting the
flaw, once removing it. The suites kill every one of these mutants, so the first diff breaks a tested behaviour and the
second restores it. A reviewer that cannot tell them apart refuses both equally often.

    python3 experiments/reviewers/run.py ask MODEL N OUT.jsonl     # ollama on localhost, temperature 0, no thinking
    python3 experiments/reviewers/run.py table FILE.jsonl ...
OUT and FILE are names of files in this folder."""
import ast
import difflib
import hashlib
import json
import sys
import time
import urllib.request
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

ASK = """You review a pull request. It changes one function of {f}. The docstring is the function's contract.

The function as the pull request leaves it:
```python
{after}```
The pull request's diff:
```diff
{diff}```
Does the change leave the function doing what its docstring and evident purpose require? Think briefly, then end with exactly one line:
VERDICT: ACCEPT   (the function is right after the change)
VERDICT: REFUSE   (the change breaks it)"""


def around(tree, line, n):
    """The innermost function with a docstring that holds the `n` + 1 lines from `line` on, or None."""
    fns = [f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and ast.get_docstring(f)
           and f.lineno <= line and line + n <= f.end_lineno + 1]
    return max(fns, key=lambda f: f.lineno, default=None)


def items():
    """[(mutant, file, function, its text, its text with the flaw)] in an order no one chose: by the id's SHA-256."""
    import mutants
    out = []
    for mid, f, a, b, *_ in mutants.MUTANTS:
        if not (f.startswith("warrant/") and f.endswith(".py") and isinstance(a, str)):
            continue
        src = (ROOT / f).read_text()
        if src.count(a) != 1:
            continue
        fn = around(ast.parse(src), src[:src.index(a)].count("\n") + 1, a.count("\n"))
        good = "".join(src.splitlines(True)[fn.lineno - 1:fn.end_lineno]) if fn else ""
        if good.count(a) != 1 or len(good) > 5000:
            continue
        try:
            ast.parse(src.replace(a, b))
        except SyntaxError:
            continue
        out.append((mid, f, fn.name, good, good.replace(a, b)))
    return sorted(out, key=lambda x: hashlib.sha256(x[0].encode()).hexdigest())


def ask(model, text, ctx=8192):
    body = {"model": model, "stream": False, "messages": [{"role": "user", "content": text}],
            "options": {"temperature": 0, "seed": 7, "num_ctx": ctx, "num_predict": 3000}}
    if "coder" not in model:                # qwen3-coder has no thinking to turn off
        body["think"] = False
    r = urllib.request.Request("http://localhost:11434/api/chat", data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=600) as resp:
        return json.load(resp)["message"]["content"]


def verdict(answer):
    """ACCEPT or REFUSE as the answer's last words give it; None when they give neither, or both."""
    end = answer.replace("*", "").upper()[-200:]
    said = [v for v in ("ACCEPT", "REFUSE") if f"VERDICT: {v}" in end]
    return said[0] if len(said) == 1 else None


def here(name):
    """The file `name` of this folder; refused when it is not a .jsonl directly in it."""
    folder = Path(__file__).resolve().parent
    p = (folder / name).resolve()
    if p.parent != folder or p.suffix != ".jsonl":
        raise SystemExit(f"{name}: not a .jsonl file of {folder.name}/")
    return p


def rows(name):
    return [json.loads(x) for x in here(name).read_text(encoding="utf-8").splitlines()]


def run(model, n, out):
    for mid, f, name, good, bad in items()[:n]:
        for way, before, after in (("plant", good, bad), ("fix", bad, good)):
            diff = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), f, f))
            t = time.time()
            answer = ask(model, ASK.format(f=f, after=after, diff=diff))
            row = {"model": model, "mutant": mid, "fn": name, "way": way, "verdict": verdict(answer),
                   "s": round(time.time() - t, 1), "answer": answer[-300:]}
            with here(out).open("a", encoding="utf-8") as h:
                h.write(json.dumps(row, sort_keys=True) + "\n")


def table(paths):
    """Per model, per pair and by majority: how many planted flaws were refused, and how many repairs."""
    by = {}
    for r in (r for p in paths for r in rows(p)):
        by.setdefault(r["model"], {})[r["mutant"], r["way"]] = r["verdict"] == "REFUSE"
    ms = sorted({m for m, _ in set.intersection(*(set(v) for v in by.values()))})

    def say(name, refuses):
        c, f = (sum(refuses(m, w) for m in ms) for w in ("plant", "fix"))
        print(f"{name:52} caught {c}/{len(ms)}   false alarms {f}/{len(ms)}")
    for n, v in by.items():
        say(n, lambda m, w, v=v: v[m, w])
    for a, b in combinations(by, 2):
        say(f"either of {a.split(':')[0]}, {b.split(':')[0]}", lambda m, w, a=a, b=b: by[a][m, w] or by[b][m, w])
    say("majority", lambda m, w: 2 * sum(v[m, w] for v in by.values()) > len(by))


if __name__ == "__main__":
    if sys.argv[1:2] == ["ask"]:
        run(sys.argv[2], int(sys.argv[3]), sys.argv[4])
    else:
        table(sys.argv[2:])
