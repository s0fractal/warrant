"""Envelopes of `acceptance-v1` with one value replaced, dropped or added, at every place, signed again so that the change is the only thing wrong.

    python3 tests/intoto_odd.py       # what warrant/intoto.py and the second reader answer, and where they differ

tests/tools_test.py IT19 holds the two against each other over these and the published vectors."""
import collections
import copy
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import intoto_vectors as V  # noqa: E402
from warrant import intoto as I  # noqa: E402
from warrant import records as R  # noqa: E402

ODD = [None, True, False, 0, -1, 1, 1.5, 1e400, 2 ** 53, 2 ** 64, "", "\ud800", "é", "\U0001F600", "a\n", [], [[]], {}, {"a": 1},
       "0" * 64, "A" * 64, ["0" * 64], "accept", "3", 3, "codex\n"]


def dump(v):
    return json.dumps(v, separators=(",", ":")).encode()


def env(payload):
    """An envelope of any payload, signed by the exporter as it stands."""
    sig = bytes.fromhex(V.EXPORTER.sign(I.pae(I.PAYLOAD_TYPE, payload)))
    return {"payloadType": I.PAYLOAD_TYPE, "payload": V.b64(payload), "signatures": [{"keyid": V.EXPORTER.id, "sig": V.b64(sig)}]}


def paths(v, p=()):
    yield p
    for k, x in v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else ():
        yield from paths(x, p + (k,))


def changed(v, p, f=None):
    """A copy of `v` with what stands at path `p` replaced by f(it), or dropped when there is no f."""
    if not p:
        return f(v)
    v = copy.deepcopy(v)
    at = v
    for k in p[:-1]:
        at = at[k]
    if f:
        at[p[-1]] = f(at[p[-1]])
    else:
        del at[p[-1]]
    return v


def grown(x):
    return dict(x, zz=1) if isinstance(x, dict) else x + [None] if isinstance(x, list) else x


def of_the_statement(s):
    for p in list(paths(s)):
        for o in ODD:
            yield f"{p}={o!r}", env(dump(changed(s, p, lambda _, o=o: o)))
        if p:
            yield f"drop {p}", env(dump(changed(s, p)))
        yield f"add at {p}", env(dump(changed(s, p, grown)))
    text = dump(s)
    for enc in ("utf-16", "utf-16-le", "utf-32", "utf-8-sig"):
        yield "encoding " + enc, env(text.decode().encode(enc))
    for name, payload in (("spaces", json.dumps(s, indent=2).encode()), ("something after it", text + b" x"), ("twice", text * 2), ("deep", b"[" * 100000),
                          ("NaN", b'{"a":NaN,' + text[1:]), ("a member more", b'{"a":1,' + text[1:]), ("a long integer", b'{"a":' + b"9" * 5000 + b"," + text[1:])):
        yield name, env(payload)


def of_the_envelope(e):
    good = e["signatures"][0]
    for k in e:
        for o in ODD:
            yield f"envelope {k}={o!r}", dict(e, **{k: o})
    for k in good:
        for o in ODD:
            yield f"signature {k}={o!r}", dict(e, signatures=[dict(good, **{k: o})])
    yield "the right one second", dict(e, signatures=[{"keyid": "x", "sig": "AAAA"}, good])
    yield "no BASE64 first", dict(e, signatures=[{"keyid": "x", "sig": "!"}, good])
    yield "no keyid", dict(e, signatures=[{"sig": good["sig"]}])
    yield "a member more", dict(e, zz=1)
    yield "the URL alphabet", dict(e, payload=e["payload"].replace("+", "-").replace("/", "_"))
    yield "no padding", dict(e, payload=e["payload"].rstrip("="))


def of_the_records(line, target):
    """The acceptance or its target with one value replaced, and everything above it made to fit: ids, signature, predicate, subjects."""
    for which, base in (("record", line["record"]), ("target", target)):
        for p in list(paths(base))[1:]:
            for o in ODD:
                r = changed(base, p, lambda _, o=o: o)
                try:
                    t = r if which == "target" else target
                    i = R.rid(t)
                    a = r if which == "record" else dict(line["record"], body=dict(line["record"]["body"], target=i), refs=[i])
                    stored = V.signed(a)
                    st = {"_type": I.STATEMENT, "subject": I.subjects(i, t, V.REPO), "predicateType": I.PREDICATE,
                          "predicate": I.predicate(stored, V.ACTOR.public, t, V.REPO)}
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue               # nothing fits it: no id, or no predicate to derive
                yield f"{which} {p}={o!r}, signed again", env(dump(st))


def cases():
    d = V.build()
    yield from of_the_statement(d["statement"])
    yield from of_the_envelope(d["envelope"])
    yield from of_the_records(d["actor_line"], d["target_record"])


def second():
    """The second reader's `verify` (tests/second_reader/README.md)."""
    spec = importlib.util.spec_from_file_location("second_reader", ROOT / "tests" / "second_reader" / "acceptance_v1.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.verify


def first(env, signers, trust):
    try:
        I.verify(env, signers, trust)
        return "OK"
    except I.Refused as e:
        return e.code
    except Exception as e:                 # no code: it would stop a whole file of envelopes
        return "RAISED " + type(e).__name__


# The document was sharpened after the second reader was written: an empty innermost array or object counts among the 256 now (warrant#887).
# Its answer is the older rule's, on this one vector; anything else it differs on is a finding.
SHARPENED = {("a body whose empty array stands 256 levels below the record: the 257th array or object", "TARGET", "OK")}


def differences(vectors):
    """(how often each answer was given, [(case, this verifier's answer, the second reader's)] where they differ)."""
    other, said, off = second(), collections.Counter(), []
    asked = [(c["case"], c["envelope"], c["signers"], c["trust"]) for c in vectors["refused"] + vectors["verified"]]
    for case, *x in asked + [(n, e, [V.EXPORTER.public], None) for n, e in cases()]:
        a, b = first(*x), other(*x)
        said[a] += 1
        if a != b and (case, a, b) not in SHARPENED:
            off.append((case, a, b))
    return said, off


if __name__ == "__main__":
    counts, wrong = differences(V.build())
    print(sum(counts.values()), "envelopes:", dict(counts))
    print("\n".join(map(str, wrong)) or "the two readers agree on every one")
    sys.exit(1 if wrong else 0)
