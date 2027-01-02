"""What one matter brings with it (PLAN.md). `python3 cone.py --self-test`; `python3 cone.py pin` writes corpus.json;
`python3 cone.py` reads the pinned stores and prints the counts."""
import hashlib
import json
import random
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE, DAY = Path(__file__).resolve().parent, 86400
HOME = Path.home() / "Projects"
REPOS = ["warrant", "minds", "interdict-mesh", "myc", "primitives", "manifesto"]


def rid(r):
    return hashlib.sha256(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def matters(records, schema_names, pr_closed):
    """{id: {kind, opened, parent, closed}} of one store. `records` {id: record}, `pr_closed` {number: time}."""
    root = {}

    def root_of(i):
        seen = []
        while i in records and records[i].get("lineage") and records[i]["lineage"] in records:
            seen.append(i)
            i = records[i]["lineage"]
        for s in seen:
            root[s] = i
        return i

    versions = {}
    for i, r in records.items():
        if r["kind"] == "entity":
            versions.setdefault(root_of(i), []).append((r["at"], i))
    kind_of = {}
    for L in versions:
        name = schema_names.get(records[L]["schema"], records[L]["schema"] or "")
        if name.startswith("obligation@"):
            kind_of[L] = "obligation"
        elif name == "pr-head@1":
            kind_of[L] = "pull request"
    out = {}
    for L, k in kind_of.items():
        out[L] = {"kind": k, "opened": records[L]["at"], "parent": None, "closed": None}
    for i, r in records.items():
        if r["kind"] == "challenge":
            out[i] = {"kind": "challenge", "opened": r["at"], "parent": None, "closed": None}

    def matter_of(x):
        if x in out:
            return x
        if x in records and records[x]["kind"] == "entity":
            return root_of(x) if root_of(x) in out else None
        return None

    for m, row in out.items():
        b = records[m]["body"]
        if row["kind"] == "challenge":
            named = [b.get("target")]
        else:
            named = []
            for f in ("serves", "answers"):
                v = b.get(f)
                named += v if isinstance(v, list) else [v]
        found = {matter_of(x) for x in named if isinstance(x, str)} - {None, m}
        found = [p for p in found if out[p]["opened"] <= row["opened"]]
        row["parent"] = max(found, key=lambda p: (out[p]["opened"], p), default=None)
    for L, k in kind_of.items():
        if k == "obligation":
            last = records[max(versions[L])[1]]
            if last["body"].get("state") in ("done", "released"):
                out[L]["closed"] = last["at"]
                out[L]["unread"] = not any(r["kind"] == "attest" and r["body"].get("target") == max(versions[L])[1]
                                           and r["body"].get("verdict") == "accept" and r["actor"] != last["actor"] for r in records.values())
        else:
            out[L]["closed"] = pr_closed.get(records[L]["body"].get("pr"))
    stood = {}
    for r in records.values():
        b = r["body"]
        if r["kind"] == "attest" and b.get("verdict") == "stand" and isinstance(b.get("answers"), str):
            stood[b["answers"]] = min(r["at"], stood.get(b["answers"], r["at"]))
    for c, row in out.items():
        if row["kind"] != "challenge":
            continue
        t = records[c]["body"].get("target")
        ends = [stood[c]] if c in stood else []
        if t in records and records[t]["kind"] == "entity":
            L = root_of(t)
            ends += [at for at, _ in versions[L] if at > row["opened"]]
            if L in out and out[L]["closed"]:
                if out[L]["closed"] >= row["opened"]:
                    ends.append(out[L]["closed"])
                elif not ends:
                    row["after"] = True         # what it targets was closed before it: nothing in the plan's rule closes it
        row["closed"] = min(ends, default=None)
    return out


def answered(rows, records, versions_of):
    """{pull request: a matter} for one that names no parent and whose later head answers a challenge on another matter filed before it."""
    got = {}
    for m, ids in versions_of.items():
        if m in rows and rows[m]["kind"] == "pull request" and rows[m]["parent"] is None:
            named = {x for i in ids for x in records[i]["body"].get("answers") or [] if x in rows}
            named = [x for x in named if rows[x]["opened"] <= rows[m]["opened"] and rows[x]["parent"] != m]
            if named:
                got[m] = max(named, key=lambda x: (rows[x]["opened"], x))
    return got


def b_of(rows, end, days=14, kind=None):
    """(b, parents) and the children of each parent by its week."""
    kids = {}
    for m, r in rows.items():
        p = r["parent"]
        if p is not None and r["opened"] - rows[p]["opened"] <= days * DAY:
            kids[p] = kids.get(p, 0) + 1
    weeks, n, total = {}, 0, 0
    for m, r in rows.items():
        if r["opened"] <= end - days * DAY and kind in (None, r["kind"]):
            weeks.setdefault(r["opened"] // (7 * DAY), []).append(kids.get(m, 0))
            n, total = n + 1, total + kids.get(m, 0)
    return (total / n if n else None), n, weeks


def interval(weeks, draws=2000, seed=1):
    rnd, ws, got = random.Random(seed), [weeks[w] for w in sorted(weeks)], []
    for _ in range(draws):
        pick = [x for _ in ws for x in rnd.choice(ws)]
        got.append(sum(pick) / len(pick))
    got.sort()
    return got[int(.025 * draws)], got[int(.975 * draws) - 1]


def stock(rows, t):
    return sum(r["opened"] <= t and not (r["closed"] and r["closed"] <= t) for r in rows.values())


def stamp(s):
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()) if s else None


def pin():
    got = {}
    for r in REPOS:
        at = subprocess.check_output(["git", "-C", str(HOME / r), "rev-parse", "origin/HEAD"], text=True).strip()
        prs = json.loads(subprocess.check_output(["gh", "pr", "list", "-R", f"s0fractal/{r}", "--state", "all", "--limit",
                                                  "5000", "--json", "number,closedAt"]))
        got[r] = {"commit": at, "pr_closed": {str(p["number"]): stamp(p["closedAt"]) for p in sorted(prs, key=lambda p: p["number"])}}
    (HERE / "corpus.json").write_text(json.dumps(got, separators=(",", ":"), sort_keys=True) + "\n")


def load():
    rows, end, claims = {}, 0, {}
    for r, c in json.loads((HERE / "corpus.json").read_text()).items():
        text = subprocess.check_output(["git", "-C", str(HOME / r), "show", f"{c['commit']}:.warrant/records.jsonl"], text=True)
        records = {}
        for line in text.splitlines():
            if line.strip():
                x = json.loads(line)["record"]
                records[rid(x)] = x
        names = {i: x["body"]["name"] for i, x in records.items() if x["kind"] == "schema"}
        end = max([end, *(x["at"] for x in records.values())])
        claims[r] = sum(x["kind"] == "entity" and not x.get("lineage") and names.get(x["schema"], x["schema"]) == "claim@1" for x in records.values())
        found = matters(records, names, {int(k): v for k, v in c["pr_closed"].items()})
        versions = {}
        for i, x in records.items():
            L = i
            while x["kind"] == "entity" and records[L].get("lineage") in records:
                L = records[L]["lineage"]
            versions.setdefault(L, []).append(i)
        for m, p in answered(found, records, versions).items():
            found[m]["answers"] = f"{r}:{p}"
        for m, row in found.items():
            rows[f"{r}:{m}"] = dict(row, repo=r, parent=row["parent"] and f"{r}:{row['parent']}")
    return rows, end, claims


def report():
    rows, end, claims = load()
    say = lambda *a: print(*a)  # noqa: E731
    b, n, weeks = b_of(rows, end)
    lo, hi = interval(weeks)
    say(f"matters {len(rows)}, claims apart {sum(claims.values())}, corpus ends {datetime.fromtimestamp(end, UTC):%Y-%m-%d}")
    say(f"b (14 days) {b:.3f} over {n} parents, 95% {lo:.3f}..{hi:.3f}")
    say("verdict:", "each brings less than one" if hi < 1 else "each brings more than one" if lo > 1 else "undecided")
    since = end - 28 * DAY
    opened = sum(r["opened"] > since for r in rows.values())
    outside = sum(r["opened"] > since and r["parent"] is None for r in rows.values())
    closed = sum(bool(r["closed"]) and since < r["closed"] <= end for r in rows.values())
    say(f"last 28 days: opened {opened} ({outside} from outside), closed {closed}: the stock", "grows" if opened > closed else "does not grow")
    say("open at each week's end:", *(stock(rows, end - 7 * DAY * k) for k in range(11, -1, -1)))
    say("\nsecond look")
    for d in (7, 30):
        say(f"  b within {d} days: {b_of(rows, end, d)[0]:.3f}")
    for k in ("obligation", "pull request", "challenge"):
        x, m, _ = b_of(rows, end, 14, k)
        say(f"  parent {k}: {x:.3f} over {m}; open now {sum(r['kind'] == k and not r['closed'] for r in rows.values())}")
    for r in REPOS:
        sub = {m: x for m, x in rows.items() if x["repo"] == r}
        x, m, _ = b_of(sub, end)
        say(f"  {r}: {x if x is None else round(x, 3)} over {m}; open now {stock(sub, end)}")
    none = sum(r["parent"] is None for r in rows.values())
    say(f"  no parent named: {none} of {len(rows)}:", {k: sum(r["parent"] is None and r["kind"] == k for r in rows.values())
                                                     for k in ("obligation", "pull request", "challenge")})
    say(f"  b if each of them had had one of the {n} parents: {b + none / n:.3f}")
    say("\nafter antigravity's objection")
    say(f"  b with the pull requests whose head answers an older finding as its children: {b_of({m: dict(x, parent=x['parent'] or x.get('answers')) for m, x in rows.items()}, end)[0]:.3f}"
        f" ({sum('answers' in x for x in rows.values())} of them)")
    say(f"  challenges filed after what they target was closed, and answered by nothing: {sum(x.get('after', False) for x in rows.values())}")
    say(f"  obligations called closed in the last 28 days that nobody but their author had accepted: "
        f"{sum(bool(x.get('unread')) and since < x['closed'] <= end for x in rows.values())}")


def self_test():
    """A store worked out by hand, then two forests whose b is known, one on each side of 1."""
    def e(i, at, schema, body, lineage=None, kind="entity"):
        return i, {"kind": kind, "at": at, "schema": schema, "body": body, "lineage": lineage}
    recs = dict([
        e("g", 0, "G", {"state": "open"}), e("o", 10, "O", {"state": "open", "serves": ["g"], "answers": "g"}),
        e("p", 20, "P", {"state": "open", "pr": 7, "serves": ["o"]}), e("p2", 30, "P", {"state": "head", "pr": 7, "serves": []}, "p"),
        e("c", 40, None, {"target": "p2"}, kind="challenge"), e("p3", 50, "P", {"state": "head", "pr": 7}, "p2"),
        e("d", 55, None, {"target": "o"}, kind="challenge"), e("s", 60, None, {"verdict": "stand", "answers": "d", "target": "o"}, kind="attest"),
        e("o2", 70, "O", {"state": "done"}, "o"), e("q", 80, "O", {"state": "open", "serves": ["p", "o2"]}),
        e("x", 90, None, {"target": "p3"}, kind="challenge"), e("y", 99, None, {"target": "o2"}, kind="challenge")])
    got = matters(recs, {"G": "goal@1", "O": "obligation@2", "P": "pr-head@1"}, {7: 95})
    want = {"o": (None, 70), "p": ("o", 95), "c": ("p", 50), "d": ("o", 60), "q": ("p", None), "x": ("p", 95), "y": ("o", None)}
    assert {m: (r["parent"], r["closed"]) for m, r in got.items()} == want, got
    b, n, _ = b_of(got, 14 * DAY + 20)          # o and p are old enough; q, c, x came of p, p and d of o
    assert (b, n) == (3, 2), (b, n)
    assert [stock(got, t) for t in (5, 45, 85, 100)] == [0, 3, 2, 2], [stock(got, t) for t in (5, 45, 85, 100)]
    for true in (0.7, 1.3):
        rnd, rows, queue = random.Random(3), {}, []
        for i in range(700):
            rows[i] = {"kind": "x", "opened": rnd.randrange(60 * DAY), "parent": None, "closed": None}
            queue.append(i)
        while queue:
            p = queue.pop()
            for _ in range(2):
                at = rows[p]["opened"] + rnd.randrange(1, 10 * DAY)
                if rnd.random() < true / 2 and at <= 60 * DAY:
                    rows[len(rows)] = {"kind": "x", "opened": at, "parent": p, "closed": None}
                    queue.append(len(rows) - 1)
        b, _, weeks = b_of(rows, 60 * DAY)
        lo, hi = interval(weeks, 400)
        assert abs(b - true) < .08 and (hi < 1 if true < 1 else lo > 1), (true, b, lo, hi)
        print(f"a forest of b {true}: measured {b:.3f}, {lo:.3f}..{hi:.3f}")
    print("self-test OK")


if __name__ == "__main__":
    {"--self-test": self_test, "pin": pin}.get((sys.argv[1:] or [""])[0], report)()
