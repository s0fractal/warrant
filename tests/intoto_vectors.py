#!/usr/bin/env python3
"""Conformance vectors of Warrant's in-toto predicate `acceptance-v1` (docs/INTOTO.md), built from fixed seeds.

    python3 tests/intoto_vectors.py           # write docs/intoto/vectors/acceptance-v1.json
    python3 tests/intoto_vectors.py --check   # exit 1 unless the file there is what this build gives

Every byte is a function of the seeds below: RFC 8785 makes the statement's bytes, Ed25519 is deterministic. An
implementation of another language reproduces `envelope` from `actor_line` and `target_record` and the exporter's
seed, and refuses each case of `refused` with its code. tests/tools_test.py (section intoto_cases) holds this file
equal to the build and runs every case."""
import base64
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from warrant import intoto as I  # noqa: E402
from warrant import jcs as C  # noqa: E402
from warrant import keys as K  # noqa: E402
from warrant import records as R  # noqa: E402
from warrant import shapes as S  # noqa: E402

OUT = ROOT / "docs" / "intoto" / "vectors" / "acceptance-v1.json"
NATIVE = OUT.with_name("record-v1.json")
DRAFT = OUT.with_name("acceptance-v2-draft.json")
SHAPE = ROOT / "docs" / "intoto" / "acceptance-v1.schema.json"
SHAPE2 = SHAPE.with_name("acceptance-v2.schema.json")
TABLE = ROOT / "docs" / "intoto" / "unicode-14.0.0-assigned.txt"
REPO = "s0fractal/warrant"
ACTOR = K.Key.from_seed_hex("a1" * 32)        # the acceptance's actor, "codex" in these vectors
EXPORTER = K.Key.from_seed_hex("e1" * 32)     # a store's exporter that is not the actor
OTHER = K.Key.from_seed_hex("0f" * 32)        # a key nobody binds
COMMIT, TREE = "4c316d7a915b1447bb8d27466dcbb354f1ae9e08", "67e43e45d8d59a96d0582de26eba6e856d7926de"
GUARD = R.guard(1, ["pr/acceptor"], {"verdict": "accept"})


def head():
    return R.record("entity", "claude", 1794615501, {"answers": [], "commit": COMMIT, "state": "head", "tree": TREE},
                    "pr-head@1", guard=GUARD)


def stored(target, actor="codex", verdict="accept", key=ACTOR, at=1794616654):
    r = R.record("attest", actor, at, {"target": R.rid(target), "verdict": verdict}, refs=[R.rid(target)])
    i, line = R.line(r, key)
    return json.loads(line)


def resigned(stmt, key=EXPORTER):
    return I.envelope(stmt, key)


def off_by_torsion(message, seed="e1" * 32):
    """A signature of `message` under the exporter's key whose R is off by a point of order 8: the equation of RFC 8032 with the
    cofactor holds for it, the one without does not (tools/verify_single.py has the same curve, for verification)."""
    p, d = 2 ** 255 - 19, -121665 * pow(121666, -1, 2 ** 255 - 19) % (2 ** 255 - 19)

    def add(a, b):
        t = d * a[0] * b[0] * a[1] * b[1]
        return (a[0] * b[1] + b[0] * a[1]) * pow(1 + t, -1, p) % p, (a[1] * b[1] + a[0] * b[0]) * pow(1 - t, -1, p) % p

    def times(n, a):
        out = (0, 1)
        for bit in bin(n)[2:]:
            out = add(out, out)
            out = add(out, a) if bit == "1" else out
        return out

    def point(y):                          # the point with this y whose x is even
        xx = (y * y - 1) * pow(d * y * y + 1, -1, p) % p
        x = pow(xx, (p + 3) // 8, p)
        x = x if (x * x - xx) % p == 0 else x * pow(2, (p - 1) // 4, p) % p
        return (x if x % 2 == 0 else p - x), y

    def h(*parts):
        return int.from_bytes(hashlib.sha512(b"".join(parts)).digest(), "little")
    base, eighth = point(4 * pow(5, -1, p) % p), point(int.from_bytes(bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"), "little"))
    assert times(8, eighth) == (0, 1) != times(4, eighth)
    a = int.from_bytes(hashlib.sha512(bytes.fromhex(seed)).digest()[:32], "little") & (2 ** 254 - 8) | 2 ** 254
    r = h(b"off by torsion", message) % ORDER
    x, y = add(times(r, base), eighth)
    first = (y | (x & 1) << 255).to_bytes(32, "little")
    return first + ((r + h(first, bytes.fromhex(EXPORTER.public), message) * a) % ORDER).to_bytes(32, "little")


def nest(n, x=1):
    """`x` in n arrays inside one another."""
    for _ in range(n):
        x = [x]
    return x


H1, H2 = "1" * 64, "2" * 64
ZERO = "01" + "00" * 31                       # the neutral point, a weak key: S = 0 and R = this point satisfy the equation for any message
FREE = ZERO + "00" * 32                       # that signature
ORDER = 2 ** 252 + 27742317777372353535851937790883648493


def b64(data):
    return base64.b64encode(data).decode()


def signed(record, key=ACTOR):
    """A stored line of any record, well formed or not."""
    i = C.digest(C.canon(record))
    return {"record": record, "sig": {"key": key.id, "ed25519": key.sign(R.SIG_DOMAIN + bytes.fromhex(i))}}


def acceptance(target, **change):
    """The acceptance of any target, as a stored line; `change`: members of the record that are not as they should be."""
    i = C.digest(C.canon(target))
    return signed(dict(R.record("attest", "codex", 1794616654, {"target": H1, "verdict": "accept"}, refs=[H1]),
                       **dict({"body": {"target": i, "verdict": "accept"}, "refs": [i]}, **change)))


def whole(target, line=None, **predicate):
    """The statement that follows section 3 to the letter for a target and an acceptance that need not be well formed: what is
    wrong with one of them is then the only thing wrong. Written apart from warrant/intoto.py, which refuses to build it."""
    line = line or acceptance(target)
    r, t = line["record"], target if isinstance(target, dict) else {}
    i, body = C.digest(C.canon(target)), t.get("body") if isinstance(t.get("body"), dict) else {}
    first = t.get("kind") == "entity" and t.get("lineage") is None
    subject = [{"name": "warrant:record:" + i, "digest": {"sha256": i}}]
    if t.get("kind") == "entity" and str(body.get("commit"))[:4] == COMMIT[:4] and len(body["commit"]) == 40 and "g" not in body["commit"]:
        subject = [{"name": f"git:{REPO}@{body['commit']}", "digest": {"gitCommit": body["commit"], "gitTree": body["tree"]}}] + subject
    return {"_type": I.STATEMENT, "predicateType": I.PREDICATE, "subject": subject, "predicate": dict({
        "record": line, "targetRecord": target, "actorKey": ACTOR.public, "repository": REPO, "warrant": "3", "verdict": "accept",
        "acceptance": C.digest(C.canon(r)), "actor": r["actor"], "at": r["at"], "target": i, "schema": t.get("schema"),
        "lineage": i if first else t.get("lineage")}, **predicate)}


def well_formed():
    """[(case, target record)] of section 4: at the edge of what is well formed, and [(case, target record)] just past it."""
    base = head()
    g = {"quorum": 1, "roles": ["a", "b"], "match": {}, "requires": [H1, H2]}
    said = R.record("attest", "codex", 1, {"target": H1}, refs=[H1])

    def b(**kw):
        return dict(base, **kw)
    fits = 16384 - len(C.canon({"x": ""}))
    good = [
        ("the time is 0", b(at=0)),
        ("an actor of 200 code points, outside the basic plane", b(actor="\U0001f600" * 200)),
        ("an actor with a space inside", b(actor="a b")),
        ("a body of 16384 bytes", b(body={"x": "a" * fits})),
        ("a number 256 levels below the record", b(body={"x": nest(254)})),
        ("an empty array 255 levels below the record: the 256th array or object", b(body={"x": nest(253, [])})),
        ("a schema of 100 code points", b(schema="é" * 100)),
        ("a guard that asks nothing", b(guard={"quorum": 0, "roles": [], "match": {}, "requires": []})),
        ("a guard of two roles and two records, two refs", b(guard=g, refs=[H1, H2], prev=H1)),
        ("a commit of 64 digits is no hex40: one subject", b(body={"commit": COMMIT + "0" * 24, "tree": TREE})),
        ("a commit of 40 characters that are not all hex digits: one subject", b(body={"commit": COMMIT[:-1] + "g", "tree": TREE})),
        ("a commit that is a list: one subject", b(body={"commit": [COMMIT], "tree": TREE})),
        ("an actor with a code point of private use", b(actor="a\ue000b")),
        ("an actor with a line separator and a paragraph separator inside", b(actor="a\u2028\u2029b")),
        ("a schema record", b(kind="schema", schema=None)),
        ("an attest with no schema", said),
        ("a challenge with a schema and two refs", dict(said, kind="challenge", schema="finding@1", refs=[H1, H2])),
    ]
    bad = [
        ("a list", [1]), ("null", None), ("a member short", {k: v for k, v in base.items() if k != "prev"}), ("a member more", b(note=None)),
        ("another version", b(warrant="2")), ("its version a number", b(warrant=3)), ("a kind there is none of", b(kind="note")),
        ("a kind that is a list", b(kind=["entity"])),
        ("no actor's name", b(actor="")), ("an actor of 201 code points", b(actor="a" * 201)), ("an actor that is a list", b(actor=["a"])),
        ("an actor not in NFC", b(actor="e\u0301")), ("a control character in the actor", b(actor="a\u0007b")),
        ("a space before the actor", b(actor=" a")), ("a no-break space after the actor", b(actor="a\u00a0")),
        ("a line separator after the actor", b(actor="a\u2028")),
        ("an actor of a code point no Unicode version assigns", b(actor="a\u0378")),
        ("an actor of a code point assigned after Unicode 14.0.0", b(actor="a\U0001fa75")),
        ("an actor with a noncharacter", b(actor="a\ufdd0b")),
        ("a time before 0", b(at=-1)), ("true for a time", b(at=True)), ("a string for a time", b(at="1")), ("no time", b(at=None)),
        ("a prev of 63 digits", b(prev="1" * 63)), ("a prev in upper case", b(prev="A" * 64)), ("a prev with a newline after it", b(prev=H1 + "\n")),
        ("a lineage that is no id", b(lineage="root")), ("an empty string for a lineage", b(lineage="")),
        ("refs out of order", b(refs=[H2, H1])), ("a ref twice", b(refs=[H1, H1])), ("a ref that is no id", b(refs=["x"])), ("null for refs", b(refs=None)),
        ("an object for refs", b(refs={})),
        ("a body that is a list", b(body=[])), ("a body of 16385 bytes", b(body={"x": "a" * (fits + 1)})),
        ("a body of 16385 bytes in 8197 code points", b(body={"x": "é" * (fits // 2) + "a" * (fits % 2 + 1)})),
        ("a guard that is empty", b(guard={})), ("a guard that is a list", b(guard=[])), ("a guard with a member more", b(guard=dict(g, x=1))),
        ("a guard's quorum below 0", b(guard=dict(g, quorum=-1))), ("true for a guard's quorum", b(guard=dict(g, quorum=True))),
        ("a guard's roles out of order", b(guard=dict(g, roles=["b", "a"]))), ("a guard's role twice", b(guard=dict(g, roles=["a", "a"]))),
        ("a guard's role that is no name", b(guard=dict(g, roles=[""]))), ("a string for a guard's roles", b(guard=dict(g, roles="a"))),
        ("a guard's match that is a list", b(guard=dict(g, match=[]))),
        ("a guard's requires out of order", b(guard=dict(g, requires=[H2, H1]))), ("a guard that requires no id", b(guard=dict(g, requires=["x"]))),
        ("no schema's name", b(schema="")), ("a schema of 101 code points", b(schema="a" * 101)), ("a number for a schema", b(schema=1)),
        ("an entity with no schema", b(schema=None)), ("a schema record that names a schema", b(kind="schema")),
        ("an attest with no target", dict(said, body={})), ("an attest whose target is no id", dict(said, body={"target": "x"}, refs=[])),
        ("an attest whose target is not among its refs", dict(said, refs=[H2])), ("an attest with a lineage", dict(said, lineage=H1)),
        ("an attest with a guard", dict(said, guard=g)), ("a challenge whose target is not among its refs", dict(said, kind="challenge", refs=[])),
        ("a challenge with a lineage", dict(said, kind="challenge", lineage=H1)), ("a challenge with a guard", dict(said, kind="challenge", guard=g)),
    ]
    return good, bad


def build():
    target = head()
    line = stored(target)
    stmt = I.statement(line, ACTOR.public, target, REPO)
    env = I.envelope(stmt, EXPORTER)
    first = I.envelope(stmt, ACTOR)
    trust = {"warrant": "trust/3", "keys": {"codex": [ACTOR.public], "exporter": [EXPORTER.public]}}

    def edited(**predicate):
        s = json.loads(json.dumps(stmt))
        s["predicate"].update(predicate)
        return s
    other_target = R.record("entity", "claude", 1794615502, {"answers": [], "commit": "1" * 40, "state": "head", "tree": TREE},
                            "pr-head@1", guard=GUARD)
    decline = stored(target, verdict="decline")
    migrated = dict(line, sig=None)
    bad_sig = OTHER.sign(R.SIG_DOMAIN + bytes.fromhex(R.rid(line["record"])))
    swapped = json.loads(json.dumps(stmt))
    swapped["subject"][0]["digest"]["sha256"] = R.rid(other_target)
    typed = dict(stmt, predicateType="https://in-toto.io/attestation/release/v0.1")
    payload = json.loads(base64.b64decode(env["payload"]))
    payload["predicate"]["actor"] = "antigravity"
    tampered = dict(env, payload=base64.b64encode(C.canon(payload)).decode())
    canon = C.canon(stmt)
    twice = b'{"predicateType":"https://in-toto.io/attestation/release/v0.1",' + canon[1:]

    def raw(payload):                      # a payload of any bytes, signed by the exporter as it stands
        return {"payloadType": I.PAYLOAD_TYPE, "payload": base64.b64encode(payload).decode(),
                "signatures": [{"keyid": EXPORTER.id, "sig": base64.b64encode(bytes.fromhex(EXPORTER.sign(I.pae(I.PAYLOAD_TYPE, payload)))).decode()}]}

    def spelled(old, new):                 # the statement with one spelling changed: what RFC 8785 would never write
        if canon.count(old) != 1:
            raise SystemExit(f"{old} is there {canon.count(old)} times")
        return raw(canon.replace(old, new))
    doubled = raw(twice)
    at, made = b'"at":%d,"body":{"target"' % line["record"]["at"], b'"at":%d,"body":{"answers"' % target["at"]
    refused = [
        ("signed by a key not given", env, [OTHER.public], None, "SIGNATURE"),
        ("payload changed after signing", tampered, [EXPORTER.public], None, "SIGNATURE"),
        ("another predicate type", resigned(typed), [EXPORTER.public], None, "STATEMENT"),
        ("a member named twice in the payload (a second predicateType a first-wins reader would not see)", doubled,
         [EXPORTER.public], None, "STATEMENT"),
        ("the predicate names another actor than its record", resigned(edited(actor="antigravity")), [EXPORTER.public], None, "PREDICATE"),
        ("the predicate's time is not its record's", resigned(edited(at=1)), [EXPORTER.public], None, "PREDICATE"),
        ("actorKey is not the key that signed the record", resigned(edited(actorKey=OTHER.public)), [EXPORTER.public], None, "ACTOR_SIG"),
        ("the record's signature changed, its key id kept", resigned(edited(record=dict(line, sig=dict(line["sig"], ed25519=bad_sig)))),
         [EXPORTER.public], None, "ACTOR_SIG"),
        ("a record with no signature (migrated)", resigned(edited(record=migrated)), [EXPORTER.public], None, "ACTOR_SIG"),
        ("an attest of verdict decline", resigned(edited(record=decline, acceptance=R.rid(decline["record"]))),
         [EXPORTER.public], None, "RECORD"),
        ("a target record that is not the acceptance's target", resigned(edited(targetRecord=other_target)), [EXPORTER.public], None, "TARGET"),
        ("a subject digest that is not the target record's", resigned(swapped), [EXPORTER.public], None, "SUBJECT"),
        ("a receiver that binds another key to the actor", env, [EXPORTER.public],
         {"warrant": "trust/3", "keys": {"codex": [OTHER.public]}}, "UNBOUND"),
        ("a trust that binds a string where a list of keys stands", env, [EXPORTER.public], {"warrant": "trust/3", "keys": {"codex": ACTOR.public}}, "RECEIVER"),
        ("a trust with no keys member", env, [EXPORTER.public], {"warrant": "trust/3"}, "RECEIVER"),
        ("a trust that is not well formed, and an envelope that is none: the trust first", dict(env, signatures=[]), [EXPORTER.public], {"keys": None}, "RECEIVER"),
        ("no signature at all", dict(env, signatures=[]), [EXPORTER.public], None, "ENVELOPE"),
        ("the payload in UTF-16", raw(canon.decode().encode("utf-16")), [EXPORTER.public], None, "STATEMENT"),
        ("the payload after a byte order mark", raw(b"\xef\xbb\xbf" + canon), [EXPORTER.public], None, "STATEMENT"),
        ("NaN in a member no reader needs", raw(b'{"a":NaN,' + canon[1:]), [EXPORTER.public], None, "STATEMENT"),
        ("a predicate with a member more", resigned(edited(note="x")), [EXPORTER.public], None, "PREDICATE"),
        ("the acceptance's time with a fraction", spelled(at, at.replace(b',"body', b'.0,"body')), [EXPORTER.public], None, "RECORD"),
        ("the acceptance's time past 2^53-1", spelled(at, b'"at":9007199254740992,"body":{"target"'), [EXPORTER.public], None, "RECORD"),
        ("a lone surrogate in the acceptance's body", spelled(b'"verdict":"accept"},"guard":null', b'"verdict":"accept","x":"\\ud800"},"guard":null'), [EXPORTER.public], None, "RECORD"),
        ("a lone surrogate in the target's body", spelled(b'"state":"head"', b'"state":"\\ud800"'), [EXPORTER.public], None, "TARGET"),
        ("the target's time with an exponent", spelled(made, b'"at":1e3,"body":{"answers"'), [EXPORTER.public], None, "TARGET"),
        ("true where the time is 1", resigned(whole(target, acceptance(target, at=1), at=True)), [EXPORTER.public], None, "PREDICATE"),
        ("a third subject", resigned(dict(stmt, subject=stmt["subject"] + [{"name": "x", "digest": {"sha256": "0" * 64}}])), [EXPORTER.public], None, "SUBJECT"),
        ("the subjects in another order", resigned(dict(stmt, subject=stmt["subject"][::-1])), [EXPORTER.public], None, "SUBJECT"),
    ]
    far = R.record("entity", "Зоря", 1794615503, {"\uffff": 1, "\U0001f600": "\u2028/é\u0007", "a": -1}, "note@1")      # no commit: one subject
    foreign = I.statement(stored(far, actor="Ґава é"), ACTOR.public, far, REPO)
    later = R.record("entity", "claude", 1794615504, {"commit": COMMIT, "state": "head", "tree": "no tree"}, "pr-head@1", lineage=R.rid(target))
    said = stored(target)["record"]                     # an acceptance of an acceptance: a target that is no entity, though its body names a commit
    said = R.record("attest", "codex", said["at"], dict(said["body"], commit=COMMIT), refs=said["refs"])
    verified = [
        ("spaces between the members: the payload need not be canonical", raw(json.dumps(stmt, indent=2).encode())),
        ("a statement member this type does not know", raw(b'{"x":[1.5],' + canon[1:])),
        ("a member this type does not know, 512 deep, the statement itself the first", raw(b'{"x":' + b"[" * 511 + b"]" * 511 + b"," + canon[1:])),
        ("a keyid that names no key", dict(env, signatures=[dict(env["signatures"][0], keyid="x")])),
        ("a signature that does not verify before the one that does", dict(env, signatures=[{"keyid": "x", "sig": "AAAA"}] + env["signatures"])),
        ("names and a body outside ASCII: escapes as RFC 8785 writes them, members in the order of UTF-16 code units; a target with no commit has one subject",
         resigned(foreign)),
        ("the target is a later version: its lineage is the version it names; its tree is no hex40, so the commit's digest has none",
         resigned(I.statement(stored(later), ACTOR.public, later, REPO))),
        ("the target is no entity: no lineage, no schema, and no commit subject though its body names one", resigned(I.statement(stored(said), ACTOR.public, said, REPO))),
    ]
    tid, by = R.rid(target), [EXPORTER.public]
    good, bad = well_formed()
    verified += [("no signer given: every key of the trust is one", env)]
    sig64 = env["signatures"][0]["sig"]
    last = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    many = b"9" * 5000
    zero = C.canon(whole(dict(target, at=0)))
    if not (sig64.endswith("==") and zero.count(b'"at":0,') == 1):
        raise SystemExit("the signature's padding or the target's time is not where these cases need it")
    verified += [
        ("an integer of 5000 digits in a member this type does not know", raw(b'{"x":' + many + b"," + canon[1:])),
        ("a number past every double in a member this type does not know", raw(b'{"x":1e400,' + canon[1:])),
        ("a lone surrogate in a member this type does not know", raw(b'{"x":"\\ud800",' + canon[1:])),
        ("the target's time written -0", raw(zero.replace(b'"at":0,', b'"at":-0,'))),
        ("a sig whose last character holds bits past the data", dict(env, signatures=[dict(env["signatures"][0], sig=sig64[:-3] + last[last.index(sig64[-3]) + 1] + "==")])),
        ("an entry that is no signature, after the one that verifies", dict(env, signatures=env["signatures"] + [7])),
        ("a signer that is no key beside the one that signed", env),
    ]
    verified += [(f"an acceptance with {what} below it", resigned(whole(target, acceptance(target, body={"target": tid, "verdict": "accept", "x": nest(n, x)}))))
                 for what, n, x in (("a number 256 levels", 254, 1), ("an empty array 255 levels, the 256th array or object,", 253, []))]
    verified += [("a target at the edge of section 4: " + why, resigned(whole(t))) for why, t in good]
    refused += [("a target that is not well formed: " + why, resigned(whole(t)), by, None, "TARGET") for why, t in bad]
    refused += [("an acceptance that is not well formed: " + why, resigned(whole(target, acceptance(target, **kw))), by, None, "RECORD") for why, kw in [
        ("a member more", {"note": None}), ("another version", {"warrant": "2"}), ("a space after the actor", {"actor": "codex "}), ("a time before 0", {"at": -1}),
        ("a target not among its refs", {"refs": []}), ("a lineage", {"lineage": tid}), ("a guard", {"guard": GUARD}), ("a prev that is no id", {"prev": "x"}),
        ("a body past 16384 bytes", {"body": {"target": tid, "verdict": "accept", "x": "a" * 16384}})]]
    no_attest = acceptance(target, kind="entity", schema="claim@1")
    sig = line["sig"]
    weak_env = {"payloadType": I.PAYLOAD_TYPE, "payload": env["payload"], "signatures": [{"keyid": K.key_id(ZERO), "sig": b64(bytes.fromhex(FREE))}]}
    s = base64.b64decode(env["signatures"][0]["sig"])
    past = s[:32] + (int.from_bytes(s[32:], "little") + ORDER).to_bytes(32, "little")
    other_type = "application/json"
    typed_env = {"payloadType": other_type, "payload": env["payload"],
                 "signatures": [{"keyid": EXPORTER.id, "sig": b64(bytes.fromhex(EXPORTER.sign(I.pae(other_type, base64.b64decode(env["payload"])))))}]}

    def deep(x, n=255):                    # a target one level past what has canonical bytes; every id is the one its RFC 8785 text would have
        t = C.canon(dict(target, body={"x": "@"})).replace(b'"@"', b"[" * n + x + b"]" * n)
        i = C.digest(t)
        fit = dict(target, body={"x": "@"})
        st = whole(fit, acceptance(fit, body={"target": i, "verdict": "accept"}, refs=[i]))
        st["predicate"]["target"] = st["predicate"]["lineage"] = i
        st["subject"] = [{"name": "warrant:record:" + i, "digest": {"sha256": i}}]
        return raw(C.canon(st).replace(C.canon(fit), t))

    def shaped(value):                     # a statement whose record member is any value
        return resigned(edited(record=value))
    refused += [
        ("an integer of 5000 digits as the acceptance's time", spelled(at, b'"at":' + many + b',"body":{"target"'), by, None, "RECORD"),
        ("an integer of 18 digits as the target's time", spelled(made, b'"at":100000000000000000,"body":{"answers"'), by, None, "TARGET"),
        ("an entry that is no signature, before the right one", dict(env, signatures=[7] + env["signatures"]), by, None, "ENVELOPE"),
        ("no signer, and an entry that is no signature: nothing is tried", dict(env, signatures=[7]), [], None, "SIGNATURE"),
        ("a signature that holds under the equation with the cofactor alone",
         dict(env, signatures=[{"keyid": EXPORTER.id, "sig": b64(off_by_torsion(I.pae(I.PAYLOAD_TYPE, base64.b64decode(env["payload"]))))}]), by, None, "SIGNATURE"),
        ("an envelope that is a list", [env], by, None, "ENVELOPE"),
        ("another payload type, signed as it stands", typed_env, by, None, "ENVELOPE"),
        ("no payload", {k: x for k, x in env.items() if k != "payload"}, by, None, "ENVELOPE"),
        ("a newline in the payload's BASE64", dict(env, payload=env["payload"][:76] + "\n" + env["payload"][76:]), by, None, "ENVELOPE"),
        ("the payload in the URL alphabet", dict(env, payload="-_-_"), by, None, "ENVELOPE"),
        ("the payload's padding left off", dict(env, payload="AA"), by, None, "ENVELOPE"),
        ("the signatures an object", dict(env, signatures={"0": env["signatures"][0]}), by, None, "ENVELOPE"),
        ("a signature with no sig, before the right one", dict(env, signatures=[{"keyid": "x"}] + env["signatures"]), by, None, "ENVELOPE"),
        ("a sig that is no BASE64, before the right one", dict(env, signatures=[{"sig": "!"}] + env["signatures"]), by, None, "ENVELOPE"),
        ("no signer and no trust", env, [], None, "SIGNATURE"),
        ("no signer, and a trust that binds no key", env, [], {"warrant": "trust/3", "keys": {}}, "SIGNATURE"),
        ("a weak key given as the signer, and the signature every message has under it", weak_env, [ZERO], None, "SIGNATURE"),
        ("a signature whose S is not below the group's order", dict(env, signatures=[{"keyid": EXPORTER.id, "sig": b64(past)}]), by, None, "SIGNATURE"),
        ("a signature of 63 bytes", dict(env, signatures=[{"keyid": EXPORTER.id, "sig": b64(s[:63])}]), by, None, "SIGNATURE"),
        ("a payload that is a list", raw(b"[" + canon + b"]"), by, None, "STATEMENT"),
        ("a member no reader needs, 513 deep", raw(b'{"x":' + b"[" * 512 + b"]" * 512 + b"," + canon[1:]), by, None, "STATEMENT"),
        ("a member no reader needs, 20001 deep", raw(b'{"x":' + b"[" * 20000 + b"]" * 20000 + b"," + canon[1:]), by, None, "STATEMENT"),
*[(f"a body whose {what} stands 257 levels below the record", deep(x), by, None, "TARGET") for what, x in (("number", b"1"), ("empty array", b"[]"))],
        ("a body whose empty array stands 256 levels below the record: the 257th array or object", deep(b"[]", 254), by, None, "TARGET"),
        ("a payload that is no JSON", raw(b"x"), by, None, "STATEMENT"),
        ("another statement type", resigned(dict(stmt, _type="https://in-toto.io/Statement/v0.1")), by, None, "STATEMENT"),
        ("a member named twice deep in a record", spelled(b'"verdict":"accept"},"guard":null', b'"verdict":"decline","verdict":"accept"},"guard":null'), by, None, "STATEMENT"),
        ("a predicate that is null", resigned(dict(stmt, predicate=None)), by, None, "PREDICATE"),
        ("a predicate with a member short", resigned(dict(stmt, predicate={k: x for k, x in stmt["predicate"].items() if k != "lineage"})), by, None, "PREDICATE"),
        ("a record that is a list", shaped([line]), by, None, "RECORD"),
        ("a record with no sig member", shaped({"record": line["record"]}), by, None, "RECORD"),
        ("a member beside record and sig", shaped(dict(line, note=1)), by, None, "RECORD"),
        ("a record of another kind that says accept", resigned(whole(target, no_attest)), by, None, "RECORD"),
        ("a member more in the record's signature", shaped(dict(line, sig=dict(sig, at=1))), by, None, "ACTOR_SIG"),
        ("the key id of another key in the record's signature", shaped(dict(line, sig=dict(sig, key=OTHER.id))), by, None, "ACTOR_SIG"),
        ("the record's signature in upper case", shaped(dict(line, sig=dict(sig, ed25519=sig["ed25519"].upper()))), by, None, "ACTOR_SIG"),
        ("a weak key as actorKey, and the signature every record has under it",
         resigned(edited(actorKey=ZERO, record=dict(line, sig={"key": K.key_id(ZERO), "ed25519": FREE}))), by, None, "ACTOR_SIG"),
        ("an actorKey that is null", resigned(edited(actorKey=None)), by, None, "ACTOR_SIG"),
        ("a repository that is a number, and no commit subject to show it", resigned(whole(good[3][1], repository=1)), by, None, "PREDICATE"),
        ("a lone surrogate in repository, a target with a commit", spelled(b'"repository":"' + REPO.encode(), b'"repository":"\\ud800'), by, None, "PREDICATE"),
        ("a lone surrogate in repository, a target with no commit", raw(C.canon(whole(good[3][1])).replace(b'"repository":"' + REPO.encode(), b'"repository":"\\ud800')),
         by, None, "PREDICATE"),
        ("the statement's warrant a number", resigned(edited(warrant=3)), by, None, "PREDICATE"),
        ("the predicate says decline of a record that says accept", resigned(edited(verdict="decline")), by, None, "PREDICATE"),
        ("another id for the acceptance", resigned(edited(acceptance=H1)), by, None, "PREDICATE"),
        ("another id for the target", resigned(edited(target=H1)), by, None, "PREDICATE"),
        ("another schema than the target's", resigned(edited(schema="claim@1")), by, None, "PREDICATE"),
        ("no subject", resigned({k: x for k, x in stmt.items() if k != "subject"}), by, None, "SUBJECT"),
        ("a member more in a digest", resigned(dict(stmt, subject=[dict(x, digest=dict(x["digest"], sha1="0" * 40)) for x in stmt["subject"]])), by, None, "SUBJECT"),
        ("another version of trust", env, by, dict(trust, warrant="trust/2"), "RECEIVER"),
        ("a trust with a member more", env, by, dict(trust, note=1), "RECEIVER"),
        ("a trust whose keys are a list", env, by, {"warrant": "trust/3", "keys": []}, "RECEIVER"),
        ("a trust that is a list", env, by, [], "RECEIVER"),
        ("a trust that binds an actor's keys out of order", env, by, {"warrant": "trust/3", "keys": {"codex": sorted([ACTOR.public, OTHER.public], reverse=True)}}, "RECEIVER"),
        ("a trust that names an actor with a space after the name", env, by, {"warrant": "trust/3", "keys": {"codex": [ACTOR.public], "x ": []}}, "RECEIVER"),
        ("a trust that does not name the actor", env, by, {"warrant": "trust/3", "keys": {"exporter": [EXPORTER.public]}}, "UNBOUND"),
    ]
    wrong_root = I.statement(stored(later), ACTOR.public, later, REPO)
    wrong_root["predicate"]["lineage"] = R.rid(later)
    refused.append(("a later version said to be its own lineage's root", resigned(wrong_root), [EXPORTER.public], None, "PREDICATE"))
    return {
        "warrant": "intoto-vectors/1",
        "predicateType": I.PREDICATE,
        "statementType": I.STATEMENT,
        "payloadType": I.PAYLOAD_TYPE,
        "keys": {"actor": ACTOR.public, "exporter": EXPORTER.public, "other": OTHER.public},
        "repository": REPO,
        "target_record": target,
        "actor_line": line,
        "statement": stmt,
        "envelope": env,
        "first_person": first,
        "receiver_trust": trust,
        "verified": [{"case": why, "envelope": e, "signers": [] if "no signer" in why else ["x", EXPORTER.public] if "no key" in why and "beside" in why else [EXPORTER.public], "trust": None if "ASCII" in why else trust} for why, e in verified],
        "refused": [{"case": why, "envelope": e, "signers": s, "trust": t, "code": code} for why, e, s, t, code in refused],
        "interop": {
            "signer": {"keyid": EXPORTER.id, "public": EXPORTER.public},
            "other_public": OTHER.public,
            "target_id": R.rid(target),
            "target_blob": base64.b64encode(C.canon(target)).decode(),
            "envelope": env,
            "tampered": {"envelope": tampered},
        },
    }


TAKEN_BY_2 = ("a predicate with a member more",)        # the refused vectors that version 2 takes


def carried(env):
    """A vector's envelope with its statement said in the draft of version 2 and signed by the exporter again; None where it holds no whole predicate of version 1
    under the exporter's one signature, or a number that is lost when it is written again: those cases are about what stands before the predicate."""
    try:
        payload = base64.b64decode(env["payload"], validate=True)
        if C._depth(payload) > I.DEPTH + 1:     # one past the limit is a case of it, a deeper one is about a reader's stack: by its depth, not by whether this Python takes it (3.15 does)
            return None
        stmt = I._json(payload.decode("utf-8"))
        p = stmt["predicate"]
        at = p.pop("at")
        if stmt["predicateType"] != I.PREDICATE or len(env["signatures"]) != 1 or "Infinity" in json.dumps(stmt):
            return None
        if not K.verify(EXPORTER.public, base64.b64decode(env["signatures"][0]["sig"], validate=True).hex(), I.pae(I.PAYLOAD_TYPE, payload)):
            return None
        p.update(acceptedAt=I._utc(at) if type(at) is int else at, notEstablished=I.SAYS_NOT)
        return I.envelope(dict(stmt, predicateType=I.PREDICATE2), EXPORTER)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


def build2():
    """The vectors of version 2's draft: version 1's, each whose predicate can be said in it (carried), and what the four differences alone decide."""
    old, by = build(), [EXPORTER.public]
    line, target = old["actor_line"], old["target_record"]
    stmt = I.statement(line, ACTOR.public, target, REPO, I.PREDICATE2)
    out = {"verified": [], "refused": []}
    for c in [*old["verified"], *old["refused"]]:
        env = carried(c["envelope"])
        if env is not None:
            taken = "code" not in c or c["case"] in TAKEN_BY_2
            out["verified" if taken else "refused"].append(dict({k: v for k, v in c.items() if not (taken and k == "code")}, envelope=env))

    def at(seconds, said):                  # an acceptance of that time, whose predicate says it as `said`
        a = stored(target, at=seconds)
        p = dict(stmt["predicate"], record=a, acceptance=R.rid(a["record"]), acceptedAt=said)
        return resigned(dict(stmt, predicate=p))

    def said(drop=(), **members):
        return resigned(dict(stmt, predicate={k: v for k, v in dict(stmt["predicate"], **members).items() if k not in drop}))
    when = stmt["predicate"]["acceptedAt"]
    twice = C.canon(stmt).replace(b'"acceptedAt":', b'"acceptedAt":"1970-01-01T00:00:00Z","acceptedAt":')
    surrogate = C.canon(stmt).replace(b'"acceptance":', b'"a":"\\ud800","acceptance":', 1)

    def raw(payload):
        return {"payloadType": I.PAYLOAD_TYPE, "payload": b64(payload), "signatures": [{"keyid": EXPORTER.id, "sig": b64(bytes.fromhex(EXPORTER.sign(I.pae(I.PAYLOAD_TYPE, payload))))}]}
    out["verified"] += [{"case": why, "envelope": e, "signers": by, "trust": None} for why, e in [
        ("the first second there is", at(0, "1970-01-01T00:00:00Z")),
        ("the last second RFC 3339 can write", at(I.LAST_SECOND, "9999-12-31T23:59:59Z")),
        ("the 29th of February of a year that is a century and leap", at(951782400, "2000-02-29T00:00:00Z")),
        ("the 1st of March of a year that is a century and not leap", at(4107542400, "2100-03-01T00:00:00Z")),
        ("version 1's `at` beside acceptedAt, and wrong: a member this type does not know", said(at=1)),
        ("a member of the predicate this type does not know, with a lone surrogate in it", raw(surrogate))]]
    out["refused"] += [{"case": why, "envelope": e, "signers": by, "trust": None, "code": code} for why, e, code in [
        ("acceptedAt another second than the record's", said(acceptedAt=when.replace("34Z", "35Z")), "PREDICATE"),
        ("acceptedAt with +00:00 for Z", said(acceptedAt=when.replace("Z", "+00:00")), "PREDICATE"),
        ("acceptedAt with a fraction", said(acceptedAt=when.replace("Z", ".0Z")), "PREDICATE"),
        ("acceptedAt in small letters", said(acceptedAt=when.lower()), "PREDICATE"),
        ("acceptedAt as the integer of the record", said(acceptedAt=line["record"]["at"]), "PREDICATE"),
        ("acceptedAt named twice, the right one last", raw(twice), "STATEMENT"),
        ("no acceptedAt, but version 1's at", said(drop=("acceptedAt",), at=line["record"]["at"]), "PREDICATE"),
        ("a time past the last RFC 3339 can write", at(I.LAST_SECOND + 1, "+10000-01-01T00:00:00Z"), "PREDICATE"),
        ("no notEstablished", said(drop=("notEstablished",)), "PREDICATE"),
        ("notEstablished in other words", said(notEstablished="nothing"), "PREDICATE"),
        ("version 1's type over this version's predicate", resigned(dict(stmt, predicateType=I.PREDICATE)), "PREDICATE"),
        ("this type over version 1's predicate", resigned(dict(old["statement"], predicateType=I.PREDICATE2)), "PREDICATE")]]
    env = I.envelope(stmt, EXPORTER)
    changed = json.loads(json.dumps(stmt))
    changed["predicate"]["actor"] = "antigravity"
    return {**{k: old[k] for k in ("warrant", "statementType", "payloadType", "keys", "repository", "target_record", "actor_line", "receiver_trust")},
            **out, "draft": True, "predicateType": I.PREDICATE2, "statement": stmt, "envelope": env, "first_person": I.envelope(stmt, ACTOR),
            "interop": dict(old["interop"], predicate_type=I.PREDICATE2, envelope=env, tampered={"envelope": dict(env, payload=b64(C.canon(changed)))})}


def shape2():
    """The JSON Schema of version 2's predicate: version 1's with the four differences and nothing else."""
    x = json.loads(SHAPE.read_text())
    x.update({"$id": x["$id"].replace("v1", "v2"), "title": "Warrant acceptance, in-toto predicate acceptance, version 2 (draft)", "additionalProperties": True, "required": list(I.PREDICATE2_MEMBERS)})
    x["description"] = x["description"].replace(I.PREDICATE, I.PREDICATE2).replace("docs/INTOTO.md", "docs/intoto/acceptance-v2.md")
    said = {"acceptedAt": {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$", "description": "the acceptance's time as its actor wrote it, in RFC 3339, UTC"},
            "notEstablished": {"const": I.SAYS_NOT, "description": "what the document does not say"}}
    x["properties"] = {m: said.get(m) or x["properties"][m] for m in I.PREDICATE2_MEMBERS}
    return json.dumps(x, indent=2, ensure_ascii=False) + "\n"


def natives():
    """The vectors of `record-v1` (docs/INTOTO.md): stored lines signed as DSSE, and the envelope each one is."""
    target = head()
    rows = {"a pull request's head, which names a commit and a tree": target,
            "its acceptance: the subject is what it accepts": R.record("attest", "codex", 5, {"target": R.rid(target), "verdict": "accept"}, refs=[R.rid(target)]),
            "a commit and no tree": R.record("entity", "codex", 5, {"commit": "c" * 40}, "x@1"),
            "a tree and no commit": R.record("entity", "codex", 5, {"tree": "d" * 40}, "x@1"),
            "a commit in capitals": R.record("entity", "codex", 5, {"commit": "C" * 40}, "x@1"),
            "an attest that names a commit itself": R.record("attest", "codex", 5, {"target": R.rid(target), "commit": "c" * 40}, refs=[R.rid(target)]),
            "a schema record": R.record("schema", "codex", 5, {"name": "x@1", "commit": "c" * 40}),
            "a challenge": R.record("challenge", f"key:{ACTOR.public}", 5, {"target": R.rid(target), "statement": "s"}, refs=[R.rid(target)]),
            "text outside ASCII": R.record("entity", "codex", 5, {"é\u2028\U0001F600": "\u007f\u0000", "\uffff": -1}, "x@1")}
    out = []
    for why, r in rows.items():
        line = json.loads(R.line(r, ACTOR, "dsse")[1])
        out.append({"case": why, "line": line, "id": R.rid(r), "envelope": I.native(line)})
    env, changed = out[1]["envelope"], json.loads(base64.b64decode(out[1]["envelope"]["payload"]))
    changed["predicate"]["at"] += 1
    tampered = dict(env, payload=base64.b64encode(C.canon(changed)).decode())
    return {"predicateType": R.PREDICATE, "actorKey": ACTOR.public, "lines": out,
            "interop": {"predicate_type": R.PREDICATE, "signer": {"keyid": ACTOR.id, "public": ACTOR.public}, "other_public": OTHER.public, "target_id": R.rid(target),
                        "target_blob": base64.b64encode(C.canon(target)).decode(), "envelope": env, "tampered": {"envelope": tampered}}}


def table():
    """The code points an actor's name may hold, for a reader whose library has another version of Unicode."""
    return "".join(f"{x}\n" for x in S.UNICODE14_ASSIGNED.split(","))


def text(of=None):
    return json.dumps((of or build)(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv):
    built = {OUT: text(), DRAFT: text(build2), SHAPE2: shape2(), NATIVE: text(natives), TABLE: table()}
    if argv == ["--check"]:
        off = [p for p, t in built.items() if not (p.is_file() and p.read_text() == t)]
        print("\n".join(f"{p.relative_to(ROOT)}: {'DIFFERS from the build' if p in off else 'same'}" for p in built))
        return 1 if off else 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    for p, t in built.items():
        p.write_text(t)
    print("wrote " + ", ".join(str(p.relative_to(ROOT)) for p in built))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
