"""How many programs of the readers agree with the reference on the whole grid (README.md).

    python3 -I experiments/strangers-read/compare.py [QUESTIONS_DIR ANSWERS_FILE]...

By truth value where the reference answers only 0 and 1, by number where it answers a code. Models wrote the programs, so
none is executed: `run` walks the parsed function and knows if, return, assignment, arithmetic, comparison and four
functions. There is no loop, attribute, import or power in it, so a program can neither reach out nor run on; one that uses
anything else counts as no program."""
import ast
import glob
import hashlib
import itertools
import json
import operator as op
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BINARY = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.FloorDiv: op.floordiv, ast.Mod: op.mod, ast.Div: op.truediv,
          ast.BitAnd: op.and_, ast.BitOr: op.or_, ast.BitXor: op.xor}
UNARY = {ast.Not: op.not_, ast.USub: op.neg, ast.UAdd: op.pos}
COMPARE = {ast.Eq: op.eq, ast.NotEq: op.ne, ast.Lt: op.lt, ast.LtE: op.le, ast.Gt: op.gt, ast.GtE: op.ge,
           ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}
CALLS = {"int": int, "min": min, "max": max, "abs": abs}


class NoProgram(Exception):
    """What the program uses is not known here."""


def known(table, node):
    if type(node) not in table:
        raise NoProgram(type(node).__name__)
    return table[type(node)]


def value(e, env):
    if isinstance(e, ast.Constant) and (e.value is None or isinstance(e.value, (int, float))):
        return e.value
    if isinstance(e, ast.Name):
        return env[e.id]
    if isinstance(e, (ast.Tuple, ast.List, ast.Set)):
        return tuple(value(x, env) for x in e.elts)
    if isinstance(e, ast.BinOp):
        return known(BINARY, e.op)(value(e.left, env), value(e.right, env))
    if isinstance(e, ast.UnaryOp):
        return known(UNARY, e.op)(value(e.operand, env))
    if isinstance(e, ast.IfExp):
        return value(e.body if value(e.test, env) else e.orelse, env)
    if isinstance(e, ast.BoolOp):
        stop = isinstance(e.op, ast.Or)
        for x in e.values:
            v = value(x, env)
            if bool(v) == stop:
                break
        return v
    if isinstance(e, ast.Compare):
        left = value(e.left, env)
        for o, x in zip(e.ops, e.comparators):
            right = value(x, env)
            if not known(COMPARE, o)(left, right):
                return False
            left = right
        return True
    if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id in CALLS and not e.keywords:
        return CALLS[e.func.id](*(value(x, env) for x in e.args))
    raise NoProgram(type(e).__name__)


def run(body, env):
    """(True, value) once a statement returned; (False, None) when the body ran to its end."""
    for s in body:
        if isinstance(s, ast.Return):
            return True, None if s.value is None else value(s.value, env)
        if isinstance(s, ast.If):
            done = run(s.body if value(s.test, env) else s.orelse, env)
            if done[0]:
                return done
        elif isinstance(s, ast.Assign) and all(isinstance(t, ast.Name) for t in s.targets):
            v = value(s.value, env)
            env.update({t.id: v for t in s.targets})
        elif isinstance(s, ast.AugAssign) and isinstance(s.target, ast.Name):
            env[s.target.id] = known(BINARY, s.op)(env[s.target.id], value(s.value, env))
        elif not isinstance(s, ast.Pass) and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)):
            raise NoProgram(type(s).__name__)
    return False, None


def program(text, name):
    """The function `name` of an answer, to be called with whole numbers; None when the answer holds none."""
    m = re.search(r"def " + name + r"\(.*?(?=\n\s*```|\n\S|\Z)", text, re.S)
    try:
        f = ast.parse(m.group(0)).body[0] if m else None
    except SyntaxError:
        return None
    if not isinstance(f, ast.FunctionDef):
        return None
    names = [a.arg for a in f.args.args]

    def call(*v):
        if len(v) != len(names):
            raise NoProgram("arguments")
        return run(f.body, dict(zip(names, v)))[1]
    return call


def number(x):
    return None if x is None else int(x)


def truth_value(x):
    return int(bool(x))


def apart(q, text):
    """At how many inputs the program parts from the reference, and a digest of all it answers; None for no program."""
    ref, p = program(q["reference"], q["name"]), program(text, q["name"])
    grid = list(itertools.product(*q["grid"]))
    truth = [ref(*v) for v in grid]
    norm = truth_value if set(truth) <= {0, 1} else number
    if p is None:
        return None, None
    try:
        got = [norm(p(*v)) for v in grid]
    except (NoProgram, KeyError, TypeError, ValueError, ArithmeticError, RecursionError):
        return None, None
    return sum(a != b for a, b in zip(got, truth)), hashlib.sha256(repr(got).encode()).hexdigest()


def main(pairs):
    for d, a in pairs:
        with open(a, encoding="utf-8") as f:
            answers = json.load(f)
        for path in sorted(glob.glob(os.path.join(d, "[0-9]*.json"))):
            with open(path, "rb") as f:
                raw = f.read()
            q, h = json.loads(raw), hashlib.sha256(raw).hexdigest()
            rows = [(x["model"], *apart(q, x["text"])) for x in answers if x["question"] == h]
            if not rows:
                continue
            same, alike = sum(n == 0 for _, n, _ in rows), {}
            for m, n, k in rows:
                if n:
                    alike.setdefault(k, []).append(m.split(":")[0])
            groups = sorted((v for v in alike.values() if len(v) > 1), key=len, reverse=True)
            print(f"{os.path.relpath(path, HERE):38} {same} of {len(rows)}; without a program {sum(n is None for _, n, _ in rows)}"
                  + "".join(f"; wrong alike: {', '.join(g)}" for g in groups))


if __name__ == "__main__":
    a = sys.argv[1:]
    main(list(zip(a[::2], a[1::2])) or [(HERE, os.path.join(HERE, "answers-1.txt")),
                                       (os.path.join(HERE, "again"), os.path.join(HERE, "answers-2.txt"))])
