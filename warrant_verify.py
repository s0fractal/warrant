#!/usr/bin/env python3
"""Warrant 3 package verifier: one file, the standard library only (docs/VERIFY.md).

You were handed a `package/3` file: the records a result rests on and the verdicts on them. Copy this file anywhere
and ask whether you may rely on it, under your own trust (which keys are whose) and profile (who holds which role):

    python3 -I warrant_verify.py PACKAGE --trust TRUST.json --profile PROFILE.json [--require ROOT ...]
                                 [--checkout DIR] [--as-of N] [--max-bytes N]
    python3 -I warrant_verify.py PACKAGE --config V3.json          # a file holding both: {trust, profile}

The exit status is the answer: 0 only when every root asked for is one you may rely on now; 1 when one is not, or
the package was refused; 2 for a command line or a file of your own that cannot be read; 3 for an error of this file
itself, never the code of a refusal. Standard output is one line of canonical JSON: per root its lineage, its guard,
who accepted it under which of your roles, the challenges, and the files its acceptances name; and two lists in
sentences, `established` and `not_established`. No package can show what its sender left out, and that is always in
the second list.

It needs no installation, no store, no network and no Git, and writes nothing. `--checkout DIR` asks Git for the
tree of DIR's HEAD, to compare the files an acceptance names with it; without Git they read NOT_CHECKED, never fresh.
`-I` keeps Python from importing a file that happens to lie beside this one.

This file is built, not written: `python3 tools/build_verify.py` puts the modules of the `warrant` package that
`warrant verify` runs (SOURCES below, each byte for byte, its SHA-256 in DIGESTS) after the few functions here: an
Ed25519 verification for an interpreter without the `cryptography` library, and the loader. `warrant verify` of the
installed package gives the same bytes on the same input; tests/verify_test.py holds both to that, and this file to
its build."""
import hashlib
import sys
import types

# Built by tools/build_verify.py from the files below, each byte for byte; edit those and build again.
DIGESTS = {
    "warrant/jcs.py": "afce4231857793db15d854d0e6f2258591d305c6b2287cb8e6217c36beb4f9b0",
    "warrant/shapes.py": "aef6b7f7750f76f4d671cf7a9655cd69533e8910a4926e72fc0636464849e04a",
    "warrant/keys.py": "1a1dcb743779d2f3488df87e7ddef9328312b6e5f9549ad639f2c28c8347ee3a",
    "warrant/merkle.py": "c8ebbcb9cacacf4a4b7d712e17daaacac469d8fe161db76ad158c5d4415e8130",
    "warrant/ots.py": "29632b5a395621128305aeea09a2a4d94e8ab44cf071a9c8c25c828a37b17f67",
    "warrant/pins.py": "87f963874174e5b65446b357f799cadd37b2ad0e13eadd8386837061131cf24f",
    "warrant/records.py": "368354238e82e640af9395195356bb6ded1bf3de2f0a3bc8ef07e6966dbd96bb",
    "warrant/engine.py": "7b0b5b2ae4a6395d748a691d60856ec2514fae1b18f4b8c590581568fae9e9b4",
    "warrant/graph.py": "21e5c4c806461168abd53b3d765954d9b3686322af10622aaffd1b77fce4173c",
    "warrant/store.py": "54786141f9e08e94f2186d6e0a4967ecd478df6fd55c1e22a6701fd51de03ab2",
    "warrant/tlog.py": "78dc4a273a2e36f05c1059993387c22318ce2b00c59abd16acc671404cf4e279",
    "warrant/verify.py": "78dc29f78af1935fae0b35651ccbf1fa4f1c4ca7409c4721ec91f9a642282f6c",
}
ORDER = ('jcs', 'shapes', 'keys', 'merkle', 'ots', 'pins', 'records', 'engine', 'graph', 'store', 'tlog', 'verify')
SOURCES = {}

SOURCES["jcs"] = r'''"""Canonical JSON (SPEC §2): RFC 8785 over integers, strings, booleans, null,
arrays and objects, plus a strict reader for the same domain."""
import hashlib
import json
import re

MAX_INT = 2**53 - 1
MAX_DEPTH = 256        # arrays and objects inside one another, the value itself the first when it is one


class NotCanonical(ValueError):
    """Bytes or values outside the encoding of SPEC §2."""


def _scalar(v):
    """The JCS text of a scalar, or None if `v` is not one."""
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, int):
        if not -MAX_INT <= v <= MAX_INT:
            raise NotCanonical("integer outside ±(2^53-1)")
        return str(v)
    if isinstance(v, str):
        _check_text(v)
        return json.dumps(v, ensure_ascii=False)
    return None


def _push_container(stack, v, depth):
    """Push the tokens of a list or object, last first."""
    if isinstance(v, list):
        stack.append(("s", "]", 0))
        for i in range(len(v) - 1, -1, -1):
            stack.append(("v", v[i], depth + 1))
            if i:
                stack.append(("s", ",", 0))
        stack.append(("s", "[", 0))
        return
    if not (isinstance(v, dict) and all(isinstance(k, str) for k in v)):
        raise NotCanonical(f"not a JSON value of this domain: {type(v).__name__}")
    keys = sorted(v, key=lambda k: k.encode("utf-16-be", "surrogatepass"))
    stack.append(("s", "}", 0))
    for i in range(len(keys) - 1, -1, -1):
        _check_text(keys[i])
        stack.extend((("v", v[keys[i]], depth + 1), ("s", ":", 0), ("s", json.dumps(keys[i], ensure_ascii=False), 0)))
        if i:
            stack.append(("s", ",", 0))
    stack.append(("s", "{", 0))


_ASTRAL = re.compile("[\U00010000-\U0010ffff]")


def _plain(v):
    """Whether `v` is in the domain with nothing json.dumps would write otherwise than RFC 8785 does: only exact
    JSON types, integers within ±(2^53-1), no lone surrogate, no key outside the Basic Multilingual Plane (there
    sort_keys's code point order and RFC 8785's UTF-16 order agree), nesting within MAX_DEPTH. Then canon is one
    json.dumps call; anything else, an error included, takes the token-by-token path. The vectors hold both."""
    level = [v]                                      # the values at one depth; a frame of the interpreter's per level made the answer hang on the caller's own depth
    for depth in range(MAX_DEPTH + 1):
        inner = []
        for x in level:
            t = type(x)
            if t is str:
                if not x.isascii() and _SURROGATE.search(x):
                    return False
            elif t is dict:
                if depth == MAX_DEPTH:               # a container at depth 256 would be the 257th, empty or not
                    return False
                for k in x:
                    if type(k) is not str or not k.isascii() and (_SURROGATE.search(k) or _ASTRAL.search(k)):
                        return False
                inner.extend(x.values())
            elif t is list:
                if depth == MAX_DEPTH:
                    return False
                inner.extend(x)
            elif t is int:
                if not -MAX_INT <= x <= MAX_INT:
                    return False
            elif x is not None and t is not bool:
                return False
        if not inner:
            return True
        level = inner
    return False


def canon(value):
    """RFC 8785 bytes. Object members are ordered by UTF-16 code units; integers
    outside ±(2^53-1), floats and lone surrogates are refused. Iterative, so
    nesting depth is bounded by MAX_DEPTH, not by the interpreter's stack: at most MAX_DEPTH arrays and objects
    inside one another, an empty innermost one counted too (a value at depth d lies inside d containers)."""
    if _plain(value):
        try:
            return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        except RecursionError:       # up to 3.11 its levels count as the interpreter's frames
            pass
    out = []
    stack = [("v", value, 0)]
    while stack:
        tag, v, depth = stack.pop()
        if tag == "s":
            out.append(v)
            continue
        text = _scalar(v)
        if text is not None:
            out.append(text)
        else:
            if isinstance(v, (list, dict)) and depth >= MAX_DEPTH:      # the 257th, though it holds nothing
                raise NotCanonical("nested too deep")
            _push_container(stack, v, depth)
    return "".join(out).encode("utf-8")


_SURROGATE = re.compile("[\ud800-\udfff]")


def _check_text(s):
    # an ASCII string holds no surrogate; any other is searched in C, not character by character in Python (the
    # store's read spent half its time here, 2026-11-17: obligation aea35e1b)
    if not s.isascii() and _SURROGATE.search(s):
        raise NotCanonical("lone surrogate")


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise NotCanonical(f"duplicate member {json.dumps(k, ensure_ascii=True)}")
        d[k] = v
    return d


def _constant(name):
    raise NotCanonical(f"not JSON: {name}")


def _float(text):
    raise NotCanonical("floats are not admitted")


def loads(raw):
    """Parse bytes that MUST be the canonical encoding of what they parse to."""
    if not isinstance(raw, (bytes, bytearray)):
        raise NotCanonical("bytes expected")
    value, why = decoded(bytes(raw))
    if why is not None:
        raise why
    return value


def decoded(raw, end=b""):
    """(value, why the bytes are not the canonical encoding of it, or None) of one line of JSON, decoded once. The value
    is the one `json.loads` gives, None when it gives none: a reader that refuses a line and still needs its place or
    its author (warrant/store.py) has both from this one decoding. `end`: the line's end, white space the value is read with
    (it tells UTF-16 apart) and the canonical bytes are not."""
    why = []

    def told(strict, plain):
        def hook(x):
            try:
                return strict(x)
            except NotCanonical as e:
                why.append(e)
                return plain(x)
        return hook
    # as canon counts, the outermost and an empty innermost one among them
    if raw.count(b"[") + raw.count(b"{") > MAX_DEPTH * 4 and _depth(raw) > MAX_DEPTH:
        why.append(NotCanonical("nested too deep"))
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        why.append(NotCanonical("not JSON: UnicodeDecodeError"))
    if json.detect_encoding(raw + end) != "utf-8":                # json.loads reads UTF-16, UTF-32 and a byte order mark too
        why.append(NotCanonical("not JSON: JSONDecodeError"))
    try:
        value = json.loads(raw + end, object_pairs_hook=told(_pairs, dict), parse_constant=told(_constant, float),
                           parse_float=told(_float, float))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as e:
        return None, (why or [NotCanonical(f"not JSON: {type(e).__name__}")])[0]
    except ValueError as e:                                 # an integer past CPython's digit limit
        return None, (why or [e])[0]
    if not why:
        try:
            if canon(value) != raw:
                why.append(NotCanonical("bytes are not canonical"))
        except (ValueError, RecursionError) as e:
            why.append(e)
    return value, why[0] if why else None


def parse(raw):
    """The JSON value in someone else's bytes or text: `json.loads`, and ValueError for whatever it cannot read.
    json.loads also raises RecursionError, on a few hundred kilobytes of `[`: a reader that caught ValueError alone was
    stopped by them, the merge gate's run among them. Not canonical (`loads` is)."""
    try:
        return json.loads(raw)
    except RecursionError:
        raise ValueError("JSON nested too deep") from None


def _depth(raw):
    depth = best = 0
    in_str = esc = False
    for b in raw:
        if in_str:
            if esc:
                esc = False
            elif b == 0x5C:
                esc = True
            elif b == 0x22:
                in_str = False
        elif b == 0x22:
            in_str = True
        elif b in (0x5B, 0x7B):
            depth += 1
            best = max(best, depth)
        elif b in (0x5D, 0x7D):
            depth -= 1
    return best


def digest(data):
    return hashlib.sha256(data).hexdigest()


def doc_id(value):
    return digest(canon(value))
'''

SOURCES["shapes"] = r'''"""The lexical shapes of SPEC §2-§3, each defined once.

A value is checked against its shape before anything reads it. Every module that checks one
of these shapes imports it from here: warrant, warrant_agent and the tools. Before this module
existed, fourteen definitions of these four shapes (hex64, hex128, a 32-digit token, a question
reference) and of the actor-id predicate lived in eleven modules, and one defect of the family,
`$` used where `\\Z` was meant, had to be fixed at fourteen sites (AMEND 2 of #164). Each pattern is
anchored with `\\Z`. With `.match`, `$` also matches before a final newline, so a 64-character
id followed by "\\n" passed. Digits are written [0-9], never \\d, because \\d matches any
Unicode digit. Hex is lowercase."""
import re
import bisect
import unicodedata

HEX = re.compile(r"^[0-9a-f]*\Z")              # lowercase hex of any length (hex_of gives it one)
HEX32 = re.compile(r"^[0-9a-f]{32}\Z")        # a view token (warrant_agent.views)
HEX64 = re.compile(r"^[0-9a-f]{64}\Z")        # a record id, a blob address, an Ed25519 public key
HEX128 = re.compile(r"^[0-9a-f]{128}\Z")      # an Ed25519 signature
# A question reference: "<transition id>:<index of its opened question>", the index without leading zeros.
QREF = re.compile(r"^[0-9a-f]{64}:(0|[1-9][0-9]{0,3})\Z")  # NOSONAR S6353: \d would admit any Unicode digit
# A citation of a record in another store: "<store>:<record id>"; the store is a name a repository or a Home gives it.
CITATION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./-]{0,127}:[0-9a-f]{64}\Z")
MAX_ACTOR = 200
# The two categories an actor id is checked for, carried as Unicode 14.0.0 has them (Codex 4fba55d3: the interpreter's
# category tables are not the format's): Cc, refused anywhere, and the white space outside Cc (Zs, Zl, Zp), refused at
# either end. tests/shapes_test.py holds both against the interpreter (S10: equal under 14.0.0 and every later version
# measured, Python 3.11 to 3.15).
CONTROL14 = ((0x00, 0x1F), (0x7F, 0x9F))
SPACE14 = frozenset((0x20, 0xA0, 0x1680, *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F, 0x3000))


def control14(cp):
    """Whether code point `cp` is a control character (General_Category Cc) in Unicode 14.0.0."""
    return any(a <= cp <= b for a, b in CONTROL14)

# ---------------------------------------------------------------- the Unicode version actor ids are read under
# The format fixes Unicode 14.0.0 for actor ids (docs/V3.md §2, `actor`) so that every receiver gives the same verdict
# on the same bytes (minds #94, 2026-11-13: "\U00016D67\U00016D67" was an actor under an interpreter's Unicode 14 and
# 15 tables and not under 16 and 17). For a string of code points assigned in 14.0.0, NFC and the categories an actor
# id is checked for read the same under every later version (normalization stability; measured over Python's 14.0 to
# 17.0 tables), so the engine carries that set and asks the interpreter, whose tables must be 14.0.0 or later, for the
# rest. UNICODE14_ASSIGNED is generated by tests/unicode14_table.py from Python 3.11's tables: `start-end` ranges in hex.
if tuple(map(int, unicodedata.unidata_version.split("."))) < (14, 0, 0):
    raise ImportError(f"warrant needs Unicode tables of version 14.0.0 or later, not {unicodedata.unidata_version}")
UNICODE14_ASSIGNED = "0-377,37a-37f,384-38a,38c-38c,38e-3a1,3a3-52f,531-556,559-58a,58d-58f,591-5c7,5d0-5ea,5ef-5f4,600-70d,70f-74a,74d-7b1,7c0-7fa,7fd-82d,830-83e,840-85b,85e-85e,860-86a,870-88e,890-891,898-983,985-98c,98f-990,993-9a8,9aa-9b0,9b2-9b2,9b6-9b9,9bc-9c4,9c7-9c8,9cb-9ce,9d7-9d7,9dc-9dd,9df-9e3,9e6-9fe,a01-a03,a05-a0a,a0f-a10,a13-a28,a2a-a30,a32-a33,a35-a36,a38-a39,a3c-a3c,a3e-a42,a47-a48,a4b-a4d,a51-a51,a59-a5c,a5e-a5e,a66-a76,a81-a83,a85-a8d,a8f-a91,a93-aa8,aaa-ab0,ab2-ab3,ab5-ab9,abc-ac5,ac7-ac9,acb-acd,ad0-ad0,ae0-ae3,ae6-af1,af9-aff,b01-b03,b05-b0c,b0f-b10,b13-b28,b2a-b30,b32-b33,b35-b39,b3c-b44,b47-b48,b4b-b4d,b55-b57,b5c-b5d,b5f-b63,b66-b77,b82-b83,b85-b8a,b8e-b90,b92-b95,b99-b9a,b9c-b9c,b9e-b9f,ba3-ba4,ba8-baa,bae-bb9,bbe-bc2,bc6-bc8,bca-bcd,bd0-bd0,bd7-bd7,be6-bfa,c00-c0c,c0e-c10,c12-c28,c2a-c39,c3c-c44,c46-c48,c4a-c4d,c55-c56,c58-c5a,c5d-c5d,c60-c63,c66-c6f,c77-c8c,c8e-c90,c92-ca8,caa-cb3,cb5-cb9,cbc-cc4,cc6-cc8,cca-ccd,cd5-cd6,cdd-cde,ce0-ce3,ce6-cef,cf1-cf2,d00-d0c,d0e-d10,d12-d44,d46-d48,d4a-d4f,d54-d63,d66-d7f,d81-d83,d85-d96,d9a-db1,db3-dbb,dbd-dbd,dc0-dc6,dca-dca,dcf-dd4,dd6-dd6,dd8-ddf,de6-def,df2-df4,e01-e3a,e3f-e5b,e81-e82,e84-e84,e86-e8a,e8c-ea3,ea5-ea5,ea7-ebd,ec0-ec4,ec6-ec6,ec8-ecd,ed0-ed9,edc-edf,f00-f47,f49-f6c,f71-f97,f99-fbc,fbe-fcc,fce-fda,1000-10c5,10c7-10c7,10cd-10cd,10d0-1248,124a-124d,1250-1256,1258-1258,125a-125d,1260-1288,128a-128d,1290-12b0,12b2-12b5,12b8-12be,12c0-12c0,12c2-12c5,12c8-12d6,12d8-1310,1312-1315,1318-135a,135d-137c,1380-1399,13a0-13f5,13f8-13fd,1400-169c,16a0-16f8,1700-1715,171f-1736,1740-1753,1760-176c,176e-1770,1772-1773,1780-17dd,17e0-17e9,17f0-17f9,1800-1819,1820-1878,1880-18aa,18b0-18f5,1900-191e,1920-192b,1930-193b,1940-1940,1944-196d,1970-1974,1980-19ab,19b0-19c9,19d0-19da,19de-1a1b,1a1e-1a5e,1a60-1a7c,1a7f-1a89,1a90-1a99,1aa0-1aad,1ab0-1ace,1b00-1b4c,1b50-1b7e,1b80-1bf3,1bfc-1c37,1c3b-1c49,1c4d-1c88,1c90-1cba,1cbd-1cc7,1cd0-1cfa,1d00-1f15,1f18-1f1d,1f20-1f45,1f48-1f4d,1f50-1f57,1f59-1f59,1f5b-1f5b,1f5d-1f5d,1f5f-1f7d,1f80-1fb4,1fb6-1fc4,1fc6-1fd3,1fd6-1fdb,1fdd-1fef,1ff2-1ff4,1ff6-1ffe,2000-2064,2066-2071,2074-208e,2090-209c,20a0-20c0,20d0-20f0,2100-218b,2190-2426,2440-244a,2460-2b73,2b76-2b95,2b97-2cf3,2cf9-2d25,2d27-2d27,2d2d-2d2d,2d30-2d67,2d6f-2d70,2d7f-2d96,2da0-2da6,2da8-2dae,2db0-2db6,2db8-2dbe,2dc0-2dc6,2dc8-2dce,2dd0-2dd6,2dd8-2dde,2de0-2e5d,2e80-2e99,2e9b-2ef3,2f00-2fd5,2ff0-2ffb,3000-303f,3041-3096,3099-30ff,3105-312f,3131-318e,3190-31e3,31f0-321e,3220-a48c,a490-a4c6,a4d0-a62b,a640-a6f7,a700-a7ca,a7d0-a7d1,a7d3-a7d3,a7d5-a7d9,a7f2-a82c,a830-a839,a840-a877,a880-a8c5,a8ce-a8d9,a8e0-a953,a95f-a97c,a980-a9cd,a9cf-a9d9,a9de-a9fe,aa00-aa36,aa40-aa4d,aa50-aa59,aa5c-aac2,aadb-aaf6,ab01-ab06,ab09-ab0e,ab11-ab16,ab20-ab26,ab28-ab2e,ab30-ab6b,ab70-abed,abf0-abf9,ac00-d7a3,d7b0-d7c6,d7cb-d7fb,d800-fa6d,fa70-fad9,fb00-fb06,fb13-fb17,fb1d-fb36,fb38-fb3c,fb3e-fb3e,fb40-fb41,fb43-fb44,fb46-fbc2,fbd3-fd8f,fd92-fdc7,fdcf-fdcf,fdf0-fe19,fe20-fe52,fe54-fe66,fe68-fe6b,fe70-fe74,fe76-fefc,feff-feff,ff01-ffbe,ffc2-ffc7,ffca-ffcf,ffd2-ffd7,ffda-ffdc,ffe0-ffe6,ffe8-ffee,fff9-fffd,10000-1000b,1000d-10026,10028-1003a,1003c-1003d,1003f-1004d,10050-1005d,10080-100fa,10100-10102,10107-10133,10137-1018e,10190-1019c,101a0-101a0,101d0-101fd,10280-1029c,102a0-102d0,102e0-102fb,10300-10323,1032d-1034a,10350-1037a,10380-1039d,1039f-103c3,103c8-103d5,10400-1049d,104a0-104a9,104b0-104d3,104d8-104fb,10500-10527,10530-10563,1056f-1057a,1057c-1058a,1058c-10592,10594-10595,10597-105a1,105a3-105b1,105b3-105b9,105bb-105bc,10600-10736,10740-10755,10760-10767,10780-10785,10787-107b0,107b2-107ba,10800-10805,10808-10808,1080a-10835,10837-10838,1083c-1083c,1083f-10855,10857-1089e,108a7-108af,108e0-108f2,108f4-108f5,108fb-1091b,1091f-10939,1093f-1093f,10980-109b7,109bc-109cf,109d2-10a03,10a05-10a06,10a0c-10a13,10a15-10a17,10a19-10a35,10a38-10a3a,10a3f-10a48,10a50-10a58,10a60-10a9f,10ac0-10ae6,10aeb-10af6,10b00-10b35,10b39-10b55,10b58-10b72,10b78-10b91,10b99-10b9c,10ba9-10baf,10c00-10c48,10c80-10cb2,10cc0-10cf2,10cfa-10d27,10d30-10d39,10e60-10e7e,10e80-10ea9,10eab-10ead,10eb0-10eb1,10f00-10f27,10f30-10f59,10f70-10f89,10fb0-10fcb,10fe0-10ff6,11000-1104d,11052-11075,1107f-110c2,110cd-110cd,110d0-110e8,110f0-110f9,11100-11134,11136-11147,11150-11176,11180-111df,111e1-111f4,11200-11211,11213-1123e,11280-11286,11288-11288,1128a-1128d,1128f-1129d,1129f-112a9,112b0-112ea,112f0-112f9,11300-11303,11305-1130c,1130f-11310,11313-11328,1132a-11330,11332-11333,11335-11339,1133b-11344,11347-11348,1134b-1134d,11350-11350,11357-11357,1135d-11363,11366-1136c,11370-11374,11400-1145b,1145d-11461,11480-114c7,114d0-114d9,11580-115b5,115b8-115dd,11600-11644,11650-11659,11660-1166c,11680-116b9,116c0-116c9,11700-1171a,1171d-1172b,11730-11746,11800-1183b,118a0-118f2,118ff-11906,11909-11909,1190c-11913,11915-11916,11918-11935,11937-11938,1193b-11946,11950-11959,119a0-119a7,119aa-119d7,119da-119e4,11a00-11a47,11a50-11aa2,11ab0-11af8,11c00-11c08,11c0a-11c36,11c38-11c45,11c50-11c6c,11c70-11c8f,11c92-11ca7,11ca9-11cb6,11d00-11d06,11d08-11d09,11d0b-11d36,11d3a-11d3a,11d3c-11d3d,11d3f-11d47,11d50-11d59,11d60-11d65,11d67-11d68,11d6a-11d8e,11d90-11d91,11d93-11d98,11da0-11da9,11ee0-11ef8,11fb0-11fb0,11fc0-11ff1,11fff-12399,12400-1246e,12470-12474,12480-12543,12f90-12ff2,13000-1342e,13430-13438,14400-14646,16800-16a38,16a40-16a5e,16a60-16a69,16a6e-16abe,16ac0-16ac9,16ad0-16aed,16af0-16af5,16b00-16b45,16b50-16b59,16b5b-16b61,16b63-16b77,16b7d-16b8f,16e40-16e9a,16f00-16f4a,16f4f-16f87,16f8f-16f9f,16fe0-16fe4,16ff0-16ff1,17000-187f7,18800-18cd5,18d00-18d08,1aff0-1aff3,1aff5-1affb,1affd-1affe,1b000-1b122,1b150-1b152,1b164-1b167,1b170-1b2fb,1bc00-1bc6a,1bc70-1bc7c,1bc80-1bc88,1bc90-1bc99,1bc9c-1bca3,1cf00-1cf2d,1cf30-1cf46,1cf50-1cfc3,1d000-1d0f5,1d100-1d126,1d129-1d1ea,1d200-1d245,1d2e0-1d2f3,1d300-1d356,1d360-1d378,1d400-1d454,1d456-1d49c,1d49e-1d49f,1d4a2-1d4a2,1d4a5-1d4a6,1d4a9-1d4ac,1d4ae-1d4b9,1d4bb-1d4bb,1d4bd-1d4c3,1d4c5-1d505,1d507-1d50a,1d50d-1d514,1d516-1d51c,1d51e-1d539,1d53b-1d53e,1d540-1d544,1d546-1d546,1d54a-1d550,1d552-1d6a5,1d6a8-1d7cb,1d7ce-1da8b,1da9b-1da9f,1daa1-1daaf,1df00-1df1e,1e000-1e006,1e008-1e018,1e01b-1e021,1e023-1e024,1e026-1e02a,1e100-1e12c,1e130-1e13d,1e140-1e149,1e14e-1e14f,1e290-1e2ae,1e2c0-1e2f9,1e2ff-1e2ff,1e7e0-1e7e6,1e7e8-1e7eb,1e7ed-1e7ee,1e7f0-1e7fe,1e800-1e8c4,1e8c7-1e8d6,1e900-1e94b,1e950-1e959,1e95e-1e95f,1ec71-1ecb4,1ed01-1ed3d,1ee00-1ee03,1ee05-1ee1f,1ee21-1ee22,1ee24-1ee24,1ee27-1ee27,1ee29-1ee32,1ee34-1ee37,1ee39-1ee39,1ee3b-1ee3b,1ee42-1ee42,1ee47-1ee47,1ee49-1ee49,1ee4b-1ee4b,1ee4d-1ee4f,1ee51-1ee52,1ee54-1ee54,1ee57-1ee57,1ee59-1ee59,1ee5b-1ee5b,1ee5d-1ee5d,1ee5f-1ee5f,1ee61-1ee62,1ee64-1ee64,1ee67-1ee6a,1ee6c-1ee72,1ee74-1ee77,1ee79-1ee7c,1ee7e-1ee7e,1ee80-1ee89,1ee8b-1ee9b,1eea1-1eea3,1eea5-1eea9,1eeab-1eebb,1eef0-1eef1,1f000-1f02b,1f030-1f093,1f0a0-1f0ae,1f0b1-1f0bf,1f0c1-1f0cf,1f0d1-1f0f5,1f100-1f1ad,1f1e6-1f202,1f210-1f23b,1f240-1f248,1f250-1f251,1f260-1f265,1f300-1f6d7,1f6dd-1f6ec,1f6f0-1f6fc,1f700-1f773,1f780-1f7d8,1f7e0-1f7eb,1f7f0-1f7f0,1f800-1f80b,1f810-1f847,1f850-1f859,1f860-1f887,1f890-1f8ad,1f8b0-1f8b1,1f900-1fa53,1fa60-1fa6d,1fa70-1fa74,1fa78-1fa7c,1fa80-1fa86,1fa90-1faac,1fab0-1faba,1fac0-1fac5,1fad0-1fad9,1fae0-1fae7,1faf0-1faf6,1fb00-1fb92,1fb94-1fbca,1fbf0-1fbf9,20000-2a6df,2a700-2b738,2b740-2b81d,2b820-2cea1,2ceb0-2ebe0,2f800-2fa1d,30000-3134a,e0001-e0001,e0020-e007f,e0100-e01ef,f0000-ffffd,100000-10fffd"
_U14 = [tuple(int(x, 16) for x in r.split("-")) for r in UNICODE14_ASSIGNED.split(",")]
_U14_STARTS = [a for a, _ in _U14]


def assigned14(cp):
    """Whether code point `cp` is assigned in Unicode 14.0.0."""
    i = bisect.bisect_right(_U14_STARTS, cp) - 1
    return i >= 0 and cp <= _U14[i][1]



def hex64(v):
    """True iff `v` is a string of exactly 64 lowercase hex digits."""
    return isinstance(v, str) and HEX64.match(v) is not None


def hex128(v):
    """True iff `v` is a string of exactly 128 lowercase hex digits."""
    return isinstance(v, str) and HEX128.match(v) is not None


def hex_of(v, n):
    """True iff `v` is a string of exactly `n` lowercase hex digits (a git object id: n = 40 or 64)."""
    return isinstance(v, str) and len(v) == n and HEX.match(v) is not None


def qref(v):
    """True iff `v` is a question reference (QREF)."""
    return isinstance(v, str) and QREF.match(v) is not None


def citation(v):
    """True iff `v` is a citation (CITATION): the id names the record, the store part says where the citer saw it."""
    return isinstance(v, str) and CITATION.match(v) is not None


def whole_of(word, ids):
    """What to say after an id that is not whole: the whole id it begins, when one of `ids` alone does; '' otherwise. An act names its record by the whole
    id: a few digits can be met by a record made to begin with them."""
    met = [i for i in ids if i.startswith(word)] if len(word) >= 8 and not hex64(word) else []
    return f"; it begins one id here, {met[0]}" if len(met) == 1 else ""


def actor_problem(v):
    """None if `v` is an actor id (SPEC §3), else the reason it is not, phrased to follow the
    member's name. An actor id is a non-empty string of at most 200 code points, each assigned in
    Unicode 14.0.0 (UNICODE14_ASSIGNED), in NFC, with no control character (Cc) and no white
    space at either end. The first rule comes first, so the reason does not depend on the
    interpreter's tables either. Nothing here asks what the actor is: a person, a model, a program
    and a rule have ids of the same shape."""
    if not (isinstance(v, str) and v and len(v) <= MAX_ACTOR):
        return f"must be a string ≤ {MAX_ACTOR}"
    if not all(assigned14(ord(c)) for c in v):
        return "must use only code points assigned in Unicode 14.0.0"
    if not unicodedata.is_normalized("NFC", v):
        return "must be in Unicode NFC"
    if any(control14(ord(c)) for c in v):
        return "must not contain a control character"
    if ord(v[0]) in SPACE14 or ord(v[-1]) in SPACE14:
        return "must not begin or end with white space"
    return None


def is_actor(v):
    """True iff `v` is an actor id (actor_problem)."""
    return actor_problem(v) is None
'''

SOURCES["keys"] = r'''"""Ed25519 keys and the record signature (SPEC §3).

A key binding authenticates an actor's records. It authorizes nothing (SPEC §6)."""
import hashlib

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from . import shapes as S

SIG_DOMAIN = b"warrant-sig-v1:"

_P = (1 << 255) - 19
# Small-order points and the non-canonical encodings of the x=0 torsion points:
# a key from this set lets a forged signature verify for many messages.
_WEAK = {bytes.fromhex(h) for h in (
    "0100000000000000000000000000000000000000000000000000000000000000",
    "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a",
    "0000000000000000000000000000000000000000000000000000000000000080",
    "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
    "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
    "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc85",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa",
    "0100000000000000000000000000000000000000000000000000000000000080",
    "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
)}


def weak_public_key(raw):
    if len(raw) != 32 or raw in _WEAK:
        return True
    return (int.from_bytes(raw, "little") & ((1 << 255) - 1)) >= _P


def sig_message(record_id):
    return SIG_DOMAIN + bytes.fromhex(record_id)


def key_id(public_hex):
    return hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()


def verify(public_hex, sig_hex, message):
    """True iff `sig_hex` is a valid Ed25519 signature of `message` by a strong key."""
    if not (S.hex64(public_hex) and S.hex128(sig_hex)):
        return False
    raw = bytes.fromhex(public_hex)
    if weak_public_key(raw):
        return False
    try:
        Ed25519PublicKey.from_public_bytes(raw).verify(bytes.fromhex(sig_hex), message)
        return True
    except (InvalidSignature, ValueError):
        return False


class Key:
    """A private signing key held by its owner. Never written into a store."""

    def __init__(self, sk):
        self._sk = sk
        self.public = sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        self.id = key_id(self.public)

    @classmethod
    def generate(cls):
        return cls(Ed25519PrivateKey.generate())

    @classmethod
    def from_seed_hex(cls, seed_hex):
        return cls(Ed25519PrivateKey.from_private_bytes(bytes.fromhex(seed_hex.strip())))

    def seed_hex(self):
        return self._sk.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                      serialization.NoEncryption()).hex()

    def sign(self, message):
        return self._sk.sign(message).hex()
'''

SOURCES["merkle"] = r'''"""Merkle roots of a store, and proofs a reader checks against a root alone (docs/V3.md §16, stage 3).

A snapshot's `digest` hashes every line in one pass: it lets nobody prove anything about one record. Two trees
replace it for that purpose (the digest stays, as the snapshot's identity):

    records   the sorted record ids of the store's lines: a record's inclusion, or its absence;
    index     the reverse index, sorted by target: each id an `attest` or a `challenge` targets, or that a later version
              names as the one before it, with the sorted [kind, id] of every one (`version` for a later version). Its
              leaf for X says everything filed on X in this store; its absence says nothing is. A name schemas give
              themselves is a target too (`name_key`), with every schema record of that name (`schema`): two lineages
              of one name are a conflict, and nothing a reader holds would lead to the second.

Hashing is RFC 9162's (§2.1): a leaf is SHA-256(0x00 || data), an inner node SHA-256(0x01 || left || right), the tree
over n leaves split at the largest power of two below n; the empty tree's root is SHA-256 of nothing. A records leaf's
data is the 32 bytes of the id; an index leaf's is the 32 bytes of the target and the SHA-256 of the canonical JSON of
its [[kind, id], ...]: a neighbour in an absence proof costs its 64 bytes, and only the leaf asked about carries its
list (2026-11-14: with the whole list in every leaf, the proof of a frame was larger than the frame in 33 of 99
lineages of warrant's store, an absence there being two neighbours for three ids in four).

An inclusion proof is RFC 9162's audit path. An absence proof of key K is the inclusion of its neighbours: the leaf
before K and the leaf after it, at adjacent indices (or K below the first leaf, or above the last), so no leaf between
them can hold K. A proof says what is in, or not in, the tree under that root: never what is in no store anywhere
(`completeness` stays UNATTESTED; `absence` names the root, Codex on the plan, 2026-11-13).

Measured once (2026-11-13, the analysis session, live stores): a record's inclusion 384 B in warrant (3068 records); a
target's absence from the reverse index at most 704 B."""
import bisect
import hashlib

from . import jcs as C
from . import shapes as S

FORMAT = "merkle/3"          # /1 had no later versions in the index, /2 none of a schema, nor the schemas of a name: left out, unseen
EMPTY = hashlib.sha256(b"").hexdigest()
SAID = ("attest", "challenge")
VERSION = "version"
SCHEMA = "schema"
UNSIGNED = "unsigned"          # the mark of an entry whose line the store held unsigned: a migration alone can vouch for it


def _h(b):
    return hashlib.sha256(b).digest()


def leaf_hash(data):
    return _h(b"\x00" + data)


def _node(left, right):
    return _h(b"\x01" + left + right)


def _split(n):
    """The largest power of two strictly below n (n >= 2)."""
    k = 1
    while k * 2 < n:
        k *= 2
    return k


def _root(hashes):
    if not hashes:
        return bytes.fromhex(EMPTY)
    if len(hashes) == 1:
        return hashes[0]
    k = _split(len(hashes))
    return _node(_root(hashes[:k]), _root(hashes[k:]))


def root(leaves):
    """The root (hex) of the tree over `leaves` (bytes each), in their order."""
    return _root([leaf_hash(d) for d in leaves]).hex()


def _path(hashes, i):
    if len(hashes) <= 1:
        return []
    k = _split(len(hashes))
    if i < k:
        return _path(hashes[:k], i) + [_root(hashes[k:])]
    return _path(hashes[k:], i - k) + [_root(hashes[:k])]


def path(leaves, i):
    """The audit path (hex, from the leaf up) of leaf `i` among `leaves`."""
    return [h.hex() for h in _path([leaf_hash(d) for d in leaves], i)]


def included(root_hex, size, i, data, audit):
    """Whether `data` is leaf `i` of a tree of `size` leaves with root `root_hex` (RFC 9162 §2.1.3.2)."""
    if not (type(size) is int and type(i) is int and 0 <= i < size and isinstance(audit, list)
            and all(S.hex64(x) for x in audit) and isinstance(data, bytes) and S.hex64(root_hex)):
        return False
    fn, sn, r = i, size - 1, leaf_hash(data)
    for p in audit:
        p = bytes.fromhex(p)
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            r = _node(p, r)
            if not fn & 1:
                while fn and not fn & 1:
                    fn, sn = fn >> 1, sn >> 1
        else:
            r = _node(r, p)
        fn, sn = fn >> 1, sn >> 1
    return sn == 0 and r.hex() == root_hex


# ---------------------------------------------------------------- the two trees of a store

def records_leaves(snap):
    """The sorted record ids of a snapshot's lines (as bytes, the leaves' data)."""
    return [bytes.fromhex(i) for i in sorted(snap.lines)]


def name_key(name):
    """The index's key of a schema name: no record's id, which is the hash of a JSON object."""
    return hashlib.sha256(b"warrant-schema-name:" + C.canon(name)).hexdigest()


def _schema_name(r):
    b = r.get("body")
    return b["name"] if r.get("kind") == "schema" and isinstance(b, dict) and isinstance(b.get("name"), str) else None


def schemas_under(recs, ids):
    """(names, schema ids): the schema names the records `ids` of `recs` ({id: record}) are read under, and every schema
    record that decides which schema each name means: those of the name, the versions before and after them, also one
    that `recs` lacks, and the same for every other name those versions bore."""
    names = {recs[i]["schema"] for i in ids if i in recs and isinstance(recs[i].get("schema"), str)}
    sch = {i: r for i, r in recs.items() if r.get("kind") == "schema"}
    after = {}
    for i, r in sch.items():
        after.setdefault(r.get("lineage"), []).append(i)
    named = {}
    for i, r in sch.items():
        named.setdefault(_schema_name(r), []).append(i)
    seen, todo = set(), [i for n in names for i in named.get(n, [])]
    while todo:
        i = todo.pop()
        if i in seen or not S.hex64(i):
            continue
        seen.add(i)
        if i in sch:
            todo += [sch[i].get("lineage"), *after.get(i, [])]
            n = _schema_name(sch[i])
            if n is not None and n not in names:
                names.add(n)
                todo += named[n]
    return names, seen


def index_entries(snap):
    """[(target, [[kind, id], ...])] sorted by target: every attest and challenge of the snapshot by what it
    targets, every later version, a schema's too, by the version it names before it, and every schema by its name. One
    whose line the store holds unsigned is [kind, id, "unsigned"]: an id says nothing of its line's signature, and a
    package may bring the record with any other."""
    out = {}
    for i, envs in snap.lines.items():
        r = envs[0]["record"]
        mark = [UNSIGNED] if any(e["sig"] is None for e in envs) else []
        t = (r.get("body") or {}).get("target") if isinstance(r.get("body"), dict) else None
        if r.get("kind") in SAID and S.hex64(t):
            out.setdefault(t, []).append([r["kind"], i, *mark])
        elif r.get("kind") in ("entity", "schema") and S.hex64(r.get("lineage")):
            out.setdefault(r["lineage"], []).append([VERSION, i, *mark])
        if _schema_name(r) is not None:
            out.setdefault(name_key(_schema_name(r)), []).append([SCHEMA, i, *mark])
    return [(t, sorted(v)) for t, v in sorted(out.items())]


def index_leaf(target, said):
    return bytes.fromhex(target) + hashlib.sha256(C.canon(said)).digest()


def roots(snap):
    """{format, records, index, size: {records, index}} of a snapshot."""
    rec, idx = records_leaves(snap), [index_leaf(t, v) for t, v in index_entries(snap)]
    return {"format": FORMAT, "records": root(rec), "index": root(idx), "size": {"records": len(rec), "index": len(idx)}}


def _keyed(keys, leaves, key, lists=None):
    """{root, size, key, in: {i, data, path} | None, before, after} over sorted `keys` with their `leaves`: the leaf of
    `key` when present, else its neighbours (absence)."""
    n, p = len(keys), bisect.bisect_left(keys, key)
    at = lambda j: {"i": j, "data": leaves[j].hex(), "path": path(leaves, j)}
    out = {"root": root(leaves), "size": n, "key": key, "in": None, "before": None, "after": None}
    if p < n and keys[p] == key:
        out["in"] = dict(at(p), **({"said": lists[p]} if lists is not None else {}))
    else:
        out["before"] = at(p - 1) if p > 0 else None
        out["after"] = at(p) if p < n else None
    return out


def prove_record(snap, rid):
    """The inclusion of record `rid` in the records tree, or its absence."""
    ids = sorted(snap.lines)
    return dict(_keyed(ids, [bytes.fromhex(i) for i in ids], rid), tree="records")


def prove_said(snap, target):
    """What the reverse index holds against `target`: its leaf (every attest, challenge and later version), or that it
    holds none."""
    entries = index_entries(snap)
    return dict(_keyed([t for t, _ in entries], [index_leaf(t, v) for t, v in entries], target, [v for _, v in entries]),
                tree="index")


def _key_of(tree, data):
    if tree == "records":
        return data.hex() if len(data) == 32 else None
    return data[:32].hex() if len(data) == 64 else None


def check(proof, root_hex=None, size=None):
    """(holds, said) of a proof from prove_record / prove_said, against `root_hex` and `size` (its own `root` and `size`
    when None: a caller that has them from a signed snapshot passes them, since RFC 9162 binds the size through the root
    and not through a leaf's path):
    `said` is the leaf's [[kind, id], ...] (index_entries) for an index leaf present, [] for a key absent from the index, True / False
    for a record in / not in the records tree. `holds` False: the proof does not show what it claims."""
    try:
        tree, key, n = proof["tree"], proof["key"], proof["size"]
        r = proof["root"] if root_hex is None else root_hex
        if (tree not in ("records", "index") or not S.hex64(key) or r != proof["root"] or type(n) is not int
                or (size is not None and n != size)):
            return False, None
        def leaf(x):
            data = bytes.fromhex(x["data"])
            return data, _key_of(tree, data), included(r, n, x["i"], data, x["path"])
        if proof["in"] is not None:
            data, k, ok = leaf(proof["in"])
            if not ok or k != key:
                return False, None
            if tree == "records":
                return True, True
            said = proof["in"].get("said")
            if not (isinstance(said, list) and hashlib.sha256(C.canon(said)).digest() == data[32:]
                    and all(isinstance(x, list) and len(x) > 1 and x[2:] in ([], [UNSIGNED]) and x[0] in (*SAID, VERSION, SCHEMA) and S.hex64(x[1]) for x in said)):
                return False, None
            return True, said
        b, a = proof["before"], proof["after"]
        if n == 0:
            return (r == EMPTY and b is None and a is None), (False if tree == "records" else [])
        kb = ka = None
        if b is not None:
            _, kb, ok = leaf(b)
            if not ok or kb is None or not kb < key:
                return False, None
        if a is not None:
            _, ka, ok = leaf(a)
            if not ok or ka is None or not key < ka:
                return False, None
        adjacent = ((b is None and a is not None and a["i"] == 0) or (a is None and b is not None and b["i"] == n - 1)
                    or (b is not None and a is not None and a["i"] == b["i"] + 1))
        return adjacent, ((False if tree == "records" else []) if adjacent else None)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False, None


# ---------------------------------------------------------------- a set of index proofs, compact (witness/1 `said`)

def pack(proofs):
    """{hashes, proofs} of index proofs from prove_said, one per key, for a witness/1: every hash of every path once,
    in a table, and each path as the table's indices; each leaf as its [target, said] value, not as hex. The root, the
    size and the tree are the witness's (its snapshot names them), so they are not repeated. Measured on warrant's
    store (2026-11-14): the proof of a lineage's frame went from 2.4 times the frame's bytes (each proof whole, hex) to
    the figures docs/V3.md §16 gives."""
    table, out = {}, {}
    def ref(h):
        return table.setdefault(h, len(table))
    for key, p in sorted(proofs.items()):
        def leaf(x, said=False):
            if x is None:
                return None
            d = bytes.fromhex(x["data"])
            got = {"i": x["i"], "path": [ref(h) for h in x["path"]]}
            return dict(got, said=x["said"]) if said else dict(got, key=d[:32].hex(), digest=d[32:].hex())
        out[key] = {"in": leaf(p["in"], True), "before": leaf(p["before"]), "after": leaf(p["after"])}
    return {"hashes": [h for h, _ in sorted(table.items(), key=lambda kv: kv[1])], "proofs": out}


def unpack(packed, key, root_hex, size):
    """The prove_said form of `key`'s proof in a pack, at the witness's root and size; None when it has none or is
    malformed (then check() is never asked)."""
    try:
        hs, p = packed["hashes"], packed["proofs"][key]
        if not (isinstance(hs, list) and all(S.hex64(h) for h in hs) and isinstance(p, dict)
                and set(p) == {"in", "before", "after"}):
            return None
        def leaf(x, said=False):
            if x is None:
                return None
            want = {"i", "said", "path"} if said else {"i", "key", "digest", "path"}
            if not (isinstance(x, dict) and set(x) == want and isinstance(x["path"], list)
                    and all(type(j) is int and 0 <= j < len(hs) for j in x["path"])):
                raise ValueError("a leaf of a pack")
            path_ = [hs[j] for j in x["path"]]
            if said:
                return {"i": x["i"], "data": index_leaf(key, x["said"]).hex(), "said": x["said"], "path": path_}
            if not (S.hex64(x["key"]) and S.hex64(x["digest"])):
                raise ValueError("a neighbour of a pack")
            return {"i": x["i"], "data": x["key"] + x["digest"], "path": path_}
        return {"tree": "index", "root": root_hex, "size": size, "key": key,
                "in": leaf(p["in"], True), "before": leaf(p["before"]), "after": leaf(p["after"])}
    except (KeyError, TypeError, ValueError):
        return None

'''

SOURCES["ots"] = r'''"""Offline OpenTimestamps v1 `.ots` Merkle-proof parser and verifier (stdlib + shapes only).

Separated from `warrant.public_anchor` so `warrant.verify` and the standalone `warrant_verify.py` bundle stay free
of store/CLI/repository imports."""
import hashlib

from . import shapes as S

OTS_MAGIC = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94"
OTS_VERSION = 1
OP_ATTEST = 0x00
OP_SHA256 = 0x08
OP_APPEND = 0xF0
OP_PREPEND = 0xF1
OP_FORK = 0xFF
TAG_PENDING = bytes.fromhex("83dfe30d2ef90c8e")
TAG_BITCOIN = bytes.fromhex("0588960d73d71901")

MAX_PROOF_BYTES = 65536
MAX_OPS = 256
MAX_DEPTH = 64
MAX_ARG_BYTES = 4096


class ProofError(ValueError):
    """Malformed or mismatched OpenTimestamps v1 proof."""


class _Reader:
    """Bounded cursor over `.ots` bytes."""

    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def remaining(self) -> int:
        return len(self.data) - self.pos

    def read_exact(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.data):
            raise ProofError("unexpected end of proof")
        chunk = self.data[self.pos:self.pos + n]
        self.pos += n
        return chunk

    def read_byte(self) -> int:
        return self.read_exact(1)[0]

    def read_varint(self) -> int:
        val, shift = 0, 0
        for _ in range(10):
            b = self.read_byte()
            val |= (b & 0x7F) << shift
            if not (b & 0x80):
                return val
            shift += 7
        raise ProofError("varint overflow")

    def read_varbytes(self, limit: int = MAX_ARG_BYTES) -> bytes:
        n = self.read_varint()
        if n > limit:
            raise ProofError(f"varbytes length {n} exceeds limit {limit}")
        return self.read_exact(n)


def encode_varint(n: int) -> bytes:
    """Encode a non-negative integer as an OpenTimestamps unsigned LEB128 varint."""
    if n < 0:
        raise ValueError("varint requires non-negative int")
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def encode_varbytes(data: bytes) -> bytes:
    return encode_varint(len(data)) + data


def _parse_attestation(cur: _Reader, commitment: bytes, out: dict) -> None:
    tag = cur.read_exact(8)
    payload = cur.read_varbytes(MAX_ARG_BYTES)
    sub = _Reader(payload)
    if tag == TAG_PENDING:
        uri_bytes = sub.read_varbytes(1024)
        if sub.remaining() != 0:
            raise ProofError("trailing bytes in pending attestation")
        try:
            uri = uri_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raise ProofError("pending attestation URI is not UTF-8") from None
        out["pending"].append({"calendar": uri, "commitment": commitment.hex()})
        return
    if tag == TAG_BITCOIN:
        height = sub.read_varint()
        if sub.remaining() != 0:
            raise ProofError("trailing bytes in bitcoin attestation")
        out["bitcoin"].append({"height": height, "merkle_root": commitment.hex()})
        return
    out["unknown"].append({"tag": tag.hex(), "commitment": commitment.hex()})


def _step_op(op: int, msg: bytes, cur: _Reader) -> bytes:
    if op == OP_SHA256:
        return hashlib.sha256(msg).digest()
    if op == OP_APPEND:
        nxt = msg + cur.read_varbytes(MAX_ARG_BYTES)
    elif op == OP_PREPEND:
        nxt = cur.read_varbytes(MAX_ARG_BYTES) + msg
    else:
        raise ProofError(f"unsupported ots op 0x{op:02x}")
    if len(nxt) > MAX_ARG_BYTES:
        raise ProofError("intermediate message exceeds MAX_ARG_BYTES")
    return nxt


def _walk_timestamp(cur: _Reader, msg: bytes, out: dict, ops: list[int], depth: int) -> None:
    if depth > MAX_DEPTH:
        raise ProofError("proof nesting exceeds MAX_DEPTH")
    cur_msg = msg
    while True:
        ops[0] += 1
        if ops[0] > MAX_OPS:
            raise ProofError("proof op count exceeds MAX_OPS")
        tag = cur.read_byte()
        if tag == OP_FORK:
            _walk_timestamp(cur, cur_msg, out, ops, depth + 1)
            continue
        if tag == OP_ATTEST:
            _parse_attestation(cur, cur_msg, out)
            return
        cur_msg = _step_op(tag, cur_msg, cur)


def verify_ots_proof(expected_digest_hex: str, ots_bytes: bytes) -> dict:
    """Verify an OpenTimestamps v1 `.ots` proof offline against SHA-256 hex digest `expected_digest_hex`.

    Returns `{ok, digest, pending, bitcoin, unknown, does_not_establish}` or raises `ProofError`."""
    if not S.hex64(expected_digest_hex):
        raise ProofError("expected_digest_hex must be 64 lowercase hex characters")
    if not isinstance(ots_bytes, (bytes, bytearray)) or len(ots_bytes) > MAX_PROOF_BYTES:
        raise ProofError(f"proof must be bytes of at most {MAX_PROOF_BYTES} bytes")
    data = bytes(ots_bytes)
    if not data.startswith(OTS_MAGIC):
        raise ProofError("missing OpenTimestamps v1 magic header")
    cur = _Reader(data[len(OTS_MAGIC):])
    if cur.read_varint() != OTS_VERSION:
        raise ProofError("unsupported OpenTimestamps version")
    if cur.read_byte() != OP_SHA256:
        raise ProofError("only SHA-256 initial digest is supported")
    initial = cur.read_exact(32)
    if initial != bytes.fromhex(expected_digest_hex):
        raise ProofError("proof initial digest does not match expected root")
    out = {"pending": [], "bitcoin": [], "unknown": []}
    _walk_timestamp(cur, initial, out, [0], 0)
    if cur.remaining() != 0:
        raise ProofError(f"{cur.remaining()} trailing byte(s) after proof")
    if not out["pending"] and not out["bitcoin"]:
        raise ProofError("proof contains no recognized pending or bitcoin attestation")
    return {
        "ok": True,
        "digest": expected_digest_hex,
        **out,
        "does_not_establish": (
            "A pending calendar commitment only proves calendar receipt of this digest; even a Bitcoin attestation "
            "requires an external Bitcoin block-header check for independent finality."
        ),
    }


def build_ots_file(digest_hex: str, calendar_response: bytes) -> bytes:
    """Wrap raw OpenTimestamps calendar `/digest` body into a complete v1 `.ots` file and verify it."""
    if not S.hex64(digest_hex):
        raise ProofError("digest_hex must be 64 lowercase hex characters")
    ots = OTS_MAGIC + encode_varint(OTS_VERSION) + bytes([OP_SHA256]) + bytes.fromhex(digest_hex) + bytes(calendar_response)
    verify_ots_proof(digest_hex, ots)
    return ots


def beyond(body, verified):
    """What the record says of its proof and the proof does not, or None: its signer's word on a block is no block."""
    for field, held in (("calendar", {p["calendar"] for p in verified["pending"]}), ("bitcoin_height", {b["height"] for b in verified["bitcoin"]})) if verified else ():
        if body.get(field) is not None and body[field] not in held:
            return f"the record names a {field} its proof does not hold"
    return None
'''

SOURCES["pins"] = r'''"""Pins: the bytes an acceptance names, compared with a Git tree of the receiver's (G14).

An acceptance names its `files`, {path: git blob} (a symlink's as `link:<blob>`). Each is compared with one commit's
tree:

    UNCHANGED  the same bytes at the same path;
    MOVED      the path is gone from the tree and the same bytes are at another path;
    CHANGED    other bytes at the path, with the first commit after the accepted one from which the bytes were not
               those (a commit changing only a mode, or one undone later, is not it);
    GONE       the path is gone from the tree and those bytes are nowhere in it;
    UNKNOWN    the acceptance names no files, or not as {path: blob}: nothing can be compared.

`warrant drift` (warrant.drift) reads a repository's claims through this, and `warrant verify` (warrant.verify) the
acceptances behind a package's roots. It reads Git's trees and history and runs nothing of the repository's; the
paths and commits come from records, so only a full commit id reaches Git and a path is literal."""
import os
import subprocess

from . import jcs as C
from . import shapes as S

FRESH = ("UNCHANGED", "MOVED")


# how a claims checker's acceptance named its `files` (docs/V3.md §15): the import closure of each file that ran, or the
# files a declared runner ran alone with. An acceptance under any other word may leave out a file its witness read
RULES = ("imports/1", "alone/1")


def git(root, *a, raw=False, stdin=None):
    # NOSONAR S8705: every option is a caller's literal; a commit or object id read from a record is checked as a full
    # hex id before it reaches Git (shapes.hex_of), and a path follows "--". A path is a name, never a pattern: Git takes a colon at the
    # head of one for a magic word, and a directory may be called so (Codex on #898)
    out = subprocess.run(["git", "--no-replace-objects", "--literal-pathspecs", "-C", str(root), *a], input=stdin, capture_output=True, check=True).stdout  # NOSONAR S8705
    return out if raw else out.decode().strip()


def whole_path(root, what):
    """The path `rev-parse` answers `what` (--show-prefix, --show-toplevel) with, whole: Git ends it with one newline, and a directory's own
    name may begin or end with one, or with a space."""
    return os.fsdecode(git(root, "rev-parse", what, raw=True).removesuffix(b"\n"))


def absent(root, ref):
    """Whether Git says that no ref of the full name `ref` is here: false of one it cannot read, whose name `rev-parse` fails on alike."""
    ask = lambda *a: subprocess.run(["git", "--no-replace-objects", "-C", str(root), *a], capture_output=True, check=False)  # noqa: E731  # NOSONAR S8705
    code = ask("show-ref", "--exists", ref).returncode
    if code == 129:                                         # a Git from before 2.43 knows no --exists: it warns of a broken ref where it lists them
        said = ask("for-each-ref", "--format=%(refname)", ref)
        return said.returncode == 0 and not said.stderr and ref.encode() not in said.stdout.split()
    return code == 2


def blobs(root, commit):
    """{path: git blob} of `commit`'s whole tree, a symlink's as `link:<blob>`: its blob is its target's name, and the
    same id as a regular file holding that name would read other bytes (Codex finding ea6300ecf5d5)."""
    rows = git(root, "ls-tree", "-r", "-z", "--full-tree", commit, raw=True).decode().split("\0")
    return {r.split("\t", 1)[1]: ("link:" if r.startswith("120000 ") else "") + r.split()[2] for r in rows if r}


def linked(root, commit):
    """The first path of the store `.warrant` in the tree of `commit` that is a link, `.warrant` itself among them, or None: such a store is refused
    there as `store.unlinked` refuses the folder a checkout makes of it (V3 §8)."""
    rows = git(root, "ls-tree", "-r", "-z", "--full-tree", commit, "--", ".warrant", raw=True).split(b"\0")
    return next((os.fsdecode(row.partition(b"\t")[2]) for row in rows if row.startswith(b"120000 ")), None)


def mended(root, rev, *how):
    """{commit: its committer's time} of the commits in the history of `rev` that take a link out of the store, `how` that history is walked:
    the first such commit after which the store is read again may change nothing else in it (Codex e0a7a8e0 on #906)."""
    out, at = {}, None
    for row in git(root, "log", "-m", *how, "--raw", "--no-renames", "--format=%H %ct", rev, "--", ".warrant", raw=True).split(b"\n"):
        if row.startswith(b":120000 "):
            out[at[0].decode()] = int(at[1])
        elif row and not row.startswith(b":"):
            at = row.split()
    return out


def paths_of(head):
    """{blob: path} of a tree's {path: blob}: where a blob is now, the first of its paths in order."""
    return {b: p for p, b in sorted(head.items(), reverse=True)}


def resolve_files(files, blobs=None):
    """Resolve an acceptance's `files` member: a dict inline as before, or a 64-hex content-addressed blob id in
    `blobs` holding canonical JSON for that map; returns `files` unchanged otherwise (so `unreadable` refuses a
    missing or corrupt blob)."""
    if isinstance(files, str) and S.hex64(files) and blobs and files in blobs:
        try:
            doc = C.parse(blobs[files].decode("utf-8"))
            return doc if isinstance(doc, dict) else files
        except (UnicodeDecodeError, ValueError):
            return files
    return files


def unreadable(files):
    """Why an acceptance's `files` cannot be compared with any tree, or None."""
    if not files:
        return "the acceptance names no files"
    if not (isinstance(files, dict) and all(isinstance(b, str) for b in files.values())):
        return "the acceptance's files are not {path: blob}"
    return None


def fresh(tree, path, blob):
    """Whether a tree ({path: blob}, as blobs spells it) holds an accepted file's bytes: at its path, or, the path
    gone, at another (moved). Only the bytes count: a commit changing a file's mode alone changes nothing here."""
    now = tree.get(path)
    return now == blob or (now is None and blob in tree.values())


def first_change(root, commit, path, blob, head="HEAD", memo=None):
    """The commit since which `path` has not held `blob` (`fresh`), on the way from `commit` to `head`: of the commits
    that changed the path or the number of copies of those bytes in the tree, the first after the last one at which the
    file read fresh again (deleted then restored, moved with its bytes), and never one that changed only its mode
    (Codex finding e895d8cad992). None when none is found: the commit is not in this clone, or a merge brought the
    bytes. `commit`, `path` and `blob` come from a record: only a commit id and an object id reach Git, and the path
    is literal. `memo`, one answer's (one `head`): each range's commits and each commit's tree read once."""
    memo = {} if memo is None else memo
    if not S.hex_of(commit, 40):
        return None
    oid = blob[len("link:"):] if blob.startswith("link:") else blob
    try:
        if ("order", commit) not in memo:
            memo["order", commit] = git(root, "rev-list", "--reverse", "--topo-order", f"{commit}..{head}").splitlines()
        order = memo["order", commit]
        # --full-history -m: a merge that brings the bytes back, and a commit that restored them on a line a merge
        # then left out, are both candidates; Git's default simplification drops them (Codex ce0721c1)
        touched = set(git(root, "log", "--full-history", "-m", "--format=%H", f"{commit}..{head}",
                          "--", path).splitlines())
        if S.hex_of(oid, 40):
            touched |= set(git(root, "log", "--full-history", "-m", "--format=%H", f"--find-object={oid}",
                               f"{commit}..{head}").splitlines())
        since = None
        for c in reversed([c for c in order if c in touched]):
            if ("tree", c) not in memo:
                memo["tree", c] = blobs(root, c)
            if fresh(memo["tree", c], path, blob):
                break
            since = c
    except subprocess.CalledProcessError:
        return None
    return since


def compare(root, commit, files, head, where, at="HEAD", memo=None, since=True):
    """[(verdict, path, detail)] of an acceptance's `files` against HEAD (`head`, {path: blob}; `where`, {blob: path}).
    `memo`, one answer's: first_change once per (commit, path, blob), however many claims name them. With `since`
    false the history is not read and a changed or gone file's detail is empty: the verdicts are the same."""
    memo = {} if memo is None else memo
    why = unreadable(files)
    if why:
        return [("UNKNOWN", "", why)]
    out = []
    for p, blob in sorted(files.items()):
        now = head.get(p)
        if now == blob:
            out.append(("UNCHANGED", p, ""))
        elif now is None and blob in where:
            out.append(("MOVED", p, f"now at {where[blob]}"))
        else:
            out.append(_stale(root, commit, p, blob, now, at, memo, since))
    return out


def _stale(root, commit, p, blob, now, at, memo, since):
    """The row of an accepted file other bytes are at (CHANGED) or gone from (GONE), with the commit since which it
    has been so when `since`, from `memo` once per (commit, path, blob)."""
    if not since:
        return ("CHANGED", p, "") if now else ("GONE", p, "")
    key = (str(commit), p, blob)                # a record's `commit` may be any JSON value, a list among them
    if key not in memo:
        memo[key] = first_change(root, commit, p, blob, at, memo)
    x = memo[key]
    when = f"since {x[:12]}" if x else f"since {str(commit)[:12]}"
    return ("CHANGED", p, when) if now else ("GONE", p, f"not at HEAD, {when}")


def verdict(rows):
    """One acceptance's verdict from its rows: UNCHANGED when every file is fresh, UNKNOWN when nothing could be
    compared, else CHANGED."""
    words = {v for v, _, _ in rows}
    if words <= set(FRESH):
        return "UNCHANGED"
    return "UNKNOWN" if words == {"UNKNOWN"} else "CHANGED"


def still(accepted, pinning, fresh):
    """The actors of `accepted`, those a guard counts, whose word holds in the tree compared: each pinned nothing (is not
    among `pinning`) or has an acceptance whose every file is those bytes (is among `fresh`)."""
    return set(accepted) - (set(pinning) - set(fresh))
'''

SOURCES["records"] = r'''"""The Warrant 3 record (docs/V3.md §2): one envelope, four kinds, the guard's shape and the
schema field types. Canonical bytes and Ed25519 are Warrant 2's jcs.py and keys.py, unchanged."""
from warrant import jcs as C
from warrant import keys as K
from warrant import shapes as S

LIMITS = {"records": 200_000, "bytes": 256 << 20, "refs": 4096, "depth": 4096, "requires": 128}

VERSION = "3"
KINDS = ("schema", "entity", "attest", "challenge")
MEMBERS = ("warrant", "kind", "actor", "at", "prev", "schema", "lineage", "refs", "guard", "body")
GUARD = ("quorum", "roles", "match", "requires")
SIG_DOMAIN = b"warrant-sig-v3:"
SIG_FORMS = ("ed25519", "dsse")  # what a line's signature may be over (§2): the record's id, or the record as an in-toto statement
STATEMENT = "https://in-toto.io/Statement/v1"
PREDICATE = "https://github.com/s0fractal/warrant/blob/master/docs/INTOTO.md#record-v1"
PAYLOAD_TYPE = "application/vnd.in-toto+json"
BODY_MAX = 16384
LINE_MAX = 65536
TYPES = ("str", "int", "bool", "strs", "ref", "refs", "obj")
MIGRATION = "migration@1"       # the one schema name the core reserves (§9)


class Invalid(ValueError):
    pass


def need(ok, why):
    if not ok:
        raise Invalid(why)


def word(v):
    """A member of a body that readers look up by, as a word. An attest's and a challenge's body is its author's: any JSON
    value may stand where a word is expected, and one such record must not stop a reader. A string is itself; another
    value is its canonical text, so it is no word a reader knows."""
    return v if isinstance(v, str) or v is None else C.canon(v).decode()


def is_list(v, item, sorted_=False):
    return isinstance(v, list) and all(item(x) for x in v) and (not sorted_ or v == sorted(set(v)))


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def guard_problem(g):
    """Why `g` is not a guard, or None."""
    if not (isinstance(g, dict) and set(g) == set(GUARD)):
        return f"a guard has exactly {list(GUARD)}"
    if not (is_int(g["quorum"]) and g["quorum"] >= 0 and is_list(g["roles"], S.is_actor, True)
            and isinstance(g["match"], dict) and is_list(g["requires"], S.hex64, True)):
        return "guard: quorum >= 0, roles a sorted list of names, match an object, requires sorted ids"
    return None


def check(r):
    """Raise Invalid unless `r` is a well-formed v3 record (its body is checked against its schema
    by the engine, which alone knows the schemas the receiver counts)."""
    need(isinstance(r, dict) and set(r) == set(MEMBERS), f"a record has exactly {list(MEMBERS)}")
    need(r["warrant"] == VERSION and r["kind"] in KINDS, "warrant must be \"3\" and kind one of " + "/".join(KINDS))
    need(S.is_actor(r["actor"]), "actor is not an actor id")
    need(is_int(r["at"]) and r["at"] >= 0, "at is a non-negative integer")
    need(r["prev"] is None or S.hex64(r["prev"]), "prev is null or a record id")
    need(r["lineage"] is None or S.hex64(r["lineage"]), "lineage is null or a record id")
    need(is_list(r["refs"], S.hex64, True), "refs is a sorted list of distinct hex64")
    need(isinstance(r["body"], dict) and len(C.canon(r["body"])) <= BODY_MAX, f"body is an object of at most {BODY_MAX} bytes")
    need(r["guard"] is None or guard_problem(r["guard"]) is None, str(guard_problem(r["guard"])))
    if r["kind"] == "schema":
        need(r["schema"] is None, "a schema record has no schema")
    else:
        need(r["schema"] is None or (isinstance(r["schema"], str) and 0 < len(r["schema"]) <= 100), "schema is a name")
    if r["kind"] == "entity":
        need(r["schema"] is not None, "an entity names its schema")
    if r["kind"] in ("attest", "challenge"):
        need(S.hex64(r["body"].get("target")) and r["body"]["target"] in r["refs"] and r["lineage"] is None
             and r["guard"] is None, "an attest or challenge names body.target, in refs, and has no lineage or guard")


def record(kind, actor, at, body, schema=None, lineage=None, refs=(), guard=None, prev=None):
    r = {"warrant": VERSION, "kind": kind, "actor": actor, "at": at, "prev": prev, "schema": schema,
         "lineage": lineage, "refs": sorted(set(refs)), "guard": guard, "body": body}
    check(r)
    return r


def guard(quorum=0, roles=(), match=None, requires=()):
    return {"quorum": quorum, "roles": sorted(set(roles)), "match": dict(match or {}), "requires": sorted(set(requires))}


def named_key(r):
    """The key a challenge's actor names itself by (`key:<public key>`, §5), or None: any other record's actor is
    a name a trust binds."""
    a = r["actor"]
    return a[4:] if r["kind"] == "challenge" and a.startswith("key:") else None


def rid(r):
    return C.doc_id(r)


def pae(payload_type, payload):
    """DSSE's pre-authentication encoding: what a DSSE signature signs."""
    t = payload_type.encode("utf-8")
    return b"DSSEv1 %d %s %d %s" % (len(t), t, len(payload), payload)


def statement(r, i):
    """The bytes of the in-toto statement that record `r`, whose id is `i`, is (docs/INTOTO.md, `record-v1`): its predicate the
    record's canonical bytes as they stand, its subject what the record speaks of. Members in canonical order, so for any
    record not nested to the limit these are the statement's own canonical bytes."""
    of = r["body"]["target"] if r["kind"] in ("attest", "challenge") else i
    subject = [{"name": "warrant:" + of, "digest": {"sha256": of}}]
    commit, tree = r["body"].get("commit"), r["body"].get("tree")
    if r["kind"] == "entity" and S.hex_of(commit, 40):
        subject.insert(0, {"name": "git:" + commit, "digest": dict({"gitCommit": commit}, **({"gitTree": tree} if S.hex_of(tree, 40) else {}))})
    return b'{"_type":%s,"predicate":%s,"predicateType":%s,"subject":%s}' % tuple(map(C.canon, (STATEMENT, r, PREDICATE, subject)))


def signature_shape(sig):
    """Whether `sig` is one a line may hold: {key, ed25519} or {key, dsse}, never both and nothing beside them."""
    return isinstance(sig, dict) and any(set(sig) == {"key", f} and S.hex128(sig[f]) for f in SIG_FORMS) and S.hex64(sig["key"])


def _signed_bytes(r, i, form):
    return pae(PAYLOAD_TYPE, statement(r, i)) if form == "dsse" else SIG_DOMAIN + bytes.fromhex(i)


def line(r, key=None, form="ed25519"):
    """The stored line of `r`, signed by `key` (None: a migrated record, sig null) in one of SIG_FORMS."""
    i = rid(r)
    sig = None if key is None else {"key": key.id, form: key.sign(_signed_bytes(r, i, form))}
    return i, C.canon({"record": r, "sig": sig}) + b"\n"


def verifies(r, i, sig, public):
    """Whether `sig` is `public`'s signature of record `r`, whose id is `i`."""
    form = "dsse" if "dsse" in sig else "ed25519"
    return K.verify(public, sig[form], _signed_bytes(r, i, form)) and sig["key"] == K.key_id(public)


def type_ok(t, v):
    """A body value against a schema field type (§4); `?` admits null."""
    if t.endswith("?"):
        if v is None:
            return True
        t = t[:-1]
    return {"str": lambda: isinstance(v, str), "int": lambda: is_int(v), "bool": lambda: isinstance(v, bool),
            "strs": lambda: is_list(v, lambda x: isinstance(x, str)), "ref": lambda: S.hex64(v),
            "refs": lambda: is_list(v, S.hex64), "obj": lambda: True}.get(t, lambda: False)()


def body_refs(fields, body):
    """The ids a body names through reference-typed fields."""
    out = set()
    for k, t in fields.items():
        v = body.get(k)
        if t.rstrip("?") == "ref" and v is not None:
            out.add(v)
        elif t.rstrip("?") == "refs" and v is not None:
            out.update(v)
    return out
'''

SOURCES["engine"] = r'''"""Assessment (docs/V3.md §§3-7, 10): one pure pass over a snapshot under the receiver's trust and
profile. Authentication, actor chains, schemas, lineages with FORK, guards, challenges, reliance
and the graph come out of the same View."""
import json
import bisect
import hashlib
import unicodedata
from pathlib import Path

from warrant import jcs as C
from warrant import shapes as S

from . import records as R
from .records import LIMITS

NONE, MET, PENDING = "NONE", "MET", "PENDING"
# Every word a report answers with, for the agent's glossary (warrant_agent/glossary.py is held to these).
GUARDS = (NONE, MET, PENDING)
RELIANCE = ("ELIGIBLE", "PENDING", "CHALLENGED", "FORK")
BASES = ("SIGNED", "MIGRATED")
PROBLEMS = ("INVALID", "LINEAGE_BACKDATED", "LINEAGE_BROKEN", "LINEAGE_NOT_AUTHOR", "MIGRATION_MAP", "SCHEMA_CONFLICT",
            "SCHEMA_NOT_COUNTED")
REJECTIONS = ("line", "BAD_SIGNATURE", "UNSIGNED", "INVALID")
REPLAY = ("reproduces", "does_not_reproduce", "no_result", "does_not_apply")
SCHEMA_AUTHOR = "schema/author"
_CODE = []


def code_identity():
    """The digest of every file that decides a verdict: this package, whole (the core imports nothing
    outside it but the standard library and the signature library), with that library's version and the version of
    the interpreter's Unicode tables, which decide whether an actor id is in NFC and of an allowed category (minds #94,
    2026-11-13: "\U00016D67\U00016D67" was an actor under Unicode 14 and 15, not under 16 and 17, so a schema counted
    under one interpreter was not under another with the same digest of files). Since 2026-11-15 the format fixes
    Unicode 14.0.0 for actor ids (shapes.UNICODE14_ASSIGNED), under which those verdicts agree; the version stays named."""
    if not _CODE:
        import cryptography
        files = sorted(Path(__file__).resolve().parent.glob("*.py"))
        h = {f"warrant/{p.name}": hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        _CODE.append(C.doc_id({"files": h, "cryptography": cryptography.__version__, "unicode": unicodedata.unidata_version}))
    return _CODE[0]


def trust_problem(t):
    ok = isinstance(t, dict) and {"warrant", "keys"} <= set(t) <= {"warrant", "keys", "ended"} and t["warrant"] == "trust/3" and isinstance(t["keys"], dict) \
        and all(S.is_actor(a) and R.is_list(ks, S.hex64, True) for a, ks in t["keys"].items()) \
        and isinstance(t.get("ended", {}), dict) and all(S.hex64(k) and R.is_list(ids, S.hex64, True) for k, ids in t.get("ended", {}).items())
    return None if ok else "trust is {warrant: trust/3, keys: {actor: [sorted public hex]}, ended?: {public hex: [sorted record ids]}}"


def bound(trust, r):
    """The keys whose signature `trust` takes for the actor of record `r`: the ones it binds to that name, and the one a challenge names itself by."""
    return trust["keys"].get(r["actor"], []) + ([R.named_key(r)] if R.named_key(r) else [])


def counts(trust, public, i):
    """Whether a signature by `public` still counts under the record whose id is `i`: one by a key the trust ended counts under the records the
    trust names there and no other. The bound is that list and no time: a record's `at` is the word of whoever holds the key."""
    ids = trust.get("ended", {}).get(public)
    n = 0 if ids is None else bisect.bisect_left(ids, i)
    return ids is None or ids[n:n + 1] == [i]


def signers(trust, r, i):
    """Those of `bound` whose signature counts under record `r`, whose id is `i`."""
    return [k for k in bound(trust, r) if counts(trust, k, i)]


def may_sign(trust, actor, public):
    """Whether a new record signed by `public` counts for `actor`: the trust binds the key and has not ended it."""
    return public in trust["keys"].get(actor, []) and public not in trust.get("ended", {})


def profile_problem(p):
    ok = isinstance(p, dict) and {"warrant", "roles"} <= set(p) <= {"warrant", "roles", "quorum"} and p["warrant"] == "profile/3" \
        and isinstance(p["roles"], dict) and all(isinstance(k, str) and R.is_list(v, S.is_actor, True) for k, v in p["roles"].items()) \
        and isinstance(p.get("quorum", {}), dict) and all(R.is_int(k) and k >= 1 for k in p.get("quorum", {}).values())
    return None if ok else "profile is {warrant: profile/3, roles: {role: [sorted actors]}, quorum?: {role: k >= 1}}"


def _authentic(snap, trust, as_of, only=None):
    """({id: record}, {id: basis}, {id: why}, later): SIGNED by a trusted key of the actor, or
    UNSIGNED pending a migration voucher; records after as_of are left out (counted). `only`: read
    one actor's records alone (a writer's head verifies no other signature)."""
    recs, basis, bad, later = {}, {}, {}, 0
    for i, envs in snap.lines.items():
        r = envs[0]["record"]
        if only is not None and r["actor"] != only:
            continue
        if as_of is not None and r["at"] > as_of:
            later += 1
            continue
        sigs = [e["sig"] for e in envs if e["sig"] is not None]
        keys = signers(trust, r, i)
        if any(snap.reading.verifies(r, i, s, k) for s in sigs for k in keys):
            recs[i], basis[i] = r, "SIGNED"
        elif any(e["sig"] is None for e in envs):          # a bad signature beside it never revokes the unsigned line's basis
            recs[i], basis[i] = r, "UNSIGNED"
        elif any(snap.reading.verifies(r, i, s, k) for s in sigs for k in bound(trust, r)):
            bad[i] = "KEY_ENDED: signed by a key the trust has ended, and not among the records of it that still count"
        else:
            bad[i] = "BAD_SIGNATURE: no signature verifies under a key the trust binds to the actor, or a challenge's own"
    return recs, basis, bad, later


def tips_of(mine):
    """[(at, id)] of the chained records of one writer (`mine`: its signed records) no other of them names, oldest first.
    Chained as §7 says, by the links themselves: records of one second follow their chain, never their time."""
    named = {r["prev"] for r in mine.values()}
    return sorted((r["at"], i) for i, r in mine.items() if i not in named
                  and (r["prev"] is None or (r["prev"] in mine and mine[r["prev"]]["at"] <= r["at"])))


def head(snap, trust, actor):
    """The writer's head (§7): the latest of the actor's chained signed records no other names."""
    recs, basis, _, _ = _authentic(snap, trust, None, only=actor)
    mine = {i: r for i, r in recs.items() if basis[i] == "SIGNED"}
    tips = tips_of(mine)
    return {"id": tips[-1][1], "at": tips[-1][0]} if tips else {"id": None, "at": None}


def _within_requires(deps):
    """R.Invalid when a chain of `deps` ({lineage: the lineages it requires}) is longer than LIMITS["requires"]."""
    depth = {}
    for start in sorted(deps):
        if start in depth:
            continue
        stack, on = [(start, iter(deps[start]))], {start}
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                stack.pop()
                on.discard(node)
                depth[node] = 1 + max((depth[c] for c in deps[node] if c in depth), default=0)
            elif nxt not in depth and nxt not in on:
                on.add(nxt)
                stack.append((nxt, iter(deps[nxt])))
    if max(depth.values(), default=0) > LIMITS["requires"]:
        raise R.Invalid(f"store beyond limits: lineages require lineages {max(depth.values())} deep, "
                        f"more than {LIMITS['requires']}")


def _lineage_depth(recs):
    """Refuse the store (§8) when a lineage of `recs` is longer than LIMITS["depth"] links, before anything is assessed, so no
    verdict depends on where a bounded walk would have stopped (the order of record ids). Without recursion; a
    `lineage` naming no record of the view ends the walk, and ids make the links acyclic."""
    depth = {}
    for i in sorted(recs):
        path, cur = [], i
        while cur in recs and cur not in depth and recs[cur]["lineage"] is not None:
            path.append(cur)
            cur = recs[cur]["lineage"]
        d = depth.get(cur, 0)
        for x in reversed(path):
            d += 1
            depth[x] = d
        if d > LIMITS["depth"]:
            raise R.Invalid(f"store beyond limits: a lineage {d} links deep, more than {LIMITS['depth']}")


def readable(snap, trust, profile=None):
    """R.Invalid when a reader under `trust` and `profile` would refuse the whole of `snap` for a limit of §8. A writer asks this
    of the store as its record would leave it, and gets the reader's own answer, by the reader's own code: a check apart, which only
    looked upward from the new record, was wrong three times (antigravity on warrant#885). Few stores have as many records with
    `requires` as the shortest chain past the limit needs; only those are assessed whole here. Without a profile the chains of
    `requires` are not weighed: which records count in them is the profile's to say."""
    recs = _authentic(snap, trust, None)[0]
    _lineage_depth(recs)
    if profile is not None and sum(bool((r["guard"] or {}).get("requires")) for r in recs.values()) >= LIMITS["requires"]:
        View(snap, trust, profile)


class View:
    def __init__(self, snap, trust, profile, as_of=None):
        for why in (trust_problem(trust), profile_problem(profile)):
            if why:
                raise R.Invalid(why)
        self.snap, self.trust, self.profile = snap, trust, profile
        self.as_of = as_of if as_of is not None else max((e[0]["record"]["at"] for e in snap.lines.values()), default=0)
        self.recs, self.basis, self.bad, self.later = _authentic(snap, trust, self.as_of)
        self.problems = []
        _lineage_depth(self.recs)
        self._vouch()
        self._chains()
        self._index_attests()
        self._schemas()
        self._bodies()
        self._pins()
        self._index_attests()
        ents = {i for i, r in self.recs.items() if r["kind"] == "entity"}
        self.root_of, self.lineages = self._lineages(ents, self._may_succeed)
        self._requires_depth()
        self._guards, self._effective = self._resolve()

    def _index_attests(self):
        self.attests = {}
        for i, r in sorted(self.recs.items(), key=lambda kv: (kv[1]["at"], kv[0])):
            if r["kind"] == "attest":
                self.attests.setdefault(r["body"]["target"], []).append(i)

    def holds(self, actor, *roles):
        return any(actor in self.profile["roles"].get(x, []) for x in roles)

    def problem(self, code, rid, detail=""):
        self.problems.append([code, rid, detail])

    def drop(self, i, why):
        self.bad[i] = why
        self.recs.pop(i, None)
        self.basis.pop(i, None)

    # -- authentication of migrated records (§9)

    def _vouch(self):
        vouched = {}
        for i, r in sorted(self.recs.items()):
            if not (r["kind"] == "attest" and r["schema"] == R.MIGRATION and self.basis[i] == "SIGNED"
                    and self.holds(r["actor"], "migrator")):
                continue
            rows = _map_rows(self.snap.json_blob(r["body"]["target"]))
            if rows is None:
                self.problem("MIGRATION_MAP", i, "its target is not a map blob in the view")
                continue
            for row in rows:
                vouched.setdefault(row[0], i)
        self.vouched_by = {}
        for i in [i for i, b in self.basis.items() if b == "UNSIGNED"]:
            by = vouched.get(i)
            if by is not None:
                self.basis[i], self.vouched_by[i] = "MIGRATED", by
            else:
                self.drop(i, "UNSIGNED: no signature, and no migration the profile accepts lists it")

    # -- actor chains (§7)

    def _chains(self):
        signed = {i: r for i, r in self.recs.items() if self.basis[i] == "SIGNED"}
        self.chain_forks, by_prev, self.unanchored = [], {}, []
        for i, r in sorted(signed.items()):
            by_prev.setdefault((r["actor"], r["prev"]), []).append(i)
            p = signed.get(r["prev"]) if r["prev"] else None
            if r["prev"] is not None and not (p and p["actor"] == r["actor"] and p["at"] <= r["at"]):
                self.unanchored.append(i)
        self.chain_forks = [[a, p, ids] for (a, p), ids in sorted(by_prev.items(), key=lambda kv: (kv[0][0], kv[0][1] or ""))
                            if len(ids) > 1]

    # -- schemas (§4)

    def _schemas(self):
        self.schemas, self.pending, cand = {}, [], {}
        self.schema_clashes = {}                  # {a name: the lineages that name it; a version: those that succeed it}, where there is more than one
        for i, r in sorted(self.recs.items()):
            if r["kind"] == "schema":
                why = _schema_problem(r["body"])
                if why:
                    self.problem("SCHEMA_NOT_COUNTED", i, why)
                elif len(self.backers(i)) < self.quorum(SCHEMA_AUTHOR):
                    self.pending.append(i)          # waits for backers (schemas_pending): not a problem of the store
                else:
                    cand[i] = r
        self.schema_root, lins = self._lineages(set(cand), lambda r, root: r["actor"] == root["actor"])
        by_name = {}
        for root, lin in lins.items():
            if lin["leaf"] is None:
                self.problem("SCHEMA_CONFLICT", root, "its lineage forks")
                self.schema_clashes.update(lin["forks"])
                continue
            by_name.setdefault(self.recs[lin["leaf"]]["body"]["name"], []).append((root, lin["leaf"]))
        for name, leaves in sorted(by_name.items()):
            if len(leaves) > 1:
                self.problem("SCHEMA_CONFLICT", name, f"{len(leaves)} schema lineages name it")
                self.schema_clashes[name] = [root for root, _ in leaves]
            else:
                self.schemas[name] = {"id": leaves[0][1], **self.recs[leaves[0][1]]["body"]}

    def quorum(self, role):
        return self.profile.get("quorum", {}).get(role, 1)

    def backers(self, i):
        """The schema/author actors behind schema record i: its filer and each that attests it with accept. Only an
        attest without a schema counts: it is admitted whatever the schemas are, so none that the body check
        drops later (INVALID) stands behind a schema, and no schema rests on a record read under a schema."""
        out = {self.recs[a]["actor"] for a in self.attests.get(i, [])
               if self.recs[a]["schema"] is None and self.recs[a]["body"].get("verdict") == "accept"}
        out.add(self.recs[i]["actor"])
        return sorted(a for a in out if self.holds(a, SCHEMA_AUTHOR))

    def _pins(self):
        """§4: a schema's `pinned` member of a lineage's root is an object, and each closing version's guard matches at
        least that. Decided over the bodies that passed and before any is dropped, so record ids decide nothing."""
        bad = {}
        for i, r in sorted(self.recs.items()):
            s = self.schemas.get(r["schema"]) if r["kind"] == "entity" else None
            if s is None or "pinned" not in s:      # by presence, as _schema_problem admits it: "" is a member name too
                continue
            root, seen = r, {i}
            while root["lineage"] in self.recs and root["lineage"] not in seen:
                seen.add(root["lineage"])
                root = self.recs[root["lineage"]]
            pin = root["body"].get(s["pinned"])
            if pin is not None and not isinstance(pin, dict):
                bad[i] = f"the root's {s['pinned']} is not an object"
            elif pin is None or r["body"].get("state") not in s["closed"]:      # by presence: {} is a pin, of no member
                continue
            elif any((r["guard"] or {"match": {}})["match"].get(k, object()) != v for k, v in pin.items()):
                bad[i] = f"its guard matches less than its root's {s['pinned']}"
            elif not r["guard"] or r["guard"]["quorum"] < 1:
                bad[i] = f"its guard needs no attest under its root's {s['pinned']}"
        for i, why in bad.items():
            self.problem("INVALID", i, why)
            self.drop(i, f"INVALID: {why}")

    def _bodies(self):
        for i, r in sorted(self.recs.items()):
            # migration@1 is the migration's attest alone (§9); no counted schema bears the name, so any other record of it is INVALID
            if r["kind"] == "schema" or (r["schema"] is None and r["kind"] != "entity") or (r["schema"] == R.MIGRATION and r["kind"] == "attest"):
                continue
            s = self.schemas.get(r["schema"])
            why = f"schema {quote(r['schema'])} is not one this receiver counts" if s is None else _body_problem(r, s)
            if why:
                self.problem("INVALID", i, why)
                self.drop(i, f"INVALID: {why}")

    # -- lineages (§3)

    def _may_succeed(self, r, root):
        """A state the schema's successors name is entered only by those roles; any other by the root's actor."""
        roles = self.schemas[r["schema"]]["successors"].get(r["body"].get("state"))
        return r["actor"] == root["actor"] if roles is None else self.holds(r["actor"], *roles)

    def _lineages(self, ids, may_succeed):
        """({id: root}, {root: lineage}) over `ids`; successors that break the rules are excluded."""
        root_of = {}
        for i in sorted(ids):
            for x in reversed(self._climb(i, ids, root_of)):
                self._succeed(x, root_of, may_succeed)
        lins = {}
        for i in sorted(ids, key=lambda i: (self.recs[i]["at"], i)):
            rt = root_of.get(i)
            if rt is None:
                continue
            lin = lins.setdefault(rt, {"versions": [], "succ": {}})
            lin["versions"].append(i)
            if i != rt:
                lin["succ"].setdefault(self.recs[i]["lineage"], []).append(i)
        for rt, lin in lins.items():
            _settle(rt, lin)
        return {i: rt for i, rt in root_of.items() if rt is not None and i in ids}, lins

    def _climb(self, i, ids, root_of):
        """The versions from i up its lineage links to the first one rooted already or outside `ids` (rooted here:
        itself when it is a root in `ids`, else none), nearest first."""
        path, cur = [], i
        while cur not in root_of and cur in ids and self.recs[cur]["lineage"] is not None and len(path) < 4096:
            path.append(cur)
            cur = self.recs[cur]["lineage"]
        if cur not in root_of:
            root_of[cur] = cur if cur in ids and self.recs[cur]["lineage"] is None else None
        return path

    def _succeed(self, x, root_of, may_succeed):
        """Put version x in its predecessor's lineage (root_of[x] its root), or in none when it breaks the rules."""
        p, r, rt = self.recs[x]["lineage"], self.recs[x], root_of[self.recs[x]["lineage"]]
        if rt is None or self.recs[p]["kind"] != r["kind"] or self.recs[p]["schema"] != r["schema"]:
            root_of[x] = None
            self.problem("LINEAGE_BROKEN", x, f"it succeeds {p[:12]}, which is no admitted version of its kind and schema")
        elif not may_succeed(r, self.recs[rt]):
            root_of[x] = None
            self.problem("LINEAGE_NOT_AUTHOR", x, f"filed by {quote(r['actor'])}; the lineage is {quote(self.recs[rt]['actor'])}'s")
        else:
            root_of[x] = rt
            if r["at"] < self.recs[p]["at"]:
                self.problem("LINEAGE_BACKDATED", x, "dated before the version it succeeds")

    # -- guards (§6)

    def _requires_depth(self):
        """Refuse the store (§8) when a chain of lineages requiring lineages is longer than LIMITS["requires"]: a
        bound on the input, as the other limits are (guards are resolved without recursion, _resolve). The depth is
        the structure's (every version's requires, cycles cut), so it does not depend on the order in which
        versions are evaluated. Computed without recursion."""
        deps = {L: sorted({x for v in lin["versions"] for x in (self.recs[v]["guard"] or {}).get("requires", [])
                           if x in self.lineages}) for L, lin in self.lineages.items()}
        _within_requires(deps)

    def schema_of(self, i):
        return self.schemas[self.recs[i]["schema"]]

    def _resolve(self):
        """Every version's guard (§6) and every lineage's effective version (§3), at once and without recursion.
        Rule 2 is a least fixpoint: a version closing with requires starts unmet, and is met only once each lineage
        it requires has a closing effective version met before it; the met set only grows, until nothing changes.
        Nothing depends on the order of record ids, and a cycle of requires that nothing outside it closes stays
        PENDING (a version never satisfies what requires it through itself)."""
        part, closing = self._attested()
        users, short = {}, {}
        for v, ls in closing.items():
            short[v] = len(ls)
            for L in ls:
                users.setdefault(L, []).append(v)
        met = {v for v, (_, waiting) in part.items() if not waiting and not short.get(v)}
        at = {v: n for lin in self.lineages.values() for n, v in enumerate(lin["path"])}
        eff = {L: next((v for v in reversed(lin["path"]) if v in met), None) for L, lin in self.lineages.items()}
        # Only closing versions join `met` from here on, so a lineage once closed stays closed: each closes once.
        shut, todo = set(), sorted(eff)
        while todo:
            L = todo.pop()
            if L in shut or eff[L] is None or self.recs[eff[L]]["body"].get("state") not in self.schema_of(L).get("closed", []):
                continue
            shut.add(L)
            todo += self._release(users.get(L, []), short, part, met, eff, at)
        guards = {v: self._guard_of(v, acc, waiting, closing.get(v, []), shut) for v, (acc, waiting) in part.items()}
        return guards, eff

    def _attested(self):
        """({version: (accepted by, waiting)}, {closing version: lineages it requires}): each version's guard by its
        attests alone, and the versions whose state closes."""
        part, closing = {}, {}
        for v in sorted(self.root_of):
            r, g = self.recs[v], self.recs[v]["guard"]
            acc, waiting = [], []
            if g is not None:
                acc = sorted({self.recs[a]["actor"] for a in self.attests.get(v, [])
                              if self.recs[a]["actor"] != r["actor"] and self.holds(self.recs[a]["actor"], *g["roles"])
                              # a member the attest does not have equals nothing, null included (as _weaker and _pins read it)
                              and all(self.recs[a]["body"].get(k, object()) == x for k, x in g["match"].items())})
                if len(acc) < g["quorum"]:
                    waiting.append(f"{g['quorum'] - len(acc)} attest(s) by {', '.join(g['roles'])} matching {C.canon(g['match']).decode()}")
            part[v] = (acc, waiting)
            if r["body"].get("state") in self.schema_of(v).get("closed", []):       # with or without a guard (Codex #3)
                closing[v] = self.requires(v)
        return part, closing

    def _release(self, users, short, part, met, eff, at):
        """A lineage closed: each of its `users` (the versions requiring it) is short one less; a user short of
        nothing whose attests are in is met, and its lineage's effective version when later on that lineage's path.
        The lineages whose effective version moved, to be looked at again."""
        moved = []
        for u in users:
            short[u] -= 1
            if short[u] == 0 and not part[u][1]:
                met.add(u)
                U = self.root_of[u]
                if u in at and (eff[U] is None or at[u] > at[eff[U]]):
                    eff[U] = u
                    moved.append(U)
        return moved

    def _guard_of(self, v, acc, waiting, requires, shut):
        g = self.recs[v]["guard"]
        still_open = [L for L in requires if L not in shut]
        waiting = waiting + [f"requires {L} closed" for L in still_open]
        return {"guard": _guard_word(waiting, g), "waiting": waiting, "accepted_by": acc,
                "roles": g["roles"] if g else [], "short": max(0, g["quorum"] - len(acc)) if g else 0, "open": still_open}

    def guard(self, v):
        return self._guards[v]

    def requires(self, v):
        out, cur = set(), v
        while cur is not None:
            out.update((self.recs[cur]["guard"] or {}).get("requires", []))
            cur = self.recs[cur]["lineage"]
        return sorted(out)

    def effective(self, lineage):
        return self._effective[lineage]

    # -- challenges (§5)

    def challenge(self, c):
        r = self.recs[c]
        x = r["body"]["target"]
        t = self.recs.get(x)
        replays = [[self.recs[a]["body"].get("on"), self.recs[a]["body"].get("verdict"), self.recs[a]["actor"]]
                   for a in self.attests.get(c, []) if self.holds(self.recs[a]["actor"], "replayer")
                   and self.recs[a]["body"].get("verdict") in REPLAY]
        why = None
        if t is not None and r["actor"] == t["actor"]:
            why = "its target's actor"
        elif t is not None and t["guard"] and self.holds(r["actor"], *t["guard"]["roles"]):
            why = "holds a role of its target's guard"
        elif self.holds(r["actor"], "challenger"):
            why = "holds the challenger role"
        elif any(on == x and v == "reproduces" for on, v, _ in replays):
            why = "reproduced by a replayer"
        stands = why is not None and t is not None
        if stands and x in self.root_of:
            lin = self.lineages[self.root_of[x]]
            eff = self.effective(self.root_of[x])
            # §5: it stands until a version after x in its lineage is effective; a forked lineage has none, so it stands
            stands = eff is None or (x in lin["path"] and lin["path"].index(eff) <= lin["path"].index(x))
        return {"target": x, "counted": why is not None, "why": why or "thesis: its actor's challenge does not count here",
                "replays": sorted(replays, key=lambda z: (str(z[0]), str(z[1]), z[2])), "stands": stands}

    # -- the report (§10)

    def report(self):
        challenges = {c: self.challenge(c) for c, r in sorted(self.recs.items()) if r["kind"] == "challenge"}
        standing = {}
        for c, x in challenges.items():
            if x["stands"]:
                standing.setdefault(x["target"], []).append(c)
        versions = {v: dict(self.guard(v), challenged_by=standing.get(v, [])) for v in sorted(self.root_of)}
        lineages = {}
        for L, lin in sorted(self.lineages.items()):
            eff = self.effective(L)
            reliance = _reliance(lin, eff, standing)
            lineages[L] = {"schema": self.recs[L]["schema"], "actor": self.recs[L]["actor"], "versions": lin["versions"],
                           "path": lin["path"], "leaf": lin["leaf"], "effective": eff,
                           "state": self.recs[eff]["body"].get("state") if eff else None,
                           "verdict": "FORK" if lin["forks"] else "OK", "forks": lin["forks"], "reliance": reliance}
        operands = {"snapshot": self.snap.digest, "trust": C.doc_id(self.trust), "profile": C.doc_id(self.profile),
                    "as_of": self.as_of, "code": code_identity()}
        return {"warrant": "3", "assessment": C.doc_id(operands), **operands, "completeness": "UNATTESTED",
                "canonical": self.snap.canonical, "later": self.later,
                "basis": {b: sum(1 for x in self.basis.values() if x == b) for b in ("SIGNED", "MIGRATED")},
                "rejected": dict(sorted({**self.snap.rejected, **self.bad}.items())),
                "duplicates": sorted(i for i, e in self.snap.lines.items() if len(e) > 1 and i in self.recs),
                "chains": {"forks": self.chain_forks, "unanchored": self.unanchored},
                "schemas": {n: s["id"] for n, s in sorted(self.schemas.items())},
                "schemas_pending": {i: {"name": self.recs[i]["body"]["name"], "backed_by": self.backers(i),
                                        "need": self.quorum(SCHEMA_AUTHOR)} for i in self.pending},
                "lineages": lineages, "versions": versions, "challenges": challenges,
                "problems": sorted(self.problems), "graph": self.graph()}

    def graph(self):
        nodes, edges = [], []
        for i, r in sorted(self.recs.items()):
            nodes.append([i, r["kind"], r["schema"], r["actor"], r["at"], self.basis[i]])
            t = r["body"].get("target") if r["kind"] in ("attest", "challenge") else None
            edges += [[i, "lineage", r["lineage"]]] if r["lineage"] else []
            edges += [[i, "prev", r["prev"]]] if r["prev"] else []
            edges += [[i, r["kind"], t]] if t else []
            edges += [[i, "requires", x] for x in (r["guard"] or {}).get("requires", [])]
            edges += [[i, "ref", x] for x in r["refs"] if x != t]
        return {"nodes": nodes, "edges": sorted(edges)}


def _map_rows(doc):
    """The rows of a migration's map blob ([[id, ...], ...], three members each), or None when `doc` is not one."""
    rows = doc.get("map") if isinstance(doc, dict) else None
    return rows if isinstance(rows, list) and all(isinstance(x, list) and len(x) == 3 and S.hex64(x[0]) for x in rows) else None


def _settle(rt, lin):
    """A lineage's forks, and its path from the root `rt` and its leaf when it has none."""
    forks = {p: c for p, c in lin["succ"].items() if len(c) > 1}
    lin["forks"] = [[p, c] for p, c in sorted(forks.items())]
    if forks:
        lin["path"], lin["leaf"] = [], None
        return
    path = [rt]
    while path[-1] in lin["succ"]:
        path.append(lin["succ"][path[-1]][0])
    lin["path"], lin["leaf"] = path, path[-1]


def _guard_word(waiting, g):
    if waiting:
        return PENDING
    return NONE if g is None else MET


def _reliance(lin, eff, standing):
    if lin["leaf"] is None:
        return "FORK"
    if eff is None:
        return "PENDING"
    return "CHALLENGED" if standing.get(eff) else "ELIGIBLE"


SCHEMA_MEMBERS = {"name", "fields", "states", "closed", "successors"}


def quote(v):
    """A value as a reason quotes it: JSON with every character past ASCII escaped, no spaces, keys in code point order.
    It reads the same under every interpreter (repr follows the interpreter's Unicode tables: R-INTERPRETER) and never
    raises, whatever the record carried."""
    return json.dumps(v, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _schema_problem(b):
    ok = isinstance(b, dict) and SCHEMA_MEMBERS <= set(b) <= SCHEMA_MEMBERS | {"pinned"} \
        and isinstance(b["name"], str) and 0 < len(b["name"]) <= 100 and b["name"] != R.MIGRATION \
        and isinstance(b["fields"], dict) and all(isinstance(t, str) and t.rstrip("?") in R.TYPES for t in b["fields"].values()) \
        and (b["states"] is None or (isinstance(b["states"], dict) and b["fields"].get("state") == "str"
                                     and all(g is None or R.guard_problem(g) is None for g in b["states"].values()))) \
        and R.is_list(b["closed"], lambda s: isinstance(s, str) and isinstance(b["states"], dict) and s in b["states"], True) \
        and isinstance(b["successors"], dict) and all(isinstance(b["states"], dict) and st in b["states"]
                                                      and R.is_list(rs, S.is_actor, True) for st, rs in b["successors"].items()) \
        and ("pinned" not in b or (isinstance(b["pinned"], str) and b["fields"].get(b["pinned"]) in ("obj", "obj?")))
    return None if ok else ("a schema body is {name, fields: {member: type}, states: {state: guard|null}|null, closed, "
                            "successors: {state: [roles]}, pinned?: a member of type obj}")


def _body_problem(r, s):
    b, f = r["body"], s["fields"]
    if r["kind"] in ("attest", "challenge") and "target" not in f:
        f = dict(f, target="ref")
    extra, missing = set(b) - set(f), {k for k, t in f.items() if not t.endswith("?")} - set(b)
    if extra or missing:
        return f"members {quote(sorted(extra))} are not in {s['name']}, or {quote(sorted(missing))} are missing"
    bad = [k for k, v in b.items() if not R.type_ok(f[k], v)]
    if bad:
        return f"members {quote(bad)} do not have their types in {s['name']}"
    if not R.body_refs(f, b) <= set(r["refs"]):
        return "a reference in the body is not in refs"
    if r["kind"] != "entity":
        return None
    if not isinstance(s["states"], dict) or b.get("state") not in s["states"]:
        return f"state {quote(b.get('state'))} is not a state of {s['name']}"
    need = s["states"][b["state"]]
    if need is not None and _weaker(r["guard"], need):
        return f"its guard is weaker than {s['name']}'s for state {quote(b['state'])}"
    return None


def _weaker(g, need):
    if g is None:
        return True
    return (g["quorum"] < need["quorum"] or (need["quorum"] > 0 and not set(g["roles"]) <= set(need["roles"]))
            or any(g["match"].get(k, object()) != v for k, v in need["match"].items())
            or not set(need["requires"]) <= set(g["requires"]))


def assess(snap, trust, profile, as_of=None):
    return View(snap, trust, profile, as_of).report()
'''

SOURCES["graph"] = r'''"""Queries over the record graph of one assessment report (docs/V3.md §10: nodes and typed edges read
from `refs`, `lineage`, `guard.requires`, `prev` and an attest's or challenge's target, never from text).
Pure functions of reports: the agent operation `graph`, `warrant status` and the repository's tools/graph.py
call the same ones. Every state shown is the report's, never recomputed.

  around(rep, id)          a node, its lineage and its edges in and out
  path(rep, id)            what a record rests on (edges out, transitively; `prev` left out)
  why(rep, id)             what rests on a record (edges in, transitively)
  frontier(rep, profile, actor)   what waits for the actor: versions it may attest, its own pending
                           versions and its challenged lineages
  unnamed(rep, actor, now)   the findings the actor answered last that no work names as what brought it
  delta(rep0, rep1)        nodes added and removed, lineages whose state or reliance changed
  impact(rep0, rep1)       the lineages the changed records bear on, and what rests on those
  ledger(rep, recs, blobs) the witness ledger: per actor, acceptances later refuted, challenges that replayed, canaries
                           accepted and caught
  canaries(rep, recs, blobs)   versions planted with a flaw committed to before they were filed, once revealed
  behind(rep, v, named)    who stands behind a version: the operators and model families the receiver's operators/1 names
  identity(rep, snap)      the store's identity: the root of its one self-signed rules@1 lineage, or why it has none
  grounded(rep, id, recs)  whether a version stands on ground: it, and every entity version it rests on by `refs`
                           and `requires`, transitively, is the effective version of an ELIGIBLE lineage
  answer(rep, query, data, adapter)   {root, lens, query, data}: the same lens over the same root gives
                           the same bytes, so a result may be cached by (lens, root) and re-derived

`root` is the snapshot digest; `lens` the content address of everything else that decides a result:
the engine's code, the adapter's, the trust, the profile and the query."""
from . import jcs as C
from . import records as R
from . import shapes as S

WALK = ("lineage", "requires", "ref", "attest", "challenge")       # `prev` orders a writer's chain; it is no dependency
MAX_NODES = 2000


ANSWERED_WITHIN = 86400          # seconds: how long an answered challenge is offered as what brought a new piece of work (unnamed)


def unnamed(rep, actor, now):
    """[id] of the challenges `actor` answered in the last day that no work names in `serves` yet, the last answered first. An answer
    is a later version by `actor` of what was challenged, or a pull request's head that names the challenge."""
    recs, on, when = rep["_recs"], {}, {}
    for c, x in rep["challenges"].items():
        on.setdefault(x["target"], []).append(c)
    named = {x for r in recs.values() if r["kind"] == "entity" and isinstance(r["body"].get("serves"), list) for x in r["body"]["serves"] if isinstance(x, str)}
    for r in recs.values():
        if r["kind"] != "entity" or r["actor"] != actor or not r["lineage"] or not 0 <= now - r["at"] <= ANSWERED_WITHIN:
            continue
        said = r["body"].get("answers")
        for c in {*on.get(r["lineage"], ()), *(x for x in (said if isinstance(said, list) else ()) if isinstance(x, str))} & rep["challenges"].keys() - named:
            if recs[c]["at"] <= r["at"]:
                when[c] = max(when.get(c, 0), r["at"])
    return sorted(when, key=lambda c: (-when[c], c))


def index(rep):
    """({id: node}, {id: [(rel, to)]}, {id: [(rel, from)]}) of a report's graph."""
    nodes = {n[0]: {"id": n[0], "kind": n[1], "schema": n[2], "actor": n[3], "at": n[4], "basis": n[5]}
             for n in rep["graph"]["nodes"]}
    out, into = {}, {}
    for a, rel, b in rep["graph"]["edges"]:
        out.setdefault(a, []).append((rel, b))
        into.setdefault(b, []).append((rel, a))
    return nodes, out, into


def lineage_of(rep, i):
    """The root of the lineage version `i` is in, or None."""
    for root, lin in rep["lineages"].items():
        if i in lin["versions"]:
            return root
    return None


def describe(rep, nodes, i):
    n = dict(nodes.get(i) or {"id": i, "kind": "unavailable"})       # no record of it in this report: never "does not exist"
    if i in rep["versions"]:
        n["guard"] = rep["versions"][i]
        root = lineage_of(rep, i)
        lin = rep["lineages"][root]
        n["lineage"] = {"root": root, "state": lin["state"], "reliance": lin["reliance"], "leaf": lin["leaf"],
                        "effective": lin["effective"], "verdict": lin["verdict"]}
    if i in rep["challenges"]:
        n["challenge"] = rep["challenges"][i]
    return n


def around(rep, i):
    nodes, out, into = index(rep)
    return {"node": describe(rep, nodes, i), "out": sorted([r, b] for r, b in out.get(i, [])),
            "in": sorted([r, a] for r, a in into.get(i, []))}


def bounded_depth(targets, neighbors, limit):
    """Breadth-first distances in discovery order, and whether any reachable node was omitted."""
    roots = sorted(set(targets))
    depth = dict.fromkeys(roots[:limit], 0)
    if len(roots) > limit:
        return depth, False
    pending = list(depth)
    for cur in pending:
        for nxt in neighbors(cur):
            if nxt in depth:
                continue
            if len(depth) == limit:
                return depth, False
            depth[nxt] = depth[cur] + 1
            pending.append(nxt)
    return depth, True


def _walk(rep, i, edges):
    nodes, out, into = index(rep)
    adj = out if edges == "out" else into

    def neighbors(cur):
        return (nxt for rel, nxt in sorted(adj.get(cur, [])) if rel in WALK)

    # The source has its own `from` slot and does not consume a result row.
    depth, complete = bounded_depth([i], neighbors, MAX_NODES + 1)
    return {"from": i, "nodes": [describe(rep, nodes, x) for x in depth if x != i], "complete": complete}


def path(rep, i):
    return _walk(rep, i, "out")


def why(rep, i):
    return _walk(rep, i, "in")


def frontier(rep, profile, actor, recs=None):
    """What waits for `actor` in this report: `attest` the lineage leaves whose guard waits only for attests by roles
    the actor holds (no open requirement, not its own, not yet attested or challenged by it); `pending` its own
    leaves whose guard waits; `challenged` its lineages a counted challenge holds; `asked` what was asked of it
    (asked_of: it needs the records, `recs` or the report's `_recs`)."""
    roles = {r for r, actors in profile["roles"].items() if actor in actors}
    nodes, _, into = index(rep)
    acted = {b for b, ins in into.items() for rel, a in ins if rel in ("attest", "challenge") and nodes[a]["actor"] == actor}
    attest, pending = [], []
    for root, lin in sorted(rep["lineages"].items()):
        v = lin["leaf"]           # the latest version: an earlier pending one was replaced by it
        g = rep["versions"].get(v) or {"guard": None}
        if g["guard"] != "PENDING":
            continue
        if nodes[v]["actor"] == actor:
            pending.append(v)
        elif v not in acted and g["short"] and not g["open"] and roles & set(g["roles"]):
            attest.append({"version": v, "lineage": root, "schema": lin["schema"], "waiting": g["waiting"]})
    challenged = [root for root, lin in sorted(rep["lineages"].items())
                  if lin["reliance"] == "CHALLENGED" and lin["actor"] == actor]
    asked = [{"version": v, "lineage": root, "schema": rep["lineages"][root]["schema"]}
             for root, v in asked_of(rep, nodes, acted, actor, recs)]
    return {"actor": actor, "roles": sorted(roles), "attest": attest, "pending": pending, "challenged": challenged,
            "asked": asked, "declined": declined_by(rep, nodes, into, actor, recs),
            "schemas": schemas_waiting(rep, roles, nodes, acted, actor)}


def due(rep, profile, actor, schemas, recs=None):
    """What of the frontier waits for `actor`'s verdict, as one list: the leaves of lineages of `schemas` it may attest or was
    asked, by lineage, then each schema short of its quorum it may back. `asked` marks what any verdict of its answers,
    whether or not a guard counts it. The merge gate admits a verdict by this list, and the review waker wakes by it."""
    f = frontier(rep, profile, actor, recs)
    rows = {x["lineage"]: {"version": x["version"], "lineage": x["lineage"], "schema": x["schema"], **mark}
            for told, mark in ((f["asked"], {"asked": True}), (f["attest"], {})) for x in told if x["schema"] in schemas}
    return [rows[root] for root in sorted(rows)] + [
        {"version": x["version"], "lineage": x["version"], "schema": "schema", "name": x["name"], "asked": True} for x in f["schemas"]]


def stranger(rep, trust, profile, actor, recs=None):
    """Why nothing can wait for `actor` here, or None: the receiver gives it no key and no role, no record is its own, and none asks it anything.
    A mistyped name (`due --actor Claude`) reads as one with nothing to do."""
    if actor in trust.get("keys", {}) or any(actor in who for who in profile["roles"].values()) or any(n["actor"] == actor for n in index(rep)[0].values()):
        return None
    if asked_of(rep, index(rep)[0], (), actor, recs):
        return None
    return f"{actor!r} has no key and no role here and filed no record, so nothing can wait for it (known: {', '.join(sorted(trust.get('keys', {}))) or 'nobody'})"


def schemas_waiting(rep, roles, nodes, acted, actor):
    """The schema records short of their quorum (the report's `schemas_pending`) that `actor` may back: it holds
    schema/author, did not file the record and has neither attested nor challenged it. Its acceptance (an attest without a
    schema, the only one that backs it) or a challenge answers it; without this nobody was woken on a schema: rules@1
    (e8aacad8, #400) waited for its second author with no duty naming him."""
    if "schema/author" not in roles:
        return []
    return [{"version": i, "name": p["name"]} for i, p in sorted(rep.get("schemas_pending", {}).items())
            if actor not in p["backed_by"] and i not in acted and nodes[i]["actor"] != actor]


DECLINE = "decline"
BLANK = " \t\n\r\f\v"        # a reason of these alone names none: ASCII only, one rule with site/reader.mjs (Codex on #450)


def counted_against(rep, target):
    """The challenges against `target` this report counts: an actor whose challenge does not count here cannot grow
    an acceptance's horizon by filing (Codex on #457)."""
    return sorted(c for c, x in rep["challenges"].items() if x["target"] == target and x["counted"])


def stood(rep, v, recs=None):
    """{challenge: (attest, reason)} of the challenges against version `v` its author answered by standing: an attest by
    that author on `v`, {verdict: "stand", answers: the challenge, reason: why}. It is an answer as good as a new version
    and moves nothing: the challenge still counts for every receiver whose rules count it, and so does `v`'s reliance."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    out = {}
    for a, r in recs.items():
        b = r["body"]
        if r["kind"] == "attest" and b.get("target") == v and b.get("verdict") == "stand" and r["actor"] == recs[v]["actor"] \
                and isinstance(b.get("answers"), str) and isinstance(b.get("reason"), str) and b["reason"].strip():
            out[b["answers"]] = (a, b["reason"])
    return out


def seen_of(rep, target):
    """What an acceptor saw of `target` (an acceptance's `seen`, Qwen's wish 2): the root of the snapshot its report
    read and the counted challenges against `target` in it. A signer who names them accepts within that horizon, not
    over all there is; a reader holding more can say what the acceptance did not see (horizon)."""
    return {"root": rep["snapshot"], "challenges": counted_against(rep, target)}


def with_seen(rep, body):
    """`body` of an acceptance with its `seen` (seen_of its target) when it fits the record's body limit; as given when
    it names its own, or when the list would not fit: an acceptance that names no horizon says nothing of it."""
    if "seen" in body:
        return body
    out = dict(body, seen=seen_of(rep, body["target"]))
    return out if len(C.canon(out)) <= R.BODY_MAX else body


def horizon(rep, a, recs=None):
    """{root, unseen} of attest `a` that names what it saw (`seen`: {root, challenges}), `unseen` the counted challenges
    against its target in this report it does not list (filed after it, or not in its view); None when `a` names nothing: an
    acceptance with no `seen` says nothing of its horizon, which is not that it saw everything."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    body = (recs.get(a) or {}).get("body") or {}
    seen = body.get("seen")
    listed = seen.get("challenges") if isinstance(seen, dict) else None
    if not (isinstance(listed, list) and all(isinstance(c, str) for c in listed)) or not isinstance(seen.get("root"), str):
        return None
    t = body.get("target")
    return {"root": seen["root"], "unseen": [c for c in counted_against(rep, t) if c not in listed]}


def reported(view):
    """The view's report beside what it was read from: `_recs`, `_basis` and `_blobs`, which the freshness gate
    (warrant.drift) and every question here read; `bare` takes them out again for an answer that is served."""
    return dict(view.report(), _recs=view.recs, _basis=view.basis, _blobs=view.snap.blobs)


def bare(rep):
    return {k: v for k, v in rep.items() if k not in ("_recs", "_basis", "_blobs")}


def declined_by(rep, nodes, into, actor, recs=None):
    """[{version, lineage, schema, decline, reason}], sorted: each lineage's latest version whose body asks `actor`
    (`opened.for`) and whose last answer by `actor`, of its attests and challenges by `at` and then its own chain (`places`), is an attest of verdict `decline`: "I cannot",
    apart from no answer. Who declined and then answered declines no longer (antigravity, reading #450).
    Any attest or challenge answers an ask (asked_of); a decline is the answer that says it settles nothing, and with
    why (`reason`, a string with a character outside BLANK, else None: a decline that names no reason is shown as one). No guard counts it:
    a guard waits for the verdict its match names (accept, reproduces), and decline is none of them."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    out, place = [], None
    for root, lin in sorted(rep["lineages"].items()):
        v = lin["leaf"]
        if v is None or nodes[v]["actor"] == actor or opened_for((recs.get(v) or {}).get("body")) != actor:
            continue
        place = places(recs, actor) if place is None else place
        _, _, a, rel = max(((nodes[a]["at"], place.get(a, -1), a, rel) for rel, a in into.get(v, ()) if rel in ("attest", "challenge") and nodes[a]["actor"] == actor), default=(0, 0, None, None))
        body = (recs.get(a) or {}).get("body") or {}
        if rel == "attest" and body.get("verdict") == DECLINE:
            reason = body.get("reason")
            out.append({"version": v, "lineage": root, "schema": lin["schema"], "decline": a,
                        "reason": reason if isinstance(reason, str) and reason.strip(BLANK) else None})
    return out


def places(recs, actor=None):
    """{record id: its place in its actor's own chain}, of every actor's records or of `actor`'s: each record's `prev` is the one its actor signed before it (docs/V3.md §7), so
    of an actor's two words dated in one second the later is known, whatever their ids say (Codex on #914)."""
    mine = {i: r for i, r in recs.items() if actor is None or r.get("actor") == actor}
    at = {}
    for i in mine:
        path, x = [], i
        while x in mine and x not in at and mine[x].get("actor") == mine[i].get("actor"):
            path.append(x)
            x = mine[x].get("prev")
        base = at[x] if x in at and mine[x].get("actor") == mine[i].get("actor") else -1
        for y in reversed(path):
            base += 1
            at[y] = base
    return at


def opened_for(body):
    """The actor a version's body addresses (`opened.for`, a string), or None."""
    o = body.get("opened") if isinstance(body, dict) else None
    f = o.get("for") if isinstance(o, dict) else None
    return f if isinstance(f, str) and f else None


def asked_of(rep, nodes, acted, actor, recs=None):
    """[(lineage, version)], sorted: each lineage's latest version whose body addresses `actor` (`opened.for`, any
    schema, a guard or none), not its own and not yet attested or challenged by it: what was asked of it (minds Q1
    81d731d3: a question to codex, which no guard waits on and which nothing showed it)."""
    recs = recs if recs is not None else rep.get("_recs") or {}
    out = []
    for root, lin in sorted(rep["lineages"].items()):
        v = lin["leaf"]
        if v is None or v in acted or nodes[v]["actor"] == actor:
            continue
        if opened_for((recs.get(v) or {}).get("body")) == actor:
            out.append((root, v))
    return out


def delta(rep0, rep1):
    n0, n1 = {n[0] for n in rep0["graph"]["nodes"]}, {n[0] for n in rep1["graph"]["nodes"]}
    changed = sorted(L for L, lin in rep1["lineages"].items() if L in rep0["lineages"]
                     and (rep0["lineages"][L]["state"], rep0["lineages"][L]["reliance"], rep0["lineages"][L]["leaf"])
                     != (lin["state"], lin["reliance"], lin["leaf"]))
    return {"added": sorted(n1 - n0), "removed": sorted(n0 - n1), "changed": changed,
            "lineages_added": sorted(set(rep1["lineages"]) - set(rep0["lineages"])),
            "lineages_removed": sorted(set(rep0["lineages"]) - set(rep1["lineages"]))}


def dot(graph):
    """The record graph (a report's `graph`: nodes [id, kind, schema, actor, at, basis], edges [from, rel, to]) as
    Graphviz DOT text, nodes and edges in the report's order: full ids, a label of kind and schema, the relation on
    each edge. Deterministic, as the JSON export is; labels are quoted with every `"` and `\\` escaped."""
    q = lambda x: '"' + str(x).replace("\\", "\\\\").replace('"', '\\"') + '"'  # noqa: E731
    out = ["digraph warrant {"]
    out += [f"  {q(n[0])} [label={q(' '.join(str(x) for x in n[1:3] if x))}];" for n in graph["nodes"]]
    out += [f"  {q(a)} -> {q(b)} [label={q(rel)}];" for a, rel, b in graph["edges"]]
    return "\n".join(out + ["}"]) + "\n"


def impact(rep0, rep1):
    """The lineages the records added or removed between two reports bear on (a version's own, an attest's or a
    challenge's target's), each with what rests on it in the later report (why), roots of other lineages only."""
    d = delta(rep0, rep1)
    touched = set(d["changed"]) | set(d["lineages_added"]) | set(d["lineages_removed"])
    for rep, ids in ((rep1, d["added"]), (rep0, d["removed"])):
        _, out, _ = index(rep)
        for i in ids:
            for x in [i] + [b for rel, b in out.get(i, []) if rel in ("attest", "challenge")]:
                root = lineage_of(rep, x)
                if root:
                    touched.add(root)
    out = []
    for L in sorted(touched):
        rep = rep1 if L in rep1["lineages"] else rep0
        lin = rep["lineages"][L]
        w = why(rep, L)
        rests = sorted({lineage_of(rep, n["id"]) for n in w["nodes"]} - {None, L})
        # `complete` false: the walk stopped at MAX_NODES and more rests on it than listed (Codex 78eb7170)
        out.append({"lineage": L, "schema": lin["schema"], "state": lin["state"], "reliance": lin["reliance"],
                    "gone": L not in rep1["lineages"], "rests_on_it": rests, "complete": w["complete"]})
    return {"delta": d, "lineages": out}


OPERATORS = "operators/1"


def operators_problem(doc):
    """None when `doc` is an operators/1: the receiver's own word on whose account each actor is and what model family it
    runs, {"warrant": "operators/1", "actors": {ACTOR: {"operator": NAME, "family"?: NAME, "keys"?: [public key, ...]}}};
    else why not. It is the receiver's as its profile is: a store that says its accounts are many people proves nothing by
    saying it. `keys` are the ones the receiver knows the actor by: under a trust someone else wrote a name is only a name."""
    ok = isinstance(doc, dict) and set(doc) == {"warrant", "actors"} and doc["warrant"] == OPERATORS and isinstance(doc["actors"], dict) \
        and all(S.is_actor(a) and isinstance(x, dict) and {"operator"} <= set(x) <= {"operator", "family", "keys"}
                and all(S.is_actor(n) for m, n in x.items() if m != "keys")
                and ("keys" not in x or (isinstance(x["keys"], list) and x["keys"] and all(S.hex64(k) for k in x["keys"]))) for a, x in doc["actors"].items())
    try:
        C.canon(doc if ok else None)                 # a lone surrogate in a name has no canonical bytes, so no digest
    except C.NotCanonical:
        ok = False
    return None if ok else "operators is {warrant: operators/1, actors: {actor: {operator: name, family?: name, keys?: [key]}}}"


def behind(rep, v, named, keys=None, by_key=False):
    """Who stands behind version `v`, counted by whose accounts they are: {"author": a tally of its author, "accepted":
    of the actors its guard counted, "reproduced": {challenge on it: of the replayers that reproduced it there}}. A
    tally is {"actors", "operators", "families", "unnamed"}: the actors, the distinct operators and families `named`
    gives them, and the actors it does not name. Two accounts of one operator are one operator; an unnamed actor is
    added to neither list, since nothing says it is apart from the others. It grants nothing and changes no reliance.

    `keys` is what the trust in use binds each name to: an entry with `keys` names its actor only when every key bound to
    the name is one of them. `by_key` (a trust the receiver did not write) asks that of every entry, so one without `keys`
    names nobody: a publisher may bind any name it likes to a key of its own. And an entry with `keys` names nobody for a
    record no key signed: what a migration vouches for (docs/V3.md §9) is the migrator's word that the actor said it."""
    held = keys or {}
    nodes, _, into = index(rep)
    named = {a: x for a, x in named["actors"].items()
             if (not by_key if "keys" not in x else bool(held.get(a)) and set(held[a]) <= set(x["keys"]))}

    def unsigned(a, on):
        return any(nodes[i]["actor"] == a and nodes[i]["basis"] != "SIGNED" for i in on if i in nodes)

    def tally(actors, on):
        """`on`: the ids of the records these actors are counted for."""
        who = {a: x for a, x in named.items() if a in actors and not ("keys" in x and unsigned(a, on))}
        known = [who[a] for a in actors if a in who]
        return {"actors": sorted(set(actors)), "operators": sorted({x["operator"] for x in known}),
                "families": sorted({x["family"] for x in known if "family" in x}),
                "unnamed": sorted({a for a in actors if a not in who})}
    author, said = (nodes.get(v) or {}).get("actor"), lambda i: [a for rel, a in into.get(i, ()) if rel == "attest"]  # noqa: E731
    return {"author": tally([author] if author is not None else [], [v]),
            "accepted": tally((rep["versions"].get(v) or {}).get("accepted_by") or [], said(v)),
            "reproduced": {c: tally([a for on, w, a in x["replays"] if on == v and w == "reproduces"], said(c))
                           for c, x in sorted(rep["challenges"].items()) if x["target"] == v}}


def behind_text(b):
    """A tally of acceptances in words, and what it does not show: ([known], [not known])."""
    t, own = b["accepted"], b["author"]["operators"]
    if not t["actors"]:
        return [], ["accepted by nobody"]
    n = len(t["operators"])
    yes = [f"accepted by {len(t['actors'])} actor(s) of {n} operator(s) ({', '.join(t['operators'])})"
           + (f" and {len(t['families'])} model family(ies) ({', '.join(t['families'])})" if t["families"] else "")] if n else []
    no = [f"{', '.join(t['unnamed'])} accepted it and your operators file names no operator for "
          f"{'it' if len(t['unnamed']) == 1 else 'them'} under the keys bound here: not counted as a separate operator"] if t["unnamed"] else []
    if n and set(t["operators"]) <= set(own):
        no.append(f"every operator known to have accepted it is its author's own ({own[0]})")
    return yes, no


CANARY = "canary/1"


def opening(body, flaw, salt):
    """The bytes of a canary's opening: what a version with this `body` gets wrong, sealed by `salt` (64 hex digits from
    a secure source: without it a reviewer holding the version could try guesses of `flaw` against the commitment). It
    names the body and not the version's id, which rests on the planter's chain and so on the commitment itself."""
    if not S.hex64(salt):
        raise ValueError("a canary's salt is 64 hex digits")
    return C.canon({"canary": CANARY, "body": C.doc_id(body), "flaw": flaw, "salt": salt})


def canaries(rep, recs, blobs):
    """[(version, challenge)] of the revealed canaries: versions planted with a known flaw, to see who accepts them.
    Planting one takes no new kind of record:

        1. commit    the planter files any record whose `refs` hold the id of an opening's blob; the blob stays home;
        2. plant     the version is filed, its record after the commitment in the planter's chain (or citing it);
        3. reveal    once the verdicts are in, the planter publishes the blob and challenges the version: the
                     challenge's `statement` is the flaw, word for word, its `refs` hold the blob and the challenges
                     others filed on the version.

    It is one only if the opening names this version's body and the flaw the challenge states (else "something is wrong",
    committed to with every version, would turn any later find into a plant), if the version comes after the commitment by links (`refs`,
    `prev`; never `at`, the planter's own word: a flaw found later could be passed off as planted), and if a replayer
    reproduced the challenge on it: a planter's word that a version is bad charges nobody. Who reads the store sees that
    something was committed, not what; a planter that commits only when it plants gives that away."""
    out, memo = [], {}
    for c, x in sorted(rep["challenges"].items()):
        v = x["target"]
        if v not in recs or not any(on == v and w == "reproduces" for on, w, _ in x["replays"]):
            continue
        for b in recs[c].get("refs", []):
            try:
                doc = C.loads(blobs[b]) if b in blobs else None
            except ValueError:                       # evidence that is no strict JSON, or nests too deep, is no opening
                continue
            if not isinstance(doc, dict) or doc.get("canary") != CANARY or not S.hex64(doc.get("salt")) \
                    or doc.get("body") != C.doc_id(recs[v]["body"]) or doc.get("flaw") != recs[c]["body"].get("statement"):
                continue
            if any(b in r.get("refs", []) and r["actor"] == recs[c]["actor"] and _cites(recs, v, i, memo, chain=True)
                   for i, r in recs.items()):
                out.append((v, c))
                break
    return out


def ledger(rep, recs=None, blobs=None):
    """The witness ledger, per actor: `accepted`, the versions whose guard the actor's acceptance counts toward;
    `refuted`, of those, [version, challenge] where a replayer attested `reproduces` on that challenge with `on` that
    version *later* than one of the actor's acceptances of it (an acceptance: an attest of the actor's on that version
    holding every member of the version's guard `match`, as the engine counts it; Codex challenge 049f0ec2b8c5: an
    attest short of the match was compared too). "Later" is read from citations first: the replay citing
    the acceptance, directly or through records it cites, is later whatever its date; the acceptance citing the replay
    is not; only where neither cites the other is it the dates, the acceptance's no later than the replay's (Codex
    challenge on c1cace09dd7c: an acceptance citing the refutation was read as refuted; Codex challenge caae1baae65e:
    citing a challenge not yet reproduced exempted a later refutation, and a date outranked a citation); `challenged`, the challenges the actor filed; `replayed`, of those, the
    ones a replayer reproduced on their own target; `missed` and `caught`, [version, challenge] of the canaries
    (`canaries`) the actor accepted, in a guard's role or in none, before the reveal, and those it had challenged itself
    when the reveal cites that challenge (its own date is no evidence that it came before). One that did both is in
    both; a planter and a version's author are in neither. `caught` alone rates no one: an actor that challenges
    everything catches every canary, so read it beside `challenged` and `replayed`. Read from the report (versions' accepted_by, challenges' replays,
    the graph, the records' refs and dates): it grants nothing, and no rule reads it. `at` is each filer's own word, which is
    why it orders only what no citation does. A challenge answered without a replay (a successor
    accepted) credits nobody here."""
    recs = rep.get("_recs", {}) if recs is None else recs     # {id: record}: a repository's report carries it
    blobs = rep.get("_blobs") or {} if blobs is None else blobs
    _, _, into = index(rep)
    actor = {n[0]: n[3] for n in rep["graph"]["nodes"]}
    rows, reproduced, memo = {}, {}, {}

    def before(m, r):       # acceptance m, replay id r: a citation orders them first, `at` only where none does
        if _cites(recs, r, m["id"], memo):
            return True
        if _cites(recs, m["id"], r, memo):
            return False
        return m["at"] <= recs[r]["at"]
    row = lambda a: rows.setdefault(a, {"accepted": [], "refuted": [], "challenged": [], "replayed": [],
                                         "missed": [], "caught": []})
    for c, x in sorted(rep["challenges"].items()):
        row(actor[c])["challenged"].append(c)
        if any(on == x["target"] and v == "reproduces" for on, v, _ in x["replays"]):
            row(actor[c])["replayed"].append(c)
            replayers = {a for on, v, a in x["replays"] if on == x["target"] and v == "reproduces"}
            runs = [i for rel, i in into.get(c, []) if rel == "attest" and i in recs and recs[i]["actor"] in replayers
                    and recs[i]["body"].get("verdict") == "reproduces" and recs[i]["body"].get("on") == x["target"]]
            reproduced.setdefault(x["target"], []).append((c, runs))
    for v, g in sorted(rep["versions"].items()):
        for a in g["accepted_by"]:
            row(a)["accepted"].append(v)
            match = ((recs.get(v) or {}).get("guard") or {}).get("match")
            mine = [dict(recs[i], id=i) for rel, i in into.get(v, []) if rel == "attest" and i in recs
                    and recs[i]["actor"] == a and match is not None   # an attest the guard counts: every member of its
                    and all(recs[i]["body"].get(k, _NOWHERE) == x for k, x in match.items())]   # match (engine._attested)
            row(a)["refuted"] += [[v, c] for c, runs in reproduced.get(v, [])
                                  if any(before(m, r) for m in mine for r in runs)]
    for v, c in canaries(rep, recs, blobs):
        said = [dict(recs[i], id=i) for rel, i in into.get(v, []) if rel in ("attest", "challenge") and i in recs
                and recs[i]["actor"] not in (recs[v]["actor"], recs[c]["actor"])]
        for a in sorted({r["actor"] for r in said if r["kind"] == "attest" and r["body"].get("verdict") == "accept" and before(r, c)}):
            row(a)["missed"].append([v, c])
        for a in sorted({r["actor"] for r in said if r["kind"] == "challenge" and _cites(recs, c, r["id"], memo)}):
            row(a)["caught"].append([v, c])
    return dict(sorted(rows.items()))


def refuted_keys(rep, keys, recs, blobs):
    """{public key: [[version, challenge], ...]}: the versions this receiver relied on and saw refuted, under the keys `keys`
    (its trust, {actor: [key]}) binds to whoever stood behind them: each acceptor the ledger charges (`refuted`, and a
    canary it `missed`), and the version's author. A refutation of a version nobody had accepted is a review at work and
    charges nobody: counted too, it would mark most the author whose work is read most."""
    actor, out = {n[0]: n[3] for n in rep["graph"]["nodes"]}, {}
    for a, row in ledger(rep, recs, blobs).items():
        for v, c in row["refuted"] + row["missed"]:
            for k in {k for who in (a, actor.get(v)) for k in keys.get(who) or ()}:
                out.setdefault(k, set()).add((v, c))
    return {k: [list(x) for x in sorted(vs)] for k, vs in sorted(out.items())}


_NOWHERE = object()      # a member an attest does not have equals nothing, null included


def _cites(recs, x, y, memo, chain=False):
    """Whether record `x` cites record `y`, directly or through records it cites (ids are hashes: no cycle); with
    `chain`, `prev` counts as a citation too: each record commits to its actor's chain before it."""
    key = (x, y, chain)
    if key not in memo:
        seen, todo = {x}, [x]
        while todo:
            r = recs[todo.pop()]
            for z in r.get("refs", []) + ([r["prev"]] if chain and r.get("prev") else []):
                if z == y:
                    seen = None
                    break
                if z in recs and z not in seen:
                    seen.add(z)
                    todo.append(z)
            if seen is None:
                break
        memo[key] = seen is None
    return memo[key]

RULES = "rules@1"


def identity(rep, snap):
    """A store's identity (obligation ec6d1ebe, docs/V3.md §14): the root of its one `rules@1` lineage, the genesis of
    the publisher's rules (stage 2a), a record that says whose rules these are, and signed by a key it binds to its own
    author. {"identity": id, "by": "rules@1"}, or {"identity": None, "why": ...} when the store counts no such lineage,
    or more than one, or its genesis carries no signature under its own body's binding. Not the first record by time:
    anyone may append a record dated earlier, and the store's name would move. Not the `repository` string of v3.json:
    a store gives itself that, and another can copy it. Nor the store's admission alone: v3.json's trust is self-given
    too, and a record's id does not cover its signature, so a store could copy the genesis, bind its author to a key of
    its own and re-sign it. `snap` holds the envelopes, and only the store's own records name it: a source read beside
    them (Snapshot.own) would else give a store its name, or take it away with a second genesis. A store that copies the genesis with its signature claims to
    continue those rules, as a minds chain that copies a genesis does."""
    own = snap.lines if snap.own is None else snap.own
    roots = sorted(L for L, lin in rep["lineages"].items() if lin["schema"] == RULES and L in own)
    if len(roots) != 1:
        return {"identity": None, "why": f"{len(roots)} {RULES} lineages: the store names its rules by none" if roots
                else f"no {RULES} genesis: the store is named only by where it is read"}
    root = roots[0]
    if not any(_self_signed(root, env, snap.reading.verifies) for env in snap.lines.get(root, [])):
        return {"identity": None, "why": f"the {RULES} genesis {root[:12]} is signed by no key its body binds to its "
                                         f"author: a copy re-signed elsewhere names no store"}
    return {"identity": root, "by": RULES}


def _self_signed(i, env, verifies=None, body=None):
    """Whether envelope `env` of record `i` is signed by a key that `body`, the record's own unless given, binds to its actor
    (a rules body's trust.keys) and does not end: what `body` says still counts of an ended key cannot name a record that names `body`,
    whose id it would have to hold. The signature is of the record as it is, whoever's body names the key."""
    rec, sig = env.get("record") or {}, env.get("sig")
    trust = ((rec.get("body") if body is None else body) or {}).get("trust")
    keys = trust.get("keys") if isinstance(trust, dict) else None
    keys = keys.get(rec.get("actor")) if isinstance(keys, dict) else None
    if not isinstance(sig, dict) or not isinstance(keys, list):
        return False
    ended = trust.get("ended", {})             # any JSON value: the body is read before anything says it is a trust
    if not isinstance(ended, dict):
        return False
    return any(isinstance(k, str) and k not in ended and _verifies(rec, i, sig, k, verifies) for k in keys)


def _verifies(r, i, sig, public, verifies):
    try:
        return (verifies or R.verifies)(r, i, sig, public)
    except (ValueError, TypeError, KeyError):
        return False


def _cyclic_nodes(edges):
    """Find the nodes in cycles by iterative Kosaraju, including singleton self-loops."""
    reverse = {v: [] for v in edges}
    for v, deps in edges.items():
        for dep in deps:
            reverse[dep].append(v)

    seen, finished = set(), []
    for root in edges:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(edges[root]))]
        while stack:
            v, children = stack[-1]
            dep = next(children, None)
            if dep is None:
                finished.append(v)
                stack.pop()
            elif dep not in seen:
                seen.add(dep)
                stack.append((dep, iter(edges[dep])))

    seen.clear()
    on_cycle = set()
    for root in reversed(finished):
        if root in seen:
            continue
        component = [root]
        seen.add(root)
        for v in component:
            for source in reverse[v]:
                if source not in seen:
                    seen.add(source)
                    component.append(source)
        if len(component) > 1 or root in edges[root]:
            on_cycle.update(component)
    return on_cycle


def grounded(rep, i, recs=None):
    """Whether entity version `i` is GROUNDED (minds' Grounded, proofs/Vars1/Grounded.lean, read over a Warrant report):
    it and every entity version it rests on, by `ref` and by `requires` (a required lineage through its effective
    version), transitively, is the effective version of a lineage whose reliance is ELIGIBLE. The least fixed point:
    a version on a cycle of grounds is not grounded. `failing` names each version of the closure that fails, with why:
    NOT_A_VERSION, UNAVAILABLE (no record of it here), NOT_EFFECTIVE (the version asked about is not its lineage's
    effective version, or a cited lineage has none), RELIANCE (its lineage is PENDING, CHALLENGED or FORK), CYCLE. A reference to no record of the report
    (a blob, or a record held elsewhere) is listed under `outside` and decides nothing: whether a closure's evidence
    must be present is R-EVIDENCE-PRESENCE (docs/V3.md §12). Pure, without recursion; ELIGIBLE alone does not
    propagate (a lineage is ELIGIBLE on a ground that is not), which is what this answers. `recs` ({id: record}, as
    ledger and frontier take it; else the report's `_recs`) is where an obligation's `answers` is read: a caller
    whose report carries no records must pass them (Codex f9698537 on #426: the agent's graph op did not)."""
    order, edges, failing, outside = _closure([i], rep, recs)
    return {"from": i, "grounded": not failing, "closure": len(order), "failing": [[v, failing[v]] for v in order if v in failing], "outside": sorted(outside)}


def ungrounded(rep, recs=None):
    """[{lineage, version, schema, on, why}] of the ELIGIBLE lineages whose effective version `grounded` would not call grounded, in one pass
    over the graph: `on`, the nearest version of its closure that fails (the least id of those as near), and why."""
    tops = {lin["effective"]: root for root, lin in rep["lineages"].items() if lin["reliance"] == "ELIGIBLE" and lin["effective"]}
    order, edges, failing, _ = _closure(sorted(tops), rep, recs)
    above = {}
    for v in order:
        for g in edges[v]:
            above.setdefault(g, []).append(v)
    on, near = {v: v for v in failing}, sorted(failing)
    while near:                                    # up from what fails, a step at a time
        found = {}
        for v in near:
            for u in above.get(v, ()):
                if u not in on:
                    found[u] = min(found.get(u, on[v]), on[v])
        on.update(found)
        near = sorted(found)
    return [{"lineage": tops[v], "version": v, "schema": rep["lineages"][tops[v]]["schema"], "on": on[v], "why": failing[on[v]]}
            for v in sorted(tops) if v in on]


def _closure(tops, rep, recs):
    """(versions, {version: its grounds}, {version: why it fails}, what is cited and lies outside the report) of `tops` and all they rest on."""
    nodes, out, _ = index(rep)
    lineage = {v: root for root, lin in rep["lineages"].items() for v in lin["versions"]}

    recs = recs if recs is not None else rep.get("_recs") or {}

    def grounds(v):
        """The grounds of v: each entity it cites by `ref`, or requires, read as its lineage (a lineage is named by any
        of its versions, its root as a rule): the lineage's effective version, or the version itself when none is. The
        ref that is v's own `answers` (the goal an obligation answers, which warrant.roadmap also cites) is a direction,
        not a ground: a met goal citing the obligations that answer it made each read CYCLE (minds: 88 failing on 18)."""
        gs, far = [], []
        answers = ((recs.get(v) or {}).get("body") or {}).get("answers")
        for rel, b in sorted(out.get(v, [])):
            if rel not in ("ref", "requires") or (rel == "ref" and b == answers):
                continue
            if b not in nodes:
                (far if rel == "ref" else gs).append(b)
            elif nodes[b]["kind"] == "entity":
                lin = rep["lineages"].get(lineage.get(b))
                gs.append((lin["effective"] or b) if lin else b)
        return sorted(set(gs)), far

    def local(v):
        if v not in nodes:
            return "UNAVAILABLE"
        if nodes[v]["kind"] != "entity" or v not in lineage:
            return "NOT_A_VERSION"
        lin = rep["lineages"][lineage[v]]
        if lin["effective"] != v:
            return "NOT_EFFECTIVE"
        return None if lin["reliance"] == "ELIGIBLE" else f"RELIANCE {lin['reliance']}"

    seen, order, outside, edges = set(tops), list(tops), set(), {}
    for cur in order:                              # the closure, breadth first
        gs, far = grounds(cur) if cur in nodes else ([], [])
        edges[cur] = gs
        outside |= set(far)
        for g in gs:
            if g not in seen:
                seen.add(g)
                order.append(g)
    on_cycle = _cyclic_nodes(edges)
    whys = {v: local(v) or ("CYCLE" if v in on_cycle else None) for v in order}
    return order, edges, {v: why for v, why in whys.items() if why}, outside

SAID = ("attest", "challenge")


def frame(rep, roots):
    """The frame of lineage `roots` in a report (site/reader.mjs frame(), the same predicate, held to it by vectors):
    the sorted ids reached, breadth first, from every version of each root by (a) the graph's WALK edges outwards,
    (b) an attest or a challenge onto a member (inwards) and (c) every version of a member's lineage; only ids that
    are nodes of the view. What lies in other stores ((d) of the reader) is not this store's."""
    out, into = {}, {}
    for a, rel, b in rep["graph"]["edges"]:
        if rel not in WALK:
            continue
        out.setdefault(a, []).append(b)
        if rel in SAID:
            into.setdefault(b, []).append(a)
    root_of = {v: L for L, lin in rep["lineages"].items() for v in lin["versions"]}
    seen, todo = set(), []
    def reach(x):
        if x not in seen:
            seen.add(x)
            todo.append(x)
    for L in roots:
        for v in (rep["lineages"].get(L) or {}).get("versions", []):
            reach(v)
    k = 0
    while k < len(todo):
        cur = todo[k]
        k += 1
        for b in out.get(cur, []):
            reach(b)
        for a in into.get(cur, []):
            reach(a)
        if cur in root_of:
            for v in rep["lineages"][root_of[cur]]["versions"]:
                reach(v)
    nodes = {n[0] for n in rep["graph"]["nodes"]}
    return sorted(i for i in seen if i in nodes)


def answer(rep, query, data, adapter):
    # as_of decides which records the assessment reads (engine._authentic): two cutoffs of one snapshot are two
    # answers (Codex 943a49fe); with none given it is the snapshot's latest record time, so it moves with the root
    lens = C.doc_id({"code": rep["code"], "adapter": adapter, "trust": rep["trust"], "profile": rep["profile"],
                     "as_of": rep["as_of"], "query": query, **({"checkout": rep["checkout"]} if "checkout" in rep else {})})
    return {"root": rep["snapshot"], "lens": lens, "query": query, "data": data}


def rules(snap, doc, ids=None, void=frozenset()):
    """Whether `doc`, a store's `.warrant/v3.json` as it was served, is what the store's own `rules@1` records lead to:
    {state, identity, version, number, why}. The file is signed by nobody, so whoever serves it can add a key to it, and
    under the file so changed the store's identity and every verdict still read as the publisher's. The records are
    signed: from the genesis (signed by a key its own body binds) each version is followed to the one signed, under the
    keys and the pr/acceptor role of the version before it, by an actor who held them. Nothing is read under `doc`, or a
    changed file could hide the very records that contradict it.

    CURRENT: `doc` is the last version. OLDER: an earlier one, as it was before keys or roles changed. OTHER: none of
    them. FORK, TWO: the records name no single version. UNRECORDED: there is no genesis, and `doc` is the server's word
    alone. `why` is None for CURRENT and UNRECORDED. A server that drops every rules record reads UNRECORDED, or starts
    a genesis of its own: only a reader who keeps the identity it saw notices. `ids`: the store's own records, when
    `snap` holds others. `void`: the versions a merge the gate reverted brought (warrant.gate.reverted_rules), for a reader
    with the repository's history: the lineage goes on from them, and they name no rules and no keys."""
    vs = {i: envs for i, envs in snap.lines.items() if (ids is None or i in ids) and _is_rules(envs[0].get("record"))}
    rec = {i: envs[0]["record"] for i, envs in vs.items()}
    roots = sorted(i for i in vs if rec[i].get("lineage") is None and any(_self_signed(i, env) for env in vs[i]))

    def out(state, path=(), why=None):
        return {"state": state, "identity": roots[0] if len(roots) == 1 else None, "version": path[-1] if path else None,
                "number": len(path), "why": why}
    if not set(roots) - void:
        return out("UNRECORDED")
    if len(roots) > 1:
        return out("TWO", why=f"the store holds {len(roots)} {RULES} geneses: its rules are one lineage")
    path, after = _followed(vs, rec, roots[0], void)
    if after:
        return out("FORK", path, f"{len(after)} versions of the publisher's rules follow {path[-1][:12]}")
    path = [i for i in path if i not in void]
    try:
        file = C.canon(doc)
    except ValueError:
        file = None
    same = [i for i in path if C.canon({k: v for k, v in rec[i]["body"].items() if k != "state"}) == file]
    if path[-1] in same:
        return out("CURRENT", path)
    if same:
        return out("OLDER", path, f"the rules served (.warrant/v3.json) are version {path.index(same[-1]) + 1} of the publisher's "
                                  f"own, whose records name version {len(path)}, {path[-1][:12]}")
    return out("OTHER", path, "the rules served (.warrant/v3.json) are not the ones the publisher's signed records name "
                              f"(version {len(path)}, {path[-1][:12]}): the file was changed by someone who did not sign")


def _followed(vs, rec, root, void):
    """(the versions from genesis `root` on, each signed under the rules before it; those after the last, when more than
    one claims its place)."""
    path = [root]
    while True:
        last = rec[next(i for i in reversed(path) if i not in void)]["body"]
        roles = last["profile"].get("roles") if isinstance(last.get("profile"), dict) else None
        held = roles.get("pr/acceptor") if isinstance(roles, dict) else None
        after = sorted(i for i in vs if rec[i].get("lineage") == path[-1] and isinstance(held, list) and rec[i].get("actor") in held
                       and any(_signed_under(last, i, env) for env in vs[i]))
        if len(after) != 1:
            return path, after
        path += after


def _is_rules(r):
    """Whether record `r` is a version of the rules. One with a guard is none: it says of itself that it waits, and a reader who took it for the rules in
    force would read under what one author wrote and nobody accepted."""
    b = r.get("body") if isinstance(r, dict) else None
    return isinstance(b, dict) and r.get("kind") == "entity" and r.get("schema") == RULES and b.get("state") == "in force" and r.get("guard") is None


def _signed_under(body, i, env):
    """Whether envelope `env` of record `i` is signed by a key that the rules `body` bind to the record's actor."""
    return _self_signed(i, env, body=body)
'''

SOURCES["store"] = r'''"""The store (docs/V3.md §8): `records.jsonl`, one canonical line per record, and `blobs/<sha256>`.
Read in any order with duplicates (union merge); written in canonical order (distinct lines by id)."""
import argparse
import contextlib
import fcntl
import copy
import hashlib
import json
import os
import tempfile
from pathlib import Path

from warrant import jcs as C
from warrant import shapes as S

from . import engine as E
from . import keys as K
from . import records as R
from .engine import head, may_sign, profile_problem, readable, trust_problem
from .records import LIMITS


# A line that cannot be read as a record is listed under `rejected` and never aborts the read (§8), whatever
# the reader raised on it (jcs refuses deep nesting itself; the tuple keeps a reader change from aborting).
UNREADABLE = (R.Invalid, ValueError, TypeError, KeyError, RecursionError)


class Refused(ValueError):
    pass


class Inadmissible(Refused):
    """An append the caller's admission refused, on the store as it is under the writers' lock."""

    def __init__(self, why):
        super().__init__("; ".join(why))
        self.why = why


def confined(path, base):
    """The real path of `path`, refused unless it lies in `base` (by real path too): a path an
    operator or a caller names never reaches a file outside the tree it is meant for."""
    b, p = os.path.realpath(base), os.path.realpath(path)
    if p != b and not p.startswith(b + os.sep):
        raise Refused(f"{path}: outside {b}")
    return p


class Args(argparse.ArgumentParser):
    """The parser of every command here, subcommands included. An option given as "" (`--trust "$MINE"` with MINE unset) is refused:
    it was given, and read as left out it puts another key, store or file in the place of the one the caller meant. "" is taken
    where it says something: by an option whose default it is, and by one marked `.empty = True`. Asked while parsing, since only the parser
    knows an option's name from a value that looks like one (`--title "--trust="`)."""

    def _get_value(self, action, arg_string):
        if arg_string == "" and action.option_strings and action.default != "" and not getattr(action, "empty", False):
            self.exit(2, f"REFUSED {max(action.option_strings, key=len)} is given as an empty string: an unset variable?\n")
        return super()._get_value(action, arg_string)


def dot_of(root):
    """A repository's store directory, `<root>/.warrant`, refused unless its real path lies in `root`: a `.warrant`
    link out of the repository never leads a reader or a writer into another store (Codex findings 24b91d75f065,
    1c3f12bcf1a9). Nor is it a link to a place inside, for what `unlinked` says of a link in it (Codex on #906)."""
    here = Path(root) / ".warrant"
    dot = Path(confined(here, root))
    unlinked(here)
    return dot


def unlinked(dot):
    """The store directory `dot`, refused where it is a `.warrant` that is a link, or anything in it, at any depth, is one. Git keeps a link's name and not what lies behind it, so
    whoever reads the store in a commit would find other records, blobs or rules there than a reader of the folder (antigravity on #906)."""
    if os.path.basename(dot) == ".warrant" and os.path.islink(dot):
        raise Refused(f"{dot}: a link; a repository's store is the folder .warrant itself")
    for at, dirs, files in os.walk(dot):
        for name in (*dirs, *files):
            if os.path.islink(os.path.join(at, name)):
                raise Refused(f"{os.path.join(at, name)}: a link; a store holds its files themselves")
    return dot


def links_on(path):
    """Each link that `path` leads through, its last name included, by the name it is reached by: `realpath` says only where they end."""
    todo, at, met = [p for p in os.path.join(os.getcwd(), path).split(os.sep) if p][::-1], os.sep, 0
    while todo:
        name = todo.pop()
        at = os.path.dirname(at) if name == ".." else at if name == "." else os.path.join(at, name)
        if name not in (".", "..") and os.path.islink(at):
            yield at
            met, to = met + 1, os.readlink(at)
            if met > 40:
                raise Refused(f"{path}: links without an end")
            at = os.sep if os.path.isabs(to) else os.path.dirname(at)
            todo += [p for p in to.split(os.sep) if p][::-1]


def read_inside(path, base):
    """The bytes of `path`, refused unless its real path lies in `base`: a configuration a repository holds (its
    `.warrant/v3.json`) is read from that repository only, never through a link to a file outside it (Codex finding
    d6127c0fd71d)."""
    return Path(confined(path, base)).read_bytes()


def rules_file(dot):
    """The v3.json of the store in `dot`: a document that holds a trust and a profile. Whatever else is there is refused, never raised as the
    accident it happens to cause in the reader; whether the two are well formed is the engine's to say (trust_problem, profile_problem)."""
    unlinked(dot)
    try:
        doc = C.parse((Path(dot) / "v3.json").read_bytes())
        C.canon(doc)                                 # else no record could hold these rules, and no digest name them
    except Refused:
        raise
    except ValueError as e:
        raise Refused(f"{dot}/v3.json is no JSON a record could hold: {e}") from None
    if not (isinstance(doc, dict) and isinstance(doc.get("trust"), dict) and isinstance(doc.get("profile"), dict)):
        raise Refused(f"{dot}/v3.json is not a receiver configuration: it holds no trust and profile")
    return doc


class Reading:
    """What one call has read so far, shared by the snapshots it takes one after another (a store before a write, the
    candidate with the new record, the store after it): each distinct line parsed once, each signature checked once.
    Both are functions of the bytes alone, never of a trust, a profile or a file: a line that changed is another line.
    `stores`: the stores read at a Git commit, by (repository, commit), which names their bytes, or why one was refused
    (warrant/sources.py). `views`: the assessments, by the snapshot's digest and the rules it was assessed under.
    It lives as long as the snapshots that hold it, and no call hands one to the next."""

    def __init__(self):
        self.lines, self.signatures, self.stores, self.views = {}, {}, {}, {}

    def line(self, raw):
        """(envelope, sort key, None) of a raw line, or (None, sort key, why no reader takes it for a record)."""
        if raw not in self.lines:
            self.lines[raw] = _parse(raw)
        return self.lines[raw][:3]

    def actor(self, raw):
        """The actor a raw line names, one no reader takes for a record too: None when it names none."""
        self.line(raw)
        return self.lines[raw][3]

    def key(self, raw):
        return self.line(raw)[1]

    def verifies(self, r, i, sig, public):
        asked = (i, *sorted(sig.items()), public)       # the member's name too: the same digits in another form are another signature
        if asked not in self.signatures:
            # a line labelled with another key fails by its label, before the signature is computed a second time
            self.signatures[asked] = S.hex64(public) and sig["key"] == K.key_id(public) and R.verifies(r, i, sig, public)
        return self.signatures[asked]

    def view(self, snap, trust, profile):
        """The assessment of `snap` under these rules (engine.View): the one this call made before when it assessed the
        same bytes under the same rules, whoever asks, and under the writers' lock too. Which records are the store's own
        and which a source's (`own`) decides nothing in an assessment: a view of the same bytes read otherwise shares it
        and names the snapshot it was asked for."""
        asked = snap.digest, snap.canonical, C.canon([trust, profile])
        if asked not in self.views:
            self.views[asked] = E.View(snap, trust, profile)
        view = self.views[asked]
        if view.snap.own != snap.own:
            view = copy.copy(view)
            view.snap = snap
        return view


def _parse(raw):
    """(envelope, sort key, why it is no record, the actor it names), all from one decoding of the line."""
    text = raw.rstrip(b"\n")
    env, why = C.decoded(text, raw[len(text):])
    if len(raw) > R.LINE_MAX:
        why = f"line longer than {R.LINE_MAX} bytes"
    if why is None:
        try:
            R.need(isinstance(env, dict) and set(env) == {"record", "sig"}, "a line is {record, sig}")
            R.check(env["record"])
            sig = env["sig"]
            R.need(sig is None or R.signature_shape(sig), "sig is null, {key, ed25519} or {key, dsse}")
            return env, (R.rid(env["record"]), raw), None, env["record"]["actor"]
        except UNREADABLE as e:
            why = e
    rec = env.get("record") if isinstance(env, dict) else None
    named = rec.get("actor") if isinstance(rec, dict) else None
    return None, _place(env, raw), f"line: {why}", named    # a rejected line sorts by what its record would be


def actor_of(raw):
    """The actor a raw line names when it is JSON but not canonical, or None: which of a source's lines are whose
    (warrant/sources.py) does not wait for them to be records."""
    try:
        a = C.parse(raw)["record"]["actor"]
        return a if isinstance(a, str) else None          # a list is no name, and no member of a set
    except (ValueError, KeyError, TypeError):
        return None


class Snapshot:
    """The bytes of one read: {id: [distinct lines]}, {hash: bytes}, and what was wrong."""

    def __init__(self, lines, blobs, sort=False, known=None):
        """`sort`: the lines are a union of stores (warrant/sources.py) to read in canonical order, each record's id
        computed once here rather than once more for a sort beforehand. `known`: a snapshot the same call took before,
        whose reading (Reading) this one goes on with."""
        self.reading = Reading() if known is None else known.reading
        self.blobs = dict(blobs)
        self.own = None                     # {id: [envelope]} of the store's own lines, set where others' were read beside them
        self.rejected, self.lines, seen = {}, {}, set()
        lines = list(lines)
        envs, keys = {}, {}
        for raw in lines:
            if raw in envs:
                continue
            envs[raw], keys[raw], why = self.reading.line(raw)
            if why is not None:
                self.rejected[hashlib.sha256(raw).hexdigest()] = why
        distinct = list(envs)
        if sort:
            distinct.sort(key=keys.__getitem__)
        order = sort or lines == sorted(distinct, key=keys.__getitem__)
        self.raw = distinct                         # every distinct line as read, rejected ones too (the limits count them)
        for raw in distinct:
            seen.add(raw)
            if envs[raw] is not None:
                self.lines.setdefault(keys[raw][0], []).append(envs[raw])
        self.canonical = order and not self.rejected          # a rejected line is never canonical, wherever it sorts
        listing = sorted(seen) + [f"b {h} {C.digest(b)}".encode() for h, b in sorted(self.blobs.items())]
        self.digest = C.digest(b"\n".join(listing))
        if len(self.lines) > LIMITS["records"] or sum(map(len, seen)) + sum(map(len, self.blobs.values())) > LIMITS["bytes"]:
            raise Refused(f"store beyond limits {LIMITS}")

    def blob(self, h):
        return self.blobs.get(h)

    def json_blob(self, h):
        try:
            return C.loads(self.blobs[h]) if h in self.blobs else None
        except (ValueError, RecursionError):  # NotCanonical, and what json.loads raises past CPython's int-digit limit
            return None


def _line_id(raw):
    """The sort key of a line: its record's id, or "" for a line that holds no record object (it is rejected)."""
    try:
        return _place(json.loads(raw), raw)
    except UNREADABLE:
        return "", raw


def _place(doc, raw):
    """_line_id of a line already decoded as `doc`."""
    try:
        rec = doc.get("record") if isinstance(doc, dict) else None
        return (R.rid(rec), raw) if isinstance(rec, dict) else ("", raw)
    except UNREADABLE:
        return "", raw


def replace_file(path, data, beside, prefix):
    """Put `data` at `path` whole and durably: written in the directory `beside` (on the same file system) under a name
    nobody has, then renamed. A write that fails leaves neither."""
    fd, tmp = tempfile.mkstemp(prefix=prefix, dir=beside)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def shelved(dot):
    """The raw lines of every archive that lies in the store `dot` now."""
    return [x + b"\n" for f in sorted(Path(dot).glob("archive/**/records.jsonl")) for x in read_inside(f, dot).split(b"\n") if x]


def _own_terms(dot):
    """(trust, profile) as the store's own v3.json has them, or None where it has none a reader could go by."""
    if not os.path.lexists(dot / "v3.json"):
        return None
    try:
        doc = rules_file(dot)
    except Refused:
        return None
    trust, profile = doc["trust"], doc["profile"]
    return None if trust_problem(trust) or profile_problem(profile) else (trust, profile)


ENDED = "KEY_ENDED: the trust has ended this key, and nothing it signs now counts"


def _terms(dot, trust, profile, stand_in=None):
    """[(trust, profile)] of those who read the store at `dot`: the writer's and, where they are others, the store's own. `stand_in` (actor, key, the keys it stands for):
    a key that signs only to try what a write would say counts in the store's own rules where one it stands for does (Codex on #906)."""
    own = None if dot is None else _own_terms(dot)
    if own is not None and stand_in is not None:
        (actor, key, real), t = stand_in, own[0]
        if real and all(k in t.get("ended", {}) for k in real):
            raise Refused(ENDED)
        if any(may_sign(t, actor, k) for k in real):
            own = dict(t, keys=dict(t["keys"], **{actor: sorted({key, *t["keys"][actor]})})), own[1]
    return [(trust, profile), *([own] if own not in (None, (trust, profile)) else [])]


def views(dot, snap, trust, profile, joined=None):
    """What each of those who read the store at `dot` (_terms) sees in `snap`, its sources beside it: what another began may count for one of them alone."""
    out = []
    for terms in _terms(Path(dot), trust, profile):
        if terms[1] is not None:
            read = joined(snap, *terms) if joined else snap
            out.append(read.reading.view(read, *terms))
    return out


def weigh(dot, snap, data, trust, profile, joined=None, beside=None, stand_in=None):
    """_read_back under the terms the writer goes by and, where they are not the store's own (`--trust FILE`), under the store's own too: whoever
    opens the store reads it by those, and a chain too short to count under the writer's may stand at its limit there (Codex on #898).
    `dot` None: the store of a source, which is read by the terms of the repository it stands beside."""
    for terms in _terms(dot, trust, profile, stand_in):
        _read_back(snap, data, *terms, joined, beside)


def _after(snap, beside, data):
    """The store `snap`, with what is read beside it, as the lines `data` would leave it."""
    return Snapshot([*snap.raw, *(beside.raw if beside else ()), *data], {**(beside.blobs if beside else {}), **snap.blobs}, sort=True, known=snap)


ONE_OPENING = "pr-head@1"          # a review has one history: no second opening of it counts for anything, whoever knew of the first
OPENS = ("repository", "pr")       # what an opening of a review is of


def _openings(view):
    """{what a review is of: the roots that open it}, of the reviews with more than one: the tools and the gate go on from neither."""
    of = {}
    for root in view.lineages:
        r = view.recs[root]
        if r["schema"] == ONE_OPENING and all(r["body"].get(k) is not None for k in OPENS):       # one that names no review opens none
            of.setdefault(C.canon([r["body"][k] for k in OPENS]), []).append(root)
    return {k: sorted(roots) for k, roots in of.items() if len(roots) > 1}


def _forks(view):
    """{a version: those that succeed it}, of the versions with more than one."""
    return {p: nexts for lin in view.lineages.values() for p, nexts in lin["forks"]}


def _joins(now, was):
    """Whether one stands in a conflict `now` who did not before: where one only leaves it is mended in part, and that is no new one (Codex on #906)."""
    return bool(set(now) - set(was))


def _schemas_said(snap, beside, records, trust, profile, joined):
    """The schemas a word among `records` is of, which it may put in force; a source may hold the schema."""
    said = {r["body"]["target"] for r in records if r["kind"] == "attest" and r["schema"] is None}
    at = [x.lines for x in (snap, beside) if x]
    if joined and any(not any(i in x for x in at) for i in said):
        at.append(joined(_after(snap, beside, []), trust, profile).lines)
    return {i for i in said if any(i in x and x[i][0]["record"]["kind"] == "schema" for x in at)}


def _brings(snap, beside, data, trust, profile, joined):
    """Whether the lines `data` bring in others, or blobs, or take some out: a word that puts a store@1 record in force has the store it names read beside this
    one, or read no more."""
    if not joined:
        return False
    before, after = (joined(_after(snap, beside, x), trust, profile) for x in ([], data))
    return set(after.raw) != set(before.raw) | set(data) or set(after.blobs) != set(before.blobs)          # a map of a migration is a blob (§9)


def _all_counted(snap, beside, records, data, trust, profile, joined=None):
    """Refused where a reader would list one of `records` as a problem, or read a schema as having no version in force, or a thing as having two next
    versions, or a review two openings, that has one now or is not there yet. The first was told to its writer as filed and counted for nobody, or for all the day its schema or its
    predecessor came: two openings of one review, two next versions of one duty. The others have no state from then on, for good (docs/V3.md §3): another writer
    filed the other after this one read the store, a merge left two that waited for what is written here, or it is the word given to a second schema that forks
    them, or to a record that has another store read beside this one, or no more. One reading before and one after, each with the sources and the blobs beside the store, as a reader reads it (Codex on #906)."""
    if profile is None:
        return
    ids = _schemas_said(snap, beside, records, trust, profile, joined)
    if not ids and all(r["kind"] in ("attest", "challenge") and r["schema"] is None for r in records) and not _brings(snap, beside, data, trust, profile, joined):
        return                                               # a word on a version, or against one, forks nothing where it is of no schema and brings no other store in, nor takes one out

    def read(lines):
        s = _after(snap, beside, lines)
        s = joined(s, trust, profile) if joined else s
        return s.reading.view(s, trust, profile)

    view, ids = read(data), ids | {R.rid(r) for r in records}
    asks = lambda v: v.schema_clashes, _forks, _openings
    after = [f(view) for f in asks]
    was = read([]) if any(after) else None                       # what stood against each other before keeps nobody from filing something else
    against, forked, twice = ({k: x for k, x in now.items() if _joins(x, f(was).get(k, ()))} for f, now in zip(asks, after))
    if against:
        raise Refused(f"SCHEMA_CONFLICT: with this {', '.join(f'{len(x)} schema lineages name {k}' if '@' in k else f'{k[:12]}: its lineage forks, {len(x)} next versions' for k, x in sorted(against.items()))}"
                      ", and the schema would count for nothing from then on. Nothing was written: another version of it is in force")
    for code, i, why in view.problems:
        if i in ids:
            raise Refused(f"{code}: {why}. A reader would list the record as a problem, so nothing was written")
    for p, nexts in sorted(forked.items()):
        root = next(L for L, lin in view.lineages.items() if p in dict(lin["forks"]))
        raise Refused(f"LINEAGE_FORK: {p[:12]} would have {'two' if len(nexts) == 2 else len(nexts)} next versions, {' and '.join(x[:12] for x in nexts[:2])}, and its lineage {root[:12]} no state for good. "
                      "Nothing was written: run this again, on what the store holds now")
    for k, roots in sorted(twice.items()):
        raise Refused(f"BEGUN_TWICE: {' and '.join(x[:12] for x in roots[:2])} would open one review, {'#'.join(str(x) for x in C.parse(k))}, and no tool nor the gate "
                      "would go on from either. Nothing was written")


def _read_back(snap, data, trust, profile, joined=None, beside=None):
    """Refused where a reader would not read the store `snap` with the lines `data` in it: a line it rejects, or a limit that refuses the whole."""
    after = _after(snap, beside, data)
    refused = [after.rejected[h] for h in (hashlib.sha256(x).hexdigest() for x in data) if h in after.rejected]
    if refused:
        raise Refused(f"no reader would read the record back: {refused[0]}")
    try:
        readable(joined(after, trust, profile) if joined else after, trust, profile)
    except ValueError as e:              # R.Invalid, Refused, or a sources.json that is none
        raise Refused(f"no reader would read the store with this record in it: {e}") from None


def _once(joined):
    """`joined`, asked once of the same bytes under the same rules: each asking reads every source through Git."""
    had = {}

    def ask(snap, trust, profile):
        k = C.canon([snap.digest, snap.canonical, trust, profile])
        if k not in had:
            had[k] = joined(snap, trust, profile)
        return had[k]
    return ask


def takes(dot, snap, records, data, trust, profile, joined=None, beside=None, stand_in=None):
    """Refused where the store `snap` at `dot` is not to take `records`, whose lines are `data`: what every write is held to, and what a tool that only
    prepares a record asks, so that it offers none the write would refuse (Codex on #906)."""
    dot = None if beside else dot
    joined = _once(joined) if joined else None
    weigh(dot, snap, data, trust, profile, joined, beside, stand_in)
    for terms in _terms(dot, trust, profile, stand_in):                    # the store's own readers too, as `weigh` (antigravity on #906)
        _all_counted(snap, beside, records, data, *terms, joined)


class Store:
    def __init__(self, root):
        self.root = unlinked(Path(root))
        self.file, self.blobs = self.root / "records.jsonl", self.root / "blobs"

    def whole(self):
        """This store, refused where a link has come into its folder since it was opened: each reading and each write asks again, as if it
        were opened then (Codex 61d20cbc on #906). One that comes while a call runs is not seen."""
        unlinked(self.root)
        return self

    def init(self):
        self.whole()
        self.blobs.mkdir(parents=True, exist_ok=True)
        self.file.touch()
        return self

    def put_blob(self, data):
        self.whole()
        h = hashlib.sha256(data).hexdigest()
        self.blobs.mkdir(parents=True, exist_ok=True)
        p = confined(self.blobs / h, self.blobs)
        if not os.path.exists(p):
            replace_file(p, data, self.root, ".blob.")      # half a blob is never in blobs/, where readers take every file
        return h

    def snapshot(self, known=None):
        lines = self.lines()
        blobs = {p.name: p.read_bytes() for p in sorted(self.blobs.iterdir())} if self.blobs.is_dir() else {}
        bad = [h for h, b in blobs.items() if hashlib.sha256(b).hexdigest() != h]
        if bad:
            raise Refused(f"blobs not named by their hash: {json.dumps(bad[:3], ensure_ascii=True, separators=(',', ':'))}")
        return Snapshot(lines, blobs, known=known)

    @contextlib.contextmanager
    def locked(self):
        """The writers' exclusive lock: on the store directory, not on records.jsonl, whose file every write
        replaces (a lock on a replaced file would let a waiting writer append to an unlinked one)."""
        fd = os.open(self.root, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self.whole()
            yield
        finally:
            os.close(fd)

    def lines(self):
        self.whole()
        raw = self.file.read_bytes() if self.file.exists() else b""
        return [x + b"\n" for x in raw.split(b"\n") if x]

    def append(self, r, key, trust, expect_head=None, admit=None, known=None, no_earlier=False, profile=None, joined=None):
        """File `r` signed by `key` as the next record of its actor's chain (§7): prev is the actor's
        head under the writers' lock; with expect_head, refused unless the head is that id ("": the actor
        has no signed record yet). The file is rewritten in canonical order."""
        return self.extend([r], key, trust, expect_head, admit, known=known, no_earlier=no_earlier, profile=profile,
                           joined=joined)[0]

    def extend(self, records, key, trust, expect_head=None, admit=None, beside=None, known=None, no_earlier=False,
               profile=None, joined=None):
        """append() for several records of one actor, chained in order, under one lock and one write. `admit(snapshot,
        records)`, called under the lock on the store as it is then, returns why the records may not be filed
        (Inadmissible), so no other writer changes the store between that decision and the write. `beside`, a
        snapshot read with this store (a repository whose source this store is, warrant/sources.py), joins it for the
        actor's head, a chain that began there going on here, and for what a reader of the two would say. `known`: a snapshot the
        caller took before (Reading); the store is read again under the lock all the same. `no_earlier`: a record dated before
        the head is dated as the head is, not refused. `profile`: the store's own, for the limit only an assessment can
        weigh (engine.readable). `joined(snapshot, trust, profile)`: what a reader of the repository reads for this store, the sources it names
        beside it (sources.joined): the limits are weighed on that (Codex 7e0ee9c85251)."""
        out, data, chained = [], [], []
        with self.locked():
            own = _own_terms(self.root)                         # as they are now: the key may have ended since the caller read them
            if any(key.public in t.get("ended", {}) for t in (trust, own[0] if own else {})):
                raise Refused(ENDED)
            snap = self.snapshot(known)
            actor = records[0]["actor"]
            h = head(Snapshot(sorted(set(snap.raw) | set(beside.raw), key=_line_id), {}, known=snap) if beside else snap, trust, actor)
            if expect_head is not None and (h["id"] or "") != expect_head:
                raise Refused(f"CHAIN_MOVED: the head of {actor} is {h['id']}")
            prev, at = h["id"], h["at"]
            for r in records:
                if no_earlier and at is not None and r["at"] < at:
                    r = dict(r, at=at)
                if r["actor"] != actor or (at is not None and r["at"] < at):
                    raise Refused(f"a record of {r['actor']} at {r['at']} does not extend {actor}'s chain at {at}")
                r = dict(r, prev=prev)
                R.check(r)
                chained.append(r)
                prev, line = R.line(r, key)
                if len(line) > R.LINE_MAX:              # a writer never writes a line its reader rejects (§8)
                    raise Refused(f"the record's line is {len(line)} bytes, more than {R.LINE_MAX}")
                at = r["at"]
                out.append(prev)
                data.append(line)
            why = admit(snap, chained) if admit else []
            if why:
                raise Inadmissible(why)
            takes(self.root, snap, chained, data, trust, profile, joined, beside)
            self.write_lines(snap.raw + data, snap.reading.key)       # every distinct line just read, the lock still held
        return out

    def add_lines(self, lines, readable=None):
        """Add lines as they are (an import, a union): under the writers' lock, in canonical order. `readable`, (trust, profile, joined) as
        extend takes them: refused, and nothing written, where a reader under them would not read the store with the lines in it."""
        with self.locked():
            self.add_held(lines, readable)

    def add_held(self, lines, readable=None):
        """add_lines for a caller that holds the lock."""
        lines = list(lines)                                     # once: what was weighed is what is written, of an iterator too
        if readable is not None:
            weigh(self.root, self.snapshot(), lines, *readable)
        self.write_lines(self.lines() + lines)

    def write_lines(self, lines, key=_line_id):
        """Replace the file with `lines` in canonical order (fmt, append, add_lines), durably. Refused, and nothing written, where one is
        not one whole line: without its end it would run into the next, and a reader would find neither."""
        self.whole()
        lines = set(lines)
        if any(not x[:-1] or b"\n" in x[:-1] or x[-1:] != b"\n" for x in lines):
            raise Refused("a line to be written is not one line with its end")
        out = b"".join(sorted(lines, key=key))
        replace_file(self.file, out, self.root, ".records.")
'''

SOURCES["tlog"] = r'''"""Proofs that a record was shown to a transparency log (SIG-3, goal G21; docs/TLOG.md): read offline, against the logs a receiver
names.

A store says nothing of what was taken out of it. A log run by somebody else does: it only grows, it signs its size and root, and
whoever keeps the log's answer can show later that a record had been there. The log is Rekor 2 (sigstore/rekor-tiles). It
takes no envelope and no plain Ed25519 signature, only a digest signed by some key (`hashedrekord` 0.0.2), so what it is given is the
SHA-256 of what a DSSE signature of the record signs: the pre-authentication encoding of the statement the record is (`record-v1`,
docs/INTOTO.md), which anyone computes from the record alone. Whose key signed the digest for the log says nothing here and is not read.

A file of proofs holds one JSON object to a line, {"entry", "line"}: the log's own answer as it gave it, and the stored line it is
about, whole, so that a record the store lost is still at hand. `read` says of each line which record it is and why its proof does not hold:

    LINE         the line is not {entry, line} with a signed Warrant line in it
    ENTRY        the entry is not one this reader knows (hashedrekord 0.0.2 over a SHA-256)
    DIGEST       the entry is of something else than this record
    LOG          its checkpoint names no log the receiver names, or none of that name with this key
    CHECKPOINT   the log's signature is not over this checkpoint, or the checkpoint does not read
    INCLUSION    the entry is not in the tree the checkpoint signs, at the index it claims

What a proof does not show: when (Rekor 2 gives no time: a time is an anchor's, docs/V3.md §16); that the log shows everybody the same tree
(its witnesses' cosignatures are not read here); that the record counts, or is true."""
import base64
import hashlib
import json
import math
import re

from . import engine as E
from . import jcs as C
from . import keys as K
from . import merkle as M
from . import records as R
from . import shapes as S
from .store import Snapshot

LOGS = "logs/1"
KIND = ("hashedrekord", "0.0.2")
_NAME = re.compile(r"[^\s+\ud800-\udfff]{1,200}\Z")          # a signed note's key name: UTF-8, no space, no plus (C2SP signed-note)
_SIZE = re.compile(r"(0|[1-9][0-9]{0,15})\Z", re.ASCII)
_SIGNED = "\u2014 "                                          # what a signature's line of a note begins with


class Bad(ValueError):
    """Why a proof does not hold: `code` is one of the words above."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def need(ok, code, detail=""):
    if not ok:
        raise Bad(code, detail)


def logs_problem(doc):
    """Why `doc` is not a receiver's logs/1 {"warrant": "logs/1", "logs": {name: Ed25519 public key in hex}}, or None."""
    if not (isinstance(doc, dict) and set(doc) == {"warrant", "logs"} and doc["warrant"] == LOGS and isinstance(doc["logs"], dict)):
        return "not a logs/1 document {warrant, logs}"
    for name, key in doc["logs"].items():
        if not _NAME.match(name):
            return f"{name!r} is not the name of a log"
        if not S.hex64(key) or K.weak_public_key(bytes.fromhex(key)):
            return f"the key of {name} is not an Ed25519 public key"
    return None


def logs_of(raw):
    """{name: key} of the bytes of a receiver's logs/1 file; Bad where they are none."""
    doc = the_object(raw, "LOGS", "the file")
    need(logs_problem(doc) is None, "LOGS", logs_problem(doc))
    return doc["logs"]


def number(text):
    """The number `text` writes in decimal, or None: also for one past what an answer here can say (jcs.MAX_INT)."""
    return int(text) if isinstance(text, str) and _SIZE.match(text) and int(text) <= C.MAX_INT else None


def digest(r):
    """What is shown to a log for record `r`: the SHA-256 of what a DSSE signature of it signs."""
    return hashlib.sha256(message(r)).digest()


def message(r):
    return R.pae(R.PAYLOAD_TYPE, R.statement(r, R.rid(r)))


def _b64(text, code, what):
    try:
        raw = base64.b64decode(text, validate=True) if isinstance(text, str) else None
    except ValueError:
        raw = None
    need(raw is not None and base64.b64encode(raw).decode() == text, code, f"{what} is not base64")
    return raw


def the_object(raw, code, what):
    """The object in `raw`: no member of it named twice, two readers would take two values; no half of a surrogate pair, which has no
    bytes; and no number that JSON does not have."""
    def one(pairs):
        d = dict(pairs)
        need(len(d) == len(pairs), code, f"{what} names a member twice")
        return d

    def none(text):
        raise ValueError(text)

    def real(text):
        return none(text) if math.isinf(float(text)) else float(text)
    try:
        v = json.loads(raw.decode("utf-8"), object_pairs_hook=one, parse_constant=none, parse_float=real)
        if b"\\u" in raw:
            json.dumps(v, ensure_ascii=False).encode()
    except Bad:
        raise
    except (ValueError, RecursionError):
        v = None
    need(isinstance(v, dict), code, f"{what} is not a JSON object")
    return v


def _at(doc, *path):
    """The member at `path` of nested objects, None where there is none."""
    for name in path:
        doc = doc.get(name) if isinstance(doc, dict) else None
    return doc


def _checkpoint(note, logs):
    """(name, size, root in hex) of a checkpoint (C2SP tlog-checkpoint) that a log of `logs` signed. Lines of other signers, its witnesses
    among them, are passed over."""
    need(isinstance(note, str) and "\n\n" in note and note.endswith("\n"), "CHECKPOINT", "not a signed note")
    text, _, sigs = note.rpartition("\n\n")
    lines = text.split("\n")
    need(len(lines) >= 3 and number(lines[1]) is not None, "CHECKPOINT", "no name, size and root")
    name, root = lines[0], _b64(lines[2], "CHECKPOINT", "the root")
    need(len(root) == 32, "CHECKPOINT", "the root is not 32 bytes")
    need(name in logs, "LOG", f"{name[:80]!r} is no log the receiver names")
    public = bytes.fromhex(logs[name])
    hint = hashlib.sha256(name.encode() + b"\n\x01" + public).digest()[:4]
    mine = []
    for row in sigs[:-1].split("\n"):
        need(row.startswith(_SIGNED) and row.count(" ") == 2, "CHECKPOINT", "a signature line does not read")
        who, sig = row[len(_SIGNED):].split(" ")
        raw = _b64(sig, "CHECKPOINT", "a signature")
        if who == name and raw[:4] == hint:
            mine.append(raw[4:])
    need(mine, "LOG", f"no signature by the key the receiver has for {name}")
    need(any(K.verify(logs[name], s.hex(), text.encode() + b"\n") for s in mine), "CHECKPOINT", f"the signature is not {name}'s of this checkpoint")
    return name, number(lines[1]), root.hex()


def check(entry, wanted, logs):
    """{"log", "index", "size", "root"} of a log's answer `entry` about the digest `wanted` (32 bytes); Bad otherwise. Of the answer, only what is
    in the tree or signed is believed: the entry's own bytes and the checkpoint. The index is believed since the path leads from it."""
    body = _b64(_at(entry, "canonicalizedBody"), "ENTRY", "the entry's body")
    doc = the_object(body, "ENTRY", "the entry's body")
    data = _at(doc, "spec", "hashedRekordV002", "data")
    need((doc.get("kind"), doc.get("apiVersion")) == KIND and _at(data, "algorithm") == "SHA2_256", "ENTRY", "not a hashedrekord 0.0.2 over a SHA-256")
    need(_b64(_at(data, "digest"), "ENTRY", "the digest") == wanted, "DIGEST", "the entry is of something else")
    name, size, root = _checkpoint(_at(entry, "inclusionProof", "checkpoint", "envelope"), logs)
    index, path = _at(entry, "logIndex"), _at(entry, "inclusionProof", "hashes")
    index = number("0" if index is None else index)          # protobuf's JSON may leave a zero out
    need(index is not None, "INCLUSION", "the index does not read")
    need(path is None or isinstance(path, list), "INCLUSION", "the path does not read")
    audit = [_b64(h, "INCLUSION", "a hash of the path").hex() for h in path or []]
    need(M.included(root, size, index, body, audit), "INCLUSION", f"not entry {index} of the {size} the checkpoint signs")
    return {"log": name, "index": index, "size": size, "root": root}


def row(entry, raw):
    """A line of a file of proofs: the log's answer and the stored line `raw` it is about."""
    return json.dumps({"entry": entry, "line": json.loads(raw)}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def read(raw, logs):
    """[{"at", "record", "raw", "env", "problem", and what check says}] of a file of proofs, in its order; `at` is the line's number in the file,
    blank ones counted; `record`, `raw` and `env` are None where the line holds no record. `logs`: {name: key}."""
    out = []
    for at, text in enumerate(raw.split(b"\n"), 1):
        if not text.strip():
            continue
        got = {"at": at, "record": None, "raw": None, "env": None, "problem": None}
        try:
            doc = the_object(text, "LINE", "the line")
            need(set(doc) == {"entry", "line"}, "LINE", "not {entry, line}")
            try:
                stored = C.canon(doc["line"]) + b"\n"
            except C.NotCanonical as e:
                raise Bad("LINE", str(e)) from None
            snap = Snapshot([stored], {})
            need(not snap.rejected and doc["line"]["sig"] is not None, "LINE", "no signed Warrant line")
            got.update(record=next(iter(snap.lines)), raw=stored, env=doc["line"])
            got.update(check(doc["entry"], digest(doc["line"]["record"]), logs))
        except Bad as e:
            got["problem"] = str(e)
        out.append(got)
    return out


def signed(got, trust):
    """Whether the line of a read proof is signed by a key whose signature `trust` counts under its record (engine.signers): bound to its
    actor, or the one a challenge names itself by, and not ended without naming the record."""
    if got["record"] is None:
        return False
    r = got["env"]["record"]
    return any(R.verifies(r, got["record"], got["env"]["sig"], k) for k in E.signers(trust, r, got["record"]))
'''

SOURCES["verify"] = r'''"""`warrant verify PACKAGE`: may this receiver rely on what it was handed? (docs/VERIFY.md)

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
'''

# ---------------------------------------------------------------- Ed25519, verification only (RFC 8032 §5.1.7)
#
# The check OpenSSL makes, which the `cryptography` library calls: S below the group order, the public key a point
# of the curve, and the bytes of [S]B - [h]A equal to the signature's first half. No cofactor is multiplied in, and
# R is never decoded: another encoding of the same point, or a point off by a small-order one, is another signature.
# warrant/keys.py refuses the small-order and non-canonical public keys before either implementation sees one.

_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _x_of(y, sign):
    """The x of the curve's point with this y and this sign of x, or None when there is none."""
    if y >= _P:
        return None
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if xx == 0:
        return None if sign else 0
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P:
        x = x * _I % _P
    if (x * x - xx) % _P:
        return None
    return _P - x if x & 1 != sign else x


def _add(p, q):
    """The sum of two points in extended coordinates (the unified, complete addition of RFC 8032 §5.1.4)."""
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a, b = (y1 - x1) * (y2 - x2) % _P, (y1 + x1) * (y2 + x2) % _P
    c, d = 2 * t1 * t2 * _D % _P, 2 * z1 * z2 % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % _P, g * h % _P, f * g % _P, e * h % _P


def _encode(p):
    x, y, z, _ = p
    zi = pow(z, _P - 2, _P)
    x, y = x * zi % _P, y * zi % _P
    return (y | (x & 1) << 255).to_bytes(32, "little")


_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = _x_of(_BY, 0)
_B = (_BX, _BY, 1, _BX * _BY % _P)


def ed25519_verify(public, signature, message):
    """True iff `signature` (64 bytes) is the Ed25519 signature of `message` under `public` (32 bytes)."""
    if len(public) != 32 or len(signature) != 64:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _L:
        return False
    y = int.from_bytes(public, "little")
    x = _x_of(y & ((1 << 255) - 1), y >> 255)
    if x is None:
        return False
    y &= (1 << 255) - 1
    minus_a = ((_P - x) % _P, y, 1, (_P - x) * y % _P)
    h = int.from_bytes(hashlib.sha512(signature[:32] + public + message).digest(), "little") % _L
    both, acc = _add(_B, minus_a), (0, 1, 1, 0)
    for i in range(max(s.bit_length(), h.bit_length()) - 1, -1, -1):        # [s]B + [h](-A), one pass over the bits
        acc = _add(acc, acc)
        bs, bh = s >> i & 1, h >> i & 1
        if bs or bh:
            acc = _add(acc, both if bs and bh else _B if bs else minus_a)
    return _encode(acc) == signature[:32]


# ---------------------------------------------------------------- the loader

def _stand_in():
    """The names warrant/keys.py imports from `cryptography`, over the verification above: for an interpreter that
    has no such library. Verification only: this file signs nothing and creates no key."""
    class InvalidSignature(Exception):
        pass

    class Ed25519PublicKey:
        def __init__(self, raw):
            self._raw = raw

        @classmethod
        def from_public_bytes(cls, raw):
            return cls(bytes(raw))

        def verify(self, signature, data):
            if not ed25519_verify(self._raw, bytes(signature), bytes(data)):
                raise InvalidSignature()

    class Ed25519PrivateKey:
        """Named by warrant/keys.py's import; never made here."""

    ed = "cryptography.hazmat.primitives.asymmetric.ed25519"
    members = {"cryptography": {"__version__": "none: the standard library"},
               "cryptography.exceptions": {"InvalidSignature": InvalidSignature},
               "cryptography.hazmat": {}, "cryptography.hazmat.primitives": {},
               "cryptography.hazmat.primitives.serialization": {}, "cryptography.hazmat.primitives.asymmetric": {},
               ed: {"Ed25519PublicKey": Ed25519PublicKey, "Ed25519PrivateKey": Ed25519PrivateKey}}
    for name, inside in members.items():
        m = types.ModuleType(name)
        m.__dict__.update(inside, __path__=[])
        sys.modules[name] = m
        if "." in name:
            setattr(sys.modules[name.rpartition(".")[0]], name.rpartition(".")[2], m)


def _signatures():
    """Use `cryptography` when this interpreter has it, as the package does; else the stand-in. Both give the same
    answer on every input (tests/verify_test.py holds them to each other and to the Ed25519 vectors)."""
    try:
        from cryptography.exceptions import InvalidSignature  # noqa: F401
        from cryptography.hazmat.primitives import serialization  # noqa: F401
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey  # noqa: F401
    except Exception:                    # absent, or present and unusable: neither is a reason to verify nothing
        for name in [n for n in sys.modules if n == "cryptography" or n.startswith("cryptography.")]:
            del sys.modules[name]
        _stand_in()


def _load():
    """The modules of SOURCES as the package `warrant`, in this process only: each compiled from its text above, in
    ORDER (a module after the ones it imports). No file is read, and an installed `warrant` is never imported."""
    pkg = types.ModuleType("warrant")
    pkg.__path__, pkg.__package__ = [], "warrant"
    sys.modules["warrant"] = pkg
    for name in ORDER:
        m = types.ModuleType(f"warrant.{name}")
        m.__package__, m.__file__ = "warrant", f"<warrant/{name}.py in warrant_verify.py>"
        sys.modules[m.__name__] = m
        exec(compile(SOURCES[name], f"warrant/{name}.py", "exec"), m.__dict__)
        setattr(pkg, name, m)
    # The engine names its code by the files of an installed package; here the code is this file's SOURCES. No answer
    # of `verify` carries that name: it differs between this file and the package, and their answers do not.
    sys.modules["warrant.engine"]._CODE[:] = [hashlib.sha256(repr(sorted(DIGESTS.items())).encode()).hexdigest()]
    return sys.modules["warrant.verify"]


def main(argv):
    _signatures()
    return _load().main(argv, prog="warrant_verify.py")


if __name__ == "__main__":
    try:
        status = main(sys.argv[1:])
    except Exception as e:               # an error of this file is exit 3, never the 1 of an uncaught Python error
        print(f"warrant_verify.py: error of the verifier: {type(e).__name__}: {e}", file=sys.stderr)
        status = 3
    sys.exit(status)
