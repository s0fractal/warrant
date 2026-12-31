"""Warrant acceptances as in-toto attestations: Warrant as a layer over Sigstore and in-toto (docs/INTOTO.md).

An acceptance is an attest record of verdict `accept`, signed by its actor's Ed25519 key over its record id. This
module writes one as an in-toto Statement v1 whose predicate is of the type `acceptance-v1` below, wrapped in a DSSE
envelope, so that the tools of that ecosystem (in-toto's libraries, cosign, witness) read and verify it, and it
verifies such an envelope back with what Warrant alone knows.

Two signatures, two questions. The DSSE signature is the exporter's: whoever holds the key the envelope is signed
with says "this acceptance is in my store, and its target is this subject". The actor's own signature travels inside
the predicate as the stored line, so a reader who trusts no exporter checks it offline: the record's id is the SHA-256
of its canonical bytes and the signature is over that id. When the exporter's key is the actor's, the envelope is
first person and any in-toto tool that holds the actor's public key has the whole statement.

The subject is the target record itself: `sha256` of its canonical bytes is its Warrant id, so the blob a generic tool
checks the subject against is `warrant intoto blob ID`. A target that names a Git commit (a `pr-head@1` version) adds
the commit as a second subject (`gitCommit`, and `gitTree` when it names one), so a tool that knows commits finds the
acceptance by the code it accepted.

What does not cross: in-toto has no guard, no role, no lineage and no challenge. Whether an acceptance counts (its
actor holds a role the receiver's guard names, no counted challenge stands) is an assessment of a store under a
receiver, `warrant status`; an envelope carries one record and its target, not the store. `verify` says so: it
checks the envelope, the statement and the actor's signature, and with `--receiver` whether the actor's key is the one
that receiver binds to that actor, never whether the acceptance counts.

    warrant intoto export ID... [--all] --key SEED [--store DIR] [--out FILE] [--draft-v2]   # DSSE envelopes, one per line
    warrant intoto verify FILE [--signer HEX]... [--receiver v3.json] [--json]  # exit 0 verified, 1 refused
    warrant intoto blob ID [--store DIR]                                        # a record's canonical bytes

Every file these commands read or write on the command line (FILE, --receiver, --store, --out) lies inside the
current directory, as `warrant`'s others do; a seed lies outside the repository (warrant.repo.load_key)."""
import base64
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

from . import engine as E
from . import jcs as C
from . import keys as K
from . import plain as PL
from . import records as R
from . import shapes as S
from .store import Args

STATEMENT, PAYLOAD_TYPE, pae = R.STATEMENT, R.PAYLOAD_TYPE, R.pae
PREDICATE = "https://github.com/s0fractal/warrant/blob/master/docs/INTOTO.md#acceptance-v1"
PREDICATE_MEMBERS = ("warrant", "acceptance", "actor", "actorKey", "at", "verdict", "target", "schema", "lineage",
                     "repository", "record", "targetRecord")
PREDICATE2 = "https://s0fractal.github.io/warrant/acceptance/v2-draft"      # a draft: its address is settled when it is offered to in-toto (docs/intoto/acceptance-v2.md)
PREDICATE2_MEMBERS = tuple({"at": "acceptedAt"}.get(m, m) for m in PREDICATE_MEMBERS) + ("notEstablished",)
MEMBERS = {PREDICATE: PREDICATE_MEMBERS, PREDICATE2: PREDICATE2_MEMBERS}
# The predicate says it itself since version 2: given the statement alone six local models took it for more than it says in 28 of 54 answers, with
# these beside it in 4 (experiments/export-read).
SAYS_NOT = ('What this document does not say: whether the acceptance counts. Whether the actor holds a role the reader asks for, whether enough others accepted, '
            'whether an objection stands, and whether a later version replaced this one are judged over the whole store, not from this document.')
LAST_SECOND = 253402300799      # 9999-12-31T23:59:59Z, the last RFC 3339 can write
RECORD_SUBJECT = "warrant:record:"
GIT_SUBJECT = "git:"
DEPTH = 512        # arrays and objects inside one another in a document read here: a limit the text names, not one this machine's stack sets
ACCEPT = "accept"
JSON_SPACE = " \t\r\n"


class Refused(ValueError):
    """An envelope, statement or record this module will not write or verify: `code` names the step."""

    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def need(ok, code, why):
    if not ok:
        raise Refused(code, why)


def subjects(target_id, target, repository):
    """The in-toto subjects of an acceptance of `target` (whose id is `target_id`), sorted by name."""
    out = [{"name": RECORD_SUBJECT + target_id, "digest": {"sha256": target_id}}]
    body = target.get("body") if isinstance(target.get("body"), dict) else {}
    commit = body.get("commit")
    if target["kind"] == "entity" and S.hex_of(commit, 40):
        d = {"gitCommit": commit}
        if S.hex_of(body.get("tree"), 40):
            d["gitTree"] = body["tree"]
        out.append({"name": f"{GIT_SUBJECT}{repository}@{commit}", "digest": d})
    return sorted(out, key=lambda s: s["name"])


def _utc(at):
    """The seconds `at` as RFC 3339 writes them, in UTC."""
    need(at <= LAST_SECOND, "PREDICATE", "the acceptance's time is past the year 9999, which RFC 3339 cannot write")
    return (datetime(1970, 1, 1) + timedelta(seconds=at)).isoformat() + "Z"


def predicate(stored, actor_public, target, repository, kind=PREDICATE):
    """The predicate of the type `kind` of one stored acceptance line ({"record", "sig"}) and its target record."""
    r, sig = stored["record"], stored["sig"]
    tid = r["body"]["target"]
    lineage = target["lineage"]
    if lineage is None and target["kind"] == "entity":         # a root version is its own lineage's root
        lineage = tid
    own = {"at": r["at"]} if kind == PREDICATE else {"acceptedAt": _utc(r["at"]), "notEstablished": SAYS_NOT}
    return {"warrant": R.VERSION, "acceptance": R.rid(r), "actor": r["actor"], "actorKey": actor_public, **own,
            "verdict": ACCEPT, "target": tid, "schema": target["schema"], "lineage": lineage, "repository": repository,
            "record": {"record": r, "sig": sig}, "targetRecord": target}


def statement(stored, actor_public, target, repository, kind=PREDICATE):
    """The in-toto Statement v1 of one acceptance."""
    check_acceptance(stored, actor_public, target)
    tid = stored["record"]["body"]["target"]
    return {"_type": STATEMENT, "subject": subjects(tid, target, repository), "predicateType": kind,
            "predicate": predicate(stored, actor_public, target, repository, kind)}


def envelope(stmt, key):
    """A DSSE envelope of `stmt`, its payload the statement's canonical bytes (RFC 8785, so the same statement always
    makes the same bytes), signed by `key` (Ed25519 is deterministic: the same envelope too)."""
    try:
        payload = C.canon(stmt)
    except C.NotCanonical:              # a record as deep as a record may be, four levels further down: no reader needs canonical bytes here
        payload = json.dumps(stmt, sort_keys=True, ensure_ascii=False).encode()
    return {"payloadType": PAYLOAD_TYPE, "payload": base64.b64encode(payload).decode("ascii"),
            "signatures": [{"keyid": key.id, "sig": base64.b64encode(bytes.fromhex(key.sign(pae(PAYLOAD_TYPE, payload)))).decode("ascii")}]}


def check_acceptance(stored, actor_public, target):
    """Raise Refused unless `stored` is a well-formed acceptance signed by `actor_public` and `target` its target."""
    need(isinstance(stored, dict) and set(stored) == {"record", "sig"}, "RECORD", "a stored line is {record, sig}")
    r, sig = stored["record"], stored["sig"]
    try:
        R.check(r)
        rid = R.rid(r)
    except (R.Invalid, C.NotCanonical) as e:       # a number or a string with no canonical bytes, and so no id
        raise Refused("RECORD", f"the acceptance is not a record: {e}") from None
    need(r["kind"] == "attest" and r["body"].get("verdict") == ACCEPT, "RECORD", "the record is no acceptance (an attest of verdict accept)")
    need(isinstance(sig, dict) and set(sig) == {"key", "ed25519"}, "ACTOR_SIG",
         "the acceptance carries no signature of its actor (a migrated record has none)")
    need(R.verifies(r, rid, sig, actor_public), "ACTOR_SIG",          # names actorKey by its id, and verifies under it
         "the actor's signature does not verify over the record's id under actorKey")
    try:
        R.check(target)
        tid = R.rid(target)
    except (R.Invalid, C.NotCanonical, TypeError) as e:
        raise Refused("TARGET", f"the target is not a record: {e}") from None
    need(tid == r["body"]["target"], "TARGET", "the target record's id is not the acceptance's target")


def _signed(lines, i, trust):
    """(stored line, public key): the first line of record `i` signed by a key `trust` binds to its actor, or None."""
    for stored in lines:
        sig = stored.get("sig")
        if not isinstance(sig, dict) or "ed25519" not in sig:       # acceptance-v1 names that form alone; a record signed as DSSE is its own envelope
            continue
        for pub in trust.get("keys", {}).get(stored["record"]["actor"], []):
            if E.counts(trust, pub, i) and K.key_id(pub) == sig.get("key") and R.verifies(stored["record"], i, sig, pub):
                return stored, pub
    return None


def export(snap, ids, key, trust, repository, kind=PREDICATE):
    """The envelopes of the acceptances `ids` in `snap` (a store read), each signed by `key`. The actor's public key is
    the one `trust` binds to the actor that verifies the stored signature."""
    out = []
    for i in ids:
        need(S.hex64(i), "RECORD", f"{i}: not a record id")
        lines = snap.lines.get(i)
        need(lines, "RECORD", f"{i}: no such record in the store")
        body = lines[0]["record"].get("body")
        tid = body.get("target") if isinstance(body, dict) else None
        tl = snap.lines.get(tid) if S.hex64(tid) else None
        need(tl, "TARGET", f"{i}: its target is not in the store")
        chosen = _signed(lines, i, trust)
        need(chosen, "ACTOR_SIG", f"{i}: no line of it is signed by a key the receiver binds to its actor")
        out.append(envelope(statement(chosen[0], chosen[1], tl[0]["record"], repository, kind), key))
    return out


def native(stored):
    """The DSSE envelope a line signed in the form `dsse` is: its record as an in-toto statement (`record-v1`) and the actor's own
    signature, which no exporter adds to. Built from the line alone, byte for byte the same whoever builds it."""
    r, sig = stored["record"], stored["sig"]
    need(isinstance(sig, dict) and "dsse" in sig, "ACTOR_SIG", "the line is not signed as a DSSE envelope")
    return {"payloadType": PAYLOAD_TYPE, "payload": base64.b64encode(R.statement(r, R.rid(r))).decode("ascii"),
            "signatures": [{"keyid": sig["key"], "sig": base64.b64encode(bytes.fromhex(sig["dsse"])).decode("ascii")}]}


def natives(snap, ids=None):
    """(the envelopes of the lines signed in the form `dsse`, in the order of their records; how many of `ids` have none)."""
    out, other = [], 0
    for i in sorted(snap.lines) if ids is None else ids:
        need(S.hex64(i) and i in snap.lines, "RECORD", f"{i}: no such record in the store")
        found = [native(x) for x in snap.lines[i] if x["sig"] and "dsse" in x["sig"]]
        out += found
        other += not found
    return out, other


def verify_record(env, signers=(), trust=None):
    """Verify one DSSE envelope of a `record-v1` statement: the payload is the one statement its record makes, and the signature
    is by one of `signers` or, with a receiver's trust, by a key it binds to the record's actor. Returns what was verified."""
    _receiver_ok(trust)
    payload = _payload(env)
    try:
        stmt = _json(str(payload, "utf-8"))
        need(isinstance(stmt, dict) and "predicate" in stmt, "STATEMENT", "the payload is no statement with a predicate")
    except Refused:
        raise
    except (ValueError, RecursionError):
        raise Refused("STATEMENT", "the payload is not JSON in UTF-8") from None
    r = stmt["predicate"]
    try:
        R.check(r)
        i = R.rid(r)
        need(R.statement(r, i) == payload, "STATEMENT", "the payload is not the statement its record makes, byte for byte")
    except (TypeError, R.Invalid, C.NotCanonical) as e:
        raise Refused("RECORD", f"the predicate is not a record: {e}") from None
    keys = dict.fromkeys(signers)
    if trust is not None:
        bound = [k for k in E.bound(trust, r) if not keys or k in keys]
        need(bound, "UNBOUND", f"the receiver binds no such key to {r['actor']!r}")
        keys = dict.fromkeys(bound)
    need(keys, "SIGNATURE", "no key given: --signer, or a receiver's trust")
    signer = _signer(env["signatures"], keys, pae(PAYLOAD_TYPE, payload), lambda k: trust is None or E.counts(trust, k, i))
    need(signer, "SIGNATURE", "no signature of the envelope verifies under the keys given")
    need(trust is None or E.counts(trust, signer, i), "ENDED",
         f"the receiver has ended that key of {r['actor']!r}, and this record is not among those of it that still count")
    return {"verdict": "VERIFIED", "record": i, "kind": r["kind"], "actor": r["actor"], "schema": r["schema"], "signer": K.key_id(signer),
            "subjects": [x["name"] for x in stmt["subject"]], "actor_key_bound": None if trust is None else True,
            "not_established": NOT_ESTABLISHED}


def _receiver_ok(trust):
    """Refused RECEIVER unless `trust` is None, no receiver at all, or a well-formed trust."""
    why = None if trust is None else _trust_problem(trust)
    need(why is None, "RECEIVER", f"the receiver's {why}")


def _payload(env):
    """The payload's bytes of an envelope whose shape holds, or Refused ENVELOPE."""
    need(isinstance(env, dict) and env.get("payloadType") == PAYLOAD_TYPE, "ENVELOPE", f"payloadType is not {PAYLOAD_TYPE}")
    payload = _b64(env.get("payload"), "ENVELOPE", "payload")
    need(isinstance(env.get("signatures"), list) and env["signatures"], "ENVELOPE", "the envelope has no signatures")
    return payload


def is_record(env):
    """Whether an envelope says it is of a `record-v1` statement: which of the two verifiers it is for, nothing more."""
    try:
        stmt = _json(str(_payload(env), "utf-8"))
        return isinstance(stmt, dict) and stmt.get("predicateType") == R.PREDICATE
    except (ValueError, RecursionError):
        return False


def acceptances(snap, trust):
    """(the ids of every acceptance in `snap` that `export` can write, sorted; the number of the others): an export
    needs a line signed by a key `trust` binds to its actor, and the target in the store. One acceptance it cannot
    write leaves the others to be written (antigravity's finding on 79b0f876a50d: one line under a rotated key, or an
    acceptance of a source's record, stopped `export --all` with nothing written)."""
    ok, other = [], 0
    for i, ls in sorted(snap.lines.items()):
        r = ls[0]["record"]
        if not (r["kind"] == "attest" and isinstance(r["body"], dict) and r["body"].get("verdict") == ACCEPT):
            continue
        if _signed(ls, i, trust) and S.hex64(r["body"].get("target")) and r["body"]["target"] in snap.lines:
            ok.append(i)
        else:
            other += 1
    return ok, other


def _b64(text, code, what):
    need(isinstance(text, str), code, f"{what} is not base64 text")
    try:
        return base64.b64decode(text.encode("ascii"), validate=True)
    except ValueError:                  # binascii.Error and UnicodeEncodeError are ValueErrors
        raise Refused(code, f"{what} is not base64") from None


def _signer(sigs, keys, message, counting=lambda key: True):
    """The key of `keys` under which the first of the envelope's signatures `sigs` that verifies `message` does, or None. Where that
    key is not `counting` (one a receiver ended), the first after it whose key is, else it: another's signature beside it stands."""
    first = None
    for s in sigs:
        try:
            raw = _b64(s.get("sig") if isinstance(s, dict) else None, "ENVELOPE", "a signature")
        except Refused:
            if first:                      # what stands after the signature that verified refuses nothing (acceptance-v1 section 5, step 2)
                continue
            raise
        hit = next((pub for pub in keys if K.verify(pub, raw.hex(), message)), None)
        if hit and counting(hit):
            return hit
        first = first or hit
    return first


def _statement(payload):
    """The in-toto Statement v1 of an acceptance that `payload` holds, refused unless it is one."""
    try:
        stmt = _json(payload.decode("utf-8"))
    except _Twice as e:
        raise Refused("STATEMENT", f"the payload names {e} twice: two parsers may read two statements") from None
    except (ValueError, RecursionError):
        raise Refused("STATEMENT", "the payload is not JSON in UTF-8 (RFC 8259)") from None
    need(C._depth(payload) <= DEPTH, "STATEMENT", f"the payload is nested more than {DEPTH} deep")
    need(isinstance(stmt, dict) and stmt.get("_type") == STATEMENT, "STATEMENT", f"_type is not {STATEMENT}")
    kind = stmt.get("predicateType")
    need(isinstance(kind, str) and kind in MEMBERS, "STATEMENT", f"predicateType is none of {list(MEMBERS)}")
    return stmt


def _derived(stmt):
    """The statement's predicate, refused unless every member and every subject derives from its two records."""
    p, kind = stmt.get("predicate"), stmt["predicateType"]
    members = set(MEMBERS[kind])
    need(isinstance(p, dict) and members <= set(p), "PREDICATE", f"the predicate has {sorted(members)}")
    need(kind != PREDICATE or set(p) == members, "PREDICATE", "the predicate of version 1 has no other member")      # later ones ignore it, as in-toto's parsing rules say
    stored, target = p["record"], p["targetRecord"]
    check_acceptance(stored, p["actorKey"], target)
    need(isinstance(p["repository"], str) and _same(p["repository"], p["repository"]), "PREDICATE", "repository is not a string with canonical bytes")
    expect = predicate(stored, p["actorKey"], target, p["repository"], kind)
    for m in sorted(members - {"record", "targetRecord", "repository"}):      # those three are what the others derive from
        need(_same(p[m], expect[m]), "PREDICATE", f"{m} is not what the record says")
    need(_same(stmt.get("subject"), subjects(p["target"], target, p["repository"])), "SUBJECT",
         "the subjects are not the target record and the commit it names")
    return p


def verify(env, signers=(), trust=None):
    """Verify one DSSE envelope of an acceptance's statement, `acceptance-v1` or the draft of version 2. `signers`: Ed25519 public keys (hex) whose signature
    of the envelope is accepted; `trust` (a receiver's `trust`): with no signers, any key it binds; and the actor's key
    must be one it binds to that actor. Returns what was verified; raises Refused with the step that failed."""
    _receiver_ok(trust)
    payload, sigs = _payload(env), env["signatures"]
    keys = dict.fromkeys(signers)
    if not keys and trust is not None:
        keys = {p: a for a, ps in sorted(trust["keys"].items()) for p in ps}
    need(keys, "SIGNATURE", "no key to verify the envelope with (--signer, or a receiver's trust)")
    signer = _signer(sigs, keys, pae(PAYLOAD_TYPE, payload))
    need(signer, "SIGNATURE", "no signature of the envelope verifies under the keys given")
    stmt = _statement(payload)
    p = _derived(stmt)
    actor, bound = p["actor"], None
    if trust is not None:
        bound = p["actorKey"] in trust.get("keys", {}).get(actor, [])
        need(bound, "UNBOUND", f"the receiver binds no such key to {actor!r}")
        signer = _signer(sigs, keys, pae(PAYLOAD_TYPE, payload), lambda k: E.counts(trust, k, p["acceptance"]))
        need(all(E.counts(trust, k, p["acceptance"]) for k in (p["actorKey"], signer)), "ENDED",
             "the receiver has ended a key this rests on, and the acceptance is not among the records of it that still count")
    return {"verdict": "VERIFIED", "acceptance": p["acceptance"], "actor": actor, "target": p["target"],
            "schema": p["schema"], "predicate_type": stmt["predicateType"], "subjects": [x["name"] for x in stmt["subject"]], "signer": K.key_id(signer),
            "signer_actor": keys.get(signer), "first_person": signer == p["actorKey"], "actor_key_bound": bound,
            "not_established": NOT_ESTABLISHED}


class _Twice(ValueError):
    pass


def _constant(word):
    raise ValueError(f"{word} is no JSON")          # NaN and Infinity: Python's reader takes them, no other need


def _integer(digits):
    """An integer as JSON writes it. Python refuses to read one of more than 4300 digits, and the member it stands in may
    be one a verifier ignores: past canon's 16 digits and a sign it is read as a float, which has no canonical bytes either."""
    return int(digits) if len(digits) <= 17 else float(digits)


def _json(text):
    """The JSON value of `text` as RFC 8259 has it, an object that names a member twice refused."""
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_constant, parse_int=_integer)


def _unique(pairs):
    """An object of the payload, refused when it names a member twice: Python's reader keeps the last, another reader
    may keep the first, and a verifier and a policy engine would then judge two different statements."""
    out = {}
    for k, v in pairs:
        if k in out:
            raise _Twice(json.dumps(k))
        out[k] = v
    return out


def _trust_problem(trust):
    """Why `trust` is none, or None: an actor's name with a lone surrogate is one no UTF-8 can hold."""
    return E.trust_problem(trust) or (None if _same(trust, trust) else "trust has no canonical bytes")


def _same(a, b):
    try:
        return C.canon(a) == C.canon(b)
    except (ValueError, RecursionError):
        return False


def _parser():
    ap = Args(prog="warrant intoto", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="op", required=True)
    e = sub.add_parser("export", help="DSSE envelopes of acceptances, one JSON line each")
    e.add_argument("ids", nargs="*")
    e.add_argument("--all", action="store_true", help="every signed acceptance in the store")
    e.add_argument("--key", required=True, help="the exporter's seed: a file outside the repository, or - for standard input")
    e.add_argument("--out", help="write the envelopes to FILE (inside the current directory) instead of standard output")
    e.add_argument("--draft-v2", action="store_true", help="in the draft of version 2 (docs/intoto/acceptance-v2.md), for a reader that asks for it")
    n = sub.add_parser("records", help="the DSSE envelopes the store's lines are, where the actor signed one: no key is needed")
    n.add_argument("ids", nargs="*")
    n.add_argument("--all", action="store_true", help="every line signed as a DSSE envelope")
    n.add_argument("--out", help="write the envelopes to FILE (inside the current directory) instead of standard output")
    v = sub.add_parser("verify", help="verify DSSE envelopes of acceptances (a file of JSON lines, or one JSON document)")
    v.add_argument("file")
    v.add_argument("--signer", action="append", default=[], help="an Ed25519 public key (hex) the envelope may be signed by")
    v.add_argument("--receiver", help="a receiver's v3.json: its trust binds the actors' keys (and the signers', with no --signer)")
    v.add_argument("--json", action="store_true")
    b = sub.add_parser("blob", help="a record's canonical bytes: the blob its subject digest names")
    b.add_argument("id")
    for p in (e, n, b):
        p.add_argument("--store", help="a .warrant directory (default: the repository's)")
    return ap


def _inside(path):
    """A file named on the command line, refused unless it lies inside the current directory, as `warrant`'s store,
    trust and profile files are (warrant.cli.here): a path given on someone's word never reaches a file elsewhere."""
    from .store import Refused as Outside, confined
    try:
        return Path(confined(path, os.getcwd()))
    except Outside as e:
        raise Refused("PATH", str(e)) from None


def _read_store(a):
    """(snapshot, trust, repository name, the repository's root) of --store, else of the repository's store."""
    from .repo import Repo
    from .sources import checkout_of
    from .store import Store
    dot = _inside(a.store) if a.store is not None else Repo().dot
    if a.store is not None:
        checkout_of(a.store)                          # a repository's own, reached through a link: refused by this name too
    store = Store(dot)                                # a store with a link in it is refused before its rules are read
    doc = _receiver((dot / "v3.json").read_bytes(), "v3.json")
    need(isinstance(doc.get("repository"), str) and _same(doc["repository"], doc["repository"]), "RECEIVER", "v3.json names no repository")
    return store.snapshot(), doc["trust"], doc["repository"], dot.parent


def _receiver(raw, what):
    """A receiver's document (v3.json) whose trust is well formed, or Refused RECEIVER: a trust that is null, or binds
    a string where a list of keys stands, would let a verifier skip or fake the actor's key binding (antigravity's
    finding on 79b0f876a50d)."""
    try:
        doc = _json(raw.decode("utf-8"))      # text: of bytes json guesses an encoding
    except (ValueError, RecursionError):
        raise Refused("RECEIVER", f"{what}: not JSON in UTF-8") from None
    need(C._depth(raw) <= DEPTH, "RECEIVER", f"{what}: nested more than {DEPTH} deep")
    need(isinstance(doc, dict), "RECEIVER", f"{what}: not a receiver's document")
    why = _trust_problem(doc.get("trust"))
    need(why is None, "RECEIVER", f"{what}: {why}")
    return doc


def _envelopes(raw):
    """The envelopes of a file: one JSON document, or one per line. Each item is an envelope or the Refused that stands
    for it: an object that names a member twice (two readers would verify two payloads), a value that is no object,
    or bytes that are no JSON are refused one by one, never a stop of the whole file (antigravity's finding on
    79b0f876a50d)."""
    text = raw.decode("utf-8")
    try:
        one = [_one(text)]
    except Refused as e:
        one = None if "\n" in text.strip(JSON_SPACE) else [e]
    return one if one is not None else [_safe(x) for x in text.split("\n") if x.strip(JSON_SPACE)]       # str.splitlines also cuts at U+2028


def _one(text):
    try:
        env = _json(text)
    except _Twice as e:
        raise Refused("ENVELOPE", f"the envelope names {e} twice: two readers may verify two payloads") from None
    except (ValueError, RecursionError):
        raise Refused("ENVELOPE", "not JSON") from None
    need(C._depth(text.encode()) <= DEPTH, "ENVELOPE", f"nested more than {DEPTH} deep")
    return env                          # an object or not: verify refuses one that is none


def _safe(text):
    try:
        return _one(text)
    except Refused as e:
        return e


# Said with every envelope that verifies, in these words: given an acceptance alone, each of six local models took it for more than it says;
# given nearly these words beside it, one did (experiments/export-read).
NOT_ESTABLISHED = ("whether it counts: whether the actor holds a role the reader asks for, whether enough others accepted, whether an objection stands, and whether "
                   "a later version replaced it are judged over the whole store (warrant status), not from this file")


def _line(r):
    if r["verdict"] != "VERIFIED":
        return f"REFUSED {r['code']} {r['why']}"
    if "record" in r:
        return (f"VERIFIED {r['record'][:12]} {r['actor']} signed {'a' if r['kind'] in ('schema', 'challenge') else 'an'} {r['kind']}"
                f"{' of ' + r['schema'] if r['schema'] else ''}{'' if r['actor_key_bound'] is None else ', actor key bound'}")
    return (f"VERIFIED {r['acceptance'][:12]} {r['actor']} accepts {r['target'][:12]} ({r['schema']})"
            f" signed by {r['signer'][:12]}{' (the actor)' if r['first_person'] else ''}"
            f"{'' if r['actor_key_bound'] is None else ', actor key bound'}")


def _verify_cmd(a):
    trust = _receiver(_inside(a.receiver).read_bytes(), a.receiver)["trust"] if a.receiver is not None else None
    try:
        envs = _envelopes(_inside(a.file).read_bytes())
    except UnicodeDecodeError:          # not ValueError: Refused is one, and a PATH refused is no envelope
        raise Refused("ENVELOPE", f"{a.file}: not UTF-8") from None
    results = []
    for env in envs:
        try:
            if isinstance(env, Refused):
                raise env
            results.append((verify_record if is_record(env) else verify)(env, a.signer, trust))
        except Refused as e:
            results.append({"verdict": "REFUSED", "code": e.code, "why": str(e)})
    for r in results:
        print(json.dumps(r, sort_keys=True) if a.json else PL.line(_line(r)))
    if not a.json and any(r["verdict"] == "VERIFIED" for r in results):
        print(f"NOT ESTABLISHED {NOT_ESTABLISHED}")
    return 0 if results and all(r["verdict"] == "VERIFIED" for r in results) else 1


def _blob_cmd(a, snap):
    need(S.hex64(a.id) and a.id in snap.lines, "RECORD", f"{a.id}: no such record in the store")
    out = getattr(sys.stdout, "buffer", None)          # bytes as they are hashed, whatever stdout's encoding
    data = C.canon(snap.lines[a.id][0]["record"])
    if out is not None:
        out.write(data)
    else:
        sys.stdout.write(data.decode("utf-8"))
    return 0


def _export_cmd(a, snap, trust, repository, root):
    from .repo import Failed, load_key
    ids, skipped = acceptances(snap, trust) if a.all else (a.ids, 0)
    if skipped:                         # said before a refusal too: then nothing could be written, and this is why
        print(f"SKIPPED {skipped} acceptance(s) with no line signed by a key the receiver binds, or no target in the store",
              file=sys.stderr)
    need(ids, "RECORD", "the store has no acceptance to export" if a.all else "name acceptances, or --all")
    try:
        key = load_key(a.key, root)
    except Failed as e:
        raise Refused(e.code, str(e)) from None
    return _write(a, export(snap, ids, key, trust, repository, PREDICATE2 if a.draft_v2 else PREDICATE))


def _records_cmd(a, snap):
    need(a.all or a.ids, "RECORD", "name records, or --all")
    envs, other = natives(snap, None if a.all else a.ids)
    if other:
        print(f"SKIPPED {other} record(s) not signed as a DSSE envelope: `export` writes an acceptance among them", file=sys.stderr)
    need(envs, "ACTOR_SIG", "no line is signed as a DSSE envelope")
    return _write(a, envs)


def _write(a, envs):
    text = "".join(C.canon(env).decode() + "\n" for env in envs)
    if a.out is not None:                # an option given as "" names no file: refused, not taken for one left out
        _inside(a.out).write_text(text)
    else:
        sys.stdout.write(text)
    return 0


def main(argv=None):
    a = _parser().parse_args(argv)
    try:
        if a.op == "verify":
            return _verify_cmd(a)
        snap, trust, repository, root = _read_store(a)
        if a.op != "export":
            return _blob_cmd(a, snap) if a.op == "blob" else _records_cmd(a, snap)
        return _export_cmd(a, snap, trust, repository, root)
    except Refused as e:
        print(f"REFUSED {e.code} {PL.line(e)}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError) as e:
        print(f"REFUSED IO {PL.line(e)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
