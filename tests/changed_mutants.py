#!/usr/bin/env python3
"""Mutants made by operators on the lines a change touches, for its author to read before the pull request opens (obligation b71bddea6968).

    python3 tests/changed_mutants.py BASE                     # the lines changed since the merge base with BASE
    python3 tests/changed_mutants.py --lines FILE:A-B ...     # these lines instead
    ... [--list] [--tests TEST.py ...] [--seconds N] [--json OUT.json]

tests/mutants.py holds the mutants somebody chose: each names its case, and a claim may cite it. These are named by nobody and back nothing: the claims checker does not
know this file. What they are for is the survivor, a change of the code that no test noticed. Its author reads it: a case is missing, the line is not needed, or
the two say the same (an equivalent mutant), which nothing here can tell.

A mutant is noticed when a section it runs ends in any other way than well: a FAIL, a crash or the time running out. It runs the sections (tests/world.py run_sections) that reach the
statement it changes, read from one clean run of each under sys.monitoring, processes the tests start counted where they take PYTHONPATH from them. A statement no
section reaches is NOT_REACHED and is a survivor. Python only."""
import argparse
import ast
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mutants as M

SKIP = re.compile(r"(^|/)(tests/|test_[^/]*$|[^/]*_test\.py$)|^warrant_verify\.py$")          # the tests, and the file built from the package
BUILT = {(M.VERIFY, "single_cases")}                # it holds a built file to its sources' bytes, so it would notice every change of them and say nothing of any
EVERY = [M.CORE, M.AGENT, M.GATE, M.TOOLS, M.VERIFY]                                             # for a file no row of tests/mutants.py names
SWAP = {ast.Lt: "<=", ast.LtE: "<", ast.Gt: ">=", ast.GtE: ">", ast.Eq: "!=", ast.NotEq: "==", ast.In: "not in", ast.NotIn: "in", ast.Is: "is not", ast.IsNot: "is"}
TRACER = '''import atexit, os, sys
for _d in sys.path:             # the interpreter's own sitecustomize, which this one hides: Homebrew's is what adds its site-packages
    _p = os.path.join(_d, "sitecustomize.py")
    if os.path.isfile(_p) and not os.path.samefile(_p, __file__):
        with open(_p, "rb") as _f:
            exec(compile(_f.read(), _p, "exec"), {"__name__": "sitecustomize", "__file__": _p})
        break
__file__ = None                 # what measures is none of the code a run names itself by (warrant.repo.identity refuses a module it does not hash)
if os.environ.get("WARRANT_LINES") and hasattr(sys, "monitoring"):
    _seen, _root, _m = set(), os.environ["WARRANT_LINES_OF"] + os.sep, sys.monitoring
    def _line(code, line):
        if code.co_filename.startswith(_root):
            _seen.add((code.co_filename[len(_root):], line))
        return _m.DISABLE
    try:
        _m.use_tool_id(4, "warrant-lines")
        _m.register_callback(4, _m.events.LINE, _line)
        _m.set_events(4, _m.events.LINE)
        def _write():
            with open(os.path.join(os.environ["WARRANT_LINES"], str(os.getpid())), "a", encoding="utf-8") as f:
                f.write("".join(f"{a}\\t{b}\\n" for a, b in _seen))
        atexit.register(_write)
    except ValueError:
        pass
'''


def edits(src, on=None):
    """[(start, end, text, what, (first line, last line of its statement))] over the bytes of the Python source `src`: every change an operator makes, each alone; with `on`, those
    that touch a line of it."""
    raw, tree = src.encode(), ast.parse(src)
    starts = [0]
    for line in raw.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    at = lambda n: (starts[n.lineno - 1] + n.col_offset, starts[n.end_lineno - 1] + n.end_col_offset)       # noqa: E731
    text = lambda n: raw[slice(*at(n))].decode()                                                              # noqa: E731
    out = []

    def add(n, new, what, st):
        out.append((*at(n), new, what, (n.lineno, n.end_lineno), st))

    def visit(n, st):
        if isinstance(n, ast.stmt):
            head = n.body[0].lineno - 1 if isinstance(getattr(n, "body", None), list) and n.body else n.end_lineno
            st = (n.lineno, max(n.lineno, head))
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
                return                                                      # a docstring
            if isinstance(n, (ast.Expr, ast.AugAssign, ast.Raise, ast.Continue, ast.Break, ast.Delete)):
                add(n, "pass", "statement deleted", st)
            if isinstance(n, ast.Return) and n.value is not None and not (isinstance(n.value, ast.Constant) and n.value.value is None):
                add(n.value, "None", "return emptied", st)
        for test in [n.test] if isinstance(n, (ast.If, ast.IfExp, ast.While, ast.Assert)) else n.ifs if isinstance(n, ast.comprehension) else []:
            for word in ("True", "False")[:1 if isinstance(n, (ast.While, ast.comprehension)) else 2]:
                if not isinstance(n, ast.While):
                    add(test, word, f"condition always {word.lower()}", st)
        if isinstance(n, ast.BoolOp):
            for i, v in enumerate(n.values):
                rest = f" {'and' if isinstance(n.op, ast.And) else 'or'} ".join(f"({text(x)})" for x in n.values[:i] + n.values[i + 1:])
                add(n, f"({rest})", f"dropped from {'and' if isinstance(n.op, ast.And) else 'or'}: {' '.join(text(v).split())[:60]}", st)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            add(n, f"({text(n.operand)})", "not dropped", st)
        if isinstance(n, ast.Compare):
            parts = [n.left, *n.comparators]
            for i, op in enumerate(n.ops):
                a, b = at(parts[i])[1], at(parts[i + 1])[0]
                between = raw[a:b].decode()
                mark = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!=", ast.In: "in", ast.NotIn: "not in", ast.Is: "is", ast.IsNot: "is not"}[type(op)]
                if between.count(mark) == 1:
                    out.append((a, b, between.replace(mark, f" {SWAP[type(op)]} "), f"{mark} made {SWAP[type(op)]}", (parts[i].end_lineno, parts[i + 1].lineno), st))
        if isinstance(n, (ast.Tuple, ast.List, ast.Set)) and isinstance(getattr(n, "ctx", ast.Load()), ast.Load) and len(n.elts) > 1:
            for i, v in enumerate(n.elts):
                if isinstance(v, (ast.Constant, ast.Name, ast.Starred)):
                    a = at(v)[0] if i + 1 < len(n.elts) else at(n.elts[i - 1])[1]
                    b = at(n.elts[i + 1])[0] if i + 1 < len(n.elts) else at(v)[1]
                    out.append((a, b, "" if i + 1 < len(n.elts) else ",", f"left out of the {type(n).__name__.lower()}: {text(v)[:40]}", (v.lineno, v.end_lineno), st))
        if isinstance(n, ast.Constant) and type(n.value) is int:
            add(n, str(n.value + 1), f"{n.value} made {n.value + 1}", st)
        keys = [n.slice] if isinstance(n, ast.Subscript) else n.args[:1] if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" else []
        for k in keys:
            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                add(k, repr(k.value + "~"), f"key {k.value!r} made another", st)
        for child in ast.iter_child_nodes(n):
            if not isinstance(n, ast.JoinedStr) and not (isinstance(n, ast.arg) and child is n.annotation):
                visit(child, st)
    visit(tree, (1, 1))
    good, seen = [], set()
    for a, b, new, what, lines, st in out:
        if (a, b, new) in seen or raw[a:b].decode() == new or on is not None and not on & set(range(lines[0], lines[1] + 1)):
            continue
        seen.add((a, b, new))
        try:
            compile(raw[:a] + new.encode() + raw[b:], "m", "exec")
        except (SyntaxError, ValueError):
            continue
        good.append((a, b, new, what, lines, st))
    return good


def changed(root, base):
    """{file: {line}} of the working tree against its merge base with `base`: the lines a change added or rewrote, Python files that are no tests."""
    git = lambda *a: subprocess.run(["git", "-C", str(root), *a], capture_output=True, check=True).stdout                    # noqa: E731
    at, out = git("merge-base", base, "HEAD").decode().strip(), {}
    diff = lambda *a: git("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames", *a)                        # noqa: E731
    for f in filter(None, os.fsdecode(diff("--name-only", "-z", at, "--", "*.py")).split("\0")):       # a name from Git's own list, not from a header, where it may stand quoted
        if not SKIP.search(f):
            for m in re.finditer(rb"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", diff("-U0", at, "--", f":(top,literal){f}"), re.M):
                out.setdefault(f, set()).update(range(int(m[1]), int(m[1]) + int(m[2] or 1)))
    return {k: v for k, v in out.items() if v}


def named(specs):
    """{file: {line}} of what `--lines` names, each file by the one name that the lines a run reached go by: from the tree's root, with no `./` in it."""
    out = {}
    for s in specs:
        m = re.fullmatch(r"(.+):(\d+)(?:-(\d+))?", s)
        if not m:
            raise SystemExit(f"--lines takes FILE:A or FILE:A-B, not {s!r}")
        out.setdefault(os.path.normpath(os.path.relpath(m[1], M.ROOT) if os.path.isabs(m[1]) else m[1]), set()).update(range(int(m[2]), int(m[3] or m[2]) + 1))
    return out


def made(root, lines):
    """[{id, file, line, what, span, new, statement}] of the mutants on `lines` ({file: {line}})."""
    out = []
    for f, on in sorted(lines.items()):
        for a, b, new, what, (first, _), st in edits((Path(root) / f).read_bytes().decode(), on):
            out.append({"file": f, "line": first, "what": what, "span": (a, b), "new": new, "statement": st})
    for n, x in enumerate(out, 1):
        x["id"] = f"X{n}"
    return out


def tests_of(f):
    """The test files that hold a mutant of `f` in tests/mutants.py, else the five large ones."""
    return sorted({r[4] for r in M.MUTANTS if r[1] == f and r[4].endswith(".py")}) or EVERY


def around(copy, section):
    """What a run of `section` in `copy` is given, traced or judged: one environment, or a test that cannot import would read as one that noticed."""
    return {"PYTHONPATH": str(copy), **({"WARRANT_SECTION": section} if section else {})}


def reached(tests, places):
    """({(test, section): {(file, line)}}, {(test, section): seconds}, [refusal]) of one clean run of each section."""
    runs = [(t, s) for t in sorted(tests) for s in (M.sections_of(t, *places[0]) or [None])]
    free, hits, took, red = queue.Queue(), {}, {}, []
    for p in places:
        (p[0] / "sitecustomize.py").write_text(TRACER)
        free.put(p)

    def one(job):
        copy, tmp = free.get()
        try:
            d = tmp / f"lines-{threading.get_ident()}-{time.monotonic_ns()}"
            d.mkdir(parents=True)
            t0 = time.monotonic()
            rc, text = M.run(job[0], copy, tmp, {**around(copy, job[1]), "WARRANT_LINES": str(d), "WARRANT_LINES_OF": str(copy)})
            took[job] = time.monotonic() - t0
            hits[job] = {(a, int(b)) for p in d.iterdir() for a, b in (x.split("\t") for x in p.read_text(encoding="utf-8").splitlines())}
            shutil.rmtree(d, ignore_errors=True)
            if rc != 0:
                red.append(f"{job[0]} {job[1] or '(whole)'}: {text[-400:]}")
        finally:
            free.put((copy, tmp))
    with ThreadPoolExecutor(len(places)) as pool:
        list(pool.map(one, runs))
    for p in places:
        (p[0] / "sitecustomize.py").unlink()
    return hits, took, red


def judge(m, hits, took, copy, tmp, seconds=600):
    """(outcome, by) of one mutant: NOTICED with the first section that did, SURVIVED, or NOT_REACHED. No section is begun past `seconds`: a line that every section
    reaches would be asked of all of them, and how many were asked is said."""
    st = range(m["statement"][0], m["statement"][1] + 1)
    jobs = [j for j, h in hits.items() if j not in BUILT and any((m["file"], n) in h for n in st)]
    if not jobs:
        return "NOT_REACHED", None
    f = copy / m["file"]
    src = f.read_bytes()
    a, b = m["span"]
    try:
        f.write_bytes(src[:a] + m["new"].encode() + src[b:])
        until = time.monotonic() + seconds
        for n, (t, s) in enumerate(sorted(jobs, key=lambda j: took[j])):          # the quickest first: most are noticed at once
            if time.monotonic() > until:
                return "SURVIVED", f"{n} of {len(jobs)} sections run in {seconds} s"
            rc, _ = M.run(t, copy, tmp, around(copy, s))
            if rc != 0:
                return "NOTICED", f"{t} {s or '(whole)'}"
    finally:
        f.write_bytes(src)
    return "SURVIVED", f"all {len(jobs)} section(s) that reach it run"


def hunt(ms, tests=None, seconds=600):
    """`ms` with their outcomes, or None when a section does not pass unmutated."""
    places = [(M.COPY, M.TMP)] + [(M.COPY.with_name(f"mutants-{w}"), M.TMP.with_name(f"mutants-tmp-{w}")) for w in range(1, M.jobs())]
    for d, t in places:
        M.copy_tree(d)
        shutil.rmtree(t, ignore_errors=True)
        t.mkdir(parents=True)
    hits, took, red = reached({t for m in ms for t in tests or tests_of(m["file"])}, places)
    if red:
        print("BASELINE_RED\n" + "\n".join(red))
        return None
    free, lock = queue.Queue(), threading.Lock()
    for p in places:
        free.put(p)

    def one(m):
        copy, tmp = free.get()
        try:
            mine = {j: h for j, h in hits.items() if j[0] in (tests or tests_of(m["file"]))}
            m["outcome"], m["by"] = judge(m, mine, took, copy, tmp, seconds)
        finally:
            free.put((copy, tmp))
        if m["outcome"] == "SURVIVED":
            with lock:
                print(told(m), flush=True)
    with ThreadPoolExecutor(len(places)) as pool:
        list(pool.map(one, ms))
    for f in sorted({m["file"] for m in ms if m["outcome"] == "NOT_REACHED"}):       # by the file: a script that no test runs would fill the page with its every line
        at = [m["line"] for m in ms if m["file"] == f and m["outcome"] == "NOT_REACHED"]
        print(f"NOT_REACHED {f}: {len(at)} on lines {', '.join(map(str, sorted(set(at))))}")
    return ms


def told(m):
    return f"{m['id']} {m.get('outcome', '')} {m['file']}:{m['line']} {m['what']}" + (f"  ({m['by']})" if m.get("by") else "")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("base", nargs="?")
    ap.add_argument("--lines", nargs="+", default=[])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--tests", nargs="+")
    ap.add_argument("--json")
    ap.add_argument("--seconds", type=int, default=600, help="how long one mutant is asked about (default 600)")
    a = ap.parse_args(argv)
    if bool(a.base) == bool(a.lines):
        ap.error("either BASE or --lines")
    lines = named(a.lines) if a.lines else changed(M.ROOT, a.base)
    kept = subprocess.run(["git", "-C", str(M.ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], capture_output=True, check=True).stdout
    if strange := sorted(set(lines) - set(os.fsdecode(kept).split("\0"))):
        raise SystemExit(f"no file of this tree is named {', '.join(strange)}")
    ms = made(M.ROOT, lines)
    if a.list or not ms:
        print("\n".join(told(m) for m in ms) or "no mutant on these lines")
        return 0
    if not hasattr(sys, "monitoring"):
        raise SystemExit("which sections reach a line is read with sys.monitoring: Python 3.12 or later")
    if hunt(ms, a.tests, a.seconds) is None:
        return 2
    if a.json:
        Path(a.json).write_text(json.dumps(ms, indent=1) + "\n")
    left = [m for m in ms if m["outcome"] != "NOTICED"]
    print(f"{len(ms)} mutants: {len(ms) - len(left)} noticed, {sum(m['outcome'] == 'SURVIVED' for m in left)} survived, "
          f"{sum(m['outcome'] == 'NOT_REACHED' for m in left)} on statements no section reaches")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
