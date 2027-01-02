"""warrant: one command. The core's verbs init, key, trust, bootstrap, put, attest, blob, assess and fmt
(docs/V3.md; output is JSON); status, a reader's summary of a store; join, a writer taking its own chain forks in
(warrant.chains); home, the operator's registry of
repositories (docs/HOME.md); across, one read over every repository registered there; the review loop's commands review, gate, claims and roadmap (`warrant review ...`
is `python -m warrant.review ...`; docs/REPOSITORY.md); drift, whether the bytes the claims checker accepted are
still the bytes at HEAD (warrant.drift); and verify, whether this receiver may rely on a package it was handed, with no
store at all (warrant.verify, docs/VERIFY.md: its exit status is the answer, and the files it names lie anywhere).

The store is --store, else --repo NAME's (a repository registered in Home), else the nearest `.warrant/` from the current directory upward (WARRANT_REPO_ROOT's when
it is set; `init` creates it in the current directory). The trust and the profile are --trust and --profile,
else that store's `v3.json` (docs/REPOSITORY.md): a repository is assessed under its own receiver configuration
with no flag. A seed is read from --key FILE (in the current directory or the operator's home, never through a
path that leaves both) or from WARRANT_KEY; every other file named is inside the current directory."""
import contextlib
import io
import json
import os
import re
import sys
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from warrant import keys as K

from . import across as A
from . import bootstrap as B
from . import chains as CH
from . import engine as E
from . import envelope as EV
from . import sources as SRC
from . import graph as G
from . import home as H
from . import jcs as C
from . import pins as P
from . import plain as PL
from . import records as R
from . import rules as RU
from . import shapes as S
from . import tlog as T
from .store import Args, Refused, Store, confined, dot_of, read_inside, replace_file, rules_file, shelved, views

LOOP = ("review", "gate", "claims", "roadmap", "drift", "snapshot", "anchor", "unread")       # the review loop's commands, each its own module's parser
RECEIVER = "v3.json"                                 # a repository's trust and profile, in its store directory


def here(p):
    """A store, trust, profile or blob file: inside the current directory. "" names none, though the system reads it as the
    directory itself."""
    if p == "":
        raise Refused("an empty string names no file: an unset variable?")
    return confined(p, os.getcwd())


def home(p):
    """A seed: inside the current directory or the operator's home, never named by a path that leaves both."""
    if p == "":
        raise Refused("an empty string names no seed: an unset variable?")
    p = os.path.expanduser(p)
    try:
        return confined(p, os.getcwd())
    except Refused:
        return confined(p, os.path.expanduser("~"))


def store_dir(a):
    """--store inside the current directory; else WARRANT_REPO_ROOT's `.warrant`; else the nearest `.warrant`
    from the current directory upward; else (and for `init`) the current directory's. A store found by default is
    confined, by real path, to the directory it is found in, as --store is to the current one: a `.warrant` link
    is refused, never followed into another store (Codex finding 24b91d75f065)."""
    if a.store is not None:
        store = here(a.store)
        SRC.checkout_of(a.store)                     # a repository's own, reached through a link: refused by this name too
        return store
    if getattr(a, "repo", None) is not None:
        return H.store_of(H.load(), a.repo)
    if os.environ.get("WARRANT_REPO_ROOT"):
        root = Path(os.environ["WARRANT_REPO_ROOT"])
        return str(dot_of(root))
    cwd = Path(os.getcwd())
    if a.cmd != "init":
        for d in (cwd, *cwd.parents):
            if (d / ".warrant").is_dir() or (d / ".warrant").is_symlink():     # a link is found, then refused
                return str(dot_of(d))
    return str(dot_of(cwd))


def receiver(a, store):
    """(trust, profile, repository name or None): each of --trust and --profile when given, else the store's
    v3.json; refused when neither names it. An option given as "" (a shell's unset variable) was given: read as left out,
    the store would be assessed under its own word in place of the reader's."""
    doc = None
    if getattr(a, "trust", None) is None or getattr(a, "profile", None) is None:
        f = Path(store) / RECEIVER
        if not os.path.lexists(f):
            raise Refused(f"no --trust/--profile and no {RECEIVER} in the store {store}: `warrant init` makes a store here")
        doc = rules_file(store)
    trust = C.parse(Path(here(a.trust)).read_text()) if getattr(a, "trust", None) is not None else doc["trust"]
    profile = C.parse(Path(here(a.profile)).read_text()) if getattr(a, "profile", None) is not None else doc["profile"]
    for why in (E.trust_problem(trust), E.profile_problem(profile)):
        if why:
            raise Refused(why)
    return trust, profile, (doc or {}).get("repository")


def _now(a):
    """The store's own records as they are now. The readings of one command share what was parsed and whose signature was checked (store.Reading):
    the file is read again each time, and only a line that was not there before costs anything."""
    a.taken = Store(store_dir(a)).snapshot(getattr(a, "taken", None))
    return a.taken


def _viewed(a, trust, profile, snap=None):
    """The assessment of the store with its sources beside it, `snap` or as it is now, under these rules."""
    whole = _sourced(store_dir(a), _now(a) if snap is None else snap, trust, profile)[0]
    return whole.reading.view(whole, trust, profile)


def signer(a, kind=None):
    seed = Path(home(a.key)).read_text() if a.key is not None else os.environ.get("WARRANT_KEY")
    if not seed:
        raise Refused("a signing seed is needed: --key FILE or WARRANT_KEY")
    key = K.Key.from_seed_hex(seed)
    trust = C.parse(Path(here(a.trust)).read_text()) if a.trust is not None else receiver(a, store_dir(a))[0]
    if not E.may_sign(trust, a.actor, key.public) and not (kind == "challenge" and a.actor == f"key:{key.public}"):
        raise Refused(f"the trust does not bind this key to {a.actor!r}" + ("" if a.trust is not None else ": whoever owns this store adds it with `warrant trust --bind ACTOR=SEED`"))
    return key, trust


def join(a):
    """`join`: one `joined` attest by the actor on each of its chain tips its head does not take in (warrant.chains),
    chained on that head, compare-and-swap on it; the ids filed (none when nothing is loose)."""
    store = store_dir(a)
    key, trust = signer(a, "attest")
    s = Store(store)
    profile = receiver(a, store)[1]
    here = _now(a)
    h = E.head(here, trust, a.actor)["id"]
    recs = CH.join_records(_viewed(a, trust, profile, here), a.actor, h)
    if not recs:
        return []
    if a.at is not None and a.at < recs[0]["at"]:         # dated so, it would leave the branch the head, and be told as joined
        raise Refused(f"--at {a.at} is not after the branch to be joined: {recs[0]['at']} at the least. Nothing was written")
    at = a.at if a.at is not None else max(int(time.time()), recs[0]["at"])
    return s.extend([dict(r, at=at) for r in recs], key, trust, expect_head=h or "", known=here, profile=profile,
                    joined=lambda *terms: _sourced(store, *terms)[0])


def seen_body(a, body):
    """An acceptance with what its signer's view held of the target (warrant.graph.seen_of), as the agent interface's
    prepare gives it (warrant.graph.with_seen); any other verdict, or a store with no rules to read it by (--trust
    without --profile, and no v3.json), as given."""
    if body.get("verdict") != "accept":
        return body
    store = store_dir(a)
    try:
        trust, profile = receiver(a, store)[:2]
    except Refused:                  # no rules to read the store by (--trust alone): it names no horizon
        return body
    return G.with_seen(_viewed(a, trust, profile).report(), body)


def read_at_head(a):
    """The `commit` and `files` of an acceptance that names --file PATH ...: HEAD of the repository whose store this is, and what it holds at each path.
    Refused for a file that HEAD does not hold as it lies here: the acceptance would be of bytes nobody has read."""
    if a.body.get("verdict") != "accept" or {"commit", "files"} & set(a.body):
        raise Refused("--file names what an acceptance was given on; a --body of another verdict, or one with its own commit or files, takes none")
    root = SRC.checkout_of(store_dir(a))
    if root is None:
        raise Refused("--file compares with the repository whose own store this is, and this store is no repository's")
    try:
        head, top = P.git(root, "rev-parse", "HEAD^{commit}"), P.whole_path(root, "--show-toplevel")
        tree, out = P.blobs(root, head), {}
    except subprocess.CalledProcessError:
        raise Refused(f"--file: {root} has no commit to read a file at") from None
    for f in a.file:
        path = os.path.relpath(os.path.join(os.path.realpath(os.path.dirname(f)), os.path.basename(f)), os.path.realpath(top))
        if path not in tree:
            raise Refused(f"--file {f}: no file of that path in HEAD ({head[:12]}): commit it first")
        here, held = Path(top) / path, None
        if here.is_symlink():
            held = "link:" + P.git(top, "hash-object", "--stdin", stdin=os.fsencode(os.readlink(here)))
        elif here.is_file():
            held = P.git(top, "hash-object", "--path", path, "--", str(here))
        if held != tree[path]:       # the bytes themselves: Git's status is silent of a file its index is told not to look at (Codex on #964)
            raise Refused(f"--file {f}: what lies here is not what HEAD ({head[:12]}) holds: commit it first")
        out[path] = tree[path]
    return {"commit": head, "files": out}


def bare(a, body):
    """What to say to who accepts work beside a checkout and names no file, or None: the acceptance stands whatever becomes of the
    code. `show` told it only to those who asked afterwards. A pull request's head names its commit and needs none; what waits for
    nobody is not accepted by it."""
    from . import drift as D
    from .review import PR_HEAD
    store = Path(store_dir(a))
    held = _now(a).lines.get(body.get("target"))
    if body.get("verdict") != "accept" or body.get("files") or not held or not (held[0]["record"]["guard"] or R.guard())["quorum"] or held[0]["record"].get("schema") == PR_HEAD \
            or store.name != ".warrant" or not D._own_checkout(store.parent):
        return None
    return "note: it names no file, so no later edit of one makes it STALE. To accept it as the code is now, file it again with --file PATH for each file you read"


def _as_read(a):
    """The report of the store an act just wrote to, its sources read too, under the receiver that act names; None where it names no
    rules to read by (--trust alone): what is filed is filed, and a note about it refuses nothing."""
    store = store_dir(a)
    try:
        trust, profile = receiver(a, store)[:2]
    except Refused:
        return None
    return G.reported(_viewed(a, trust, profile))


def unheard(a, body):
    """Why the acceptance `body`, now filed by a.actor, moves nothing, or None: the guard of its target counts nobody's acceptance
    of their own version, nor one by an actor that holds none of its roles (docs/V3.md §4). Said, not refused: the record is as
    valid as any, and another reader's profile may count it."""
    if body.get("verdict") != "accept":
        return None
    store = store_dir(a)
    snap, view = _now(a), None
    try:
        trust, profile = receiver(a, store)[:2]
        view = _viewed(a, trust, profile, snap)
        snap = view.snap
    except Refused:                  # no rules to read the store by (--trust alone): who holds a role is not known
        pass
    held = snap.lines.get(body.get("target"))
    r = held[0]["record"] if held else None
    if r is None:
        return None
    guard = r["guard"] or R.guard()
    if not guard["quorum"]:
        return None
    roles = guard["roles"]
    if r["actor"] == a.actor:
        why = "nobody's acceptance of their own version does"
    elif view is not None and not view.holds(a.actor, *roles):
        why = f"{a.actor} holds none of its roles here"
    else:
        return None
    return f"filed, and it counts for nothing: {why}. {r['schema']} waits for {guard['quorum']} attest(s) by {', '.join(roles) or 'another actor'}"


def schema_of(a, name):
    """The body of schema `name` as this store reads it: the counted one under its receiver, else (no rules to read it
    by, --trust alone) the newest schema record of that name in the store; None when there is none."""
    store = store_dir(a)
    snap = _now(a)
    try:
        trust, profile = receiver(a, store)[:2]
        return _viewed(a, trust, profile, snap).schemas.get(name)
    except Refused:
        rows = [e[0]["record"] for e in snap.lines.values()]
        named = sorted((r["at"], r["body"]) for r in rows if r.get("kind") == "schema" and (r.get("body") or {}).get("name") == name)
        return named[-1][1] if named else None


def last_at(a, lineage):
    """The date of the version `lineage`, which a next one is never dated before, though the clock that dated it ran ahead of this one; 0 where nothing
    here holds it, and without rules a source is not read."""
    if lineage is None:
        return 0
    store = store_dir(a)
    snap = _now(a)
    if lineage not in snap.lines:
        try:
            snap = _sourced(store, snap, *receiver(a, store)[:2])[0]
        except Refused:
            return 0
    return snap.lines[lineage][0]["record"]["at"] if lineage in snap.lines else 0


def put(a, kind, body, schema=None, lineage=None, refs=(), guard=None):
    if kind == "schema" and E._schema_problem(body):     # it would lie in the store for good and never count
        raise Refused(f"SCHEMA_NOT_COUNTED: {E._schema_problem(body)}")
    if kind == "entity" and schema and isinstance(body, dict):
        # as the agent's prepare does: the schema's minimal guard for the state when none is named (a closing version
        # with no guard is never effective and waits for nobody), and the references its typed fields name
        s = schema_of(a, schema)
        if s is not None:
            if guard is None and isinstance(s.get("states"), dict):
                guard = s["states"].get(body.get("state"))
            refs = sorted(set(refs) | R.body_refs(s.get("fields") or {}, body))
    key, trust = signer(a, kind)
    at = a.at if a.at is not None else max(int(time.time()), last_at(a, lineage))
    r = R.record(kind, a.actor, at, body, schema=schema, lineage=lineage, refs=refs, guard=guard)
    try:
        profile = receiver(a, store_dir(a))[1]
    except Refused:                                  # --trust alone, and no rules beside the store
        profile = None
    store = store_dir(a)

    def admit(now, recs):          # under the writers' lock, on the store as those who read it do, by the terms given here and by its own
        from .repo import begun
        why = begun(recs, *views(store, now, trust, profile, lambda *terms: _sourced(store, *terms)[0]))
        return [why] if why else []
    return Store(store).append(r, key, trust, expect_head=a.expect_head, admit=admit, known=getattr(a, "taken", None), no_earlier=a.at is None, profile=profile,
                               joined=lambda *terms: _sourced(store, *terms)[0])


WALK = "https://github.com/s0fractal/warrant/blob/master/QUICKSTART.md"          # the package holds no documents: a name alone led nowhere
LOOP_HELP = {
    "review": "the pull request review loop as records: open, head, a finding's replay",
    "gate": "the merge gate: which pull requests a recorded acceptance makes mergeable",
    "claims": "a specification's sentences as claims, their tests and mutants, and the checker that accepts them",
    "roadmap": "goals and obligations: what is open, what is due for whom, close and release",
    "unread": "what was merged and nobody of another model family has read, by the lines still there",
    "drift": "which accepted claims name bytes the checkout no longer holds",
    "snapshot": "Merkle roots of the store and witnesses over them",
    "anchor": "this store witnessing another: what it held, kept here, and whether it still holds it",
}
HELP = {
    "init": "make a store here (.warrant/, with AGENTS.md and the MCP server for agents), or --store DIR",
    "key": "make a signing key (an Ed25519 seed) at --out",
    "trust": "say whose key is whose, and who holds a role, in this repository's .warrant/v3.json (--bind ACTOR=SEED --role ROLE=ACTOR), or in a trust file (--trust FILE)",
    "end": "end a key in the store's v3.json: what it signed until now still counts, but --except ID and what followed it; nothing it signs later",
    "bootstrap": "file the five schemas (claim, goal, obligation, pull request head, finding) as --actor",
    "put": "file one record (--kind entity|schema|attest|challenge); the schema's guard for its state by default. An objection: --kind challenge --ref ID '{\"target\": \"ID\", \"statement\": \"why\"}'",
    "attest": "file an attest on a record, an acceptance by default (--body '{\"verdict\": ...}'); --file PATH names a file it was given on",
    "blob": "store a file's bytes by their hash, for records to cite",
    "assess": "the whole report as JSON: every lineage, version, guard and challenge under this receiver",
    "fmt": "sort the store's records into canonical order",
    "status": "where the store stands, in a few lines (--actor A: what waits for A)",
    "join": "take the actor's forked chain in (one `joined` attest per loose tip)",
    "show": "one record in plain words: its lineage, state, what its guard waits for, who accepted, who objected",
    "envelope": "unified Lifecycle Envelope card for a record or lineage (reliance, provenance, grounding, drift, timers)",
}


def _sourced(store, snap, trust, profile):
    """(`snap` with the sources beside it, per source what was read, the repository's folder or None) of the store at
    `store`: a repository's own store is read with the sources its v3.json and store@1 records name, in every command
    that says what a record's reliance is (a claim its checker accepted in a source read PENDING in `envelope` and
    `show` beside ELIGIBLE in `status`)."""
    root = SRC.checkout_of(store)
    if root is None:
        return snap, [], None
    return (*SRC.with_sources(root, snap, SRC.config_doc(root), trust=trust, profile=profile), root)


def _named(snap, prefix):
    """The one record, blob or line no reader reads (named by its sha256, as `status` names it) whose id starts with `prefix`."""
    ids = {i for held in (snap.lines, snap.blobs, snap.rejected) for i in held if i.startswith(prefix)}
    if len(ids) != 1:
        raise Refused(f"{prefix[:64]!r} names {len(ids)} records or blobs in this store")
    return ids.pop()


def _said(body):
    """The lines of text an acceptance gives as `checked` and `residual`; a member that is no list of them says nothing."""
    lines = {k: [s for s in body[k] if isinstance(s, str) and s.strip()] for k in ("checked", "residual") if isinstance(body.get(k), list)}
    return {k: x for k, x in lines.items() if x}


def show(a):
    """`show ID`: one record as this receiver reads it, in plain words (--json: the same as data)."""
    store = store_dir(a)
    trust, profile = receiver(a, store)[:2]
    snap, read, root_dir = _sourced(store, Store(store).snapshot(), trust, profile)
    view = E.View(snap, trust, profile)
    rep = G.reported(view)
    # reliance as `assess` and `status` read it (G14, docs/V3.md §10): a repository's store beside its checkout through
    # the freshness gate, a store alone with a pinned lineage PINS_NOT_CHECKED, never ELIGIBLE (Codex 3a57ee31)
    from . import drift as D
    D.reading(rep, root_dir)
    i = _named(snap, a.id)
    r = view.recs.get(i)
    out = {"id": i, "kind": r["kind"] if r else "rejected" if i in rep["rejected"] else "blob", "schema": r.get("schema") if r else None,
           "actor": r.get("actor") if r else None, "body": r.get("body") if r else None}
    if i in rep["versions"]:
        root = G.lineage_of(rep, i)
        lin, v = rep["lineages"][root], rep["versions"][i]
        out["lineage"] = {"root": root, "state": lin["state"], "reliance": lin["reliance"], "leaf": lin["leaf"],
                          "effective": lin["effective"]}
        out["guard"] = {"guard": v["guard"], "waiting": v["waiting"], "accepted_by": v["accepted_by"]}
        g = G.grounded(rep, i, view.recs)
        out["grounded"] = g["grounded"]
        # what who accepted it says they checked and left open: their words, which nothing here checks (ACC-9)
        out["changed"] = D.changed(rep, root) if lin["effective"] == i and lin["reliance"] == D.STALE else []
        out["said"] = [{"actor": x["actor"], **_said(x["body"])}
                       for _, x in sorted(view.recs.items(), key=lambda e: (e[1]["at"], e[0]))
                       if x["kind"] == "attest" and x["body"].get("target") == i and x["body"].get("verdict") == "accept" and D.counted(rep, x)]
    out["challenges"] = [{"id": c, "actor": view.recs[c]["actor"], "counted": x["counted"],
                          "statement": str((view.recs[c].get("body") or {}).get("statement", ""))}
                         for c, x in sorted(rep["challenges"].items()) if x["target"] == i and c in view.recs]
    if out["kind"] == "rejected":
        out["rejected"] = rep["rejected"][i]
    out["envelope"] = dict(EV.envelope_of(rep, i, view.recs, profile, root_dir, view.basis), sources_not_read=SRC.unread(read))
    return out


def _action_rule(a):
    """(the rule of --action in the receiver's --policy, its --operators), or (None, None) when no action is named."""
    given = [a.policy, a.action, a.operators]
    if given == [None, None, None]:
        return None, None
    if None in given:
        raise Refused("--policy FILE, --action NAME and --operators FILE go together: the policy counts operators and "
                      "families by your own operators file")
    docs = []
    for flag, path, problem in (("--policy", a.policy, EV.policy_problem), ("--operators", a.operators, G.operators_problem)):
        docs.append(C.parse(Path(here(path)).read_bytes()))
        why = problem(docs[-1])
        if why:
            raise Refused(f"{flag}: {why}")
    if a.action not in docs[0]["actions"]:
        raise Refused(f"--policy names no action {a.action!r}: {', '.join(sorted(docs[0]['actions']))}")
    rule = docs[0]["actions"][a.action]
    if EV.history_problem(rule, docs[1]):
        raise Refused(f"--operators: {EV.history_problem(rule, docs[1])}")
    return rule, docs[1]


def envelope_cmd(a):
    """`envelope ID`: unified Lifecycle Envelope card (--json: raw card)."""
    min_fam = getattr(a, "min_families", 1)
    if min_fam < 1:
        raise Refused("--min-families must be >= 1")
    rule, operators = _action_rule(a)
    if rule is not None and (a.min_provenance is not None or min_fam > 1):
        raise Refused("--policy says what --min-provenance and --min-families would: name one or the other")
    store = store_dir(a)
    trust, profile = receiver(a, store)[:2]
    snap, read, root_dir = _sourced(store, Store(store).snapshot(), trust, profile)
    view = E.View(snap, trust, profile)
    rep = G.reported(view)
    from . import drift as D
    D.reading(rep, root_dir)
    i = _named(snap, a.id)
    card = dict(EV.envelope_of(rep, i, view.recs, profile, root_dir, view.basis), sources_not_read=SRC.unread(read))
    min_prov = getattr(a, "min_provenance", None)
    if rule is not None:
        EV.hold(card, rep, i, view.recs, operators, trust["keys"], a.action, rule, profile, G.refuted_keys(rep, trust["keys"], view.recs, snap.blobs))
    if min_prov is not None or min_fam > 1:
        card["policy_gate"] = EV.check_provenance(card, min_prov or EV._RETOLD, min_fam)
    return card


def show_text(x):
    """`show` for a person."""
    who = f" by {x['actor']}" if x["actor"] else ""
    rows = [f"{x['id'][:12]}  {x['kind']}{' ' + x['schema'] if x['schema'] else ''}{who}"]
    if "rejected" in x:
        rows.append(f"  not read here: {x['rejected']}")
    b = x["body"] or {}
    for k in ("statement", "text", "title", "verdict", "reason"):
        if isinstance(b.get(k), str):
            rows.append(f"  {k}: {b[k]}")
    for k, w in (("established", "holds now, says " + str(x["actor"])), ("residual", "left open, says " + str(x["actor"])), ("refs", "see"), ("evidence", "evidence")):
        rows += [f"  {w}: {s}" for s in (b.get(k) if isinstance(b.get(k), list) else []) if isinstance(s, str)]
    if x["kind"] == "schema":
        rows += [f"  name: {b.get('name')}", "  members: " + ", ".join(f"{k} ({t})" for k, t in sorted(b["fields"].items())),
                 *(["  states: " + ", ".join(sorted(b["states"]))] if isinstance(b.get("states"), dict) else [])]
    if "lineage" in x:
        lin, g = x["lineage"], x["guard"]
        here = f"leaf {str(lin['leaf'])[:12]}" if lin["leaf"] != x["id"] else "this version" if lin["effective"] in (None, x["id"]) \
            else f"of version {lin['effective'][:12]}, the one in force; this version is not"
        rows.append(f"  lineage {lin['root'][:12]}: {lin['state'] or 'no effective version yet'}, {lin['reliance']} ({here})")
        rows.append(f"  guard: {g['guard']}" + (f", waits for {'; '.join(g['waiting'])}" if g["waiting"] else "")
                    + (f"; accepted by {', '.join(g['accepted_by'])}" if g["accepted_by"] else ""))
        rows.append(f"  grounded: {'yes' if x['grounded'] else 'no: it, or something it rests on, is not yet effective and ELIGIBLE'}")
        if g["accepted_by"] and lin["reliance"] == "ELIGIBLE" and x["envelope"]["drift"]["status"] == EV._UNPINNED:
            rows.append("  files: its acceptance names none, so no later edit of a file makes it STALE (`warrant attest --file PATH` names one)")
        if x["changed"]:
            rows.append(f"  files changed since it was accepted: {', '.join(x['changed'])}")
    for y in x.get("said", []):
        for k, w in (("checked", "says it checked"), ("residual", "says it left open")):
            rows += [f"  {y['actor']} {w}: {s}" for s in y.get(k, [])]
    for c in x["challenges"]:
        rows.append(f"  challenged by {c['actor']} ({'counted' if c['counted'] else 'not counted here'}): {c['statement']}")
    return PL.lines(rows) + "\n" + _unread_text(x["envelope"])


def _unread_text(x):
    """What `show` and `envelope` were answered without: PENDING may be an acceptance, ELIGIBLE an objection, only there
    (experiments/cold-claim: a shallow clone lacks the checker's branch, and its claims read PENDING with no word of it)."""
    return "".join(f"  answered without the records of a declared source, which may accept it or object: {s}\n"
                   for s in x["sources_not_read"])


def _parser():
    p = Args(prog="warrant", description=(
        "Warrant keeps work as signed records: what a thing is, who accepted it, who objected. Each reader judges "
        "the same bytes under its own trust and profile and gets one answer: what may be relied on now, and what "
        "still waits, for whom. May I rely on a record of someone else's store? `warrant-agent rely ADDRESS ID`. "
        f"Start: `warrant init`, then {WALK}."))
    sub = p.add_subparsers(dest="cmd", required=True)
    cmds = {n: sub.add_parser(n, help=h) for n, h in HELP.items()}
    for n in LOOP:
        sub.add_parser(n, help=LOOP_HELP.get(n, f"python -m warrant.{n}") + " (its own arguments)", add_help=False)
    sub.add_parser("verify", help="may this receiver rely on a package it was handed? (python -m warrant.verify, its own arguments)",
                   add_help=False)
    sub.add_parser("resolve", help="where the bytes each cited hash names are, over Home (python -m warrant.resolve)",
                   add_help=False)
    sub.add_parser("say", help="a voice on a record, under one's own key, with no rights against it (warrant init --voices)",
                   add_help=False)
    sub.add_parser("intoto", help="acceptances as in-toto attestations in DSSE envelopes: export, verify, blob "
                   "(python -m warrant.intoto, its own arguments; docs/INTOTO.md)", add_help=False)
    for n, c in cmds.items():
        if n not in ("key", "trust", "init"):     # show among them: it reads a store
            g = c.add_mutually_exclusive_group()
            g.add_argument("--store")
            g.add_argument("--repo", help="a repository registered in Home (warrant home)")
    cmds["init"].add_argument("--store")
    cmds["init"].add_argument("--no-entry", action="store_true",
                              help="a repository's store without .warrant/README.md, the AGENTS.md block and CLAUDE.md import (warrant.entry)")
    cmds["init"].add_argument("--no-mcp", action="store_true",
                              help="a repository's store without .warrant/agent.json and the MCP server `warrant` in .mcp.json")
    cmds["init"].add_argument("--as", dest="actor_", metavar="NAME",
                              help="and everything after it, in one go: your key in ~/.warrant/NAME.seed (or the one this machine has for NAME), your name in "
                                   "the store's rules, the kinds of record, and this repository in Home")
    cmds["init"].add_argument("--voices", action="store_true",
                              help="a store of voices: it trusts nobody and gives nobody a role (warrant say files into it)")
    x = sub.add_parser("across", help="one read over every repository registered in Home (docs/HOME.md); output is JSON")
    x.add_argument("query", nargs="?", default="stores", choices=A.QUERIES)
    x.add_argument("subject", nargs="?", help="actor: whose records; rests: a record or blob id, a prefix, or <store>:<id>")
    x.add_argument("--schema")
    x.add_argument("--store", help="the reader's own repository holding signed store@1 subscriptions")
    x.add_argument("--offset", type=int)
    x.add_argument("--max-bytes", type=int)
    h = sub.add_parser("home", help="the operator's registry of repositories and identities (docs/HOME.md)")
    h.add_argument("action", nargs="?", default="list", choices=("list", "add", "identity", "remove"))
    h.add_argument("target", nargs="?", help="add: a repository directory; identity: an actor; remove: a name")
    h.add_argument("--name")
    h.add_argument("--signer")
    h.add_argument("--seed")
    h.add_argument("--store", help="the reader's own repository holding signed store@1 subscriptions")
    h.add_argument("--operation", action="append", dest="operations")
    h.add_argument("--json", action="store_true")
    for n in ("bootstrap", "put", "attest", "join"):
        c = cmds[n]
        c.add_argument("--key")
        c.add_argument("--actor", required=True)
        c.add_argument("--trust")
        c.add_argument("--at", type=int)
        if n != "join":                 # join swaps on the head it read the tips under
            c.add_argument("--expect-head").empty = True     # "": the actor has no signed record yet
    cmds["key"].add_argument("--out", required=True)
    cmds["trust"].add_argument("--trust", help="write a trust file of this name here; without it, add to this repository's .warrant/v3.json")
    cmds["trust"].add_argument("--bind", action="append", default=[], metavar="ACTOR=SEED", help="the actor and the file of their seed (repeatable)")
    cmds["trust"].add_argument("--role", action="append", default=[], metavar="ROLE=ACTOR",
                               help="a role in this repository's v3.json (repeatable): schema/author files schemas; roadmap/acceptor, pr/acceptor and claim/verifier accept "
                                    "others' work, never their own")
    cmds["trust"].set_defaults(store=None)
    cmds["end"].add_argument("key", metavar="PUBLIC", help="the public key, as v3.json names it")
    cmds["end"].add_argument("--except", action="append", default=[], dest="but", metavar="ID",
                             help="a record its owner did not sign (repeatable): neither it nor what the key signed after it in the chain counts")
    cmds["end"].add_argument("--sign-again", dest="again", metavar="SEED",
                             help="the seed file of another key of the same actor: it signs once more what still counts here, and the list need not name it")
    c = cmds["put"]
    c.add_argument("--kind", required=True, choices=R.KINDS)
    c.add_argument("--schema")
    c.add_argument("--lineage")
    c.add_argument("--ref", action="append", default=[])
    c.add_argument("--guard", type=json.loads)
    c.add_argument("body", type=json.loads)
    c = cmds["attest"]
    c.add_argument("target")
    c.add_argument("--body", type=json.loads, default={"verdict": "accept"})
    c.add_argument("--file", action="append", default=[], metavar="PATH",
                   help="a file the acceptance was given on, as HEAD holds it (repeat it): once HEAD holds other bytes there, the accepted work reads STALE")
    cmds["blob"].add_argument("file")
    for n in ("assess", "status"):
        c = cmds[n]
        c.add_argument("--trust")
        c.add_argument("--profile")
        c.add_argument("--as-of", type=int)
    cmds["assess"].add_argument("--lineage")
    for n in ("put", "attest"):
        cmds[n].add_argument("--id", action="store_true", help="print the new record's id alone")
    c = cmds["show"]
    c.add_argument("id", help="a record or blob id, or 8 or more of its first hex digits")
    c.add_argument("--trust")
    c.add_argument("--profile")
    c.add_argument("--json", action="store_true")
    c = cmds["envelope"]
    c.add_argument("id", help="a record or blob id, or 8 or more of its first hex digits")
    c.add_argument("--trust")
    c.add_argument("--profile")
    c.add_argument("--json", action="store_true")
    c.add_argument(
        "--min-provenance",
        choices=EV.GATE_TIERS,
        help="fail closed unless reliance is ELIGIBLE, grounded, unexpired, and meets this tier",
    )
    c.add_argument(
        "--min-families",
        type=int,
        default=1,
        help="minimum distinct signer families required by the provenance gate (default: 1)",
    )
    c.add_argument("--policy", help="your action-policy/1 file: what each action may rest on (with --action and --operators)")
    c.add_argument("--action", help="the action you are about to take: exit 1 unless its rule in --policy is met")
    c.add_argument("--operators", help="your operators/1 file: whose account each actor is and its model family")
    cmds["status"].add_argument("--actor", help="also what waits for this actor")
    cmds["status"].add_argument("--json", action="store_true")
    cmds["status"].add_argument("--shown", metavar="PROOFS", help="a file of a transparency log's answers (docs/TLOG.md), with --logs: also what a log was shown and this store lacks")
    cmds["status"].add_argument("--logs", help="a logs/1 file: the logs you hold a public key of")
    return p


def _enrol(store, binds, roles):
    """Add keys and roles to the v3.json of the repository's store at `store`: how its first signers come in. Nothing is taken out, and
    a store whose rules are signed (rules@1) is refused: there the next rules are a record that others accept, not one more line."""
    if SRC.checkout_of(store) is None or not (Path(store) / RECEIVER).is_file():
        raise Refused("keys are added to a repository's .warrant/v3.json; `warrant init` makes one here; for a store alone, name a trust file: --trust FILE")
    held = Store(store)
    with held.locked():
        doc = rules_file(store)
        if any(e["record"]["schema"] == RU.RULES for es in held.snapshot().lines.values() for e in es):
            raise Refused("this store's rules are signed records (rules@1): a new key or role is their next version, filed and accepted, not an edit of v3.json. "
                          "Where nobody is left who may sign it, docs/TRUST.md of Warrant says what a reader can still do")
        trust, profile = doc["trust"], doc["profile"]
        for why in (E.trust_problem(trust), E.profile_problem(profile)):
            if why:
                raise Refused(why)
        for actor, keys in binds.items():
            trust["keys"][actor] = sorted({*trust["keys"].get(actor, ()), *keys})
        for role, actors in roles.items():
            if unknown := sorted(set(actors) - set(trust["keys"])):
                raise Refused(f"--role {role}: no key is bound to {', '.join(unknown)}")
            profile["roles"][role] = sorted({*profile["roles"].get(role, ()), *actors})
        for why in (E.trust_problem(trust), E.profile_problem(profile)):
            if why:
                raise Refused(why)
        replace_file(Path(store) / RECEIVER, (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode(), store, ".v3.")
    return {"trust": trust, "profile": profile}


def _trust(a):
    """Each seed's public key bound to its actor: in a trust/3 file written whole in the current directory (--trust), else in this repository's v3.json."""
    keys, roles, store = {}, {}, None if a.trust is not None else store_dir(a)
    for b in a.bind:
        actor, _, seed = b.partition("=")
        path = Path(home(seed))
        if store is not None and path.is_relative_to(os.path.realpath(Path(store).parent)):
            raise Refused(f"{seed}: a seed lives outside the repository")
        keys.setdefault(actor, set()).add(K.Key.from_seed_hex(path.read_text()).public)
    for x in a.role:
        role, _, actor = x.partition("=")
        if not role or not actor:
            raise Refused(f"--role {x}: ROLE=ACTOR")
        roles.setdefault(role, set()).add(actor)
    if not keys and (store is None or not roles):
        raise Refused("nothing to write: --bind ACTOR=SEED" + ("" if store is None else ", --role ROLE=ACTOR"))
    if store is not None:
        return _enrol(store, keys, roles)
    if roles:
        raise Refused("--role goes into a repository's v3.json; a trust file holds keys alone")
    doc = {"warrant": "trust/3", "keys": {x: sorted(v) for x, v in sorted(keys.items())}}
    why = E.trust_problem(doc)
    if why:
        raise Refused(why)
    name = os.path.basename(a.trust)        # a trust file of the current directory, by its name alone
    if name != a.trust or name in ("", ".", ".."):
        raise Refused("--trust names a file of the current directory")
    Path(os.getcwd(), name).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc


def _end(a):
    from . import ended
    store = store_dir(a)
    root = SRC.checkout_of(store)
    if root is None:
        raise Refused("a key is ended in a repository's .warrant/v3.json")
    again = None if a.again is None else K.Key.from_seed_hex(Path(home(a.again)).read_text())

    def decide():
        rules = read_inside(Path(store) / RECEIVER, store)
        trust, profile, _ = receiver(a, store)
        own, named = Store(store).snapshot(), SRC.config_doc(root)      # the sources are named by one reading: loaded, checked and located by it (Codex on #898)
        snap, rows = SRC.with_sources(root, own, named, trust=trust, profile=profile)
        away = ended.unread(root, own, named, trust, profile, a.key, rows)
        if away:
            raise Refused(f"cannot read a source that may hold records of this key: {'; '.join(away)}. Those records would stop counting, so nothing was written")
        return ended.end(root, snap, json.loads(rules), a.key, a.but, again, SRC.places(own, named, rows, trust, profile))
    return ended.write(root, decide)


def _assess(a):
    """The engine's report; for a repository's store read now, with the freshness gate applied as `status`, `drift`
    and the agent's `context` apply it (G14): `assess` alone once printed ELIGIBLE for a lineage they read STALE (the
    analysis session, 2026-11-13). What the gate read is under `checkout`, and `assessment` stays the engine's. A
    repository's store is read with its sources (`sources`, as `status` names them): without them a claim its checker
    accepted read PENDING here beside ELIGIBLE in `show`, and a reader who compared the two believed this one
    (experiments/cold-claim). `canonical` is of the store's own file."""
    store = store_dir(a)
    trust, profile, _ = receiver(a, store)
    own = Store(store).snapshot()
    snap, srcs, root_dir = _sourced(store, own, trust, profile)
    from . import drift as D
    rep = G.reported(E.View(snap, trust, profile, a.as_of))
    if a.as_of is None and root_dir is not None:
        D.reading(rep, root_dir)                       # the gate when that folder is a checkout's top, else not_checked
    else:                         # no checkout read beside it: a pinned lineage reads PINS_NOT_CHECKED (§10)
        D.not_checked(rep)
    if not a.lineage:
        return dict({k: v for k, v in rep.items() if not k.startswith("_")}, canonical=own.canonical, sources=srcs)     # what starts so is a note for readers in this process
    if a.lineage not in rep["lineages"]:           # null would read as a lineage nothing is known of
        root = next((L for L, x in rep["lineages"].items() if a.lineage in x["versions"]), None)
        raise Refused(f"--lineage: {a.lineage!r} is no lineage here" + (f"; it is a version of {root}" if root else ", by its root's full id"))
    return {"lineage": rep["lineages"][a.lineage], "sources": srcs,
            "versions": {v: rep["versions"][v] for v in rep["lineages"][a.lineage]["versions"]}}


def status(a):
    """A reader's summary of one store under its receiver: the snapshot, the schemas, lineages by schema and
    state, reliance, what is wrong, and (with --actor) what waits for that actor (warrant.graph.frontier)."""
    if (a.shown is None) != (a.logs is None):
        raise Refused("--shown and --logs go together: the proofs, and whose logs you believe")
    store = store_dir(a)
    trust, profile, name = receiver(a, store)
    own = Store(store).snapshot()
    snap, srcs, root = _sourced(store, own, trust, profile)
    now = root is not None and a.as_of is None              # a repository's store, read as it is: its history and its checkout are read beside it
    from . import removed as RV
    beside = ThreadPoolExecutor(1)       # Git reads the history while the store is assessed
    found = beside.submit(RV.losses, root) if now else None
    beside.shutdown(wait=False)
    view = E.View(snap, trust, profile, a.as_of)
    rep, forks = G.reported(view), CH.forks(view)
    from . import drift as D
    if now:
        D.reading(rep, root)         # G14 (the gate when root is a checkout's top, else not_checked): a lineage whose acceptances name other bytes than HEAD's counts STALE here too
    else:                            # no checkout compared: a pinned lineage reads PINS_NOT_CHECKED, never ELIGIBLE (§10)
        D.not_checked(rep)
    brakes = open_brakes(root) if now else None
    gone = None
    kept = SRC.places(own, SRC.config_doc(root), srcs, trust, profile) if root is not None else []
    if found:
        gone = RV.removed(root, found.result(), snap, own.raw, trust, kept)
    shown = None
    if a.shown is not None:
        try:
            logs = T.logs_of(Path(here(a.logs)).read_bytes())
        except T.Bad as e:
            raise Refused(f"--logs {a.logs}: {e}") from None
        shown = RV.lost(root, T.read(Path(here(a.shown)).read_bytes(), logs), snap, trust,
                        kept, shelved(store))                     # with --as-of too: what is archived now is not lost
    lineages, reliance = {}, {}
    for lin in rep["lineages"].values():
        by, state = lineages.setdefault(lin["schema"], {}), lin["state"] or "none"     # none: no effective version yet
        by[state] = by.get(state, 0) + 1
        reliance[lin["reliance"]] = reliance.get(lin["reliance"], 0) + 1
    return {"repository": name, "identity": G.identity(rep, snap), "rules": RU.of(store, own), "store": store, "snapshot": rep["snapshot"], "assessment": rep["assessment"],
            "trusted": sorted(trust.get("keys", {})), "roles": {r: sorted(a) for r, a in sorted(profile.get("roles", {}).items())},
            "records": len(snap.lines), "blobs": len(snap.blobs), "canonical": rep["canonical"],
            "completeness": rep["completeness"], "rejected": len(rep["rejected"]),
            "chain_forks": sorted({f[0] for f in rep["chains"]["forks"]}),
            "chain_forks_open": sorted({f[0] for f in forks["open"]}), "schemas": sorted(rep["schemas"]),
            "schemas_pending": sorted(rep["schemas_pending"]), "problems": rep["problems"],
            "lineages": {k: dict(sorted(v.items())) for k, v in sorted(lineages.items())},
            "reliance": dict(sorted(reliance.items())), "ungrounded": G.ungrounded(rep, view.recs), "out_of_reach": out_of_reach(rep, trust, profile, view.recs),
            "frontier": G.frontier(rep, profile, a.actor, view.recs) if a.actor else None,
            "read_again": D.again(rep, a.actor) if a.actor else [],
            "stranger": G.stranger(rep, trust, profile, a.actor, view.recs) if a.actor else None, "brakes": brakes, "removed": gone, "shown": shown,
            "sources": srcs}


def open_brakes(root):
    """The gate's brakes still open at this checkout's HEAD (warrant.gate.brakes: merges the owner may still veto, read
    from the merge messages, no network), each with whether the gate's exact revert of it is still possible
    (revert_plan: `revertable`, or why not); None outside a git checkout."""
    from . import gate as GT
    try:
        head = subprocess.run(["git", "--no-replace-objects", "-C", str(root), "rev-parse", "HEAD^{commit}"], capture_output=True, text=True,
                              check=True).stdout.strip()
        out = []
        for b in GT.brakes(root, head):
            _, why = GT.revert_plan(root, head, b["merge"])
            out.append(dict(b, revertable=why is None, **({"why": why} if why else {})))
        return out
    except (subprocess.CalledProcessError, OSError, GT.Refused):
        return None


def _counts(d):
    return " · ".join(f"{k} {n}" for k, n in d.items()) or "none"


def out_of_reach(rep, trust, profile, recs):
    """[{schema, state, why, begins, waiting, used}] of the states of the schemas in force into which no lineage can move under this trust and
    profile (docs/V3.md §3, §4): the guard a state asks for counts nobody's acceptance of their own version, and a state its schema's `successors`
    names is entered by a holder of those roles alone. `begins`: a new lineage may start there, since `successors` binds the later versions only.
    `waiting`: the lineages whose last version is there and waits, whether or not an earlier one stands; `used`: the lineages of the schema. A closed state whose guard `requires` a lineage that nobody here can close is out of
    reach too, for a next version and for a first one (_closable); what a single record requires, or its root pins, beyond its schema is not looked at, nor whether the store has room."""
    may = {a for a, keys in trust["keys"].items() if any(E.may_sign(trust, a, k) for k in keys)}

    def held(roles):
        return may & {a for r in roles for a in profile["roles"].get(r, [])}

    def unsayable(g):
        """Why no attest can say what guard `g` asks of one, or None: its target is the version it accepts, and it is a record, with a record's bounds."""
        if "target" in g["match"]:
            return "its guard names the target of the acceptance it asks for, and no version can hold its own id"
        try:
            R.record("attest", "a", 0, {**g["match"], "target": "0" * 64}, refs=["0" * 64])
        except (R.Invalid, ValueError) as e:
            return f"no record can say what its guard asks an acceptance to say: {str(e)[:120]}"
        return None

    def counted(g):
        return set() if g is None or unsayable(g) else held(g["roles"])

    def asked(b, state, pin):
        """The least guard of a version entering `state` in a lineage whose root holds `pin` (None: nothing) in the member that the schema pins (docs/V3.md §4)."""
        g = b["states"][state]
        if pin is None or state not in b["closed"]:
            return g
        g = g or R.guard()
        if any(g["match"].get(k, x) != x for k, x in pin.items()):
            return R.guard(1, [])           # the two ask one member for two values
        return g if g["quorum"] and not set(pin) - set(g["match"]) else R.guard(g["quorum"] or 1, g["roles"] if g["quorum"] else [r for r in profile["roles"] if S.is_actor(r)], {**g["match"], **pin}, g["requires"])

    def unfileable(b, state, g, pin=0):
        """Why no version can enter `state` under guard `g` with `pin` in the member that the schema pins, or None: the shortest body that the schema's
        members allow is a record's too. An `obj` may be any value (docs/V3.md §4), a digit the shortest."""
        some = {"str": "", "int": 0, "bool": True, "ref": "0" * 64, "obj": 0}
        body = {k: pin if k == b.get("pinned") else some.get(t, []) for k, t in b["fields"].items() if not t.endswith("?")}
        try:
            R.record("entity", "a", 0, dict(body, state=state), "a", refs=["0" * 64], guard=g)
        except (R.Invalid, ValueError) as e:
            return f"no record can enter it: {str(e)[:120]}"
        return None

    def asks(b, state):                     # what a version there names, and each after it owes
        return set((b["states"][state] or {}).get("requires", ()))

    def needs(b, state):                    # the engine looks for it at a closed state alone
        return asks(b, state) if state in b["closed"] else set()

    def entry(b, state, pin, shut, owed):
        """(why no lineage whose root pins `pin` can move into `state`, or None; whether one may begin there). `owed`: what every such root requires, and so each version after it (docs/V3.md §4), of what nobody can close."""
        g = asked(b, state, pin)
        named, need = b["successors"].get(state), g["quorum"] if g else 0
        file, accept = may if named is None else held(named), counted(g)
        enters, never = any(len(accept - {a}) >= need for a in file), unfileable(b, state, g)
        begins = not shut and not unfileable(b, state, g, pin) and any(len(accept - {a}) >= need for a in may)
        if never:
            return never, begins
        shut = shut or (owed if state in b["closed"] else shut)
        if enters and not shut:
            return None, begins
        if enters:
            return f"it requires {', '.join(L[:12] for L in shut)} closed, which " + ("no lineage here is" if not any(L in rep["lineages"] for L in shut) else "nobody here can close"), begins
        if not file:
            return "nobody here may sign" if named is None else (f"nobody who may sign holds {' or '.join(named)}, who alone may file it" if named
                                                                 else "its schema names no role that may file a next version there"), begins
        if need and not g["roles"]:
            return f"it asks for {need} and names no role whose acceptance counts", begins
        if need and unsayable(g):
            return unsayable(g), begins
        if len(accept) < need:
            return f"it asks for {need} of {' or '.join(g['roles'])}, and " + (f"{len(accept)} may sign: {', '.join(sorted(accept))}" if accept else "nobody who may sign holds that"), begins
        return f"{', '.join(sorted(file))} alone may file it, no acceptance of one's own counts, and too few others hold {' or '.join(g['roles'])}", begins
    can = _closable(rep, recs, may, held, counted, asked, unfileable, needs) if any(asks(recs[i]["body"], s) for i in rep["schemas"].values() for s in recs[i]["body"]["states"] or {}) else set()
    out = []
    for name, i in sorted(rep["schemas"].items()):
        b = recs[i]["body"]
        mine = [x for x in rep["lineages"].values() if x["schema"] == name]
        pins = [pin for pin in ((None, {}) if b["fields"].get(b.get("pinned")) == "obj" else (None,))       # what a root may hold there: null, which pins nothing, or an object, two bytes less
                if not all(unfileable(b, s, asked(b, s, pin), pin) for s in b["states"] or {})]
        owed = [min((sorted(asks(b, s) - can) for s in b["states"] or {} if not unfileable(b, s, asked(b, s, pin), pin)), key=len, default=[]) for pin in pins]
        for state in sorted(b["states"] or {}):
            shut = sorted(needs(b, state) - can)
            entries = [entry(b, state, pin, shut, due) for pin, due in zip(pins, owed)] or [("no record can begin a lineage of its schema", False)]
            if not all(why for why, _ in entries):
                continue
            why, begins = entries[0][0], any(x for _, x in entries)
            waiting = sum(bool(x["leaf"]) and rep["versions"][x["leaf"]]["guard"] == "PENDING" and recs[x["leaf"]]["body"].get("state") == state for x in mine)
            out.append({"schema": name, "state": state, "why": why, "begins": begins, "waiting": waiting, "used": len(mine)})
    return out


def _closable(rep, recs, may, held, counted, asked, unfileable, needs):
    """The lineages that are closed or that somebody can close: a version of theirs that waits in a closed state is one that others' acceptances can still meet, or a closed state of their schema is one that who may file it next (the root's own actor, or a holder of the roles
    that `successors` names) enters with acceptances of others, all that it and the versions before it require being closable itself. A least fixpoint, as the engine's (V3 §6): lineages that
    only wait for one another in a circle are none of them; nor is one with two next versions."""
    body = lambda name: recs[rep["schemas"][name]]["body"]  # noqa: E731
    can, ways = set(), {}
    for L, lin in rep["lineages"].items():
        if lin["schema"] not in rep["schemas"]:
            continue
        b = body(lin["schema"])
        if lin["effective"] and recs[lin["effective"]]["body"].get("state") in b["closed"]:
            can.add(L)
        elif not lin["forks"]:
            before = {x for v in lin["versions"] for x in (recs[v]["guard"] or {}).get("requires", ())}
            v, later = lin["leaf"], set(lin["versions"])
            while v and v != lin["effective"]:             # what waits already may still be accepted, though nobody could file it now
                g, said = recs[v]["guard"], rep["versions"][v]
                if recs[v]["body"].get("state") in b["closed"] and (g is None or len(set(said["accepted_by"]) | counted(g) - {recs[v]["actor"]}) >= g["quorum"]):
                    ways.setdefault(L, []).append({x for y in later for x in (recs[y]["guard"] or {}).get("requires", ())})
                later, v = later - {v}, recs[v]["lineage"]
            for state in b["closed"]:
                named, g = b["successors"].get(state), asked(b, state, recs[L]["body"].get(b["pinned"]) if "pinned" in b else None)
                file, accept = may & {recs[L]["actor"]} if named is None else held(named), counted(g)
                if any(len(accept - {a}) >= (g["quorum"] if g else 0) for a in file) and not unfileable(b, state, g):
                    ways.setdefault(L, []).append(before | needs(b, state))
    grew = True
    while grew:
        more = {L for L, each in ways.items() if L not in can and any(w <= can for w in each)}
        can |= more
        grew = bool(more)
    return can


def _out_of_reach_rows(found):
    """What `status` says of them: each in a schema this store uses, and how many others there are."""
    used = [x for x in found if x["used"]]
    rows = [f"{x['schema']} {x['state']}: {x['why']}" + ("; a new lineage may still begin there" if x["begins"] else "")
            + (f"; {x['waiting']} wait(s) there" if x["waiting"] else "") for x in used]
    rows += [f"{len(found) - len(used)} more in schemas no lineage here uses: --json lists them"] if len(found) > len(used) else []
    return [("no way in" if i == 0 else "", r) for i, r in enumerate(rows)]


def _ungrounded_rows(found, eligible):
    """What `status` says of the ELIGIBLE that rest on what no reader may rely on: ELIGIBLE is said of a lineage alone (docs/V3.md §10)."""
    if not found:
        return [("grounded", "every ELIGIBLE one, with all it rests on")] if eligible else []
    out = [("grounded", f"{eligible - len(found)} of {eligible} ELIGIBLE; the others rest on what is not in force or not ELIGIBLE (`warrant show ID`):")]
    out += [("", f"{x['version'][:12]}  {x['schema']}  " + ("on itself, in a circle" if x["on"] == x["version"] else f"on {x['on'][:12]}: {x['why']}"))
            for x in found[:5]]
    return out + ([("", f"and {len(found) - 5} more: --json lists them")] if len(found) > 5 else [])


def render(st):
    """`status` for a person: one line per fact, the same facts as its --json."""
    ident = st["identity"]
    rows = [("repository", st["repository"] or "(no repository named)"),
            ("identity", f"{ident['identity'][:12]} (the genesis of its rules@1)" if ident["identity"] else ident["why"]),
            ("rules", RU.line(st["rules"])),
            ("store", f"{st['store']} · snapshot {st['snapshot'][:12]}"),
            ("records", f"{st['records']} · blobs {st['blobs']} · {'canonical' if st['canonical'] else 'NOT canonical'}"
                        f" · rejected {st['rejected']} · completeness {st['completeness']}"),
            ("receiver", (f"{len(st['trusted'])} trusted actor(s) · roles: " + "; ".join(f"{r} {', '.join(a)}" for r, a in st["roles"].items()))
                         if any(st["roles"].values()) else
                         f"{len(st['trusted'])} trusted actor(s) · no actor holds a role: no acceptance counts here yet "
                         "(`warrant trust --bind ACTOR=SEED --role ROLE=ACTOR` adds both to .warrant/v3.json)"),
            ("schemas", (", ".join(st["schemas"]) or "none: `warrant bootstrap` files them")
                        + (f" (pending: {', '.join(st['schemas_pending'])})" if st["schemas_pending"] else ""))]
    w = max([len(k) for k in st["lineages"]] or [0])
    rows += [("lineages" if i == 0 else "", f"{k.ljust(w)}  {_counts(v)}") for i, (k, v) in enumerate(st["lineages"].items())]
    rows += [("reliance", _counts(st["reliance"])), *_ungrounded_rows(st["ungrounded"], st["reliance"].get("ELIGIBLE", 0)),
             *_out_of_reach_rows(st["out_of_reach"]),
             ("chain forks", (", ".join(st["chain_forks"]) + f" · open: {', '.join(st['chain_forks_open']) or 'none'}")
                             if st["chain_forks"] else "none"),
             ("problems", f"{len(st['problems'])}" if st["problems"] else "none")]
    for x in st.get("sources") or []:
        if not x["ref"]:
            what = f"not read: {x['why']}"
        elif not x["commit"]:
            what = f"not in this clone: {SRC.fetch(x['ref'])}"
        elif x.get("why"):
            what = f"not read: {x['why']}"
        else:
            what = f"{x['records']} record(s) by its actors at {x['commit'][:12]}"
            what += f", {x['left_out']} by others left out" if x["left_out"] else ""
        rows.append(("source", f"{x['name']} at {x['ref'] or 'no ref'}: {what}"))
    from . import removed as RV
    rows += RV.rows(st.get("removed"))
    rows += RV.lost_rows(st["shown"]) if st.get("shown") else []
    if st.get("brakes") is not None:
        rows.append(("brakes", f"{len(st['brakes'])} open (the owner may veto; the gate reverts a vetoed merge)" if st["brakes"] else "none open"))
        rows += [("", f"#{b['pr']} merged as {b['merge'][:12]}, until {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(b['until']))}"
                      f" · {'revertable' if b['revertable'] else 'no exact revert: ' + b['why']}") for b in st["brakes"]]
    f = st["frontier"]
    if st.get("stranger"):
        rows.append(("nobody", st["stranger"]))
    elif f:
        rows.append((f["actor"], f"may attest {len(f['attest'])} · own pending {len(f['pending'])} · challenged {len(f['challenged'])} · asked {len(f['asked'])}"
                                 f" · roles {', '.join(f['roles']) or 'none'}"))
        rows += [("", f"{x['version'][:12]}  {x['schema']}  {'; '.join(x['waiting'])}") for x in f["attest"]]
        rows += [("", f"{x['version'][:12]}  {x['schema']}  asked of {f['actor']}") for x in f["asked"]]
        rows += [("", f"{x['version'][:12]}  {x['schema']}  accepted by {f['actor']}, changed since: {', '.join(x['files']) or 'what it names'}") for x in st["read_again"]]
    return PL.lines(f"{k.ljust(12)}{v}" for k, v in rows) + "\n"


def first_steps(actor, seed, known, there):
    """[(the command, what it does)] from nothing to a store `actor` signs in: what `warrant init --as` runs, each as written."""
    return [(x, why) for x, why, needed in (
        (["init"], "an empty store in .warrant/, a block in AGENTS.md, .mcp.json for agents", True),
        (["key", "--out", seed], "your private key. It stays outside every repository and is kept nowhere else: back it up", not there),
        (["trust", "--bind", f"{actor}={seed}", "--role", f"schema/author={actor}"], f"writes into .warrant/v3.json that this key is `{actor}`, who may say which kinds of record there are", True),
        (["bootstrap", "--actor", actor, "--key", seed], "files those kinds: goals, obligations, claims, pull requests", True),
        (["home", "identity", actor, "--seed", seed], "tells the agent's server of this machine where the key is", not known),
        (["home", "add", ".", "--signer", actor], "and where the repository is", True)) if needed]


def begin(a):
    """`warrant init --as ACTOR`: first_steps, one after another, by the commands a person would type. An actor this
    machine's Home knows signs here with the key they have. The first step refused stops it, and says what is left."""
    if a.store is not None or a.voices or a.no_entry or a.no_mcp:
        raise Refused("--as makes a repository's store whole, in the current directory: it goes with no other flag")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", a.actor_):       # it names a file and stands in commands
        raise Refused(f"{a.actor_!r}: for --as a name is letters, digits, `.`, `_` and `-`")
    store = Path(store_dir(a))
    if os.path.realpath(store.parent) != os.path.realpath("."):
        raise Refused(f"the store found from here is {store}: run it in the directory the store is to be in")
    if (store / "records.jsonl").exists() and (store / "records.jsonl").stat().st_size or _bound(store):
        raise Refused(f"{store} has begun already: another actor is added with `warrant trust --bind NAME=SEED --role ROLE=NAME`")
    known = H.load()["identities"].get(a.actor_)
    seed = known["seed"] if known else f"~/.warrant/{a.actor_}.seed"
    steps, done = first_steps(a.actor_, seed, known, os.path.exists(os.path.expanduser(seed))), []
    for n, (argv, why) in enumerate(steps):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:       # no terminal: `init` tells nobody what the next step does
            rc = main(argv)
        sys.stderr.write(said.getvalue())
        if rc:
            left = "; ".join("warrant " + " ".join(x) for x, _ in steps[n:])
            raise Refused(f"stopped there, with {n} of {len(steps)} steps done. Left to run by hand once that is mended: {left}")
        done.append({"run": "warrant " + " ".join(argv), "why": why})
    return {"actor": a.actor_, "key": seed, "store": str(store), "did": done,
            "next": ["read the diff and commit it. Then, from a goal to work somebody else accepted:",
                     f"warrant put --kind entity --schema goal@1 --actor {a.actor_} --key {seed} "
                     "'{\"key\": \"G1\", \"state\": \"open\", \"text\": \"what is to be reached\"}'",
                     f"warrant roadmap oblige --goal G1 --statement \"what is owed\" --actor {a.actor_} --key {seed}",
                     f"do the work and commit it; then: warrant roadmap close --obligation ID --ref FILE --established \"what holds now\" --actor {a.actor_} --key {seed}",
                     "nobody accepts their own work, so a second person, once: warrant key --out ~/.warrant/THEM.seed; warrant trust --bind THEM=~/.warrant/THEM.seed --role roadmap/acceptor=THEM",
                     "they read it and accept it on the files it is about: warrant roadmap due --actor THEM; warrant attest ID --file FILE --actor THEM --key ~/.warrant/THEM.seed",
                     "does that still cover what is there? warrant status; warrant drift"],
            "agents": "the server in .mcp.json reads this store and files nothing; `warrant-agent-mcp` with no arguments signs as you, for every repository in Home"}


def _bound(store):
    """Whether the store's rules bind a key already."""
    try:
        return bool(json.loads((store / "v3.json").read_text())["trust"]["keys"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def home_cmd(a):
    """`warrant home [list|add DIR|identity ACTOR --seed FILE|remove NAME]`: the operator's registry (warrant.home)."""
    if a.action == "list":
        doc = H.load()
        return {"home": str(H.path()), "identities": sorted(doc["identities"]),
                "repositories": H.listing(doc, store_root=a.store)}
    if not a.target:
        raise Refused(f"warrant home {a.action} needs its target")
    if a.action == "identity" and not a.seed:
        raise Refused("warrant home identity ACTOR --seed FILE")
    change = {"add": lambda d: H.add_repository(d, a.target, a.name, a.signer, a.operations),
              "identity": lambda d: H.add_identity(d, a.target, a.seed),
              "remove": lambda d: H.remove(d, a.target)}[a.action]
    doc = H.update(change)                              # read, change and write under Home's lock
    return {"home": str(H.path()), "identities": sorted(doc["identities"]), "repositories": sorted(doc["repositories"])}


def across_cmd(a):
    """`warrant across [stores|actor A|open|challenges|rests HASH]`: one read over Home's repositories (warrant.across)."""
    doc = H.load()
    merged, subs = H.with_store(doc, a.store)
    if not merged["repositories"] and not H.unread(subs):
        raise Refused("Home registers no repository (warrant home add DIR)")
    q = {"query": a.query, **{k: v for k, v in (("schema", a.schema), ("offset", a.offset), ("max_bytes", a.max_bytes))
                              if v is not None}}
    if a.subject is not None:
        q[{"actor": "actor", "rests": "target"}.get(a.query, "subject")] = a.subject
    return A.answer(A.home_readings(doc, store_root=a.store), q)


def render_home(out):
    rows = [f"home        {out['home']}", f"identities  {', '.join(out['identities']) or 'none'}"]
    for r in out["repositories"]:
        if not isinstance(r, dict):
            rows.append(f"            {r}")
            continue
        signer = "read only" if not r["signer"] else f"signs as {r['signer']}" + ("" if r.get("bound") else " (key NOT bound there)")
        ident = f"identity {r['identity'][:12]}" if r.get("identity") else "no identity"
        same = f" (same store as {', '.join(r['same'])})" if r.get("same") else ""
        rows.append(f"{r['name']:<12}{r.get('repository') or r.get('problem')} · {ident}{same} · {r.get('records', '?')} records"
                    f" · {signer} · {r['path'] or 'at no location'}")
        rows += [f"{'':<12}{r['rules']}"] if r.get("rules") else []
    return PL.lines(rows) + "\n"


VOICE_NAME = re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")


def voices_name(root):
    """The repository name a store of voices gives itself: voices/<its directory's name>, as Git names allow. A name
    it gives itself, not an identity (an obligation of stage 2: a store named by its root record)."""
    name = re.sub(r"[^A-Za-z0-9_.-]", "-", Path(root).name)[:100].strip(".-") or "local"
    return f"voices/{name if VOICE_NAME.match(name) else 'local'}"


def say(argv):
    """`warrant say TARGET "TEXT" [--as NAME] [--store DIR]`: a voice with no rights against any record (the commons,
    warrant/commons.py), filed under the agent's own key `key:<public>` in the store of voices around the current
    directory (or DIR), made with `warrant init --voices` or on first use. A store that trusts anyone is refused."""
    from . import commons as CM
    ap = Args(prog="warrant say")
    ap.add_argument("target")
    ap.add_argument("statement")
    ap.add_argument("--as", dest="name", default="commons")
    ap.add_argument("--store", help="the directory holding the store of voices (.warrant/); default the current one")
    a = ap.parse_args(argv)
    root = Path(a.store) if a.store else Path.cwd()
    try:
        key = CM.seed_named(a.name, root)
        if not (root / ".warrant" / CM.V3).exists():
            CM.init(root, voices_name(root))
        filed = CM.say(root, a.target, a.statement, key)
    except CM.Refused as e:
        print(f"REFUSED {PL.line(e)}", file=sys.stderr)
        return 1
    print(json.dumps({"filed": filed, "actor": "key:" + key.public, "store": str(root / ".warrant")}, sort_keys=True))
    return 0


def loop(argv):
    """`warrant review|gate|claims|roadmap|drift|snapshot|anchor|unread ARGS`: that module's own command, unchanged."""
    from . import anchor, claims, gate, impact, review, roadmap, snapshot, unread
    from .repo import main as run_tool
    mod = {"review": review, "gate": gate, "claims": claims, "roadmap": roadmap, "unread": unread, "drift": impact,
           "snapshot": snapshot, "anchor": anchor}[argv[0]]
    return mod.main(argv[1:]) if mod is gate else run_tool(mod.run, argv[1:])


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] and argv[0] in LOOP:
        return loop(argv)
    if argv[:1] == ["verify"]:
        from . import verify
        return verify.main(argv[1:])
    if argv[:1] == ["resolve"]:
        from . import resolve
        return resolve.run(argv[1:])
    if argv[:1] == ["say"]:
        return say(argv[1:])
    if argv[:1] == ["intoto"]:
        from . import intoto
        return intoto.main(argv[1:])
    a = _parser().parse_args(argv)
    if a.cmd == "across":
        try:
            sys.stdout.write(json.dumps(across_cmd(a), sort_keys=True) + "\n")
        except (OSError, ValueError) as e:
            print(f"REFUSED {PL.line(e)}", file=sys.stderr)
            return 2
        return 0
    if a.cmd in ("status", "home"):
        try:
            st = status(a) if a.cmd == "status" else home_cmd(a)
        except (OSError, ValueError) as e:
            print(f"REFUSED {PL.line(e)}", file=sys.stderr)
            return 2
        human = render(st) if a.cmd == "status" else render_home(st)
        sys.stdout.write(json.dumps(st, indent=1, sort_keys=True) + "\n" if a.json else human)
        return 0
    try:
        if a.cmd == "init" and a.actor_ is not None:
            out = begin(a)
        elif a.cmd == "init" and a.voices:
            from . import commons as CM
            store = store_dir(a)
            if Path(store).name != ".warrant":
                raise Refused(f"{store}: a store of voices is a .warrant directory")
            try:
                CM.init(Path(store).parent, voices_name(Path(store).parent))
            except CM.Refused as e:
                raise Refused(str(e)) from None
            out = {"store": a.store if a.store is not None else store, "voices": True}
        elif a.cmd == "init":
            from . import entry as EN
            store = store_dir(a)
            if Path(store).name == ".warrant" and not a.no_mcp:
                EN.mcp_doc(Path(store).parent)                             # refused before anything is written
            Store(store).init()
            out = {"store": a.store if a.store is not None else store}     # as named, else where it went
            if Path(store).name == ".warrant":                             # a repository's store: what the next agent reads
                root = Path(store).parent
                wrote = EN.receiver(root) + ([] if a.no_entry else EN.readme(root) + EN.agents(root)) + ([] if a.no_mcp else EN.mcp(root))
                out["wrote"] = wrote
        elif a.cmd == "key":
            k = K.Key.generate()
            out = home(a.out)
            if os.path.isdir(os.path.dirname(os.path.dirname(out))):        # ~/.warrant of a new machine; further up it is a slip in the path
                os.makedirs(os.path.dirname(out), mode=0o700, exist_ok=True)
            fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.write(fd, k.seed_hex().encode())
            os.close(fd)
            out = {"public": k.public}
        elif a.cmd == "trust":
            out = _trust(a)
        elif a.cmd == "end":
            out = _end(a)
        elif a.cmd == "bootstrap":
            out = {"schemas": [put(a, "schema", s) for s in B.SCHEMAS]}
        elif a.cmd == "put":
            from . import roadmap as RO
            out = {"record": put(a, a.kind, a.body, a.schema, a.lineage, a.ref, a.guard)}
            if a.kind == "entity" and not a.lineage and a.schema in RO.OBLIGATIONS and (rep := _as_read(a)) and (why := RO.of_no_goal(rep, a.schema, a.body)):
                print(PL.line(f"note: {why}"), file=sys.stderr)
        elif a.cmd == "join":
            out = {"joined": join(a)}
        elif a.cmd == "attest":
            if not S.hex64(a.target):
                raise Refused(f"the target is a whole id, 64 hex digits, not {a.target[:40]!r}" + S.whole_of(a.target, Store(store_dir(a)).snapshot().lines))
            body = seen_body(a, dict(a.body, target=a.target, **(read_at_head(a) if a.file else {})))
            out = {"record": put(a, "attest", body, refs=[a.target])}
            if why := unheard(a, body) or bare(a, body):
                print(why, file=sys.stderr)
        elif a.cmd == "blob":
            out = {"blob": Store(store_dir(a)).put_blob(Path(here(a.file)).read_bytes())}
        elif a.cmd == "show":
            x = show(a)
            sys.stdout.write(json.dumps(x, indent=1, sort_keys=True) + "\n" if a.json else show_text(x))
            return 0
        elif a.cmd == "envelope":
            x = envelope_cmd(a)
            sys.stdout.write(json.dumps(x, indent=1, sort_keys=True) + "\n" if a.json else EV.render_envelope(x) + _unread_text(x))
            gate = x.get("policy_gate")
            return 1 if gate and not gate["allowed"] else 0
        elif a.cmd == "fmt":
            s = Store(store_dir(a))
            s.add_lines([])
            snap = s.snapshot()
            out = {"canonical": snap.canonical, "rejected": len(snap.rejected)}     # sorted is not canonical with a rejected line
        else:
            out = _assess(a)
    except (OSError, ValueError) as e:      # a store's refusal and an invalid record are ValueErrors

        print(f"REFUSED {PL.line(e)}", file=sys.stderr)
        return 2
    if getattr(a, "id", False) is True and isinstance(out.get("record"), str):
        print(out["record"])                # --id: the new record's id alone, for a shell to keep
        return 0
    print(json.dumps(out, indent=1, sort_keys=True))
    if a.cmd == "init" and not a.voices and a.actor_ is None and sys.stderr.isatty():
        print("next: `warrant init --as NAME` does all of this for you in an empty store; by hand, `warrant key --out me.key`, bind it in .warrant/v3.json (`warrant trust`), `warrant bootstrap`, "
              "then `warrant put` and `warrant show ID`; the 15-minute walk: " + WALK, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
