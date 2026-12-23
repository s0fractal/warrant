"""How many programs of the readers agree with the reference on the whole grid (README.md).

    python3 -I experiments/strangers-read/compare.py [QUESTIONS_DIR ANSWERS_FILE]...

By truth value where the reference answers only 0 and 1, by number where it answers a code. It runs text that models wrote,
with no builtins but int, min, max and abs: read new answers before you run it on them."""
import glob
import hashlib
import itertools
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def program(text, name):
    m = re.search(r"def " + name + r"\(.*?(?=\n\s*```|\n\S|\Z)", text, re.S)
    if not m:
        return None
    g = {"__builtins__": {"int": int, "min": min, "max": max, "abs": abs}}
    try:
        exec(m.group(0), g)
        return g[name]
    except Exception:
        return None


def apart(q, text):
    """At how many inputs the program parts from the reference; None: no program that runs. With what it answers."""
    ref, p = program(q["reference"], q["name"]), program(text, q["name"])
    grid = list(itertools.product(*q["grid"]))
    truth = [ref(*v) for v in grid]
    norm = (lambda x: int(bool(x))) if set(truth) <= {0, 1} else (lambda x: int(x) if x is not None else None)
    if p is None:
        return None, None
    try:
        got = [norm(p(*v)) for v in grid]
    except Exception:
        return None, None
    return sum(a != b for a, b in zip(got, truth)), hashlib.sha256(repr(got).encode()).hexdigest()


def main(pairs):
    for d, a in pairs:
        with open(a, encoding="utf-8") as f:
            answers = json.load(f)
        for f in sorted(glob.glob(os.path.join(d, "[0-9]*.json"))):
            raw = open(f, "rb").read()
            q, h = json.loads(raw), hashlib.sha256(raw).hexdigest()
            rows = [(x["model"], *apart(q, x["text"])) for x in answers if x["question"] == h]
            if not rows:
                continue
            same, alike = sum(n == 0 for _, n, _ in rows), {}
            for m, n, k in rows:
                if n:
                    alike.setdefault(k, []).append(m.split(":")[0])
            groups = sorted((v for v in alike.values() if len(v) > 1), key=len, reverse=True)
            print(f"{os.path.relpath(f, HERE):38} {same} of {len(rows)}; without a program {sum(n is None for _, n, _ in rows)}"
                  + "".join(f"; wrong alike: {', '.join(g)}" for g in groups))


if __name__ == "__main__":
    a = sys.argv[1:]
    main(list(zip(a[::2], a[1::2])) or [(HERE, os.path.join(HERE, "answers-1.txt")),
                                       (os.path.join(HERE, "again"), os.path.join(HERE, "answers-2.txt"))])
