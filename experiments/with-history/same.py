#!/usr/bin/env python3
"""Which proven faults of a head's four readings are one fault, and which are real, by two answers that do not know the readings (WAR-27; PLAN.md).

    same.py ask ID READINGS DESKS CLONE [1|2] -- COMMAND…     # a desk of the head without its records, the list, and COMMAND run there
    same.py found READINGS DESKS                              # what `compare.py say` takes

READINGS holds ID-cold-2.json, ID-history-1.json, ID-history-2.json as `reader.py judge` wrote them; the first cold reading is ../refutations/claude.jsonl's.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "refutations"))
import reader  # noqa: E402

TASK = """# Which of these are one fault

This directory is a Git repository. Its last commit is a pull request, "{title}"; the commit before it is what it was proposed to.
LIST.json holds {n} statement(s) that something in the pull request is wrong. A test showed what each says about the code's behaviour. Some may tell of one fault in other words.

Say two things, reading the code and the documents as they are at the last commit:

- which statements are the same fault: the same mistake in the same place, so that one repair of it answers both. Two faults that only touch the same function are two.
- whether each fault is real by the pull request's own words: what it or the documents it changes promise, or what its code is plainly for, is not so. One that asks for more than was promised is not real.

Write ANSWER.json here, every number once and nothing else in it:

{{"faults": [{{"items": [1, 4], "real": true, "why": "one sentence"}}]}}

Work in this directory alone and change nothing else in it.
"""
NAME = re.compile(r"\b(?=[0-9a-f]*[0-9])[0-9a-f]{8,64}\b")


def rows(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines() if x]


def proven(i, readings):
    """[(reading 0-3, finding)] whose own test prints FAIL on the head, in no order that tells the reading."""
    first = next(x for x in rows(HERE.parent / "refutations/claude.jsonl") if x["id"] == i)
    four = [first, *(json.loads((Path(readings) / f"{i}-{k}.json").read_text()) for k in ("cold-2", "history-1", "history-2"))]
    return [(k, f) for k, r in enumerate(four) for f in r["findings"] if f.get("here") == "reproduces"]


def listed(i, readings, turn):
    return sorted(proven(i, readings), key=lambda x: hashlib.sha256(f"{turn} {x[1]['statement']} {x[0]}".encode()).hexdigest())


def ask(i, readings, desks, clone, turn, command):
    it = next(x for x in rows(HERE.parent / "refutations/items.jsonl") if x["id"] == i)
    items = listed(i, readings, turn)
    if not items:
        return 0
    at = reader.desk(it, Path(desks) / f"{i}-same-{turn}", clone)
    (at / "TASK.md").write_text(TASK.format(title=it["title"], n=len(items)))
    (at / "LIST.json").write_text(json.dumps([{"number": n, "where": f["where"], "statement": NAME.sub("…", f["statement"])}
                                              for n, (_, f) in enumerate(items, 1)], indent=1, ensure_ascii=False) + "\n")
    return reader.ask(at, command, 2400)


def answer(i, readings, desks, turn):
    """{(reading, statement): (which fault, whether real)}; an answer that does not name each number once is none."""
    items = listed(i, readings, turn)
    if not items:
        return {}
    faults = json.loads((Path(desks) / f"{i}-same-{turn}/ANSWER.json").read_text())["faults"]
    if sorted(n for f in faults for n in f["items"]) != list(range(1, len(items) + 1)) or not all(type(f["real"]) is bool for f in faults):
        raise SystemExit(f"{i}, answer {turn}: not every number once, or real is no boolean")
    return {(items[n - 1][0], items[n - 1][1]["statement"]): (k, f["real"]) for k, f in enumerate(faults) for n in f["items"]}


def joined(one, two):
    """{fault: [found by cold 1, cold 2, history 1, history 2]}: two statements are one fault where both answers join them, and it counts where both call it real."""
    out = {}
    for x in one:
        if one[x][1] and two[x][1]:
            out.setdefault(f"{one[x][0]}-{two[x][0]}", [0] * 4)[x[0]] = 1
    return out


def main(argv):
    if argv[:1] == ["ask"] and "--" in argv:
        k = argv.index("--")
        i, readings, desks, clone, turn = argv[1:k]
        return ask(i, readings, desks, clone, int(turn), argv[k + 1:])
    if argv[:1] == ["found"] and len(argv) == 3:
        ids = [x["id"] for x in rows(HERE.parent / "refutations/items.jsonl") if (Path(argv[1]) / f"{x['id']}-cold-2.json").exists()]
        print(json.dumps({i: joined(*(answer(i, *argv[1:], t) for t in (1, 2))) for i in ids}, indent=1))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
