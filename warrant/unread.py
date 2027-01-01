"""What was merged and nobody of another model family has read.

While the other families are away the gate merges on one family's word (docs/V3.md §14, `solo`). That keeps the work
going; it does not review it. This lists what is still owed that reading, by how much of it the checkout still holds:

    warrant unread [--root DIR] [--path PREFIX ...] [--limit N] [--json]

A merge is unread when its own message, which the gate writes, says `solo`, and the version merged has no acceptance
and no finding its guard counts from an actor of another family than its author's (`actor_families` of `.warrant/merge.json`; an actor
with none declared is not known to be another; where the policy declares no family at all, each actor is its own, as the
gate counts them). `lines` are the lines of HEAD that `git blame` gives to its commits: what
later work replaced needs no reading any more. Records are not counted: they are signed data. A text nobody read is not
wrong, and one that was read is not right: this says where nobody else has looked.

To pay it, read the lines as they stand (`git blame`, or the merge) and accept the version named, as before a merge, or
file a finding on it. Either counts after the merge as before it, and the next run leaves it out.

Not seen: what a person merged by hand, a squash or a rebase, and the merges of a store with no pull request records."""
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from . import jcs as C
from . import gate as GT
from . import plain as PL
from . import review as RV
from .repo import Failed, Repo, dump, env_root, main
from .store import Args

RECORDS = ".warrant/"
PR_HEAD = "pr-head@1"


def brought_by(root):
    """{commit: (when, the first-parent commit of HEAD that brought it)}: each takes what no earlier one brought. {} outside
    a checkout."""
    try:
        main = GT.first_parent(root, "HEAD")
        rows = [x.split() for x in GT.git(root, "rev-list", "--parents", "HEAD").decode().splitlines()]
    except subprocess.CalledProcessError:
        return {}
    parents, when = {x[0]: x[1:] for x in rows}, {}
    for commit, _, at, _ in reversed(main):         # oldest first
        todo = [commit]
        while todo:
            c = todo.pop()
            if c not in when:
                when[c] = (at, commit)
                todo += parents.get(c, [])
    return when


def merged_in(root, rep):
    """{pr-head@1 lineage: (when it was merged, the commit that merged it)}, read from the history of the checkout at
    `root`: the commit its last version names is in HEAD's history, and the first-parent commit that brought it merged it. A gate that
    merges files no `merged` observation, so a sweep that read only those saw no merge of this repository's after
    2026-11-14. {} outside a checkout. Not seen: a squash or a rebase (the commit named is not in the history) and what
    a shallow clone left out; a merge reverted since still counts."""
    when, out = brought_by(root), {}
    for L, lin in rep["lineages"].items():
        if lin["schema"] == PR_HEAD:
            heads = [r["body"]["commit"] for r in (rep["_recs"][v] for v in lin["versions"]) if r["body"].get("commit")]
            if heads and heads[-1] in when:
                out[L] = when[heads[-1]]
    return out


def families(root):
    """The gate's policy at HEAD, for its `actor_families`; {} where the repository has none."""
    try:
        doc = C.parse(GT.git(root, "show", "HEAD:.warrant/merge.json"))
    except (subprocess.CalledProcessError, ValueError):
        return {}
    return doc if isinstance(doc, dict) and GT.actor_families_problem(doc.get(GT.ACTOR_FAMILIES) or {}) is None else {}


def read_by(rep, gate, version):
    """The actors of another family than the author's whose acceptance or finding on the version its guard counts."""
    author, who = rep["_recs"][version]["actor"], gate.get(GT.ACTOR_FAMILIES)
    said = {*rep["versions"][version]["accepted_by"],
            *(rep["_recs"][c]["actor"] for c, x in rep["challenges"].items() if x["target"] == version and x["counted"])}
    if not who:                                                # no families declared: each actor is its own, as at the gate
        return sorted(said - {author})
    own = who.get(author)
    return sorted(a for a in said if own and who.get(a) not in (None, own))


def unread(root, rep):
    """[{lineage, version, pr, title, actor, at, merge}] of the unread merges in HEAD's history, the newest first."""
    gate, out = families(root), []
    for L, (at, merge) in merged_in(root, rep).items():
        v = rep["lineages"][L]["leaf"]
        if v and RV.merged_how(RV.git(root, "cat-file", "commit", merge)) == "solo" and not read_by(rep, gate, v):
            b = rep["_recs"][L]["body"]
            out.append({"lineage": L, "version": v, "pr": b.get("pr"), "title": b.get("title") or "", "actor": rep["_recs"][v]["actor"],
                        "at": at, "merge": merge})
    return sorted(out, key=lambda x: (-x["at"], x["lineage"]))


def held(root, paths=()):
    """{path: {commit: lines}} of HEAD's text outside the records, by who last wrote each line."""
    at = RV.git(root, "rev-parse", "HEAD")
    names = [n for n in GT.git(root, "ls-tree", "-r", "-z", "--name-only", at).decode("utf-8", "surrogateescape").split("\0")
             if n and not n.startswith(RECORDS) and (not paths or n.startswith(tuple(paths)))]
    for p in paths:
        if not any(n.startswith(p) for n in names):
            raise Failed("PATH", f"--path {p!r}: HEAD has no file whose path starts so, outside the records")

    def blame(name):
        try:
            text = GT.git(root, "blame", "-l", at, "--", name)
        except subprocess.CalledProcessError:                  # a submodule or a link: nothing of ours to read
            return {}
        rows = [] if b"\0" in text else text.split(b"\n")          # bytes, not lines
        return Counter(x[:40].decode("ascii", "replace") for x in rows if x)        # ^: the root commit's, no merge's
    with ThreadPoolExecutor(6) as ex:
        return dict(zip(names, ex.map(blame, names)))


def weigh(root, rows, lines):
    """`rows` with `lines` and `files` ({path: lines}), what each merge brought that HEAD still holds; the most first."""
    brought = {}
    for c, (_, merge) in brought_by(root).items():
        brought.setdefault(merge, set()).add(c)
    for x in rows:
        mine = brought.get(x["merge"], set())
        n = {p: sum(k for c, k in by.items() if c in mine) for p, by in lines.items()}
        x["files"] = dict(sorted(((p, k) for p, k in n.items() if k), key=lambda pk: (-pk[1], pk[0])))
        x["lines"] = sum(n.values())
    return sorted(rows, key=lambda x: (-x["lines"], -x["at"], x["lineage"]))


def run(argv=None):
    root, argv = env_root(list(sys.argv[1:] if argv is None else argv))
    ap = Args(prog="warrant unread")
    ap.add_argument("--path", action="append", default=[], help="only files whose path starts with this (repeat)")
    ap.add_argument("--limit", type=int, default=20, help="how many merges to print, the most lines first (default 20)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.limit < 1:
        raise Failed("LIMIT", "--limit is at least 1")
    repo = Repo(root)
    try:
        RV.git(repo.root, "rev-parse", "--verify", "--quiet", "HEAD")
    except subprocess.CalledProcessError:
        raise Failed("NO_COMMIT", f"{repo.root} is no Git checkout with a commit: nothing was merged here") from None
    rows, lines = unread(repo.root, repo.report()), held(repo.root, a.path)
    rows = weigh(repo.root, rows, lines)
    total, owed = sum(sum(by.values()) for by in lines.values()), sum(x["lines"] for x in rows)
    if a.json:
        dump({"unread": rows, "lines": {"unread": owed, "all": total}, "paths": sorted(a.path)})
        return 0
    live = [x for x in rows if x["lines"]]
    for x in live[:a.limit]:
        top = ", ".join(f"{p} {k}" for p, k in list(x["files"].items())[:3])
        print(PL.lines([f"{x['lines']:>6} lines  #{x['pr']} {x['version'][:12]} by {x['actor']}: {x['title'][:90]}", f"{'':<14}{top}"]))
    print(f"unread: {len(rows)} merge(s) nobody of another family read; HEAD holds lines of {len(live)}, {owed} of the {total} lines "
          f"{'under ' + ', '.join(sorted(a.path)) if a.path else 'outside the records'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(run))
