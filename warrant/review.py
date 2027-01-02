"""The pull request review loop as records (schemas pr-head@1 and finding@1).

A pull request is a pr-head@1 lineage: its root (state `open`: repository, pr, title, serves) and one `head`
version per commit the author asks to have reviewed (commit, tree; guard: an attest `accept` by a
pr/acceptor). The reviewer accepts a head version (an attest) or files findings against it (finding@1
challenges; a finding may carry a test: {file, case, patch}, a new file under tests/). The review replay
checker runs each finding's test at each later head and attests the result on the finding
({verdict: reproduces | does_not_reproduce | no_result | does_not_apply, on: head version, commit, tree}).
A merge is a Git act, observed by an attest {verdict: merged, merge, tip, how} on the head version merged; `how` is
solo, verdicts, accepted (the gate's, by its commit message) or hand.

    python3 -m warrant.review [--root DIR] due --base M [--json]           # the waker's: due for review
    python3 -m warrant.review [--root DIR] gate --base M [--merge] [--gate-var V] [--summary FILE] [--pr N ...]
    python3 -m warrant.review open --pr N --title T [--serves ID ...] --actor A --key SEED
    python3 -m warrant.review head --pr N [--commit SHA] [--answers ID ...] [--awaits CHECK ...] [--awaits-family] --actor A --key SEED
    python3 -m warrant.review merged --pr N --merge SHA --actor A --key SEED
    python3 -m warrant.review identity                                      # the replay checker's actor, code, env
    python3 -m warrant.review [--root DIR] replay --key -                   # the checker: run, attest, print ids
    python3 -m warrant.review verify --base M                               # CI: re-execute replays new since M
    python3 -m warrant.review view [--out FILE]

The commands run on the repository `--root` names, else the Git checkout around the current directory (warrant.repo):
its `.warrant/` (the name of the repository and its trust and profile are its `.warrant/v3.json`'s) and its Git data.

The checker is the actor `review-replayer`, one key bound once. Each replay names the code that ran (`code`, the
digest of the checker's whole import closure: this package's modules; a tools/ shim is outside it, so the checker
runs as `python3 -m warrant.review`)
and its environment (`env`). Whoever holds its seed can sign as it, so CI re-executes every replay new since the
base at the commit it names (`verify`), and refuses a different result or a `code` that is not that commit's."""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import bootstrap as B
from . import chains as CH
from . import engine as E
from . import gate as GT
from . import plain as PL
from . import records as R
from . import shapes as S
from .repo import Failed, Repo, checker_problem, code_tree, dump, emit, enters, env_root, identity, least_guard, load_key, main, offer
from .store import Args

REPLAYER = "review-replayer"          # the replay checker's actor: one key, bound once; its code is in each attest
TEST_FILE = re.compile(r"[a-z0-9_]{1,80}_test\Z")
CASE = re.compile(r"[A-Za-z0-9_.-]{1,40}\Z")
RUN_SECONDS = 600
# A run its jail refused (the waker's sandbox denies all network: a test that serves the reader over 127.0.0.1 cannot
# bind there) observed nothing: it is no replay, and is not filed, as a run that failed is not one. Filed as no_result,
# CI's re-execution with a network got a result, and every later head was replayed into REPLAY_DIFFERS again (#449).
DENIED = "denied"
JAIL_DENIED = re.compile(r"PermissionError: \[Errno 1\] Operation not permitted|\b(?:listen|bind|connect) EPERM\b")
REPLAY_VERDICTS = ("reproduces", "does_not_reproduce", "no_result", "does_not_apply")
PR_HEAD = "pr-head@1"
# pr-head@1 with a head another agent files: `carried`, entered only by a holder of pr/acceptor and accepted as a head is.
# A state of its own and not `head` under `successors`, which would exclude every head filed by an actor without that role.
PR_HEAD_SCHEMA = next(s for s in B.SCHEMAS if s["name"] == PR_HEAD)
PR_HEAD_SCHEMA = dict(PR_HEAD_SCHEMA, states=dict(PR_HEAD_SCHEMA["states"], carried=PR_HEAD_SCHEMA["states"]["head"]),
                      closed=["carried", "head"], successors={"carried": [GT.ACCEPTOR]})


def lineage_of(rep, repository, n):
    found = [L for L, lin in rep["lineages"].items() if lin["schema"] == PR_HEAD
             and rep["_recs"][L]["body"].get("pr") == n and rep["_recs"][L]["body"].get("repository") == repository]
    if len(found) != 1:
        raise Failed("REVIEW", f"{len(found)} pr-head@1 lineages of {repository}#{n} in the store")
    return found[0]


def git(root, *a):
    return GT.git(root, *a).decode().strip()


# ---------------------------------------------------------------- the replay checker

def finding_test(body):
    """(file, case, patch) of a finding's test, or None: a patch that adds one new file tests/<file>.py."""
    t = body.get("test")
    if not (isinstance(t, dict) and set(t) == {"file", "case", "patch"} and isinstance(t["file"], str)
            and TEST_FILE.match(t["file"]) and isinstance(t["case"], str) and CASE.match(t["case"]) and isinstance(t["patch"], str)):
        return None
    files = re.findall(r"^\+\+\+ (?:b/)?(\S+)", t["patch"], re.M)
    if files != [f"tests/{t['file']}.py"] or re.findall(r"^--- (?!/dev/null)", t["patch"], re.M):
        return None
    return t["file"], t["case"], t["patch"]


def run_test(root, file, case, patch):
    """The verdict of a finding's test in the checkout `root`: the patch applied, the file run once, removed."""
    try:                         # the patch on standard input: no file of it anywhere
        GT.git(root, "apply", "--check", "-", stdin=patch.encode())
    except subprocess.CalledProcessError:
        return "does_not_apply"
    GT.git(root, "apply", "-", stdin=patch.encode())
    try:
        r = subprocess.run([sys.executable, "-B", f"tests/{file}.py"], cwd=root, capture_output=True, text=True,
                           timeout=RUN_SECONDS, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        out = r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        out = ""
    finally:
        (Path(root) / "tests" / f"{file}.py").unlink(missing_ok=True)
    lines, named = [x.split() for x in out.splitlines()], ([case], [case + ":"])
    if any(x[:1] == ["FAIL"] and x[1:2] in named for x in lines):
        return "reproduces"
    if any(x[:1] == ["ok"] and x[1:2] in named for x in lines):
        return "does_not_reproduce"
    return DENIED if JAIL_DENIED.search(out) else "no_result"


def to_replay(rep, replayers):
    """[(finding, head version, (file, case, patch))]: each finding's test at each head version of its pull request
    from the one it targets on, that no replayer has observed yet."""
    recs = rep["_recs"]
    seen = {(recs[a]["body"]["target"], recs[a]["body"].get("on")) for a in recs
            if recs[a]["kind"] == "attest" and recs[a]["actor"] in replayers}
    return [x for x in replayable(rep) if x[:2] not in seen]


def replayable(rep):
    """[(finding, head version, (file, case, patch))]: each finding's test at each head version of its pull request
    from the one it targets on."""
    recs, out = rep["_recs"], []
    for c, r in sorted(recs.items()):
        if r["kind"] != "challenge" or r["schema"] != "finding@1" or finding_test(r["body"]) is None:
            continue
        t = r["body"]["target"]
        L = next((L for L, lin in rep["lineages"].items() if t in lin["path"]), None)
        if L is None:
            continue
        path = rep["lineages"][L]["path"]
        for h in path[path.index(t):]:
            if recs[h]["body"].get("state") in GT.HEADS:
                out.append((c, h, finding_test(r["body"])))
    return out


def replay(repo, key):
    """Run every finding's test not yet replayed at the head version whose commit's code this checkout holds (its
    tree equals that commit's tree outside .warrant/), and attest each result as the checker, naming the code that
    ran (this tool's own, wherever --root points) and its environment."""
    me = identity(repo.root)
    trust, profile, _ = repo.config()
    if not E.may_sign(trust, REPLAYER, key.public):
        raise Failed("SIGNER", f"the seed's key is not one .warrant/v3.json binds to {REPLAYER}")
    rep = repo.report()
    head = git(repo.root, "rev-parse", "HEAD")
    code = code_tree(repo.root, head)
    filed = []
    for c, h, (file, case, patch) in to_replay(rep, set(profile["roles"].get("replayer", [])) | {REPLAYER}):
        x = rep["_recs"][h]["body"].get("commit")
        try:
            held = S.hex_of(x, 40) and code_tree(repo.root, x) == code
        except subprocess.CalledProcessError:
            held = False
        if not held:                       # this checkout does not hold that head's code: said, not silent (Codex on #501)
            print(f"not run {c[:12]} on {h[:12]}: this checkout holds another head's code (no observation here)", flush=True)
            continue
        t0 = int(time.time())
        verdict = run_test(repo.root, file, case, patch)
        if verdict == DENIED:
            print(f"not run {c[:12]} on {h[:12]}: the jail denied what its test needs (no observation)", flush=True)
            continue
        body = {"target": c, "verdict": verdict, "on": h, "commit": x, "tree": git(repo.root, "rev-parse", f"{x}^{{tree}}"),
                "test": f"{file}:{case}", "window": [t0, int(time.time())], **me}
        [i] = repo.file(REPLAYER, key, [R.record("attest", REPLAYER, 0, body, refs=[c, h])])
        filed.append(i)
        print(f"{i} {verdict} {c[:12]} on {h[:12]}", flush=True)
    return filed


def _whole_store(root, commit):
    """The store at `commit` as the gate reads it; refused where it is refused or has a problem there: a baseline with less in it than
    was filed would call old records new."""
    try:
        snap, problems = GT.store_at(root, commit)
    except GT.Refused as e:
        raise Failed("STORE", str(e)) from None
    if problems:
        raise Failed("STORE", f"{commit[:12]}: {problems[:2]}")
    return snap


def verify(repo, base):
    """Re-execute every signed replay attest that is new since commit `base`, at the commit it names, in a temporary
    worktree; refused (REPLAY_DIFFERS) when a result differs or its `code` is not the checker's code at that commit
    (CODE_DIFFERS), or when it is not one replay would run: its finding's test at a head version of the finding's pull
    request from the one it targets on, at that version's commit (REPLAY_NOT_DUE). A migrated replay rests on the
    migration and its replay (docs/V3.md §9), not on a re-execution here."""
    _, profile, _ = repo.config()
    replayers = set(profile["roles"].get("replayer", []))
    old = _whole_store(repo.root, base)
    rep = repo.report()
    recs, bad, n = rep["_recs"], [], 0
    due = {(c, h) for c, h, _ in replayable(rep)}
    for i, r in sorted(recs.items()):
        if r["kind"] != "attest" or r["actor"] not in replayers or i in old.lines or r["body"].get("verdict") not in REPLAY_VERDICTS \
                or rep["_basis"].get(i) != "SIGNED":
            continue
        f = recs.get(r["body"]["target"])
        test = finding_test(f["body"]) if f else None
        if test is None:
            bad.append(f"{i[:12]}: its finding has no test")
            continue
        n += 1
        why = _reexecuted(repo, i, r, test, recs, due)
        if why:
            bad.append(f"{i[:12]}: {why}")
    if bad:
        raise Failed("REPLAY_DIFFERS", "; ".join(bad))
    return n


def _reexecuted(repo, i, r, test, recs, due):
    """Why replay attest i (`r`, its finding's `test`) does not hold when re-executed at the commit it names, or None."""
    wt = Path(repo.root) / "build" / f"verify-{os.getpid()}-{i[:12]}"      # the checkout's own scratch, ignored
    why = checker_problem(r["body"], repo.root)
    on = recs.get(r["body"].get("on")) or {"body": {}}
    if why is None and ((r["body"]["target"], r["body"].get("on")) not in due or r["body"].get("commit") != on["body"].get("commit")):
        why = f"REPLAY_NOT_DUE: no replay runs its finding at {str(r['body'].get('on'))[:12]} on {str(r['body'].get('commit'))[:12]}"
    if why:
        return why
    git(repo.root, "worktree", "add", "--detach", "--quiet", str(wt), r["body"]["commit"])
    try:
        got = run_test(wt, *test)
    finally:
        git(repo.root, "worktree", "remove", "--force", str(wt))
    if got != r["body"]["verdict"]:
        return f"says {r['body']['verdict']}, re-executed {got}"
    return None



# ---------------------------------------------------------------- the view

def view(rep):
    recs = rep["_recs"]
    out = ["# Reviews", "", f"Generated from `.warrant/records.jsonl` (snapshot `{rep['snapshot'][:12]}`); a build artifact.", ""]
    for L, lin in sorted(((L, lin) for L, lin in rep["lineages"].items() if lin["schema"] == PR_HEAD),
                         key=lambda x: -int(recs[x[0]]["body"].get("pr") or 0)):
        b = recs[L]["body"]
        out.append(f"## {b.get('repository')}#{b.get('pr')}: {b.get('title')}")
        out.append(f"State {lin['state']}, reliance {lin['reliance']}" + (", FORK" if lin["verdict"] == "FORK" else ""))
        for v in lin["versions"]:
            out += _head_view(rep, v)
        out.append("")
    return PL.lines(out) + "\n"


def _head_view(rep, v):
    """The view's lines of version v when it is a head: its guard, the findings against it, the merge observed."""
    recs = rep["_recs"]
    vb, g = recs[v]["body"], rep["versions"][v]
    if vb.get("state") not in GT.HEADS:
        return []
    out = [f"- head `{v[:12]}` at `{str(vb.get('commit'))[:12]}`: {g['guard']}"
           + (f", carried by {recs[v]['actor']}" if vb["state"] == "carried" else "")
           + (f", accepted by {', '.join(g['accepted_by'])}" if g["accepted_by"] else "")]
    out += [_finding_view(recs, c, x) for c, x in sorted(rep["challenges"].items()) if x["target"] == v]
    for a in sorted(recs):
        if recs[a]["kind"] == "attest" and recs[a]["body"].get("target") == v and recs[a]["body"].get("verdict") == "merged":
            out.append(f"  - merged as `{str(recs[a]['body'].get('merge'))[:12]}` (observed by {recs[a]['actor']})")
    return out


def _finding_view(recs, c, x):
    fb = recs[c]["body"]
    reps = "; ".join(f"{z[1]} on {str(z[0])[:12]}" for z in x["replays"])
    return (f"  - finding `{c[:12]}` by {recs[c]['actor']} ({'counted' if x['counted'] else 'thesis'}"
            f"{', stands' if x['stands'] else ''}): {PL.cut(str(fb.get('statement')), 200)}" + (f" [{reps}]" if reps else ""))


def _resolve_base(root, base):
    """Resolve a branch or ref name to its 40-hex commit id for read-only `due`; pass flags and bad inputs through."""
    if not isinstance(base, str) or not base or base.startswith("-") or S.hex_of(base, 40):
        return base
    try:
        sha = git(root, "rev-parse", "--verify", f"{base}^{{commit}}")
    except (subprocess.CalledProcessError, OSError):
        return base
    return sha if S.hex_of(sha, 40) else base


# ---------------------------------------------------------------- commands

def run(argv=None):
    root, argv = env_root(list(sys.argv[1:] if argv is None else argv))
    ap = Args(prog="warrant.review")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("due")
    g = sub.add_parser("gate")
    for p in (d, g):
        p.add_argument("--base", required=True)
        p.add_argument("--json", action="store_true")
        p.add_argument("--remote", default="origin")
    g.add_argument("--merge", action="store_true")
    g.add_argument("--gate-var", default="")
    g.add_argument("--summary")
    g.add_argument("--pr", type=int, action="append", default=[])
    o = sub.add_parser("open")
    o.add_argument("--title", required=True)
    o.add_argument("--serves", action="append", default=[])
    h = sub.add_parser("head")
    h.add_argument("--commit")
    h.add_argument("--answers", action="append", default=[])
    h.add_argument("--awaits", action="append", default=[], metavar="CHECK",
                   help="a required check that stays red until the verdict: the reviewer is asked all the same")
    h.add_argument("--awaits-family", action="store_true",
                   help="no silence merges it: it waits for a reviewer of another model family, who is asked as ever")
    m = sub.add_parser("merged")
    m.add_argument("--merge", required=True)
    j = sub.add_parser("join")
    for p in (o, h, m, j):
        p.add_argument("--pr", type=int, required=(p is not j))
        p.add_argument("--actor", required=True)
        p.add_argument("--key", required=True)
    sub.add_parser("identity")
    r = sub.add_parser("replay")
    r.add_argument("--key", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--base", required=True)
    w = sub.add_parser("view")
    w.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "due":
            return GT.cmd_due(root, _resolve_base(root, a.base), a.json, a.remote)
        if a.cmd == "gate":
            return GT.cmd_gate(root, a.base, a.merge, a.gate_var == "hold", a.summary, a.pr, a.remote, a.json)
    except GT.Refused as e:  # the gate's refusal is the tool's: exit 2 (a base with no .warrant/merge.json)
        raise Failed(e.code, str(e)) from None
    if a.cmd == "identity":
        dump({"actor": REPLAYER, **identity(root)})
        return 0
    repo = Repo(root)
    if a.cmd == "replay":
        replay(repo, load_key(a.key, root))
        return 0
    if a.cmd == "verify":
        print(f"replays new since {a.base[:12]}: {verify(repo, a.base)} re-executed, all equal")
        return 0
    rep = repo.report()
    if a.cmd == "view":
        from . import drift as D
        D.reading(rep, repo.root)     # the view's reliance as status reads it (Codex 5afe86ba)
        from . import views as VW         # the view's full root and lens under its title (Codex e283140f)
        emit(VW.bound(rep, repo.root, {"REVIEWS.md": view(rep)})["REVIEWS.md"], a.out, root)
        return 0
    key = load_key(a.key, root)
    if a.cmd == "join":
        fork_joins = CH.join_records(repo.view(), a.actor, repo.head(a.actor))
        dump({"filed": repo.file(a.actor, key, fork_joins) if fork_joins else [], "joined": len(fork_joins)})
        return 0
    _, _, name = repo.config()
    # a merge of the base after this actor filed there too forks its chain (CHAIN_FORK): its `joined` attests take
    # the loose tips in first, nothing re-signed, so the record lands on one chain (antigravity's ISM-W6, the form
    # that keeps every record as it was signed). Not with a head: what is filed after the commit it names is its tail,
    # where the gate admits no record of another lineage (TAIL_RECORD_UNREVIEWED), a `joined` attest no more than any
    joins = CH.join_records(repo.view(), a.actor, repo.head(a.actor), adds=True)
    left = len(joins) if a.cmd == "head" else 0
    if left:
        joins = []
        print(f"{left} branch(es) of {a.actor}'s chain are not taken in, and a head's tail may not hold their `joined` "
              "attests. This head is filed without them. To take them in: `warrant join`, commit, then a new head",
              file=sys.stderr)
    dump({"filed": repo.file(a.actor, key, [*joins, _pr_record(repo, rep, a, name)]), "joined": len(joins), "loose": left})
    if a.cmd == "open":                   # four pull requests stood opened with no head, and no reviewer saw them (2027-01-01)
        print(f"#{a.pr} has no head yet, and until it has one nobody is asked to review it. Commit this record, then: warrant review head --pr {a.pr}", file=sys.stderr)
        if not a.serves:                  # an obligation it serves says what brought it
            offer(rep, a.actor, a.serves, "warrant roadmap oblige --goal G --statement S --serves ID, for what this pull request does")
    return 0


def range_snapshots(root, rng):
    """(base, head, base snapshot, head snapshot) of a range BASE..HEAD (HEAD by default) of the checkout at `root`,
    each store read from Git's objects at its commit (gate.store_at, as the gate reads a base); a store with problems
    there is refused. Here, not in warrant.repo, so the core's import closure holds no gate (CF6)."""
    base, _, head = rng.partition("..")
    try:
        base, head = (git(root, "rev-parse", "--verify", f"{x}^{{commit}}") for x in (base, head or "HEAD"))
    except subprocess.CalledProcessError:
        raise Failed("RANGE", f"{rng[:80]!r} is not BASE..HEAD of two commits of this repository") from None
    snaps = []
    for c in (base, head):
        snaps.append(_whole_store(root, c))
    return base, head, snaps[0], snaps[1]


def _head_state(repo, opener, a, schema):
    """The state a head by `a.actor` is filed in: `head` by who may enter it (enters: who opened the pull request's lineage, unless the schema
    names roles), else `carried`, where this store's schema has it and lets the actor. Another's head would be excluded, so it is refused unsigned."""
    profile = repo.config()[1]
    may, roles = {s: enters(schema, opener, profile, s) for s in ("head", "carried")}, {}
    for state in may:
        if a.actor in may[state][0]:
            return state
        roles[state] = may[state][1]
    if roles["head"] is not None:                    # a rule of the schema's own on who files a head at all
        who = sorted(may["head"][0] | may["carried"][0])
        raise Failed("REVIEW", f"the {PR_HEAD} this store counts lets {f'only {chr(44).join(who)}' if who else 'nobody'} file #{a.pr}'s head")
    if not roles["carried"]:                         # not named, or named with no role that may enter it
        raise Failed("REVIEW", f"#{a.pr} is {opener}'s, and the {PR_HEAD} this store counts lets no other actor file its head")
    raise Failed("REVIEW", f"#{a.pr} is {opener}'s: only a holder of {', '.join(roles['carried'])} may carry it")


def _pr_record(repo, rep, a, name):
    """The record `open`, `head` or `merged` files."""
    if a.cmd == "open":
        was = [L for L, lin in rep["lineages"].items() if lin["schema"] == PR_HEAD
               and all(rep["_recs"][L]["body"].get(k) == v for k, v in (("repository", name), ("pr", a.pr)))]
        if was:
            raise Failed("REVIEW", f"#{a.pr} is open already, as {was[0][:12]}: a second opening would leave it with two histories and no head. File its head")
        return R.record("entity", a.actor, 0, {"state": "open", "repository": name, "pr": a.pr, "title": a.title,
                                               "serves": sorted(a.serves)}, PR_HEAD, refs=a.serves, guard=least_guard(rep, PR_HEAD, "open"))
    L = lineage_of(rep, name, a.pr)
    leaf = rep["lineages"][L]["leaf"]
    if leaf is None:
        raise Failed("REVIEW", f"#{a.pr}'s heads fork")
    if a.cmd == "head":
        x = git(repo.root, "rev-parse", "--verify", f"{a.commit or 'HEAD'}^{{commit}}")
        schema = rep["_recs"][rep["schemas"][PR_HEAD]]["body"]
        state = _head_state(repo, rep["_recs"][L]["actor"], a, schema)
        body = {"state": state, "commit": x, "tree": git(repo.root, "rev-parse", f"{x}^{{tree}}"), "answers": sorted(a.answers)}
        waits = [GT.AWAITS + c for c in sorted(set(a.awaits))] + [GT.AWAITS_FAMILY] * a.awaits_family
        if waits:
            body["residual"] = waits
        return R.record("entity", a.actor, 0, body, PR_HEAD, lineage=leaf, refs=a.answers, guard=least_guard(rep, PR_HEAD, state))
    merge = git(repo.root, "rev-parse", "--verify", f"{a.merge}^{{commit}}")
    tip = git(repo.root, "rev-parse", f"{merge}^2")
    return R.record("attest", a.actor, 0, {"target": leaf, "verdict": "merged", "merge": merge, "tip": tip,
                                           "how": merged_how(git(repo.root, "cat-file", "commit", merge))}, refs=[leaf])


MERGE_HOW = (("merge-on-acceptance: revert of", "revert"), ("merge-on-acceptance: solo:", "solo"), ("merge-on-acceptance: verdicts only", "verdicts"),
             ("merge-on-acceptance: head version", "accepted"))


def merged_how(message):
    """How a merge came about, read from its commit object's message (the gate writes it, docs/V3.md §14): `solo` (the
    gate, one model family, its window passed: no second family reviewed it), `verdicts` (the gate, verdicts only),
    `accepted` (the gate, on a pr/acceptor's acceptance), `revert` (the gate's revert of a merge vetoed in its brake
    window), else `hand` (not the gate's merge). The observation says it
    plainly; a reader checks it against the merge commit it names."""
    return next((w for p, w in MERGE_HOW if p in message), "hand")


def entry():
    """The console script `warrant-review`."""
    return main(run)


if __name__ == "__main__":
    sys.exit(main(run))
