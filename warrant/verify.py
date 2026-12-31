"""`warrant verify PACKAGE`: may this receiver rely on what it was handed? (docs/VERIFY.md)

One party hands another a `package/3` (the agent interface's `handoff export`, docs/V3.md §13): the records a result
rests on and the verdicts on them. This assesses the package alone, under the receiver's own trust and profile, with
no store, no workspace and no agent configuration, and writes nothing.

    warrant verify PACKAGE (--trust T --profile P | --config V3JSON) [--as-of N] [--checkout DIR]
                           [--require ROOT ...] [--max-bytes N] [--shown PROOFS --logs LOGS]

The answer is one line of canonical JSON on standard output, and the exit status is the gate:

    0   every root asked for is one this receiver may rely on now;
    1   otherwise: a root is not relied on, or the package was refused (the answer says which);
    2   the command line, or a file of the receiver's own that it names, cannot be read;
    3   an error of this verifier itself, never the code of a refusal;
    4   with --witness: the witness showed two histories (two of its snapshots after the same one).

With --witness FILE (a `witness/1`: snapshot@1 lines of one witness and warrant.merkle proofs, warrant.snapshot
prove), the answer has `absence`: against the reverse index root R of the snapshot it uses, signed by an actor this
receiver's trust binds and its profile names `witness`, every attest and challenge that store held against an id of the
asked roots' frame (graph.frame), and every later version in the roots' lineages and those they require, is in the
package, or what is missing. `completeness` stays UNATTESTED: `absence`
says what was not in that root, never that it is nowhere. A package that leaves out what the witnessed store holds is
not relied on. With --extends HELD (a snapshot id the receiver accepted before), the snapshot used must descend from
it in the witness's lineage: an older one, or one on another branch, is a rollback, refused.

With --shown FILE --logs FILE (warrant/tlog.py, docs/TLOG.md), the answer has `shown`: which records of the package a transparency
log the receiver names has been shown, and what was shown and the package leaves out about what it holds. A proof never makes anything
count; one that does not hold, and a verdict, a challenge or a later version left out, make `rely` false.

A root is a record id. It is relied on when it is the effective version of its lineage (docs/V3.md §3: a lineage
that forks has none, and a version whose guard waits is not it), no counted challenge in the package stands against
it, and, with --checkout, the files its acceptances name are still those bytes in that checkout's HEAD (warrant.pins;
without a checkout they are listed, not checked, and a root they pin reads PINS_NOT_CHECKED, never relied on: §10). The roots are --require's, else the ones the package names.

The answer keeps five things apart and never folds them into one word: `integrity` (the bytes are the bytes their
names hash), `authenticity` (whose signatures verify under the receiver's trust), `completeness` (what the slice
does not hold: always something, since its sender chose it), `execution` (the schemas and rules as this receiver
counts them) and, per root, the right to rely. `established` and `not_established` say the same in sentences,
built from what this run found.

The agent interface's `handoff` reads a package through `unpack`, `snapshot` and `describe` here, so there is one
reader of the format. warrant_verify.py at the repository's root is this module and the ones it imports as one
standard-library file (tools/build_verify.py)."""
import base64
import re
import hashlib
import json
import subprocess
import sys

from . import engine as E
from . import graph as G
from . import jcs as C
from . import merkle as M
from . import ots as O
from . import pins as P
from . import records as R
from . import shapes as S
from . import tlog as T
from .store import Args, Refused, Snapshot

PACKAGE = "package/3"
PUBLIC_ANCHOR, ANCHOR, ANCHOR_BUNDLE = "public-anchor@1", "anchor@1", "anchor/1"
# warrant.claims' own words (it reads the repository, so this verifier does not import it; tests/verify_test VP3 holds
# them equal): the claims checker's actor, the claim schema and the closure its files are compared under
CHECKER, CLAIM = "claims-checker", "claim@1"
NOWHERE = object()                     # what a member a body does not have equals: nothing, null included
ANSWER = "verify/3"
MAX_BYTES = 64 << 20
MEMBERS = {"warrant", "roots", "lines", "blobs"}
# Why a root is not relied on: it is relied on only when none holds. A reliance the engine gives an effective version
# other than ELIGIBLE is passed on under the engine's own word (today CHALLENGED), so a new one fails the gate too.
WHY_NOT = ("UNAVAILABLE", "NOT_A_VERSION", "NOT_EFFECTIVE", "CHALLENGED", "STALE", "PINS_NOT_CHECKED")
# Why a package is refused before anything is assessed, each with its one sentence (no reader's own wording: another
# implementation gives the same bytes).
REFUSALS = {
    "TOO_LARGE": "the package is larger than {limit} bytes",
    "NOT_JSON": "the package is not UTF-8 JSON, or an object in it names a member twice",
    "NOT_A_PACKAGE": "a package is {{warrant: " + PACKAGE + ", roots, lines, blobs}}",
    "BAD_BASE64": "a blob is not base64",
    "BAD_BLOB": "a blob is not named by its hash",
    "BAD_LINE": "{n} line(s) of the package are not records",
    "LIMITS": "the package is beyond the engine's limits",
}


# A blob in a package: base64 of RFC 4648 §4 in its one padded form, read by this rule and not by binascii, whose strict mode
# takes and words otherwise from one Python version to the next (R-INTERPRETER: 3.11 decoded "YWJj=", 3.13 refuses it).
_BASE64 = re.compile(r"(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?")


class Refusal(ValueError):
    """A package that is not read: `code` (REFUSALS), its sentence, and `detail`, a reader's own words for a caller
    that wants them (never in an answer)."""

    def __init__(self, code, detail="", **words):
        super().__init__(REFUSALS[code].format(**words))
        self.code, self.detail = code, detail


class Usage(Exception):
    """The command line, or a file of the receiver's own, cannot be read: exit 2."""


# ---------------------------------------------------------------- the format

def read_json(raw):
    """The JSON value in `raw`, read one way or refused: an object naming a member twice has two readings (Python
    keeps the last value, other readers the first). A float, NaN or Infinity is read and then fits no shape a
    package, a trust or a profile has; a record's line is read by the canonical reader (warrant.jcs), which takes
    neither."""
    def one(pairs):
        d = dict(pairs)
        if len(d) != len(pairs):
            raise ValueError("a member is named twice")
        return d
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=one)
    except (ValueError, RecursionError) as e:
        raise Refusal("NOT_JSON", f"{type(e).__name__}: {e}") from None


def unpack(pkg, limit=None):
    """(lines, blobs) of a package object: each line's bytes with its newline, {hash: bytes}. Refused: another shape,
    a blob that is not base64 or not named by its hash, more than `limit` bytes of lines and blobs (None: the caller
    bounded the package's own bytes already)."""
    if not (isinstance(pkg, dict) and pkg.get("warrant") == PACKAGE and set(pkg) == MEMBERS
            and isinstance(pkg["lines"], list) and all(isinstance(x, str) for x in pkg["lines"])
            and isinstance(pkg["blobs"], dict) and isinstance(pkg["roots"], list) and all(S.hex64(r) for r in pkg["roots"])):
        raise Refusal("NOT_A_PACKAGE")
    if not all(isinstance(b, str) and _BASE64.fullmatch(b) for b in pkg["blobs"].values()):
        raise Refusal("BAD_BASE64")
    blobs = {h: base64.b64decode(b) for h, b in pkg["blobs"].items()}
    # A lone surrogate is not UTF-8: its bytes stay what no reader takes for a record (snapshot counts the line).
    lines = [x.encode("utf-8", "surrogatepass") + b"\n" for x in pkg["lines"]]
    if limit is not None and sum(map(len, lines)) + sum(map(len, blobs.values())) > limit:
        raise Refusal("TOO_LARGE", limit=limit)
    if not all(S.hex64(h) and C.digest(b) == h for h, b in blobs.items()):
        raise Refusal("BAD_BLOB")
    return lines, blobs


def snapshot(lines, blobs):
    """The package as one read (store.Snapshot), refused when a line is not a record. A line holds one newline, its
    last byte: a second one would be the same record under another digest."""
    snap = Snapshot(lines, blobs)
    extra = [x for x in snap.raw if x.count(b"\n") != 1 and hashlib.sha256(x).hexdigest() not in snap.rejected]
    if snap.rejected or extra:
        raise Refusal("BAD_LINE", n=len(snap.rejected) + len(extra))
    return snap


def describe(rep, ids):
    """{id: its node, lineage, guard and challenge in report `rep`} (graph.describe); an id the report has no record
    of reads `unavailable`, never as absent from the world."""
    nodes, _, _ = G.index(rep)
    return {i: G.describe(rep, nodes, i) for i in ids}


# ---------------------------------------------------------------- the answer

def _assess_package(raw, receiver, asked, trust, profile, as_of, limit):
    try:
        if len(raw) > limit:
            raise Refusal("TOO_LARGE", limit=limit)
        pkg = read_json(raw)
        lines, blobs = unpack(pkg)                       # what a package holds is smaller than its file
        snap = snapshot(lines, blobs)
        try:
            view = E.View(snap, trust, profile, as_of)
        except (Refused, R.Invalid) as e:
            raise Refusal("LIMITS", str(e)) from None
        return pkg, snap, view, None
    except Refusal as e:
        return None, None, None, _refused(e, receiver, asked)
    except Refused as e:                                 # the snapshot beyond the engine's limits
        return None, None, None, _refused(Refusal("LIMITS", str(e)), receiver, asked)


def _apply_extensions(ans, snap, view, rep, asked, trust, profile, limit, witness, extends, anchors, operators=None, shown=None):
    if witness is not None:
        ans["absence"] = absence(witness, snap, rep, asked["roots"], trust, profile, extends)
        ans["rely"] = ans["rely"] and ans["absence"]["holds"]
    pa = _public_anchors(snap, view, rep, ans.get("absence"))
    if pa is not None:
        ans["public_anchors"] = pa
        ans["rely"] = ans["rely"] and pa["holds"]
    if anchors:
        anc = _check_anchors(anchors, snap, view, rep, trust, profile, limit)
        ans["anchors"] = anc
        ans["rely"] = ans["rely"] and anc["holds"]
    if shown is not None:
        ans["shown"] = _shown(shown, snap, view, trust)
        ans["rely"] = ans["rely"] and ans["shown"]["holds"]
    if operators is not None:
        ans["receiver"]["operators"] = C.doc_id(operators)
        for i, r in ans["roots"].items():
            r["behind"] = G.behind(rep, i, operators, trust["keys"]) if i in rep["versions"] else None
    if witness is not None or pa is not None or anchors or operators is not None or shown is not None:
        ans["established"], ans["not_established"] = _sentences(ans)


def verify(raw, trust, profile, as_of=None, require=(), checkout=None, limit=MAX_BYTES, witness=None, extends=None, anchors=(),
           operators=None, shown=None):
    """The answer (a JSON object, module docstring) for the bytes of a package file. `require`: the roots the receiver
    asks about (none: the package's own); `checkout`: what read_checkout gave, or None; `operators`: the receiver's
    operators/1 (graph.operators_problem), by which each root's `behind` is counted; `shown`: (the bytes of a file of proofs, the
    receiver's logs/1)."""
    for why in (E.trust_problem(trust), E.profile_problem(profile), None if operators is None else G.operators_problem(operators),
                None if shown is None else T.logs_problem(shown[1])):
        if why:
            raise Usage(why)
    try:
        receiver = {"trust": C.doc_id(trust), "profile": C.doc_id(profile), "as_of": as_of}
    except C.NotCanonical as e:                          # a lone surrogate in a name: the receiver's file, not our error
        raise Usage(f"the trust or the profile has no canonical bytes: {e}") from None
    asked = {"by": "receiver" if require else "package", "roots": sorted(set(require))}
    pkg, snap, view, refused = _assess_package(raw, receiver, asked, trust, profile, as_of, limit)
    if refused is not None:
        return refused
    if not require:
        asked["roots"] = sorted(set(pkg["roots"]))
    rep = view.report()
    ans = _answer(snap, view, rep, dict(receiver, as_of=view.as_of), asked, checkout)
    _apply_extensions(ans, snap, view, rep, asked, trust, profile, limit, witness, extends, anchors, operators, shown and (*shown, as_of))
    return ans


def _speaks_of(r):
    """The id a record is about: the target of a verdict or a challenge, the version a later one follows; None for a first one."""
    return r["body"]["target"] if r["kind"] in ("attest", "challenge") else r["lineage"]


def _shown(shown, snap, view, trust):
    """What the proofs of `shown` say of this package: `records`, those of its records a log was shown; `refused`, the proofs that do not hold;
    `left_out`, records a log was shown, signed under the receiver's trust and not admitted here, that speak of one here: a verdict or a
    challenge on it, or a later version of it, also by way of others not admitted. `why` says what became of one whose line the package does bring: with
    its signature changed, or its schema left out, it weighs nothing, and the package must not be read as if it had been weighed. Others are counted: a
    package is a part of a store. The time that leaves a record
    out is the one the receiver named, never the package's own latest: what came after it is what a package hides."""
    rows = T.read(shown[0], shown[1]["logs"])
    good = [g for g in rows if g["problem"] is None]
    held = {i for i, b in view.basis.items() if b == "SIGNED"}
    mine = [g for g in good if g["record"] not in view.recs and T.signed(g, trust) and (shown[2] is None or g["env"]["record"]["at"] <= shown[2])]
    # an id is its content's hash, so what a record speaks of is known from any copy, whatever became of its signature; a challenge may name its own key
    known = {i: envs[0]["record"] for i, envs in snap.lines.items() if envs[0]["record"]["actor"] in trust["keys"] or R.named_key(envs[0]["record"])}
    known.update((g["record"], g["env"]["record"]) for g in mine)
    out, more = {}, set()
    for g in mine:
        r = g["env"]["record"]
        of = at = _speaks_of(r)
        while at in known and at not in view.recs:
            at = _speaks_of(known[at])
        if at in view.recs:
            out[g["record"]] = {"record": g["record"], "kind": r["kind"], "actor": r["actor"], "of": of, "log": g["log"], "index": g["index"],
                                "why": view.bad.get(g["record"], "its line does not read") if g["record"] in snap.lines else None}
        else:
            more.add(g["record"])
    refused = [{"line": g["at"], "record": g["record"], "problem": g["problem"]} for g in rows if g["problem"] is not None]
    return {"holds": not refused and not out,
            "records": [{k: g[k] for k in ("record", "log", "index", "size")} for g in good if g["record"] in held],
            "refused": refused, "left_out": [out[i] for i in sorted(out)], "elsewhere": len(more),
            "does_not_establish": ("A log's proof says that the record was shown to that log before it signed the checkpoint: not when, not that "
                                   "every reader is shown the same tree, and not that the record counts.")}


def _public_anchors(snap, view, rep, absence=None):
    """Offline OpenTimestamps verification of `public-anchor@1` lineages in the package; None when the package holds none."""
    lins = [(lineage_id, lin) for lineage_id, lin in sorted(rep["lineages"].items()) if lin["schema"] == PUBLIC_ANCHOR]
    if not lins:
        return None
    ident = G.identity(rep, snap)["identity"]
    pkg_root = M.roots(snap)["records"]
    wit_root = (absence or {}).get("records")
    rows = [_verify_one_public_anchor(lineage_id, lin, snap, view, ident, pkg_root, wit_root) for lineage_id, lin in lins]
    holds = bool(rows) and not any(r["problem"] for r in rows)
    return {
        "holds": holds,
        "records": pkg_root,
        "anchors": rows,
        "does_not_establish": (
            "Offline `.ots` verification confirms the Merkle path from an anchored `records` root to its "
            "calendar or Bitcoin commitment; pending commitments still depend on calendar honesty until "
            "checked against independent Bitcoin block headers."
        ),
    }


def _verify_one_public_anchor(lineage_id, lin, snap, view, ident, pkg_root, wit_root):
    if lin["forks"] or not lin["leaf"]:
        return {"lineage": lineage_id, "leaf": lin["leaf"], "actor": view.recs[lineage_id]["actor"], "records": None,
                "log": None, "calendar": None, "bitcoin_height": None, "matches_package": False,
                "matches_witness": False if wit_root else None, "verified": None,
                "problem": "public-anchor@1 lineage forked or has no leaf"}
    leaf = lin["leaf"]
    rec = view.recs[leaf]
    body = rec["body"]
    proof_id = body.get("proof")
    rec_root = body.get("records")
    blob = snap.blob(proof_id) if S.hex64(proof_id) else None
    verified, problem = None, None
    if ident and body.get("store") != ident:
        problem = f"public-anchor@1 store {str(body.get('store'))[:12]} does not match package identity {ident[:12]}"
    elif blob is None:
        problem = "proof blob missing"
    else:
        try:
            verified = O.verify_ots_proof(rec_root, blob)
            problem = O.beyond(body, verified)
        except O.ProofError as e:
            problem = str(e)
    return {
        "lineage": lineage_id, "leaf": leaf, "actor": rec["actor"], "records": rec_root,
        "log": body.get("log"), "calendar": body.get("calendar"), "bitcoin_height": body.get("bitcoin_height"),
        "matches_package": rec_root == pkg_root,
        "matches_witness": (rec_root == wit_root) if wit_root else None,
        "verified": verified, "problem": problem,
    }


def _ids_of_anchor_blob(blob):
    if blob is None or len(blob) % 32:
        return None
    ids = [blob[i:i + 32].hex() for i in range(0, len(blob), 32)]
    return ids if ids == sorted(set(ids)) else None


def _anchor_lineage_held(blob_fn, recs, lin):
    if not lin["leaf"] or lin["forks"]:
        return None, f"FORKED ({len(lin['forks'])}): the witness showed two histories"
    chain, v = [], lin["leaf"]
    while v is not None:
        chain.append(v)
        v = recs[v].get("lineage")
    have = set()
    for v in reversed(chain):
        b = recs[v]["body"]
        got = _ids_of_anchor_blob(blob_fn(b["added"]) if S.hex64(b.get("added")) else None)
        if got is None:
            return None, f"{v[:12]}: its `added` is no blob of sorted ids in this store"
        if have & set(got):
            return None, f"{v[:12]}: its `added` names ids an earlier version had"
        have |= set(got)
        if M.root([bytes.fromhex(i) for i in sorted(have)]) != b["records"] or len(have) != b["size"]:
            return None, f"{v[:12]}: its blobs do not make the records root it signed"
    return have, None


def _unpack_anchor_doc(doc, limit):
    if not isinstance(doc, dict):
        raise Refusal("NOT_A_PACKAGE", "anchor input is not a JSON object")
    w = doc.get("warrant")
    if w == PACKAGE:
        return unpack(doc, limit=limit)
    if w != ANCHOR_BUNDLE:
        raise Refusal("NOT_A_PACKAGE", f"expected {ANCHOR_BUNDLE} or {PACKAGE}")
    return unpack({"warrant": PACKAGE, "roots": [], "lines": doc.get("lines"), "blobs": doc.get("blobs")}, limit=limit)


def _check_anchors(anchors, snap, view, rep, trust, profile, limit):
    """Assess external `anchor/1` or `package/3` anchor bundles strictly under receiver `trust` and `profile`."""
    ident = G.identity(rep, snap)["identity"]
    now_ids = set(snap.lines)
    signed = {i for i, b in view.basis.items() if b == "SIGNED"}
    pkg_actors = {r["actor"] for r in view.recs.values()}
    pkg_keys = {k for a in pkg_actors for k in trust.get("keys", {}).get(a, [])}
    bundles = [_assess_one_anchor(doc, ident, now_ids, signed, pkg_keys, trust, profile, limit) for doc in anchors]
    return {
        "holds": bool(bundles) and all(b["holds"] for b in bundles),
        "store": ident,
        "bundles": bundles,
        "does_not_establish": (
            "Cross-store anchors confirm that every record ID held in the witnessed snapshot is present in "
            "this package under the receiver's own trust; while an anchor actor's key overlaps this store's "
            "writers (`one_account`), the anchor is that account's word."
        ),
    }


def _collect_anchor_rows(anc_snap, anc_view, anc_rep, ident, now_ids, signed, pkg_keys, trust):
    rows, one_account = [], set()
    for lineage_id, lin in sorted(anc_rep["lineages"].items()):
        if lin["schema"] != ANCHOR or anc_view.recs[lineage_id]["body"].get("store") != ident:
            continue
        have, why = _anchor_lineage_held(anc_snap.blob, anc_view.recs, lin)
        actor = anc_view.recs[lineage_id]["actor"]
        if set(trust.get("keys", {}).get(actor, [])) & pkg_keys:
            one_account.add(actor)
        leaf = lin["leaf"]
        rows.append({
            "lineage": lineage_id, "actor": actor, "leaf": leaf,
            "at": anc_view.recs[leaf]["body"].get("commit") if leaf else None,
            "held": len(have or ()), "missing": sorted((have or set()) - now_ids),
            "unsigned": len(((have or set()) & now_ids) - signed), "problem": why,
        })
    return rows, sorted(one_account)


def _assess_one_anchor(doc, ident, now_ids, signed, pkg_keys, trust, profile, limit):
    if not ident:
        return {"holds": False, "anchors": [], "one_account": [], "problem": "package holds no rules@1 identity"}
    try:
        lines, blobs = _unpack_anchor_doc(doc, limit)
        anc_snap = snapshot(lines, blobs)
        anc_view = E.View(anc_snap, trust, profile)
    except (Refusal, Refused, R.Invalid) as e:
        return {"holds": False, "anchors": [], "one_account": [], "problem": f"invalid anchor bundle: {e}"}
    anc_rep = anc_view.report()
    rows, one_account = _collect_anchor_rows(anc_snap, anc_view, anc_rep, ident, now_ids, signed, pkg_keys, trust)
    if not rows:
        extra = f" ({len(anc_rep['rejected'])} rejected under receiver trust)" if anc_rep["rejected"] else ""
        return {"holds": False, "anchors": [], "one_account": [],
                "problem": f"no trusted {ANCHOR} lineage for store {ident[:12]}{extra}"}
    ok = not any(r["missing"] or r["problem"] for r in rows)
    return {"holds": ok, "anchors": rows, "one_account": one_account, "problem": None}


WITNESS, WITNESS_ROLE, SNAPSHOT = "witness/1", "witness", "snapshot@1"


def _witness_lines(doc):
    """{id: line} of a witness/1 document's lines, or a ValueError that says what is wrong with it."""
    if not (isinstance(doc, dict) and set(doc) == {"warrant", "lines", "use", "said"} and doc["warrant"] == WITNESS
            and isinstance(doc["lines"], list) and S.hex64(doc["use"]) and isinstance(doc["said"], dict)):
        raise ValueError("a witness/1 is {warrant, lines, use, said}")
    out = {}
    for ln in doc["lines"]:
        sig = ln.get("sig") if isinstance(ln, dict) else None
        if not (isinstance(ln, dict) and set(ln) == {"record", "sig"} and R.signature_shape(sig)):
            raise ValueError("a line is {record, sig}, signed")
        R.check(ln["record"])
        out[R.rid(ln["record"])] = ln
    return out


def absence(doc, snap, rep, roots, trust, profile, extends=None):
    """The `absence` of an answer (module docstring): {holds, in, records, snapshot, witnessed_by, commit, frame,
    missing, later, uncounted, unproved, equivocation, why}."""
    out = {"holds": False, "in": None, "records": None, "snapshot": None, "witnessed_by": None, "commit": None,
           "frame": 0, "missing": [], "later": [], "uncounted": [], "unproved": [], "equivocation": [], "why": None}
    try:
        lines = _witness_lines(doc)
    except ValueError as e:                       # R.Invalid, C.NotCanonical and the document's own shape
        return dict(out, why=f"WITNESS_SHAPE: {e}")
    use = lines.get(doc["use"])
    if use is None:
        return dict(out, why="the snapshot it uses is not among its lines")
    r = use["record"]
    actor, b = r["actor"], r["body"]
    signed = lambda ln: bool(ln["sig"]) and any(R.verifies(ln["record"], R.rid(ln["record"]), ln["sig"], k)
                                                for k in E.signers(trust, ln["record"], R.rid(ln["record"])))
    if not (r["kind"] == "entity" and r["schema"] == SNAPSHOT and signed(use)):
        return dict(out, why=f"{doc['use'][:12]} is no snapshot@1 signed with a key this receiver binds to {actor!r}")
    if actor not in (profile.get("roles", {}).get(WITNESS_ROLE) or []):
        return dict(out, why=f"{actor!r} holds no `{WITNESS_ROLE}` role in this receiver's profile")
    if not (isinstance(b, dict) and S.hex64(b.get("records")) and S.hex64(b.get("index"))):
        return dict(out, why="the snapshot names no records and index roots")
    if b.get("format") != M.FORMAT:
        return dict(out, why=f"the snapshot's trees are {str(b.get('format'))[:20]!r}, and this reads {M.FORMAT}")
    out.update(**{"in": b["index"], "records": b["records"], "snapshot": doc["use"], "witnessed_by": actor,
                  "commit": b.get("commit")})
    mine = {i: ln["record"] for i, ln in lines.items() if ln["record"]["actor"] == actor
            and ln["record"]["schema"] == SNAPSHOT and ln["record"]["kind"] == "entity" and signed(ln)}
    after = {}
    for i, x in mine.items():
        after.setdefault(x.get("lineage"), []).append(i)
    out["equivocation"] = sorted(sorted(v) for v in after.values() if len(v) > 1)
    if out["equivocation"]:
        return dict(out, why=f"{actor} showed two histories: two of its snapshots follow the same one")
    if extends is not None:
        chain, x = [], doc["use"]
        while x in mine:
            chain.append(x)
            x = mine[x].get("lineage")
        if extends not in chain:
            return dict(out, why=f"ROLLBACK: {doc['use'][:12]} does not descend from {extends[:12]}, the snapshot "
                                 "held: an older one, or one on another branch")
    root_of = {v: L for L, lin in rep["lineages"].items() for v in lin["versions"]}
    ids = G.frame(rep, sorted({root_of.get(i, i) for i in roots}))
    ids = sorted(set(ids) | {i for i in roots if i in snap.lines})
    # What the frame leads to and the package does not hold. A version's own earlier version is of the same store, and a
    # root is what was asked: either one left out takes what stands against it out of the frame unseen, so it is missing.
    # Another record a member names may lie in another store: it is read when the witness proves it, and else it is the
    # answer's completeness that names it.
    admitted = {n[0] for n in rep["graph"]["nodes"]}
    inside, back = set(ids), {a: b for a, rel, b in rep["graph"]["edges"] if rel == "lineage"}
    for i in ids:                                 # a broken lineage is no lineage of the report: its versions are walked here
        while i in back and back[i] in admitted and back[i] not in inside:
            i = back[i]
            inside.add(i)
    # What decides the roots' verdicts: their own lineages, those a version of them requires closed, and so on. What one of
    # these rests on and the package lacks is missing, whether or not the witness/1 says anything of it: its proofs are
    # not signed, so one the sender took out is a gap, never an answer.
    needs, decides = {}, set()
    for a, rel, x in rep["graph"]["edges"]:
        if rel == "requires":
            needs.setdefault(root_of.get(a, a), set()).add(root_of.get(x, x))
    todo = [root_of.get(i, i) for i in roots]
    while todo:
        L = todo.pop()
        if L not in decides:
            decides.add(L)
            todo += needs.get(L, ())
    led = {(rel, b) for a, rel, b in rep["graph"]["edges"] if a in inside and rel in G.WALK and b not in admitted}
    out["missing"] = sorted({b for rel, b in led if rel == "lineage"} | {i for i in {*roots, *decides} if i not in admitted})
    proofs = doc["said"].get("proofs")
    ids = inside | set(out["missing"]) | {b for _, b in led if isinstance(proofs, dict) and b in proofs}
    # The schemas the frame is read under lie in no frame, and which record a name means decides whether a record of the
    # frame counts at all: a later version, another schema of the name, or what backs either, left out, is missing.
    names, schemas = M.schemas_under({i: envs[0]["record"] for i, envs in snap.lines.items()}, ids)
    ids = sorted(ids | schemas | {M.name_key(n) for n in names})
    out["missing"] = sorted({*out["missing"], *(i for i in schemas if i not in snap.lines)})
    out["frame"] = len(ids)
    size = b["size"].get("index") if isinstance(b.get("size"), dict) else None     # the witness's own body: any JSON value
    # In the package is what its assessment admitted, not a line with that id: a line whose signature does not verify is
    # left out by the engine, and counted here as missing (the analysis session on #393: a challenge kept in the
    # package with its signature spoiled read as present). A line signed under a key this receiver's trust does not bind
    # is in the package and counted for nothing here: `uncounted`, said, never folded into either answer.
    # The split is by the keys: where a signature of one this receiver goes by for the record (bound to its actor and not ended, or
    # a challenge's own named key) would count, the line it did not admit is missing: that signature may be what the witnessed store
    # holds, was not delivered, and a line signed again under another key, an ended one too, is no less missing: the witness's index
    # says which records there are and not whose key signed them (antigravity's finding on #893). Where no key would count, the actor
    # bound to none or only to keys this receiver ended, it is uncounted: present, and nothing its sender could have left out. One the witnessed store held unsigned has no such excuse, whatever signature the
    # package brings it with: a migration vouches for it there, and not admitted here it came without that migration, or
    # with its line changed, so it is missing; unless this receiver lets nobody migrate, and it would count nowhere.
    migrates = bool(profile.get("roles", {}).get("migrator"))
    def own_key(x, mark):
        envs = snap.lines.get(x, [])
        if not envs or (migrates and mark):
            return False
        return not E.signers(trust, envs[0]["record"], x)
    # A later version left out changes the verdict in the roots' own lineages and in those they require closed, there and
    # further: it is missing. In a lineage the frame only names, it changes none here: it is said (`later`).
    for i in ids:
        # read at the witness's root and size, as signed: RFC 9162 binds the size through the root, not through a
        # leaf's path, and the neighbours of an absence are adjacent only in a tree of that size
        proof = M.unpack(doc["said"], i, b["index"], size) if type(size) is int else None
        holds, said = M.check(proof, b["index"], size) if proof else (False, None)
        if not holds:
            out["unproved"].append(i)
            continue
        for kind, x, *mark in said:
            if x not in admitted:
                only_named = kind == M.VERSION and i not in schemas and root_of.get(i, i) not in decides
                out["uncounted" if own_key(x, mark) else "later" if only_named else "missing"].append(x)
    for k in ("missing", "later", "uncounted"):
        out[k] = sorted(set(out[k]))
    out["holds"] = not out["unproved"] and not out["missing"]
    if not out["holds"]:
        out["why"] = (f"{len(out['missing'])} record(s) of the frame, or that the witnessed store holds against it, are not in "
                      f"the package" if out["missing"] else f"{len(out['unproved'])} id(s) of the frame have no proof against {b['index'][:12]}")
    return out


def _refused(e, receiver, asked):
    return {"warrant": ANSWER, "rely": False, "refused": {"code": e.code, "why": str(e)}, "package": None,
            "receiver": receiver, "asked": asked, "checkout": None, "integrity": None, "authenticity": None,
            "completeness": None, "execution": None, "roots": {}, "established": [],
            "not_established": [f"integrity: the package was refused and nothing in it was assessed: {e}"]}


def _answer(snap, view, rep, receiver, asked, checkout):
    nodes, out, _ = G.index(rep)
    roots = {i: _root(snap, view, rep, nodes, out, i, checkout) for i in asked["roots"]}
    code = {i: w.split(":")[0] for i, w in rep["rejected"].items()}
    by = {}
    for i, a in sorted(view.vouched_by.items()):
        by[a] = by.get(a, 0) + 1
    named = sum(1 for i, r in view.recs.items() if view.basis[i] == "SIGNED" and R.named_key(r))
    q = view.quorum(E.SCHEMA_AUTHOR)
    problems = sorted({(p[0], p[1]) for p in rep["problems"]})
    ans = {
        "warrant": ANSWER, "rely": bool(roots) and all(r["rely"] for r in roots.values()), "refused": None,
        "package": snap.digest, "receiver": receiver, "asked": asked,
        "checkout": None if checkout is None else {"tree": checkout["tree"]},
        "integrity": {"records": len(snap.lines), "blobs": len(snap.blobs),
                      "bytes": sum(map(len, snap.raw)) + sum(map(len, snap.blobs.values()))},
        "authenticity": {"signed": rep["basis"]["SIGNED"], "migrated": rep["basis"]["MIGRATED"], "named_keys": named,
                         "migrations": [{"attest": a, "actor": view.recs[a]["actor"], "records": n} for a, n in sorted(by.items())],
                         "rejected": {i: c for i, c in sorted(code.items()) if c != "INVALID"},
                         "duplicates": rep["duplicates"]},
        "completeness": {"attested": rep["completeness"], "later": rep["later"],
                         "unavailable": sorted({x for r in roots.values() for x in r["unavailable"]}),
                         "unanchored": len(rep["chains"]["unanchored"]), "chain_forks": len(rep["chains"]["forks"])},
        "execution": {"schemas": rep["schemas"], "quorum": q,
                      "schemas_pending": {i: p["name"] for i, p in sorted(rep["schemas_pending"].items())},
                      "invalid": sorted(i for i, c in code.items() if c == "INVALID"),
                      "problems": [list(p) for p in problems]},
        "roots": roots}
    ans["established"], ans["not_established"] = _sentences(ans)
    return ans


def _accepted(view, v, by):
    """The attests behind version v's met or waiting guard: those of the actors the engine counted (`by`, its
    accepted_by: docs/V3.md §6, rule 1) whose body has every member the guard matches, each with the roles of the
    guard its actor holds under the receiver's profile."""
    g = view.recs[v]["guard"]
    rows = []
    for a in view.attests.get(v, []) if g is not None else []:
        x = view.recs[a]
        if x["actor"] in by and all(x["body"].get(k, NOWHERE) == w for k, w in g["match"].items()):
            rows.append({"attest": a, "actor": x["actor"], "roles": [role for role in g["roles"] if view.holds(x["actor"], role)]})
    return sorted(rows, key=lambda d: (d["actor"], d["attest"]))


def _rests(out, starts):
    """Every id reached from `starts` along the graph's dependency edges (graph.WALK), the starts left out."""
    seen, todo = set(starts), sorted(starts)
    while todo:
        for rel, nxt in out.get(todo.pop(), []):
            if rel in G.WALK and nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return seen - set(starts)


def _pins(view, v, accepted, checkout):
    """The files the acceptances behind version v name, each compared with the checkout's tree (warrant.pins):
    {verdict, acceptances}. NONE: no acceptance names files, or no checkout was given and those that name none meet the
    guard alone (warrant.drift.unpinned). NOT_CHECKED: some do and no tree was read. Else FRESH when
    the guard's quorum is still met by the actors that name no files or have an acceptance whose every file is those
    bytes (unchanged or moved), and STALE when it is not."""
    rows, fresh, pinning = [], set(), set()
    read = checkout is not None and checkout["tree"] is not None
    # the claims checker's signed acceptances pin whether or not the version's guard counts them (warrant.drift.pinned):
    # one outside the guard was dropped here before (Codex a41c55aa)
    counted = {a["attest"] for a in accepted}
    # only a signed `accept` pins: an imported word, or one a guard counts under another verdict, fills its place in the
    # quorum and names no files to compare, as every other reader has it (antigravity on 5ca0063bcafa)
    pins = lambda a: view.basis.get(a) == "SIGNED" and view.recs[a]["body"].get("verdict") == "accept"  # noqa: E731
    extra = [{"attest": a, "actor": CHECKER} for a in sorted(view.attests.get(v, []))
             if a not in counted and view.recs[a]["actor"] == CHECKER]
    blobs = getattr(view.snap, "blobs", None)
    for a in (x for x in accepted + extra if pins(x["attest"])):
        b = view.recs[a["attest"]]["body"]
        files = P.resolve_files(b.get("files"), blobs)
        checker = a["actor"] == CHECKER
        if files is None and not checker:
            continue
        pinning.add(a["actor"])
        commit = b.get("commit") if S.hex_of(b.get("commit"), 40) or S.hex_of(b.get("commit"), 64) else None
        if checker and (files is None or b.get("closure") not in P.RULES):
            # the claims checker's acceptance signed before it named files, or naming only its test and mutated files:
            # pinned all the same (warrant.drift.pinned), nothing to compare (Codex a9aa65e7)
            word, listed = ("UNKNOWN" if read else "NOT_CHECKED"), []
        elif P.unreadable(files):
            word, listed = "UNKNOWN", []
        elif not read:
            word, listed = "NOT_CHECKED", [{"path": p, "blob": x, "verdict": "NOT_CHECKED", "detail": ""} for p, x in sorted(files.items())]
        else:
            got = P.compare(checkout["root"], commit or "unknown", files, checkout["head"], checkout["where"], checkout["commit"])
            word, listed = P.verdict(got), [{"path": p, "blob": files[p], "verdict": w, "detail": d} for w, p, d in got]
        if word == "UNCHANGED":
            fresh.add(a["actor"])
        rows.append({"attest": a["attest"], "actor": a["actor"], "commit": commit, "verdict": word, "files": listed})
    if not rows:
        return {"verdict": "NONE", "acceptances": []}
    # only an actor the guard counts fills a place in its quorum: not the claims checker where the guard does not count it.
    # Where it does, one more pin of its own takes nothing from a quorum met without it (warrant.drift.unpinned)
    g, by = view.recs[v]["guard"], {a["actor"] for a in accepted}
    holds, outside = lambda fresh: len(P.still(by, pinning, fresh)) >= (g["quorum"] if g else 0), pinning - by  # noqa: E731
    if not read:
        alone = checkout is None and bool(g) and not outside and holds(())
        return {"verdict": "NONE" if alone else "NOT_CHECKED", "acceptances": rows}
    if outside and not fresh:         # drift.gate: a covered lineage is stale unless some pinned acceptance is unchanged
        return {"verdict": "STALE", "acceptances": rows}
    return {"verdict": "FRESH" if holds(fresh) else "STALE", "acceptances": rows}


def _root(snap, view, rep, nodes, out, i, checkout):
    n = G.describe(rep, nodes, i)
    kind = "blob" if n["kind"] == "unavailable" and i in snap.blobs else n["kind"]
    rejected = rep["rejected"].get(i)
    root = {"kind": kind, "schema": n.get("schema"), "actor": n.get("actor"), "at": n.get("at"), "basis": n.get("basis"),
            "rejected": rejected.split(":")[0] if rejected else None, "lineage": None, "guard": None, "accepted": [],
            "challenges": {}, "pins": {"verdict": "NONE", "acceptances": []}, "unavailable": []}
    why = []
    if kind == "unavailable":
        why.append("UNAVAILABLE")
    elif "lineage" not in n:
        why.append("NOT_A_VERSION")
        root["challenges"] = _challenges(view, rep, {i})
        root["unavailable"] = _missing(snap, view, out, {i})
    else:
        L = n["lineage"]["root"]
        lin, g = rep["lineages"][L], n["guard"]
        acc = _accepted(view, i, g["accepted_by"])
        # a retired claim is not the freshness gate's (warrant.drift.covered): its pins are not read (Codex a9aa65e7). One
        # whose retirement waits is not retired: the version that stands is the pinned one (antigravity, on 1645ac41)
        retired = lin["schema"] == CLAIM and lin["state"] == "retired"
        pins = {"verdict": "NONE", "acceptances": []} if retired else _pins(view, i, acc, checkout)
        root.update(guard=g, accepted=acc, pins=pins, challenges=_challenges(view, rep, set(lin["versions"])),
                    unavailable=_missing(snap, view, out, {i} | {a["attest"] for a in acc}),
                    lineage={"root": L, "state": lin["state"], "reliance": lin["reliance"], "verdict": lin["verdict"],
                             "leaf": lin["leaf"], "effective": lin["effective"], "forks": lin["forks"]})
        if lin["effective"] != i:
            why.append("NOT_EFFECTIVE")
        elif lin["reliance"] != "ELIGIBLE":
            why.append(lin["reliance"])
        if pins["verdict"] == "STALE":
            why.append("STALE")
        if pins["verdict"] == "NOT_CHECKED":       # no tree read beside it: never ELIGIBLE on pins nobody compared (§10)
            why.append("PINS_NOT_CHECKED")
        # the lineage's reliance is its effective version's, whichever version was asked: an earlier version need not
        # carry the effective one's pins (Codex eb81cfd8: an open root read ELIGIBLE beside a pinned done successor)
        eff = lin["effective"]
        if eff == i or retired:
            eff_pins = pins
        elif eff in rep["versions"]:
            eff_pins = _pins(view, eff, _accepted(view, eff, rep["versions"][eff]["accepted_by"]), checkout)
        else:
            eff_pins = {"verdict": "NONE"}
        if lin["reliance"] == "ELIGIBLE" and eff_pins["verdict"] in ("STALE", "NOT_CHECKED"):
            # the receiver's tree read beside the package (docs/V3.md §15), or none read (§10)
            root["lineage"]["reliance"] = "STALE" if eff_pins["verdict"] == "STALE" else "PINS_NOT_CHECKED"
    root["why_not"] = why
    root["rely"] = not why
    return root


def _challenges(view, rep, targets):
    return {c: dict(x, actor=view.recs[c]["actor"]) for c, x in sorted(rep["challenges"].items()) if x["target"] in targets}


def _missing(snap, view, out, starts):
    return sorted(x for x in _rests(out, starts) if x not in view.recs and x not in snap.blobs)


# ---------------------------------------------------------------- in sentences

def _n(n, one, many=None):
    return f"{n} {one if n == 1 else many or one + 's'}"


def _sentences(ans):
    """(established, not_established): each sentence names its dimension first and is built from what this run found.
    One sentence is always there: no package can show what its sender left out."""
    yes, no = [], []
    it, au, co, ex = ans["integrity"], ans["authenticity"], ans["completeness"], ans["execution"]
    tree = (ans["checkout"] or {}).get("tree")
    yes.append(f"integrity: {_n(it['records'], 'record')} and {_n(it['blobs'], 'blob')}, each named by the hash of its "
               f"bytes, checked here; together they are package {ans['package']}")
    bound = au["signed"] - au["named_keys"]
    if bound:
        yes.append(f"authenticity: {_n(bound, 'record')} signed with a key your trust binds to the record's actor; "
                   "each signature verified here")
    if au["named_keys"]:
        yes.append(f"authenticity: {_n(au['named_keys'], 'challenge')} signed with the key its actor names itself by; "
                   "the signature verified here, and no trust says whose key it is")
    for m in au["migrations"]:
        no.append(f"authenticity: {_n(m['records'], 'record')} unsigned, vouched for by migration {m['attest'][:12]} of "
                  f"{m['actor']}, a migrator in your profile: that actor's word, not the writers' signatures")
    if au["rejected"]:
        no.append(f"authenticity: {_n(len(au['rejected']), 'record')} with no signature that verifies under your trust "
                  "and no migration you accept: left out, counted for nothing")
    if ex["schemas"]:
        yes.append(f"execution: {_n(len(ex['schemas']), 'schema')} counted at your quorum of {ex['quorum']} "
                   f"schema/author: {', '.join(sorted(ex['schemas']))}")
    if ex["schemas_pending"]:
        no.append(f"execution: {_n(len(ex['schemas_pending']), 'schema')} short of your quorum of {ex['quorum']} "
                  f"schema/author, counted for nothing: {', '.join(sorted(ex['schemas_pending'].values()))}")
    if ex["invalid"]:
        no.append(f"execution: {_n(len(ex['invalid']), 'record')} that fit no schema you count: left out")
    if ex["problems"]:
        codes = sorted({p[0] for p in ex["problems"]})
        no.append(f"execution: the engine lists {_n(len(ex['problems']), 'problem')}: "
                  + ", ".join(f"{c} {sum(1 for p in ex['problems'] if p[0] == c)}" for c in codes))
    no.append("completeness: the package holds what its sender chose to include: a challenge or a later version it "
              "left out cannot be seen here")
    ab = ans.get("absence")
    if ab and ab["holds"]:
        yes.append(f"absence: every attest and challenge the store witnessed by {ab['witnessed_by']} at index root "
                   f"{ab['in'][:12]} (snapshot {ab['snapshot'][:12]}) holds against the {_n(ab['frame'], 'record')} of the "
                   "roots' frame, and every later version of the roots and of what they require, is in the package; a statement about that root, not about every store")
    elif ab:
        no.append(f"absence: not shown: {ab['why']}")
    if ab and ab["later"]:
        no.append(f"absence: {_n(len(ab['later']), 'later version')} of records the frame only names, in the witnessed store "
                  "and not in the package: what those records say now may differ from what you read here")
    if ab and ab["uncounted"]:
        no.append(f"absence: {_n(len(ab['uncounted']), 'record')} the witness saw against the frame "
                  f"{'is' if len(ab['uncounted']) == 1 else 'are'} in the package, of an actor your trust binds no key "
                  "to but one it ended: you count them for nothing; they are not hidden from you")
    _anchor_sentences(ans, yes, no)
    if co["unavailable"]:
        no.append(f"completeness: {_n(len(co['unavailable']), 'record or blob', 'records or blobs')} that the roots rest "
                  "on, named and not in the package: " + ", ".join(x[:12] for x in co["unavailable"]))
    if co["unanchored"]:
        no.append(f"completeness: {_n(co['unanchored'], 'signed record')} naming an earlier record of its writer that "
                  "the package does not hold: the writers' own order is not witnessed here")
    if co["chain_forks"]:
        no.append(f"completeness: {_n(co['chain_forks'], 'writer')} with two records naming the same earlier one: that "
                  "writer's order forks")
    if co["later"]:
        no.append(f"completeness: {_n(co['later'], 'record')} dated after {ans['receiver']['as_of']}, left out of this view")
    if ans["asked"]["by"] == "package":
        no.append("reliance: the roots answered are the ones the package names; --require names the ones you ask about")
    if not ans["roots"]:
        no.append("reliance: no root is named, by --require or by the package: nothing was asked, nothing is relied on")
    for i, r in ans["roots"].items():
        _root_sentences(i, r, tree, ans["checkout"] is not None, yes, no)
    return yes, no


def _anchor_sentences(ans, yes, no):
    sh = ans.get("shown")
    if sh:
        if sh["records"]:
            yes.append(f"shown: {_n(len({r['record'] for r in sh['records']}), 'record')} of the package in the log of {', '.join(sorted({r['log'] for r in sh['records']}))}")
        if sh["refused"]:
            no.append("shown: proofs that do not hold: " + "; ".join(f"line {r['line']} ({r['problem']})" for r in sh["refused"]))
        if sh["left_out"]:
            no.append("shown: a log holds what the package leaves out: " + "; ".join(f"{r['kind']} {r['record'][:12]} by {r['actor']} on {r['of'][:12]}"
                                                                                       + (f" (brought, and not admitted: {r['why']})" if r["why"] else "") for r in sh["left_out"]))
    pa = ans.get("public_anchors")
    if pa:
        if pa["holds"]:
            yes.append(f"public-anchor: {_n(len(pa['anchors']), 'OpenTimestamps proof')} verified offline against its anchored records root")
        else:
            bad = [f"{a['lineage'][:12]} ({a['problem']})" for a in pa["anchors"] if a["problem"]]
            no.append("public-anchor: verification failed: " + "; ".join(bad))
    anc = ans.get("anchors")
    if anc:
        if anc["holds"]:
            total = sum(len(b["anchors"]) for b in anc["bundles"])
            yes.append(f"anchors: all anchored records held across {_n(total, 'anchor lineage')} under receiver trust")
        else:
            probs = [b["problem"] for b in anc["bundles"] if b.get("problem")]
            missing = [f"{a['actor']} {a['lineage'][:12]} missing {len(a['missing'])}"
                       for b in anc["bundles"] for a in b["anchors"] if a["missing"] or a["problem"]]
            no.append("anchors: NOT HELD: " + "; ".join(probs + missing))


def _root_sentences(i, r, tree, asked_tree, yes, no):
    s, lin, pins = i[:12], r["lineage"], r["pins"]
    if lin and lin["effective"] == i:
        head = f"reliance: {s} ({r['schema']}, state {lin['state']}) is the effective version of its lineage"
        if r["guard"]["guard"] == E.MET:
            by = ", ".join(sorted({f"{a['actor']} ({', '.join(a['roles'])})" for a in r["accepted"]}))
            yes.append(f"{head}; its guard is met by {by}" if by else f"{head}; its guard asks for no attest")
        else:
            yes.append(f"{head}; it carries no guard and stands as filed by {r['actor']}"
                       + (", unsigned, on a migration's word" if r["basis"] == "MIGRATED" else ""))
        if not r["guard"]["challenged_by"]:
            yes.append(f"reliance: no challenge in the package stands against {s}")
    for a in pins["acceptances"]:
        files, who = _n(len(a["files"]), "file"), f"{a['attest'][:12]} by {a['actor']}"
        if a["verdict"] == "UNCHANGED":
            moved = sum(1 for f in a["files"] if f["verdict"] == "MOVED")
            yes.append(f"pins: {s}: the acceptance {who} names {files}, the same bytes in your tree {tree[:12]}"
                       + (f", {moved} at another path" if moved else ""))
        elif a["verdict"] == "CHANGED":
            other = _n(sum(1 for f in a["files"] if f["verdict"] not in P.FRESH), "file")
            no.append(f"pins: {s}: the acceptance {who} names {files}; {other} of them are other bytes in your tree {tree[:12]}")
        elif a["verdict"] == "UNKNOWN":
            no.append(f"pins: {s}: the acceptance {who} names its files in no form that can be compared")
        else:
            no.append(f"pins: {s}: the acceptance {who} names {files}; "
                      + ("git is not available here" if asked_tree else "no checkout was given")
                      + ", so whether they are still those bytes is not checked")
    if r.get("behind"):
        for said, out in zip(G.behind_text(r["behind"]), (yes, no)):
            out += [f"behind: {s}: {x}" for x in said]
    if asked_tree and lin and pins["verdict"] == "NONE":
        no.append(f"pins: {s}: no acceptance behind it names files: nothing ties it to your tree")
    if r["rely"]:
        return
    cause = []
    if "NOT_EFFECTIVE" in r["why_not"]:
        if lin["verdict"] == "FORK":
            cause.append("its lineage forks and has no effective version")
        if r["guard"]["guard"] == E.PENDING:
            cause.append("its guard waits for " + " and ".join(r["guard"]["waiting"]))
        if lin["effective"]:
            cause.append(f"{lin['effective'][:12]} is the effective version of its lineage")
    words = {
        "UNAVAILABLE": "the package holds no admitted record of that id" + (f" (its line is {r['rejected']})" if r["rejected"] else ""),
        "NOT_A_VERSION": f"it is a record of kind {r['kind']} in no lineage",
        "NOT_EFFECTIVE": "; ".join(cause) or "its lineage has no effective version",
        "CHALLENGED": "a counted challenge stands against it: " + ", ".join(c[:12] for c in (r["guard"] or {}).get("challenged_by", [])),
        "STALE": "the files its acceptances name are no longer those bytes in your tree",
        "PINS_NOT_CHECKED": "the files its acceptances name were to be compared with your tree and could not be",
    }
    no.append(f"reliance: {s} is not relied on: " + "; ".join(words.get(w, f"its lineage reads {w}") for w in r["why_not"]))


# ---------------------------------------------------------------- the command

def read_checkout(d):
    """What the pins are compared with: HEAD's commit and tree in the Git checkout `d`, and {path: blob} of it; with no
    git to ask, a tree of None (the pins then read NOT_CHECKED, never fresh). A directory that is no checkout with a
    commit is the receiver's own mistake."""
    try:
        commit = P.git(d, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
        head = P.blobs(d, commit)
        return {"root": d, "commit": commit, "tree": P.git(d, "rev-parse", f"{commit}^{{tree}}"), "head": head,
                "where": P.paths_of(head)}
    except subprocess.CalledProcessError:
        raise Usage(f"--checkout {d}: not a Git checkout with a commit") from None
    except OSError:
        return {"root": d, "commit": None, "tree": None, "head": None, "where": None}


def _bytes(path, flag):
    try:
        with open(path, "rb") as f:  # NOSONAR S8707: a file of the receiver's own that its command line names, read as data
            return f.read()
    except OSError as e:
        raise Usage(f"{flag} {path}: {type(e).__name__}") from None


def _own(path, flag):
    """A JSON file of the receiver's own."""
    try:
        return read_json(_bytes(path, flag))
    except Refusal:
        raise Usage(f"{flag} {path}: not JSON that reads one way") from None


def _receiver(a):
    if a.config and not (a.trust or a.profile):
        doc = _own(a.config, "--config")
        if not (isinstance(doc, dict) and "trust" in doc and "profile" in doc):
            raise Usage(f"--config {a.config}: not a receiver configuration {{trust, profile}}")
        trust, profile = doc["trust"], doc["profile"]
    elif a.trust and a.profile and not a.config:
        trust, profile = _own(a.trust, "--trust"), _own(a.profile, "--profile")
    else:
        raise Usage("name the receiver: --trust T and --profile P, or --config V3JSON")
    return trust, profile                                # verify() holds them to their shapes


def _run(argv, prog):
    ap = Args(prog=prog, allow_abbrev=False, description="May this receiver rely on what it was "
                                 "handed? Exit 0: yes, every root asked for. 1: no. 2: a wrong command line. 3: an "
                                 "error of the verifier.")
    ap.add_argument("package", help="a package/3 file (handoff export)")
    ap.add_argument("--trust", help="your trust/3 file: which keys are whose")
    ap.add_argument("--profile", help="your profile/3 file: who holds which role")
    ap.add_argument("--config", help="a file holding both, {trust, profile} (a repository's .warrant/v3.json)")
    ap.add_argument("--as-of", type=int, help="leave out records dated after this Unix time")
    ap.add_argument("--checkout", help="a Git checkout: compare the files the acceptances name with its HEAD")
    ap.add_argument("--require", nargs="+", action="extend", default=[], metavar="ROOT",
                    help="the record ids you ask about (default: the ones the package names)")
    ap.add_argument("--max-bytes", type=int, default=MAX_BYTES, help=f"refuse a larger package (default {MAX_BYTES})")
    ap.add_argument("--witness", help="a witness/1 file: a witness's snapshots and proofs against its roots (absence)")
    ap.add_argument("--extends", help="with --witness: a snapshot id accepted before; the one used must descend from it")
    ap.add_argument("--anchor", action="append", default=[],
                    help="an anchor/1 or package/3 file holding anchor@1 lineages of this store (repeatable)")
    ap.add_argument("--operators", help="your operators/1 file: whose account each actor is and its model family; each root is "
                                     "then answered with the operators and families behind it")
    ap.add_argument("--shown", metavar="PROOFS", help="a file of a transparency log's answers about records (warrant/tlog.py), with --logs")
    ap.add_argument("--logs", help="your logs/1 file: the logs you hold a public key of")
    a = ap.parse_args(argv)
    if (a.shown is None) != (a.logs is None):
        raise Usage("--shown and --logs go together: the proofs, and whose logs you believe")
    if a.extends is not None and (a.witness is None or not S.hex64(a.extends)):
        raise Usage("--extends names a snapshot id (64 lowercase hex digits), with --witness")
    if a.max_bytes < 1 or (a.as_of is not None and a.as_of < 0):
        raise Usage("--max-bytes is at least 1 and --as-of is not negative")
    if not all(S.hex64(r) for r in a.require):
        raise Usage("--require names record ids: 64 lowercase hex digits each")
    trust, profile = _receiver(a)
    try:
        with open(a.package, "rb") as f:  # NOSONAR S8707: the package its command line names, read as data within --max-bytes
            raw = f.read(a.max_bytes + 1)
    except OSError as e:
        raise Usage(f"the package {a.package}: {type(e).__name__}") from None
    wit = None if a.witness is None else _own(a.witness, "--witness")
    anc = [_own(p, "--anchor") for p in a.anchor]
    ans = verify(raw, trust, profile, a.as_of, a.require, None if a.checkout is None else read_checkout(a.checkout), a.max_bytes,
                 wit, a.extends, anc, None if a.operators is None else _own(a.operators, "--operators"),
                 None if a.shown is None else (_bytes(a.shown, "--shown"), _own(a.logs, "--logs")))
    line = C.canon(ans) + b"\n"
    out = getattr(sys.stdout, "buffer", None)            # the bytes, whatever encoding the terminal has
    if out is None:
        sys.stdout.write(line.decode("utf-8"))
    else:
        out.write(line)
        out.flush()
    if (ans.get("absence") or {}).get("equivocation"):
        return 4
    return 0 if ans["rely"] else 1


def main(argv=None, prog="warrant verify"):
    """The command: the exit status is the gate (module docstring). An error of this file exits 3: an uncaught Python
    error would exit 1, the code of a negative answer."""
    try:
        return _run(sys.argv[1:] if argv is None else list(argv), prog)
    except Usage as e:
        print(f"{prog}: {e}", file=sys.stderr)
        return 2
    except Exception as e:                       # NOSONAR: every error of the verifier itself is exit 3
        print(f"{prog}: error of the verifier: {type(e).__name__}: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
