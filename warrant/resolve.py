"""Where the bytes a cited hash names are (docs/HOME.md): one state for each hex64 a record of a registered store cites.

    PRESENT   in the citing store itself (a record line, or a blob);
    RESOLVED  its bytes were found elsewhere and hash to the name: a record or blob of another store of Home, or an
              object of a registered clone's Git: a cell or atom of a minds chain (refs/vars/heads/*: cas/cells/xx/...,
              cas/atoms/xx/..., named by the sha256 of their bytes);
    LOCATED   a place is known to name it, but its bytes are not here (a tree lists the path, the object is absent);
    DROPPED   a store dropped it: its bytes are in a registered clone's Git history of that store (a line removed from
              records.jsonl, a file deleted from blobs/), hashed to the name, and not at the clone's HEAD; `where`
              names the commit that dropped it. It says where the bytes were, not why: a retirement and a rewrite read
              alike;
    MISSING   none of the above: no store holds it and no registered clone's history of a store ever did.

Where the bytes are is not whether they changed: freshness is `drift`'s, and nothing here says anything about it.
Bytes that do not hash to their name are a refusal (BYTES_MISMATCH), never MISSING: a transport is not trusted. Nothing
of a repository is executed or written: the stores are read as data, a clone through `git cat-file`, `ls-tree`,
`for-each-ref` and `log`. The answer carries `root` (every store's snapshot and every Git tip read) and `lens` (the code and the
query), as `across` does. Each store's `identities` entry is the root of its one self-signed rules@1 lineage
(warrant.graph.identity), or None: a store's `repository` string is one it gives itself, and another can copy it.

    python -m warrant.resolve [ID ...] [--json]     # every cited id not PRESENT in its citing store, or these ids"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

from . import engine as E
from . import home as H
from . import rules as RU
from . import jcs as C
from . import records as R
from . import shapes as S
from .pins import git
from .store import Store

FORMAT = "resolve/1"
STATES = ("PRESENT", "RESOLVED", "LOCATED", "DROPPED", "MISSING")
# how `git log` is asked for what a history removed: first by commits with one parent, then by merges, against each parent
# (git shows no diff of a merge by itself; it leaves out a side whose file the merge did not take, unless --full-history or -m)
REMOVALS = (("--full-history", "--no-merges"), ("--merges", "-m"))
GIT_PLACES = ("cas/cells", "cas/atoms")           # a minds chain's content-addressed objects, by the sha256 of their bytes
# Standard VARS-1 cell schema hashes (minds verify/minds_verify.py H_SCHEMA).
MINDS_SCHEMAS = {
    "aaf70509e078bf1f833492eb82a116e4122232d424cf1668c05a9dd25855dcda": "axiom",
    "391bbd2090d93f580fe033df9109cff948d46a07db24b9db05d55dc84e84277b": "contract",
    "1c97bc0b74ffc978ade540c55592b294b0d9f2502b94b969f89ef00d99dd10bb": "computation",
    "77655a8f5ca5b1c6347634e9a5848fdacee6efefd58569242d39f43410747639": "checkpoint",
    "065f1b5b54fa199d65fb7f3e185e6f024d7523e829af1ad98269de018a8fb548": "cycle_witness",
    "5a48e9c69afc5c3cebb3ca2980052151f2aaa539052702e0e23f7ba5504eb6fb": "decision",
    "1293a1513baa6e0e1edfdcf8c8f4b992efa1391ddbc0889efe9698d59c9b0cdf": "question",
    "c661936c020c0d817b8516b93454af5a30fe4282d854c1b0f628731c80f95d66": "acceptance",
    "9aab50548f8fc7c5e2090fa89a73440af7de5e92d800b928261f13f20a4bd2a9": "scope",
    "ad702699d5fc7b3d94138c38643c9889f1520a6e1c20760aa6b11a8e273dfdae": "verdict",
    "8029ae880cb62a8034f47ec44e8f5c5982ebc14a14be2c6893a3ab8f968aa818": "projection",
}


def minds_cell_schema(data):
    """Schema label (`minds:<name>`) of a VARS-1 cell's raw bytes, or None if not a known VARS-1 cell."""
    if len(data) < 296 or data[:7] != b"VAR1\x00\x00\x00":
        return None
    k = data[7]
    if k > 64 or len(data) != 296 + 32 * k:
        return None
    name = MINDS_SCHEMAS.get(data[8:40].hex())
    return f"minds:{name}" if name else None


class Mismatch(Exception):
    """Bytes found under a name they do not hash to."""


def cited(record):
    """The hex64 ids a record cites: its refs, target, lineage, prev and requires."""
    b = record.get("body") or {}
    out = [x for x in record.get("refs") or [] if isinstance(x, str)]
    out += [x for x in (b.get("target"), record.get("lineage"), record.get("prev")) if isinstance(x, str)]
    out += [x for x in record.get("requires") or [] if isinstance(x, str)]
    return {x for x in out if S.hex64(x)}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


class Place:
    """One registered repository: its store's snapshot and, where its clone has them, its refs/vars heads."""

    def __init__(self, name, repo_path, store_path):
        self.name, self.path = name, os.path.expanduser(repo_path)
        self.snap = Store(store_path).snapshot()
        trust, profile, _ = H.receiver(self.path)
        try:
            self.identity = H.identity_of(store_path, trust, profile, snap=self.snap)
        except Exception:                # NOSONAR S112: a store its own rules cannot assess has no identity, and still resolves
            self.identity = None
        ruled = RU.of(H.dot_of(self.path), self.snap)
        self.rules = ruled["why"] if ruled else None            # said, and deciding nothing: resolve asks where bytes are
        self.records = {i: envs[0]["record"] for i, envs in self.snap.lines.items()}
        try:
            rows = git(self.path, "for-each-ref", "--format=%(objectname) %(refname)", "refs/vars/heads").splitlines()
        except (subprocess.CalledProcessError, OSError):
            rows = []
        self.tips = dict(reversed(r.split(" ", 1)) for r in rows if " " in r)
        self.cell_schemas = {}
        rel = os.path.relpath(os.path.realpath(store_path), os.path.realpath(self.path))
        self.store_rel = None if rel == ".." or rel.startswith(".." + os.sep) else rel
        self._removed = {}

    def holds(self, i):
        return i in self.snap.lines or i in self.snap.blobs

    def bytes_of(self, i):
        """(bytes, where) of `i` as a record or blob of this store, verified, or None."""
        if i in self.snap.lines:
            if R.rid(self.records[i]) != i:
                raise Mismatch(f"{self.name}: a record line keyed {i[:12]} has another id")
            return C.canon(self.records[i]), f"store:{self.name}"
        if i in self.snap.blobs:
            if _sha(self.snap.blobs[i]) != i:
                raise Mismatch(f"{self.name}: the blob {i[:12]} does not hash to its name")
            return self.snap.blobs[i], f"store:{self.name}"
        return None

    def in_git(self, i):
        """("RESOLVED" | "LOCATED", where) of `i` in a refs/vars head of this clone, or None."""
        for ref, tip in sorted(self.tips.items()):
            for place in GIT_PLACES:
                path = f"{place}/{i[:2]}/{i[2:]}"
                try:
                    row = git(self.path, "ls-tree", tip, "--", path)
                except subprocess.CalledProcessError:
                    continue
                if not row:
                    continue
                oid = row.split()[2]
                try:
                    data = git(self.path, "cat-file", "blob", oid, raw=True)
                except subprocess.CalledProcessError:
                    return "LOCATED", f"git:{self.name}:{ref}:{path}"
                if _sha(data) != i:
                    raise Mismatch(f"git:{self.name}:{ref}:{path} does not hash to its name")
                where = f"git:{self.name}:{ref}:{path}"
                if place == "cas/cells":
                    label = minds_cell_schema(data)
                    if label is not None:
                        self.cell_schemas[where] = label
                return "RESOLVED", where
        return None


    def dropped(self, i):
        """("DROPPED", where) of `i` when this clone's history of its store held it and its HEAD does not, or None.

        A record: the newest commit of HEAD's history whose diff of records.jsonl removes a line whose record has the id
        `i` (each removed line's id is computed from its bytes, so it is `i`'s bytes by construction). A blob: the newest
        commit that deleted blobs/`i`, its bytes read as that commit's parent had them and hashed to the name, or refused.
        A merge is named only when no other commit removed `i` (REMOVALS): it removes what one of its parents held and it
        does not, also when it takes the other parent's whole file. Only HEAD's history, as a store is read from the checkout."""
        if self.store_rel is None or self.holds(i):
            return None
        base = "" if self.store_rel == "." else self.store_rel + "/"
        for how in REMOVALS:
            if how not in self._removed:
                self._removed[how] = (self._removed_lines(base + "records.jsonl", how), self._removed_blobs(base + "blobs", how))
            lines, blobs = self._removed[how]
            if i in lines:
                return "DROPPED", lines[i]
            if i not in blobs:
                continue
            commit, oid = blobs[i]
            try:
                data = git(self.path, "cat-file", "blob", oid, raw=True)
            except (subprocess.CalledProcessError, OSError):
                return None
            if _sha(data) != i:
                raise Mismatch(f"git:{self.name}:{commit}^:{base}blobs/{i} does not hash to its name")
            return "DROPPED", f"git:{self.name}:{commit}:{base}blobs/{i}"
        return None

    def _removed_blobs(self, path, how):
        """{file name: (commit, Git's id of its bytes)} of every file HEAD's history deleted from the directory `path`."""
        try:
            log = git(self.path, "log", *how, "--raw", "--no-abbrev", "--no-renames", "--diff-filter=D", "--format=commit %H",
                      "HEAD", "--", path)
        except (subprocess.CalledProcessError, OSError):
            return {}
        out, commit = {}, None
        for line in log.splitlines():
            if line.startswith("commit "):
                commit = line[len("commit "):]
            elif line.startswith(":") and commit:
                meta, _, name = line.partition("\t")
                out.setdefault(name.rsplit("/", 1)[-1], (commit, meta.split()[2]))
        return out

    def _removed_lines(self, path, how):
        """{record id: where} of every record line HEAD's history removed from `path`, read as `how` says (REMOVALS), the
        newest removal of each."""
        try:
            log = git(self.path, "log", *how, "-p", "--no-renames", "--no-color", "--format=commit %H", "HEAD", "--", path)
        except (subprocess.CalledProcessError, OSError):
            return {}
        out, commit = {}, None
        for line in log.splitlines():
            if line.startswith("commit "):
                commit = line[len("commit "):]
            elif line.startswith("-{") and commit:
                try:
                    rid = R.rid(C.parse(line[1:])["record"])
                except (ValueError, KeyError, TypeError):
                    continue
                out.setdefault(rid, f"git:{self.name}:{commit}:{path}")
        return out


def places(doc, store_root=None):
    doc, subs = H.with_store(doc, store_root)
    out, unavailable = [], [{"store": n, "why": why[:200]} for n, why in H.unread(subs)]
    for name, r in sorted(doc["repositories"].items()):
        try:
            out.append(Place(name, r["path"], H.store_of(doc, name)))
        except (OSError, ValueError) as e:
            unavailable.append({"store": name, "why": f"{type(e).__name__}: {e}"[:200]})
    return out, unavailable


def stores(ps):
    """The places of each store (obligation ec6d1ebe; Codex on its closure): places of one identity are one store,
    keyed `rules@1:<identity>`, whose citations count once; a place with no identity is a store by its name."""
    out = {}
    for p in ps:
        out.setdefault(f"rules@1:{p.identity}" if p.identity else p.name, []).append(p)
    return out


def state(i, home, others):
    """(state, where) of `i` cited from store `home`, the places of one store (none for an id asked for)."""
    for p in home:
        if p.holds(i):
            return "PRESENT", f"store:{p.name}"
    for p in others:
        got = p.bytes_of(i)
        if got:
            return "RESOLVED", got[1]
    for p in [*home, *others]:
        got = p.in_git(i)
        if got:
            return got
    for p in [*home, *others]:
        got = p.dropped(i)
        if got:
            return got
    return "MISSING", None


def _resolve_row(ps, i, s, where, cited_by):
    row = {"id": i, "state": s, "where": where, "cited_by": cited_by}
    if s == "RESOLVED" and where:
        schema = next((p.cell_schemas[where] for p in ps if where in p.cell_schemas), None)
        if schema is not None:
            row["schema"] = schema
    return row


def _resolve_ids(ps, ids, counts):
    rows = []
    for i in sorted(set(ids)):
        s, where = state(i, [], ps)
        cited_by = sorted(p.name for p in ps if any(i in cited(r) for r in p.records.values()))
        rows.append(_resolve_row(ps, i, s, where, cited_by))
        counts[s] += 1
    return rows


def _resolve_cited(ps, counts):
    rows = []
    for _, home in sorted(stores(ps).items()):
        recs = [r for p in home for r in p.records.values()]
        needed = sorted(set().union(*(cited(r) for r in recs)) if recs else set())
        others = [q for q in ps if q not in home]
        names = [p.name for p in home]
        for i in needed:
            s, where = state(i, home, others)
            counts[s] += 1
            if s != "PRESENT":
                rows.append(_resolve_row(ps, i, s, where, names))
    return rows


def answer(doc, ids=None, store_root=None):
    """The resolve/1 answer over Home `doc` (extended by `store@1` subscriptions from `store_root` when given):
    for `ids`, each id's state; else each id a store cites that it does not hold, with counts of every state."""
    ps, unavailable = places(doc, store_root=store_root)
    counts = dict.fromkeys(STATES, 0)
    rows = _resolve_ids(ps, ids, counts) if ids else _resolve_cited(ps, counts)
    root = C.doc_id({"stores": {p.name: p.snap.digest for p in ps}, "git": {p.name: p.tips for p in ps if p.tips},
                     "unavailable": unavailable})
    lens = C.doc_id({"code": E.code_identity(), "query": {"ids": sorted(set(ids or []))}})
    return {"warrant": FORMAT, "completeness": "UNATTESTED", "untrusted": True, "root": root, "lens": lens,
            "stores": [p.name for p in ps], "identities": {p.name: p.identity for p in ps},
            **({"rules": {p.name: p.rules for p in ps if p.rules}} if any(p.rules for p in ps) else {}), "unavailable": unavailable,
            "counts": counts, "rows": rows}


def run(argv=None):
    ap = argparse.ArgumentParser(prog="warrant resolve", description=__doc__.split("\n\n")[0])
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--store", help="the reader's own repository holding signed store@1 subscriptions")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    bad = [i for i in a.ids if not S.hex64(i)]
    if bad:
        print(f"REFUSED not a record or blob id: {bad[0][:80]!r}", file=sys.stderr)
        return 2
    try:
        out = answer(H.load(), a.ids, store_root=a.store)
    except Mismatch as e:
        print(f"REFUSED BYTES_MISMATCH {e}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:
        print(f"REFUSED {e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(out, indent=1, sort_keys=True))
    else:
        for name, ident in out["identities"].items():
            print(f"store {name}: " + (f"identity {ident[:12]}" if ident else "no identity (named by where it is read)")
                  + (f"; {out['rules'][name]}" if name in out.get("rules", {}) else ""))
        print("cited ids: " + " · ".join(f"{s} {n}" for s, n in out["counts"].items()))
        for r in out["rows"]:
            extra = (f" · {r['schema']}" if r.get("schema") else "") + (f" · {r['where']}" if r["where"] else "")
            print(f"{r['state']:<9} {r['id'][:12]} cited by {', '.join(r['cited_by']) or '-'}{extra}")
    return 0


if __name__ == "__main__":
    sys.exit(run())
