"""Anchors: one store witnessed in another (docs/V3.md §16, cross-store witnessing): `anchor@1`.

A `snapshot@1` lies in the store it witnesses, so whoever rewrites that store's history rewrites its witness with it
(§16: "while a witness writes where the store does, its word is that account's"). An anchor lies in another store. A
witness that holds store B and reads store A files, in B, versions of an `anchor@1` lineage of its own for A: each names
A's identity (its `rules@1` genesis, warrant.graph.identity), the commit read, A's records root and size, A's digest,
and `added`, a blob of B holding the ids A gained since the version before, sorted, 32 bytes each. The lineage's blobs
together are every id A held at its leaf: B alone keeps what A was, and to rewrite A's history unseen one must rewrite
every store that anchors it too.

A store is a set of lines sorted by id, merged by union (§8), not a log: a new record lands anywhere in its records
tree, so no Merkle proof of the tree alone says that a later store holds an earlier one. The ids are the proof
instead, held where A cannot reach them. A witness checks two things before it signs: that its own blobs make the root
its leaf named (the anchors are honest), and that A now holds every id they name (`ANCHOR_REWRITTEN` names what is
gone). An id covers a record's content, not its signature. `check` answers where each anchored record is by
the one comparison warrant.removed makes (Now): one a source holds, or the store's own archive, is not gone, and one whose
signature was spoiled or taken off since the anchored commit is. Where that commit cannot be read (a store read by its
address, a history written anew) it names how many stand without a signature that counts, and claims no more of them.

What an anchor establishes: that A, read at that commit, held those records, by the witness's word, kept in B. Not
that A holds nothing else, nor that B was not rewritten as well: B's defence is its own anchors elsewhere. While the
witness and A's writers are one account, the anchor is that account's word, and says so in `check`.

    python -m warrant.anchor --root DIR init --actor W --key K --repository NAME   # a witness's store of its own
    python -m warrant.anchor schema  --actor W --key K                 # file anchor@1 in this store
    python -m warrant.anchor witness --of CLONE [--commit C] --actor W --key K
    python -m warrant.anchor check   --of CLONE [--commit C] [--json]  # exit 0 held, 1 rewritten or not anchored

A store read by its address, with no clone, is warrant_agent.anchor's (`warrant-agent anchor`): the core reads no
network."""
import base64
import json
import sys
from pathlib import Path

from . import engine as E
from . import graph as G
from . import jcs as C
from . import merkle as M
from . import plain as PL
from . import records as R
from . import removed as RV
from . import shapes as S
from .pins import git
from .repo import Failed, Repo, dump, env_root, load_key, main
from .snapshot import at_commit, seen_at
from .store import Args, _line_id

ANCHOR_BUNDLE = "anchor/1"

SCHEMA = {"name": "anchor@1",
          "fields": {"state": "str", "store": "str", "repository": "str", "commit": "str", "records": "str",
                     "size": "int", "digest": "str", "added": "str", "format": "str"},
          "states": {"witnessed": None}, "closed": [], "successors": {}}
NAME = SCHEMA["name"]


def read(of, commit=None):
    """(commit, snapshot, identity, repository, now, then) of the store of the clone at `of`, at `commit` (HEAD by default),
    under the receiver its v3.json gives at that commit. A store read by its address instead is warrant_agent.anchor's
    (the core reads no network): `witness` and `check` take its reader as `read`."""
    commit = commit or git(of, "rev-parse", "HEAD").strip()
    snap = at_commit(of, commit)
    try:
        doc = C.parse(git(of, "show", f"{commit}:.warrant/v3.json"))
    except Exception:
        raise Failed("ANCHOR_CONFIG", f".warrant/v3.json cannot be read at {commit[:12]}") from None
    return (commit, snap, *identity_of(snap, doc), RV.at(of, commit, snap, doc), lambda c: seen_at(of, c))


def identity_of(snap, doc):
    """(identity, repository) of a store read with its v3.json `doc`; refused when it names itself by nothing."""
    ident = G.identity(snap.reading.view(snap, doc["trust"], doc["profile"]).report(), snap)
    if not ident["identity"]:
        raise Failed("ANCHOR_IDENTITY", f"the store names itself by nothing an anchor can keep: {ident['why']}")
    return ident["identity"], doc.get("repository", "")


def lineages(rep, store):
    """{root: [versions in lineage order]} of every anchor@1 lineage of `store` (an identity) in this report."""
    out = {}
    for L, lin in rep["lineages"].items():
        if lin["schema"] == NAME and rep["_recs"][L]["body"].get("store") == store:
            out[L] = lin
    return out


def ids_of(blob):
    """The sorted, distinct 32-byte ids of an `added` blob, or None when it is not one."""
    if blob is None or len(blob) % 32:
        return None
    ids = [blob[i:i + 32].hex() for i in range(0, len(blob), 32)]
    return ids if ids == sorted(set(ids)) else None


def held(blob, rep, lin):
    """(ids, problem) along one anchor lineage up to its leaf: the union of its versions' `added`, each version's root
    made again from the union so far (a witness whose blobs do not make the roots it signed is caught here). `blob`
    gives a blob's bytes by its id, or None: the anchoring store's, read from disk or over HTTPS."""
    if not lin["leaf"]:
        return None, f"FORKED ({len(lin['forks'])}): the witness showed two histories"
    chain, v = [], lin["leaf"]
    while v is not None:
        chain.append(v)
        v = rep["_recs"][v].get("lineage")
    have = set()
    for v in reversed(chain):
        b = rep["_recs"][v]["body"]
        got = ids_of(blob(b["added"]) if S.hex64(b.get("added")) else None)
        if got is None:
            return None, f"{v[:12]}: its `added` is no blob of sorted ids in this store"
        if have & set(got):
            return None, f"{v[:12]}: its `added` names ids an earlier version had"
        have |= set(got)
        if M.root([bytes.fromhex(i) for i in sorted(have)]) != b["records"] or len(have) != b["size"]:
            return None, f"{v[:12]}: its blobs do not make the records root it signed"
    return have, None


def init(root, actor, key, repository):
    """Make at `root` a witness's store of its own: a v3.json binding `actor` to `key` and naming it the one schema
    author, the rules@1 genesis (that v3.json, self-signed: the store's identity, §14) and anchor@1. A store that would
    otherwise anchor nothing (its rules counting no anchor@1, as a store whose schema quorum waits) gets one this way,
    under rules no other store's writers hold. [ids filed]; refused where a store is already."""
    from .gate import RULES, RULES_SCHEMA
    dot = Path(root) / ".warrant"      # NOSONAR S8707: the directory its own operator names with --root, made there
    if dot.exists() or dot.is_symlink():
        raise Failed("ANCHOR_INIT", f"{root} holds a store already")
    (dot / "blobs").mkdir(parents=True, exist_ok=True)
    doc = {"warrant": "repository/3", "repository": repository,
           "trust": {"warrant": "trust/3", "keys": {actor: [key.public]}},
           "profile": {"warrant": "profile/3", "quorum": {E.SCHEMA_AUTHOR: 1}, "roles": {E.SCHEMA_AUTHOR: [actor]}}}
    (dot / "v3.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    repo = Repo(root)
    ids = repo.file(actor, key, [R.record("schema", actor, 0, RULES_SCHEMA), R.record("schema", actor, 0, SCHEMA)])
    return ids + repo.file(actor, key, [R.record("entity", actor, 0, dict(doc, state="in force"), RULES, refs=[])])


def witness(repo, of, actor, key, commit=None, read=read):
    """File the next version of `actor`'s anchor lineage for the store at `of` (a clone, or what `read` reads); its id."""
    commit, snap, store, name, there, then = read(of, commit)
    rep = repo.report()
    own = G.identity(rep, repo.store.snapshot())["identity"]
    if own == store:
        raise Failed("ANCHOR_SELF", "an anchor lies in another store than the one it witnesses (that is snapshot@1)")
    mine = {L: lin for L, lin in lineages(rep, store).items() if rep["_recs"][L]["actor"] == actor}
    prev, have, last = None, set(), None
    if len(mine) > 1:
        raise Failed("ANCHOR_LINEAGES", f"{actor} keeps {len(mine)} anchor lineages of {store[:12]}")
    if mine:
        (L, lin), = mine.items()
        have, why = held(repo.read().blob, rep, lin)
        if why:
            raise Failed("ANCHOR_BROKEN", why)
        prev = lin["leaf"]
        last = rep["_recs"][prev]["body"]["commit"]
    now = set(snap.lines)
    told = there.told(have, lambda: then(last))
    gone = sorted({*(have - now), *told["missing"]})
    if gone:
        raise Failed("ANCHOR_REWRITTEN", f"{len(gone)} record(s) the store held when anchored last are gone at "
                     f"{commit[:12]}: " + ", ".join(g[:12] for g in gone[:8]) + RV.beside(told))
    added = repo.store.put_blob(b"".join(bytes.fromhex(i) for i in sorted(now - have)))
    r = M.roots(snap)
    body = {"state": "witnessed", "store": store, "repository": name, "commit": commit, "format": r["format"],
            "records": r["records"], "size": r["size"]["records"], "digest": snap.digest, "added": added}
    return repo.file(actor, key, [R.record("entity", actor, 0, body, NAME, lineage=prev, refs=[])])[0]


def check(repo, of, commit=None, read=read):
    """Every anchor lineage this store keeps of the store at `of`, against that store at `commit`: {store, commit,
    holds, anchors: [{lineage, actor, leaf, at, held, missing, moved, archived, unsigned, problem}], one_account}. `holds`: at
    least one anchor and none whose ids are gone or whose blobs are broken."""
    commit, _, store, _, now, then = read(of, commit)
    out = against(repo.report(), repo.read().blob, repo.config()[0], store, now, then)
    return {"store": store, "commit": commit, **out}


def against(rep, blob, trust, store, now, then=None):
    """Every anchor lineage of `store` (an identity) in the anchoring store's report `rep`, against the store as it
    is `now` (removed.Now): {holds, anchors: [{lineage, actor, leaf, at, held, missing, moved, archived, unsigned, problem}],
    one_account}. `missing` lists ids, the three after it count those told of apart. `blob` reads the anchoring store's blobs,
    `trust` is its trust, `then(commit)` the store as it was at a commit, where one can say. `holds`: at least one anchor and none
    whose ids are gone or whose blobs are broken. One reader for a clone (check) and an address (warrant-agent rely)."""
    rows = []
    for L, lin in sorted(lineages(rep, store).items()):
        have, why = held(blob, rep, lin)
        leaf = lin["leaf"]
        at = rep["_recs"][leaf]["body"]["commit"] if leaf else None
        told = now.told(have or (), None if then is None else lambda c=at: then(c))
        rows.append({"lineage": L, "actor": rep["_recs"][L]["actor"], "leaf": leaf, "at": at, "held": len(have or ()),
                     "missing": told["missing"], **{k: len(told[k]) for k in RV.APART}, "problem": why})
    # the witness's keys among the witnessed store's own writers: then the anchor is one account's word
    keys = {k for ks in (now.trust.get("keys") or {}).values() for k in ks}
    one = sorted({r["actor"] for r in rows if set(trust.get("keys", {}).get(r["actor"], [])) & keys})
    ok = bool(rows) and not any(r["missing"] or r["problem"] for r in rows)
    return {"holds": ok, "anchors": rows, "one_account": one}


def _attest_index(rep):
    att_by_target = {}
    for r_id, rec in rep["_recs"].items():
        tgt = (rec.get("body") or {}).get("target") if rec.get("kind") == "attest" else None
        if tgt:
            att_by_target.setdefault(tgt, set()).add(r_id)
    return att_by_target


def _collect_lineage_records(target_lins, att_by_target, rep):
    wanted_ids = set()
    for lineage_id, lin in target_lins.items():
        wanted_ids.add(lineage_id)
        wanted_ids.update(lin["versions"])
        for v in lin["versions"]:
            wanted_ids.update(att_by_target.get(v, ()))
            wanted_ids.update(cid for cid, ch in rep["challenges"].items() if ch["target"] == v)
    return wanted_ids


def _collect_schema_records(rep, att_by_target):
    wanted_ids = set()
    for r_id, rec in rep["_recs"].items():
        if rec.get("kind") == "schema" and (rec.get("body") or {}).get("name") in (NAME, "rules@1"):
            wanted_ids.add(r_id)
            wanted_ids.update(att_by_target.get(r_id, ()))
    for lin in rep["lineages"].values():
        if lin["schema"] == "rules@1":
            wanted_ids.update(lin["versions"])
            for v in lin["versions"]:
                wanted_ids.update(att_by_target.get(v, ()))
    return wanted_ids


def _collect_added_blobs(target_lins, rep, snap):
    blobs_out = {}
    for lin in target_lins.values():
        for v in lin["versions"]:
            added = (rep["_recs"].get(v) or {}).get("body", {}).get("added")
            raw_blob = snap.blob(added) if S.hex64(added) else None
            if raw_blob is not None:
                blobs_out[added] = base64.b64encode(raw_blob).decode("ascii")
    return blobs_out


def export_bundle(repo, of_identity=None):
    """Export this store's `anchor@1` lineages (optionally filtered to `of_identity`) as an offline `anchor/1` bundle."""
    snap = repo.store.snapshot()
    rep = repo.report(snap)
    ident = G.identity(rep, snap)["identity"]
    target_lins = lineages(rep, of_identity) if of_identity else {
        lineage_id: lin for lineage_id, lin in sorted(rep["lineages"].items()) if lin["schema"] == NAME
    }
    att_by_target = _attest_index(rep)
    wanted_ids = _collect_lineage_records(target_lins, att_by_target, rep) | _collect_schema_records(rep, att_by_target)
    blobs_out = _collect_added_blobs(target_lins, rep, snap)
    lines_out = [
        raw.decode("utf-8").rstrip("\n")
        for raw in snap.raw
        if _line_id(raw)[0] in wanted_ids             # "" for a line that is no record
    ]
    return {
        "warrant": ANCHOR_BUNDLE,
        "repository": repo.config()[2],
        "identity": ident,
        "lines": lines_out,
        "blobs": blobs_out,
    }


def _run_export(repo, a):
    if a.of is not None and not S.hex64(a.of):
        raise Failed("BAD_REQUEST", "--of is a store identity (64 lowercase hex digits)")
    bundle = export_bundle(repo, a.of)
    if a.out is not None:
        Path(a.out).write_bytes(json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n")  # NOSONAR S8707
    else:
        dump(bundle)
    return 0


def run(argv=None):
    root, argv = env_root(list(sys.argv[1:] if argv is None else argv))
    ap = Args(prog="warrant anchor")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("schema", "witness", "init"):
        p = sub.add_parser(n)
        p.add_argument("--actor", required=True)
        p.add_argument("--key", required=True)
    sub.add_parser("check")
    exp = sub.add_parser("export")
    exp.add_argument("--of", help="filter exported anchor@1 lineages to one store rules@1 identity")
    exp.add_argument("--out", help="write the exported anchor/1 JSON bundle to FILE")
    for n in ("witness", "check"):
        sub.choices[n].add_argument("--of", required=True, help="a clone on disk (an address: warrant-agent anchor)")
        sub.choices[n].add_argument("--commit")
    sub.choices["check"].add_argument("--json", action="store_true")
    sub.choices["init"].add_argument("--repository", required=True, help="the name the witness's store gives itself")
    a = ap.parse_args(argv)
    if a.cmd == "init":
        dump({"init": init(root, a.actor, load_key(a.key, root), a.repository)})
        return 0
    repo = Repo(root)
    if getattr(a, "commit", None) is not None and not S.hex_of(a.commit, 40):
        raise Failed("BAD_REQUEST", "--commit is a full commit id")
    if a.cmd == "export":
        return _run_export(repo, a)
    if a.cmd == "schema":
        dump({"schema": repo.file(a.actor, load_key(a.key, root), [R.record("schema", a.actor, 0, SCHEMA)])[0]})
        return 0
    if a.cmd == "witness":
        dump({"anchor": witness(repo, a.of, a.actor, load_key(a.key, root), a.commit)})
        return 0
    out = check(repo, a.of, a.commit)
    show(out, a.of, a.json)
    return 0 if out["holds"] else 1


def _state(r):
    """One anchor lineage's line of `check`'s answer."""
    if r["problem"]:
        return r["problem"]
    if r["missing"]:
        return f"{len(r['missing'])} record(s) gone: " + ", ".join(m[:12] for m in r["missing"][:8]) + RV.beside(r)
    return f"all {r['held']} anchored records held" + RV.beside(r)


def show(out, of, as_json):
    """Print what `check` answered."""
    if as_json:
        dump(out)
        return
    word = "HELD" if out["holds"] else "NOT HELD" if out["anchors"] else "NOT ANCHORED here"
    print(f"store       {out['store'][:12]} at {out['commit'][:12] or of}: {word}")
    for r in out["anchors"]:
        print(PL.line(f"anchor      {r['actor']} {r['lineage'][:12]} (last at {(r['at'] or '?')[:12]}): {_state(r)}"))
    if out["one_account"]:
        print(f"one account {PL.line(', '.join(out['one_account']))}: a key of the witnessed store's own trust; their anchor is its word")


if __name__ == "__main__":
    sys.exit(main(run))
