#!/usr/bin/env python3
"""Round 2 (PLAN.md): planted flaws inside whole merged pull requests of this repository.

    python3 experiments/reviewers/prs.py list                       # the 40 items, no model asked
    python3 experiments/reviewers/prs.py ask MODEL OUT.jsonl        # both arms; starts again where OUT ends
    python3 experiments/reviewers/prs.py ask MODEL OUT.jsonl whole  # that arm alone (round 2's repeat)
    python3 experiments/reviewers/prs.py again A.jsonl B.jsonl      # how many verdicts of the same question differ
    python3 experiments/reviewers/prs.py score FILE.jsonl
OUT, FILE, A and B are names of files in this folder."""
import ast
import difflib
import hashlib
import json
import re
import subprocess
import sys
import time

import run as ROUND1

ROOT = ROUND1.ROOT
TIP, N = "bd6dbf8c407370479294f9b85e2e2a97bf20bbcf", 40          # master when the plan was registered
CODE = ("warrant/*.py", "warrant_agent/*.py", "tools/*.py", ":!warrant_verify.py")
WHOLE = """You review a pull request to a Python repository. Title: {title}

Its whole change to the code (tests and documents left out):
```diff
{diff}```
Look for a mistake: code that does not do what its docstring, its comments or the title say, a check that no longer
checks, a case handled the wrong way round. Think briefly, then end with exactly one line:
VERDICT: ACCEPT
VERDICT: REFUSE function_name      (the function that holds the mistake)"""


def git(*a):
    return subprocess.run(["git", "--no-replace-objects", "-C", str(ROOT), *a], capture_output=True, text=True, check=True).stdout


def key(s):
    return hashlib.sha256(str(s).encode()).hexdigest()


def functions(text):
    """{qualified name: source text} of every function of a module, the nested ones inside their outer one."""
    out, lines = {}, text.splitlines(True)

    def walk(node, prefix):
        for n in ast.iter_child_nodes(node):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out[prefix + n.name] = "".join(lines[n.lineno - 1:n.end_lineno])
            elif isinstance(n, ast.ClassDef):
                walk(n, f"{prefix}{n.name}.")
    walk(ast.parse(text), "")
    return out


def added(diff):
    """{path: [added line]} of a unified diff."""
    out, path = {}, None
    for ln in diff.splitlines():
        if ln.startswith("+++ "):
            path = ln[6:]
        elif ln.startswith("+"):
            out.setdefault(path, []).append(ln[1:])
    return out


def added_by(text, lines):
    """Whether each line of `text` that says anything is in one of `lines`."""
    return all(any(x in y for y in lines) for x in text.strip("\n").split("\n") if x.strip())


def changed_function(text, bad):
    """The one function whose text differs between two versions of a module; None when it is not one, or `bad` is no Python."""
    try:
        was, now = functions(text), functions(bad)
    except SyntaxError:
        return None
    hit = [f for f in was if now.get(f) != was[f]]
    return hit[0] if len(hit) == 1 and hit[0] in now else None


def plant(merge, diff, seen):
    """(mutant, path, function, the file with the flaw) of the first mutant, by its id's SHA-256, whose text this pull
    request added, once, inside a function, and that is not one of `seen`; None when it added no such text."""
    import mutants
    new = added(diff)
    for mid, path, a, b, *_ in sorted(mutants.MUTANTS, key=lambda m: key(m[0])):
        if mid in seen or path not in new or not isinstance(a, str) or not a.strip() or not added_by(a, new[path]):
            continue
        text = git("show", f"{merge}:{path}")
        fn = changed_function(text, text.replace(a, b)) if text.count(a) == 1 else None
        if fn:
            return mid, path, fn, text.replace(a, b)
    return None


def items():
    """The first N merged pull requests, by their number's SHA-256, with 2,000 to 30,000 characters of code diff and a
    mutant to plant."""
    merges = []
    for ln in git("log", "--first-parent", "--merges", "--format=%H%x09%s", TIP).splitlines():
        h, s = ln.split("\t", 1)
        m = re.search(r"#(\d+)", s)
        if m:
            merges.append((key(m[1]), m[1], h))
    titles = {}                                     # a merge by the gate does not say the title; the pull request's record does
    for ln in git("show", f"{TIP}:.warrant/records.jsonl").splitlines():
        r = json.loads(ln)["record"]
        if r["schema"] == "pr-head@1" and r["body"].get("pr"):
            titles.setdefault(r["body"]["pr"], r["body"].get("title"))
    out, seen = [], {m[0] for m in ROUND1.items()[:60]}
    for _, pr, h in sorted(merges):
        diff = git("diff", f"{h}^1", h, "--", *CODE)
        got = plant(h, diff, seen) if 2000 <= len(diff) <= 30000 else None
        if got:
            title = titles.get(int(pr)) or git("log", "-1", "--format=%b", h).strip().split("\n")[0]
            out.append({"pr": pr, "merge": h, "title": title, "diff": diff, "mutant": got[0], "path": got[1], "fn": got[2], "bad": got[3]})
            if len(out) == N:
                break
    return out


def file_diff(before, after, path):
    return "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), f"a/{path}", f"b/{path}"))


def before_of(it, path):
    try:
        return git("show", f"{it['merge']}^1:{path}")
    except subprocess.CalledProcessError:
        return ""


def planted(it):
    """The pull request's diff with the flaw in it: the same files, the one that holds it written with it."""
    rest = [p for p in added(it["diff"]) if p != it["path"] and p != "ev/null"]
    return "".join([git("diff", f"{it['merge']}^1", it["merge"], "--", p) for p in rest]
                   + [file_diff(before_of(it, it["path"]), it["bad"], it["path"])])


def parts(it, flawed):
    """[(path, function, before, after)] of the functions the pull request leaves changed; with `flawed`, only the one
    that holds the flaw."""
    out = []
    for path in [it["path"]] if flawed else sorted(added(it["diff"])):
        if not path.endswith(".py") or path == "ev/null":
            continue
        was, now = functions(before_of(it, path)), functions(it["bad"] if flawed else git("show", f"{it['merge']}:{path}"))
        out += [(path, f, was.get(f, ""), now[f]) for f in now if now[f] != was.get(f) and (not flawed or f == it["fn"])]
    return out


def said(answer):
    """(verdict, function named) of the answer's last verdict line."""
    got = re.findall(r"VERDICT:\s*(ACCEPT|REFUSE)[ \t]*`?([\w.]*)", answer.replace("*", ""))
    return got[-1] if got else (None, "")


def ask(model, out, arms=("whole", "parts")):
    done = {(r["pr"], r["arm"], r["way"], r["fn"]) for r in ROUND1.rows(out)} if ROUND1.here(out).exists() else set()

    def put(it, arm, way, fn, text):
        if arm not in arms or (it["pr"], arm, way, fn) in done:
            return
        t = time.time()
        answer = ROUND1.ask(model, text, ctx=16384)
        v, named = said(answer)
        with ROUND1.here(out).open("a", encoding="utf-8") as h:
            h.write(json.dumps({"model": model, "pr": it["pr"], "arm": arm, "way": way, "fn": fn, "mutant": it["mutant"], "planted_in": it["fn"],
                                "verdict": v, "named": named, "s": round(time.time() - t, 1), "answer": answer[-500:]}, sort_keys=True) + "\n")
    for it in items():
        for way, diff in (("planted", planted(it)), ("merged", it["diff"])):
            put(it, "whole", way, "", WHOLE.format(title=it["title"], diff=diff))
        for way in ("planted", "merged"):
            for path, fn, was, now in parts(it, way == "planted"):
                put(it, "parts", way, f"{path}:{fn}", ROUND1.ASK.format(f=path, after=now, diff=file_diff(was, now, path)))


def score(path):
    R = ROUND1.rows(path)
    prs = sorted({r["pr"] for r in R}, key=int)
    get = lambda pr, arm, way: [r for r in R if (r["pr"], r["arm"], r["way"]) == (pr, arm, way)]
    last = lambda f: f.split(".")[-1]
    whole = {p: get(p, "whole", "planted") for p in prs}
    caught = [p for p, r in whole.items() if r and r[0]["verdict"] == "REFUSE" and last(r[0]["named"]) == last(r[0]["planted_in"])]
    alarms = [p for p in prs if any(r["verdict"] == "REFUSE" for r in get(p, "whole", "merged"))]
    print(f"whole: caught {len(caught)}/{len(prs)} (refused at all {sum(r[0]['verdict'] == 'REFUSE' for r in whole.values() if r)}); merged refused {len(alarms)}/{len(prs)}: {alarms}")
    caught = [p for p in prs if any(r["verdict"] == "REFUSE" for r in get(p, "parts", "planted"))]
    fns = [r for r in R if r["arm"] == "parts" and r["way"] == "merged"]
    bad = [r for r in fns if r["verdict"] == "REFUSE"]
    print(f"parts: caught {len(caught)}/{len(prs)}; merged refused {len({r['pr'] for r in bad})}/{len(prs)}, by {len(bad)} of {len(fns)} functions")
    print("no verdict:", sum(r["verdict"] is None for r in R), "of", len(R))


def again(a, b):
    """The questions two runs both asked, and those whose verdict differs, by arm and way."""
    A, B = ({(r["arm"], r["way"], r["pr"], r["fn"]): r["verdict"] for r in ROUND1.rows(p)} for p in (a, b))
    for kind in sorted({k[:2] for k in A.keys() & B.keys()}):
        both = [k for k in A.keys() & B.keys() if k[:2] == kind]
        print(*kind, f"differ {sum(A[k] != B[k] for k in both)}/{len(both)}", sorted(k[2] for k in both if A[k] != B[k]))


if __name__ == "__main__":
    if sys.argv[1:2] == ["ask"]:
        ask(sys.argv[2], sys.argv[3], tuple(sys.argv[4:]) or ("whole", "parts"))
    elif sys.argv[1:2] == ["again"]:
        again(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] == ["score"]:
        score(sys.argv[2])
    else:
        for i in items():
            print(i["pr"], i["merge"][:8], len(i["diff"]), i["mutant"], i["path"], i["fn"], len(parts(i, False)), i["title"][:70])
