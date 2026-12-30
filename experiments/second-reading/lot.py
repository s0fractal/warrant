#!/usr/bin/env python3
"""A second reading by lot: which merged pull requests are read again, and what two lists say of the third (ACC-4).

    lot.py draw FROM NAME=CLONE ...       # the merges after date FROM, one in four by their own hash, one JSON line each
    lot.py estimate ITEMS RESULTS         # what both missed, from `reader.py judge`'s lines on the drawn items
    lot.py try                            # the estimate against made-up readers whose misses are known

An item goes to ../refutations/reader.py (`desk`, `ask`, `judge`), whose desk holds no review and nothing later.
"""
import collections
import json
import math
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "refutations"))
import corpus  # noqa: E402
from reader import git, key  # noqa: E402

ONE_IN = 4                              # of the merges whose change another family read
MAX_DIFF = 200_000
FAMILY = {"claude": "claude", "codex": "gpt", "antigravity": "gemini"}
ENOUGH = 3                              # faults both found: under it no number is said


def readings(recs):
    """{pull request: (title, author, {commit: [(at, actor, finding id or None)]}, {finding: commit that answers it})}."""
    def root(i):
        while recs[i]["lineage"] is not None:
            i = recs[i]["lineage"]
        return i
    heads = {i: r for i, r in recs.items() if r["kind"] == "entity" and r["schema"] == "pr-head@1"}
    out, by_commit = {}, {}
    for i, r in sorted(heads.items(), key=lambda x: x[1]["at"]):
        top = recs[root(i)]["body"]
        row = out.setdefault(top.get("pr"), (top.get("title"), recs[root(i)]["actor"], collections.defaultdict(list), {}))
        if r["body"].get("commit"):
            by_commit[r["body"]["commit"]] = row
            for a in r["body"].get("answers") or []:
                row[3].setdefault(a, r["body"]["commit"])
    for i, r in recs.items():
        b = r["body"]
        if r["kind"] == "attest" and b.get("verdict") == "accept" and heads.get(b.get("target"), {"body": {}})["body"].get("commit"):
            commit, what = heads[b["target"]]["body"]["commit"], None
        elif r["kind"] == "challenge" and b.get("commit") in by_commit:
            commit, what = b["commit"], i
        else:
            continue
        by_commit[commit][2][commit].append((r["at"], r["actor"], what))
    return out


def draw(name, clone, since):
    """The drawn merges of one repository, and why the others drawn are not read."""
    main = next(b for b in ("origin/master", "origin/main") if git(clone, "rev-parse", "-q", "--verify", b, check=False))
    prs, out, left = readings(corpus.records(clone)), [], collections.Counter()
    for line in git(clone, "log", "--first-parent", "--merges", f"--since={since}", "--format=%H %s", main).splitlines():
        merge, _, subject = line.partition(" ")
        left["merges"] += 1
        m = re.search(r"#(\d+)", subject)
        title, author, seen, repairs = prs.get(int(m.group(1)) if m else None, (None, None, {}, {}))
        others = sorted((at, who, c) for c, xs in seen.items() for at, who, _ in xs if who in FAMILY and FAMILY.get(author) not in (None, FAMILY[who]))
        if not others:
            left["no other family read it"] += 1
            continue
        left["read by another family"] += 1
        if int(merge, 16) % ONE_IN:
            continue
        left["drawn"] += 1
        _, first, commit = others[0]
        base = git(clone, "merge-base", commit, f"{merge}^1", check=False).strip()
        size = len(git(clone, "diff", base, commit, "--", ".", ":!.warrant", ":!*.lock", check=False)) if base else 0
        if not 0 < size <= MAX_DIFF:
            left["no change to show" if not size else "too long to show"] += 1
            continue
        found = sorted({i for _, who, i in seen[commit] if who == first and i})
        out.append({"id": key(name, merge)[:16], "kind": "faulty", "repository": name, "pr": int(m.group(1)), "title": title, "author": author,
                    "merge": merge, "commit": commit, "base": base, "size": size, "first": first,
                    "second": next(a for a in sorted(FAMILY) if a not in (author, first)),
                    "first_found": {i: repairs[i] for i in found if i in repairs}, "unanswered": [i for i in found if i not in repairs],
                    "repairs": sorted({repairs[i] for i in found if i in repairs})})
    return out, left


def matched(first, second):
    """The most pairs (a fault of the first, a finding of the second) with every one in one pair at most. `first`: {fault: the
    commit that repaired it}; `second`: for each finding the repairs on which its test no longer fails."""
    of = {}

    def place(s, seen):
        for f in sorted(first):
            if first[f] in second[s] and f not in seen:
                seen.add(f)
                if f not in of or place(of[f], seen):
                    of[f] = s
                    return True
        return False
    return sum(place(s, set()) for s in range(len(second)))


def estimate(n1, n2, both):
    """(all, low, high) by Chapman, with Chao's interval on what neither found; None when too few were found by both."""
    if both < ENOUGH:
        return None
    seen = n1 + n2 - both
    total = (n1 + 1) * (n2 + 1) / (both + 1) - 1
    var = (n1 + 1) * (n2 + 1) * (n1 - both) * (n2 - both) / ((both + 1) ** 2 * (both + 2))
    unseen = total - seen
    if unseen <= 0 or not var:
        return seen, seen, seen
    c = math.exp(1.96 * math.sqrt(math.log(1 + var / unseen ** 2)))
    return total, seen + unseen / c, seen + unseen * c


def of_results(items, rows):
    """The three counts over all the changes read. `rows`: `reader.py judge`'s lines; a finding with `struck` (why it is no
    fault, written by who read its test) counts for nothing."""
    first = {i["id"]: i["first_found"] for i in items}
    n1 = n2 = both = 0
    for r in rows:
        known = first[r["id"]]
        second = [{c for c, v in f["repaired"].items() if v == "does_not_reproduce"} for f in r["findings"]
                  if f.get("here") == "reproduces" and not f.get("struck")]
        n1, n2 = n1 + len(known), n2 + len(second)
        both += matched({i: c[:12] for i, c in known.items()}, second)
    return n1, n2, both


def trial(faults, p1, p2, hard, rng):
    """Two readers of `faults` faults, `hard` of which (a share) either finds five times less often."""
    a, b = set(), set()
    for i in range(faults):
        k = 0.2 if rng.random() < hard else 1
        a |= {i} if rng.random() < p1 * k else set()
        b |= {i} if rng.random() < p2 * k else set()
    return len(a), len(b), len(a & b)


def main():
    what, args = sys.argv[1], sys.argv[2:]
    if what == "draw":
        for name, (clone, _) in corpus.places(args[1:]).items():
            got, left = draw(name, clone, args[0])
            print(f"{name}: {len(got)} to read;", *(f"{v} {k};" for k, v in left.items()), file=sys.stderr)
            for i in got:
                print(json.dumps(i, sort_keys=True))
    elif what == "estimate":
        items, rows = ([json.loads(x) for x in open(f, encoding="utf-8")] for f in args)
        rows = [r for r in rows if r["verdict"]]                           # one that gave no answer read nothing
        n1, n2, both = of_results(items, rows)
        e = estimate(n1, n2, both)
        print(f"{len(rows)} changes: the first found {n1}, the second {n2}, both {both}; one of them {n1 + n2 - both}")
        print("too few in both to say what neither found" if e is None else
              f"at least {e[0] - (n1 + n2 - both):.1f} found by neither ({e[1] - (n1 + n2 - both):.1f} to {e[2] - (n1 + n2 - both):.1f})")
    elif what == "try":
        rng = random.Random(4)
        for faults in (20, 40):
            for hard in (0, 0.5):
                es = [(estimate(*trial(faults, 0.6, 0.4, hard, rng))) for _ in range(4000)]
                said = [e for e in es if e]
                print(f"{faults} faults, {hard:.0%} hard: a number in {len(said) / len(es):.0%}; its mean {sum(e[0] for e in said) / len(said):.1f}; "
                      f"the interval holds the truth in {sum(e[1] <= faults <= e[2] for e in said) / len(said):.0%}, "
                      f"lies below it in {sum(e[2] < faults for e in said) / len(said):.0%}")
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
