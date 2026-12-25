#!/usr/bin/env python3
"""Conformance vectors of Warrant's in-toto predicate `acceptance-v1` (docs/INTOTO.md), built from fixed seeds.

    python3 tests/intoto_vectors.py           # write docs/intoto/vectors/acceptance-v1.json
    python3 tests/intoto_vectors.py --check   # exit 1 unless the file there is what this build gives

Every byte is a function of the seeds below: RFC 8785 makes the statement's bytes, Ed25519 is deterministic. An
implementation of another language reproduces `envelope` from `actor_line` and `target_record` and the exporter's
seed, and refuses each case of `refused` with its code. tests/tools_test.py (section intoto_cases) holds this file
equal to the build and runs every case."""
import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from warrant import intoto as I  # noqa: E402
from warrant import jcs as C  # noqa: E402
from warrant import keys as K  # noqa: E402
from warrant import records as R  # noqa: E402

OUT = ROOT / "docs" / "intoto" / "vectors" / "acceptance-v1.json"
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
        ("true where the time is 1", resigned(edited(at=True)), [EXPORTER.public], None, "PREDICATE"),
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
        ("a keyid that names no key", dict(env, signatures=[dict(env["signatures"][0], keyid="x")])),
        ("a signature that does not verify before the one that does", dict(env, signatures=[{"keyid": "x", "sig": "AAAA"}] + env["signatures"])),
        ("names and a body outside ASCII: escapes as RFC 8785 writes them, members in the order of UTF-16 code units; a target with no commit has one subject",
         resigned(foreign)),
        ("the target is a later version: its lineage is the version it names; its tree is no hex40, so the commit's digest has none",
         resigned(I.statement(stored(later), ACTOR.public, later, REPO))),
        ("the target is no entity: no lineage, no schema, and no commit subject though its body names one", resigned(I.statement(stored(said), ACTOR.public, said, REPO))),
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
        "verified": [{"case": why, "envelope": e, "signers": [EXPORTER.public], "trust": None if "ASCII" in why else trust} for why, e in verified],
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


def text():
    return json.dumps(build(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv):
    if argv == ["--check"]:
        same = OUT.is_file() and OUT.read_text() == text()
        print(f"{OUT.relative_to(ROOT)}: {'same' if same else 'DIFFERS from the build'}")
        return 0 if same else 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text())
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
