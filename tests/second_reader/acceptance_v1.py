"""Verifier for the in-toto predicate `acceptance-v1`."""

from __future__ import annotations

import base64
import binascii
from bisect import bisect_left, bisect_right
import hashlib
import json
import re
import unicodedata
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

_PAYLOAD_TYPE = "application/vnd.in-toto+json"
_PAYLOAD_TYPE_BYTES = b"application/vnd.in-toto+json"
_STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
_PREDICATE_TYPE = (
    "https://github.com/s0fractal/warrant/blob/master/docs/INTOTO.md#acceptance-v1"
)
_ACTOR_SIG_PREFIX = b"warrant-sig-v3:"

_MAX_SAFE_INT = (1 << 53) - 1
_MIN_SAFE_INT = -_MAX_SAFE_INT
_MAX_CANON_DEPTH = 256
_MAX_JSON_DEPTH = 512
_MAX_BODY_BYTES = 16384

_HEX_CHARS = frozenset("0123456789abcdef")
_SPACE_CATS = frozenset(("Zs", "Zl", "Zp"))
_TRUST_KEYS = frozenset(("warrant", "keys"))
_PREDICATE_KEYS = frozenset(
    (
        "record",
        "targetRecord",
        "actorKey",
        "repository",
        "warrant",
        "verdict",
        "acceptance",
        "actor",
        "at",
        "target",
        "schema",
        "lineage",
    )
)
_RECORD_WRAP_KEYS = frozenset(("record", "sig"))
_SIG_KEYS = frozenset(("key", "ed25519"))
_RECORD_KEYS = frozenset(
    (
        "warrant",
        "kind",
        "actor",
        "at",
        "prev",
        "schema",
        "lineage",
        "refs",
        "guard",
        "body",
    )
)
_RECORD_KINDS = frozenset(("schema", "entity", "attest", "challenge"))
_GUARD_KEYS = frozenset(("quorum", "roles", "match", "requires"))

_WEAK_KEYS = frozenset(
    (
        "0000000000000000000000000000000000000000000000000000000000000000",
        "0000000000000000000000000000000000000000000000000000000000000080",
        "0100000000000000000000000000000000000000000000000000000000000000",
        "0100000000000000000000000000000000000000000000000000000000000080",
        "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
        "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc85",
        "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a",
        "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa",
        "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
        "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
    )
)
_ED25519_P = (1 << 255) - 19
_Y_MASK = (1 << 255) - 1

# Exact ranges from unicode-14.0.0-assigned.txt (inclusive hex pairs).
_UNICODE_14_RANGES_STR = """
0-377 37a-37f 384-38a 38c-38c 38e-3a1 3a3-52f 531-556 559-58a 58d-58f 591-5c7 5d0-5ea 5ef-5f4
600-70d 70f-74a 74d-7b1 7c0-7fa 7fd-82d 830-83e 840-85b 85e-85e 860-86a 870-88e 890-891 898-983
985-98c 98f-990 993-9a8 9aa-9b0 9b2-9b2 9b6-9b9 9bc-9c4 9c7-9c8 9cb-9ce 9d7-9d7 9dc-9dd 9df-9e3
9e6-9fe a01-a03 a05-a0a a0f-a10 a13-a28 a2a-a30 a32-a33 a35-a36 a38-a39 a3c-a3c a3e-a42 a47-a48
a4b-a4d a51-a51 a59-a5c a5e-a5e a66-a76 a81-a83 a85-a8d a8f-a91 a93-aa8 aaa-ab0 ab2-ab3 ab5-ab9
abc-ac5 ac7-ac9 acb-acd ad0-ad0 ae0-ae3 ae6-af1 af9-aff b01-b03 b05-b0c b0f-b10 b13-b28 b2a-b30
b32-b33 b35-b39 b3c-b44 b47-b48 b4b-b4d b55-b57 b5c-b5d b5f-b63 b66-b77 b82-b83 b85-b8a b8e-b90
b92-b95 b99-b9a b9c-b9c b9e-b9f ba3-ba4 ba8-baa bae-bb9 bbe-bc2 bc6-bc8 bca-bcd bd0-bd0 bd7-bd7
be6-bfa c00-c0c c0e-c10 c12-c28 c2a-c39 c3c-c44 c46-c48 c4a-c4d c55-c56 c58-c5a c5d-c5d c60-c63
c66-c6f c77-c8c c8e-c90 c92-ca8 caa-cb3 cb5-cb9 cbc-cc4 cc6-cc8 cca-ccd cd5-cd6 cdd-cde ce0-ce3
ce6-cef cf1-cf2 d00-d0c d0e-d10 d12-d44 d46-d48 d4a-d4f d54-d63 d66-d7f d81-d83 d85-d96 d9a-db1
db3-dbb dbd-dbd dc0-dc6 dca-dca dcf-dd4 dd6-dd6 dd8-ddf de6-def df2-df4 e01-e3a e3f-e5b e81-e82
e84-e84 e86-e8a e8c-ea3 ea5-ea5 ea7-ebd ec0-ec4 ec6-ec6 ec8-ecd ed0-ed9 edc-edf f00-f47 f49-f6c
f71-f97 f99-fbc fbe-fcc fce-fda 1000-10c5 10c7-10c7 10cd-10cd 10d0-1248 124a-124d 1250-1256
1258-1258 125a-125d 1260-1288 128a-128d 1290-12b0 12b2-12b5 12b8-12be 12c0-12c0 12c2-12c5
12c8-12d6 12d8-1310 1312-1315 1318-135a 135d-137c 1380-1399 13a0-13f5 13f8-13fd 1400-169c
16a0-16f8 1700-1715 171f-1736 1740-1753 1760-176c 176e-1770 1772-1773 1780-17dd 17e0-17e9
17f0-17f9 1800-1819 1820-1878 1880-18aa 18b0-18f5 1900-191e 1920-192b 1930-193b 1940-1940
1944-196d 1970-1974 1980-19ab 19b0-19c9 19d0-19da 19de-1a1b 1a1e-1a5e 1a60-1a7c 1a7f-1a89
1a90-1a99 1aa0-1aad 1ab0-1ace 1b00-1b4c 1b50-1b7e 1b80-1bf3 1bfc-1c37 1c3b-1c49 1c4d-1c88
1c90-1cba 1cbd-1cc7 1cd0-1cfa 1d00-1f15 1f18-1f1d 1f20-1f45 1f48-1f4d 1f50-1f57 1f59-1f59
1f5b-1f5b 1f5d-1f5d 1f5f-1f7d 1f80-1fb4 1fb6-1fc4 1fc6-1fd3 1fd6-1fdb 1fdd-1fef 1ff2-1ff4
1ff6-1ffe 2000-2064 2066-2071 2074-208e 2090-209c 20a0-20c0 20d0-20f0 2100-218b 2190-2426
2440-244a 2460-2b73 2b76-2b95 2b97-2cf3 2cf9-2d25 2d27-2d27 2d2d-2d2d 2d30-2d67 2d6f-2d70
2d7f-2d96 2da0-2da6 2da8-2dae 2db0-2db6 2db8-2dbe 2dc0-2dc6 2dc8-2dce 2dd0-2dd6 2dd8-2dde
2de0-2e5d 2e80-2e99 2e9b-2ef3 2f00-2fd5 2ff0-2ffb 3000-303f 3041-3096 3099-30ff 3105-312f
3131-318e 3190-31e3 31f0-321e 3220-a48c a490-a4c6 a4d0-a62b a640-a6f7 a700-a7ca a7d0-a7d1
a7d3-a7d3 a7d5-a7d9 a7f2-a82c a830-a839 a840-a877 a880-a8c5 a8ce-a8d9 a8e0-a953 a95f-a97c
a980-a9cd a9cf-a9d9 a9de-a9fe aa00-aa36 aa40-aa4d aa50-aa59 aa5c-aac2 aadb-aaf6 ab01-ab06
ab09-ab0e ab11-ab16 ab20-ab26 ab28-ab2e ab30-ab6b ab70-abed abf0-abf9 ac00-d7a3 d7b0-d7c6
d7cb-d7fb d800-fa6d fa70-fad9 fb00-fb06 fb13-fb17 fb1d-fb36 fb38-fb3c fb3e-fb3e fb40-fb41
fb43-fb44 fb46-fbc2 fbd3-fd8f fd92-fdc7 fdcf-fdcf fdf0-fe19 fe20-fe52 fe54-fe66 fe68-fe6b
fe70-fe74 fe76-fefc feff-feff ff01-ffbe ffc2-ffc7 ffca-ffcf ffd2-ffd7 ffda-ffdc ffe0-ffe6
ffe8-ffee fff9-fffd 10000-1000b 1000d-10026 10028-1003a 1003c-1003d 1003f-1004d 10050-1005d
10080-100fa 10100-10102 10107-10133 10137-1018e 10190-1019c 101a0-101a0 101d0-101fd 10280-1029c
102a0-102d0 102e0-102fb 10300-10323 1032d-1034a 10350-1037a 10380-1039d 1039f-103c3 103c8-103d5
10400-1049d 104a0-104a9 104b0-104d3 104d8-104fb 10500-10527 10530-10563 1056f-1057a 1057c-1058a
1058c-10592 10594-10595 10597-105a1 105a3-105b1 105b3-105b9 105bb-105bc 10600-10736 10740-10755
10760-10767 10780-10785 10787-107b0 107b2-107ba 10800-10805 10808-10808 1080a-10835 10837-10838
1083c-1083c 1083f-10855 10857-1089e 108a7-108af 108e0-108f2 108f4-108f5 108fb-1091b 1091f-10939
1093f-1093f 10980-109b7 109bc-109cf 109d2-10a03 10a05-10a06 10a0c-10a13 10a15-10a17 10a19-10a35
10a38-10a3a 10a3f-10a48 10a50-10a58 10a60-10a9f 10ac0-10ae6 10aeb-10af6 10b00-10b35 10b39-10b55
10b58-10b72 10b78-10b91 10b99-10b9c 10ba9-10baf 10c00-10c48 10c80-10cb2 10cc0-10cf2 10cfa-10d27
10d30-10d39 10e60-10e7e 10e80-10ea9 10eab-10ead 10eb0-10eb1 10f00-10f27 10f30-10f59 10f70-10f89
10fb0-10fcb 10fe0-10ff6 11000-1104d 11052-11075 1107f-110c2 110cd-110cd 110d0-110e8 110f0-110f9
11100-11134 11136-11147 11150-11176 11180-111df 111e1-111f4 11200-11211 11213-1123e 11280-11286
11288-11288 1128a-1128d 1128f-1129d 1129f-112a9 112b0-112ea 112f0-112f9 11300-11303 11305-1130c
1130f-11310 11313-11328 1132a-11330 11332-11333 11335-11339 1133b-11344 11347-11348 1134b-1134d
11350-11350 11357-11357 1135d-11363 11366-1136c 11370-11374 11400-1145b 1145d-11461 11480-114c7
114d0-114d9 11580-115b5 115b8-115dd 11600-11644 11650-11659 11660-1166c 11680-116b9 116c0-116c9
11700-1171a 1171d-1172b 11730-11746 11800-1183b 118a0-118f2 118ff-11906 11909-11909 1190c-11913
11915-11916 11918-11935 11937-11938 1193b-11946 11950-11959 119a0-119a7 119aa-119d7 119da-119e4
11a00-11a47 11a50-11aa2 11ab0-11af8 11c00-11c08 11c0a-11c36 11c38-11c45 11c50-11c6c 11c70-11c8f
11c92-11ca7 11ca9-11cb6 11d00-11d06 11d08-11d09 11d0b-11d36 11d3a-11d3a 11d3c-11d3d 11d3f-11d47
11d50-11d59 11d60-11d65 11d67-11d68 11d6a-11d8e 11d90-11d91 11d93-11d98 11da0-11da9 11ee0-11ef8
11fb0-11fb0 11fc0-11ff1 11fff-12399 12400-1246e 12470-12474 12480-12543 12f90-12ff2 13000-1342e
13430-13438 14400-14646 16800-16a38 16a40-16a5e 16a60-16a69 16a6e-16abe 16ac0-16ac9 16ad0-16aed
16af0-16af5 16b00-16b45 16b50-16b59 16b5b-16b61 16b63-16b77 16b7d-16b8f 16e40-16e9a 16f00-16f4a
16f4f-16f87 16f8f-16f9f 16fe0-16fe4 16ff0-16ff1 17000-187f7 18800-18cd5 18d00-18d08 1aff0-1aff3
1aff5-1affb 1affd-1affe 1b000-1b122 1b150-1b152 1b164-1b167 1b170-1b2fb 1bc00-1bc6a 1bc70-1bc7c
1bc80-1bc88 1bc90-1bc99 1bc9c-1bca3 1cf00-1cf2d 1cf30-1cf46 1cf50-1cfc3 1d000-1d0f5 1d100-1d126
1d129-1d1ea 1d200-1d245 1d2e0-1d2f3 1d300-1d356 1d360-1d378 1d400-1d454 1d456-1d49c 1d49e-1d49f
1d4a2-1d4a2 1d4a5-1d4a6 1d4a9-1d4ac 1d4ae-1d4b9 1d4bb-1d4bb 1d4bd-1d4c3 1d4c5-1d505 1d507-1d50a
1d50d-1d514 1d516-1d51c 1d51e-1d539 1d53b-1d53e 1d540-1d544 1d546-1d546 1d54a-1d550 1d552-1d6a5
1d6a8-1d7cb 1d7ce-1da8b 1da9b-1da9f 1daa1-1daaf 1df00-1df1e 1e000-1e006 1e008-1e018 1e01b-1e021
1e023-1e024 1e026-1e02a 1e100-1e12c 1e130-1e13d 1e140-1e149 1e14e-1e14f 1e290-1e2ae 1e2c0-1e2f9
1e2ff-1e2ff 1e7e0-1e7e6 1e7e8-1e7eb 1e7ed-1e7ee 1e7f0-1e7fe 1e800-1e8c4 1e8c7-1e8d6 1e900-1e94b
1e950-1e959 1e95e-1e95f 1ec71-1ecb4 1ed01-1ed3d 1ee00-1ee03 1ee05-1ee1f 1ee21-1ee22 1ee24-1ee24
1ee27-1ee27 1ee29-1ee32 1ee34-1ee37 1ee39-1ee39 1ee3b-1ee3b 1ee42-1ee42 1ee47-1ee47 1ee49-1ee49
1ee4b-1ee4b 1ee4d-1ee4f 1ee51-1ee52 1ee54-1ee54 1ee57-1ee57 1ee59-1ee59 1ee5b-1ee5b 1ee5d-1ee5d
1ee5f-1ee5f 1ee61-1ee62 1ee64-1ee64 1ee67-1ee6a 1ee6c-1ee72 1ee74-1ee77 1ee79-1ee7c 1ee7e-1ee7e
1ee80-1ee89 1ee8b-1ee9b 1eea1-1eea3 1eea5-1eea9 1eeab-1eebb 1eef0-1eef1 1f000-1f02b 1f030-1f093
1f0a0-1f0ae 1f0b1-1f0bf 1f0c1-1f0cf 1f0d1-1f0f5 1f100-1f1ad 1f1e6-1f202 1f210-1f23b 1f240-1f248
1f250-1f251 1f260-1f265 1f300-1f6d7 1f6dd-1f6ec 1f6f0-1f6fc 1f700-1f773 1f780-1f7d8 1f7e0-1f7eb
1f7f0-1f7f0 1f800-1f80b 1f810-1f847 1f850-1f859 1f860-1f887 1f890-1f8ad 1f8b0-1f8b1 1f900-1fa53
1fa60-1fa6d 1fa70-1fa74 1fa78-1fa7c 1fa80-1fa86 1fa90-1faac 1fab0-1faba 1fac0-1fac5 1fad0-1fad9
1fae0-1fae7 1faf0-1faf6 1fb00-1fb92 1fb94-1fbca 1fbf0-1fbf9 20000-2a6df 2a700-2b738 2b740-2b81d
2b820-2cea1 2ceb0-2ebe0 2f800-2fa1d 30000-3134a e0001-e0001 e0020-e007f e0100-e01ef f0000-ffffd
100000-10fffd
"""


def _build_unicode_bounds() -> tuple[int, ...]:
    bounds: list[int] = []
    for tok in _UNICODE_14_RANGES_STR.split():
        lo_s, hi_s = tok.split("-")
        lo = int(lo_s, 16)
        hi = int(hi_s, 16) + 1
        if bounds and bounds[-1] == lo:
            bounds[-1] = hi
        else:
            bounds.append(lo)
            bounds.append(hi)
    return tuple(bounds)


_UNICODE_14_BOUNDS = _build_unicode_bounds()

# Sentinel for valid JSON numbers outside canon's integer domain
# (numbers with fraction/exponent or integers outside [-(2^53-1), 2^53-1]).
_NON_CANON_NUMBER = object()


class _JsonError(Exception):
    pass


_WS_RE = re.compile(r"[ \t\n\r]*")
_STR_CHUNK_RE = re.compile(r'[^"\\\x00-\x1f]*')
_HEX4_RE = re.compile(r"[0-9a-fA-F]{4}")
_NUM_RE = re.compile(r"-?(?:0|[1-9][0-9]*)(?:(\.[0-9]+))?(?:([eE][+-]?[0-9]+))?")
_SIMPLE_ESCAPES = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}


def _parse_json_string(text: str, pos: int) -> tuple[str, int]:
    """Parse a JSON string starting at opening quote text[pos] == '\"'."""
    pos += 1
    n = len(text)
    m = _STR_CHUNK_RE.match(text, pos)
    assert m is not None
    end = m.end()
    if end < n and text[end] == '"':
        return text[pos:end], end + 1

    parts: list[str] = []
    if end > pos:
        parts.append(text[pos:end])
    pos = end

    while pos < n:
        ch = text[pos]
        if ch == '"':
            return "".join(parts), pos + 1
        if ch != "\\":
            raise _JsonError()
        pos += 1
        if pos >= n:
            raise _JsonError()
        esc = text[pos]
        simple = _SIMPLE_ESCAPES.get(esc)
        if simple is not None:
            parts.append(simple)
            pos += 1
        elif esc == "u":
            if pos + 5 > n:
                raise _JsonError()
            h4 = text[pos + 1 : pos + 5]
            if _HEX4_RE.fullmatch(h4) is None:
                raise _JsonError()
            code = int(h4, 16)
            pos += 5
            if 0xD800 <= code <= 0xDBFF:
                if pos + 6 <= n and text[pos] == "\\" and text[pos + 1] == "u":
                    lo4 = text[pos + 2 : pos + 6]
                    if _HEX4_RE.fullmatch(lo4) is not None:
                        lo = int(lo4, 16)
                        if 0xDC00 <= lo <= 0xDFFF:
                            code = 0x10000 + ((code - 0xD800) << 10) + (lo - 0xDC00)
                            pos += 6
            parts.append(chr(code))
        else:
            raise _JsonError()

        m = _STR_CHUNK_RE.match(text, pos)
        assert m is not None
        end = m.end()
        if end > pos:
            parts.append(text[pos:end])
            pos = end

    raise _JsonError()


def _parse_json_bytes(data: bytes) -> tuple[bool, Any]:
    """Parse strict RFC 8259 JSON from UTF-8 bytes without BOM.

    Enforces:
    - no UTF-8 BOM
    - valid UTF-8
    - at most _MAX_JSON_DEPTH (512) nested arrays/objects (root container is #1)
    - no duplicate object keys at any depth
    - no NaN / Infinity
    - arbitrary-length numbers accepted (non-canon numbers return _NON_CANON_NUMBER)
    """
    if data.startswith(b"\xef\xbb\xbf"):
        return False, None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return False, None

    n = len(text)
    pos = _WS_RE.match(text, 0).end()  # type: ignore[union-attr]
    if pos >= n:
        return False, None

    # Stack entries: [is_obj: bool, container: dict | list, pending_key: str | None]
    stack: list[list[Any]] = []
    root: Any = None
    # States: 0 = EXPECT_VALUE, 1 = EXPECT_KEY, 2 = AFTER_VALUE
    state = 0

    try:
        while True:
            if state == 0:  # EXPECT_VALUE
                if pos >= n:
                    return False, None
                ch = text[pos]
                if ch == "{":
                    if len(stack) >= _MAX_JSON_DEPTH:
                        return False, None
                    pos = _WS_RE.match(text, pos + 1).end()  # type: ignore[union-attr]
                    if pos >= n:
                        return False, None
                    if text[pos] == "}":
                        pos += 1
                        val: Any = {}
                        if not stack:
                            root = val
                        else:
                            top = stack[-1]
                            if top[0]:
                                top[1][top[2]] = val
                                top[2] = None
                            else:
                                top[1].append(val)
                        state = 2
                    else:
                        stack.append([True, {}, None])
                        state = 1
                elif ch == "[":
                    if len(stack) >= _MAX_JSON_DEPTH:
                        return False, None
                    pos = _WS_RE.match(text, pos + 1).end()  # type: ignore[union-attr]
                    if pos >= n:
                        return False, None
                    if text[pos] == "]":
                        pos += 1
                        val = []
                        if not stack:
                            root = val
                        else:
                            top = stack[-1]
                            if top[0]:
                                top[1][top[2]] = val
                                top[2] = None
                            else:
                                top[1].append(val)
                        state = 2
                    else:
                        stack.append([False, [], None])
                        state = 0
                elif ch == '"':
                    val, pos = _parse_json_string(text, pos)
                    if not stack:
                        root = val
                    else:
                        top = stack[-1]
                        if top[0]:
                            top[1][top[2]] = val
                            top[2] = None
                        else:
                            top[1].append(val)
                    state = 2
                elif ch == "-" or ("0" <= ch <= "9"):
                    m = _NUM_RE.match(text, pos)
                    if m is None:
                        return False, None
                    end = m.end()
                    if (
                        m.group(1) is None
                        and m.group(2) is None
                        and (end - pos) <= 17
                    ):
                        iv = int(text[pos:end])
                        if _MIN_SAFE_INT <= iv <= _MAX_SAFE_INT:
                            val = iv
                        else:
                            val = _NON_CANON_NUMBER
                    else:
                        val = _NON_CANON_NUMBER
                    pos = end
                    if not stack:
                        root = val
                    else:
                        top = stack[-1]
                        if top[0]:
                            top[1][top[2]] = val
                            top[2] = None
                        else:
                            top[1].append(val)
                    state = 2
                elif ch == "t":
                    if not text.startswith("true", pos):
                        return False, None
                    pos += 4
                    val = True
                    if not stack:
                        root = val
                    else:
                        top = stack[-1]
                        if top[0]:
                            top[1][top[2]] = val
                            top[2] = None
                        else:
                            top[1].append(val)
                    state = 2
                elif ch == "f":
                    if not text.startswith("false", pos):
                        return False, None
                    pos += 5
                    val = False
                    if not stack:
                        root = val
                    else:
                        top = stack[-1]
                        if top[0]:
                            top[1][top[2]] = val
                            top[2] = None
                        else:
                            top[1].append(val)
                    state = 2
                elif ch == "n":
                    if not text.startswith("null", pos):
                        return False, None
                    pos += 4
                    val = None
                    if not stack:
                        root = val
                    else:
                        top = stack[-1]
                        if top[0]:
                            top[1][top[2]] = val
                            top[2] = None
                        else:
                            top[1].append(val)
                    state = 2
                else:
                    return False, None

            elif state == 1:  # EXPECT_KEY
                if pos >= n or text[pos] != '"':
                    return False, None
                key, pos = _parse_json_string(text, pos)
                top = stack[-1]
                if key in top[1]:
                    return False, None
                pos = _WS_RE.match(text, pos).end()  # type: ignore[union-attr]
                if pos >= n or text[pos] != ":":
                    return False, None
                pos = _WS_RE.match(text, pos + 1).end()  # type: ignore[union-attr]
                top[2] = key
                state = 0

            else:  # state == 2: AFTER_VALUE
                pos = _WS_RE.match(text, pos).end()  # type: ignore[union-attr]
                if not stack:
                    if pos != n:
                        return False, None
                    return True, root
                if pos >= n:
                    return False, None
                ch = text[pos]
                top = stack[-1]
                if top[0]:  # object
                    if ch == ",":
                        pos = _WS_RE.match(text, pos + 1).end()  # type: ignore[union-attr]
                        state = 1
                    elif ch == "}":
                        pos += 1
                        val = stack.pop()[1]
                        if not stack:
                            root = val
                        else:
                            parent = stack[-1]
                            if parent[0]:
                                parent[1][parent[2]] = val
                                parent[2] = None
                            else:
                                parent[1].append(val)
                        state = 2
                    else:
                        return False, None
                else:  # array
                    if ch == ",":
                        pos = _WS_RE.match(text, pos + 1).end()  # type: ignore[union-attr]
                        state = 0
                    elif ch == "]":
                        pos += 1
                        val = stack.pop()[1]
                        if not stack:
                            root = val
                        else:
                            parent = stack[-1]
                            if parent[0]:
                                parent[1][parent[2]] = val
                                parent[2] = None
                            else:
                                parent[1].append(val)
                        state = 2
                    else:
                        return False, None
    except _JsonError:
        return False, None


def _canon(value: Any, max_bytes: int | None = None) -> bytes | None:
    """Compute RFC 8785 (JCS) canonical bytes over the spec's restricted JSON domain.

    Returns None if the value lies outside the domain (or exceeds max_bytes).
    Iterative to avoid Python recursion limits on hostile input.
    """
    out = bytearray()
    # Stack items are either raw bytes to emit or (level, val) pairs.
    stack: list[Any] = [(0, value)]

    while stack:
        item = stack.pop()
        if type(item) is bytes:
            out.extend(item)
            if max_bytes is not None and len(out) > max_bytes:
                return None
            continue

        level, val = item
        if level > _MAX_CANON_DEPTH:
            return None

        t = type(val)
        if val is None:
            out.extend(b"null")
        elif t is bool:
            out.extend(b"true" if val else b"false")
        elif t is int:
            if val < _MIN_SAFE_INT or val > _MAX_SAFE_INT:
                return None
            out.extend(str(val).encode("ascii"))
        elif t is str:
            try:
                encoded = json.dumps(val, ensure_ascii=False).encode("utf-8")
            except UnicodeEncodeError:
                return None
            out.extend(encoded)
        elif t is list:
            if not val:
                out.extend(b"[]")
            else:
                if level >= _MAX_CANON_DEPTH:
                    return None
                out.append(0x5B)  # '['
                stack.append(b"]")
                child_level = level + 1
                for i in range(len(val) - 1, -1, -1):
                    stack.append((child_level, val[i]))
                    if i > 0:
                        stack.append(b",")
        elif t is dict:
            if not val:
                out.extend(b"{}")
            else:
                if level >= _MAX_CANON_DEPTH:
                    return None
                key_pairs: list[tuple[bytes, str]] = []
                for k in val:
                    if type(k) is not str:
                        return None
                    try:
                        u16 = k.encode("utf-16-be")
                    except UnicodeEncodeError:
                        return None
                    key_pairs.append((u16, k))
                key_pairs.sort(key=lambda pair: pair[0])
                out.append(0x7B)  # '{'
                stack.append(b"}")
                child_level = level + 1
                for i in range(len(key_pairs) - 1, -1, -1):
                    k = key_pairs[i][1]
                    kb = json.dumps(k, ensure_ascii=False).encode("utf-8")
                    stack.append((child_level, val[k]))
                    stack.append(b":")
                    stack.append(kb)
                    if i > 0:
                        stack.append(b",")
        else:
            return None

        if max_bytes is not None and len(out) > max_bytes:
            return None

    return bytes(out)


def _is_same(a: Any, b: Any) -> bool:
    ca = _canon(a)
    if ca is None:
        return False
    cb = _canon(b)
    if cb is None:
        return False
    return ca == cb


def _is_hex(s: Any, length: int) -> bool:
    return type(s) is str and len(s) == length and all(c in _HEX_CHARS for c in s)


def _decode_base64(s: Any) -> bytes | None:
    if type(s) is not str:
        return None
    if (len(s) & 3) != 0:
        return None
    try:
        raw = s.encode("ascii")
    except UnicodeEncodeError:
        return None
    try:
        return base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return None


def _is_valid_actor(s: Any) -> bool:
    if type(s) is not str:
        return False
    n = len(s)
    if n < 1 or n > 200:
        return False
    for ch in s:
        cp = ord(ch)
        if 0xD800 <= cp <= 0xDFFF:
            return False
        if (bisect_right(_UNICODE_14_BOUNDS, cp) & 1) == 0:
            return False
        if unicodedata.category(ch) == "Cc":
            return False
    if (
        unicodedata.category(s[0]) in _SPACE_CATS
        or unicodedata.category(s[-1]) in _SPACE_CATS
    ):
        return False
    if not unicodedata.is_normalized("NFC", s):
        return False
    return True


def _is_strictly_ascending_hex64_list(val: Any) -> bool:
    if type(val) is not list:
        return False
    prev: str | None = None
    for item in val:
        if not _is_hex(item, 64):
            return False
        if prev is not None and not (prev < item):
            return False
        prev = item
    return True


def _load_ed25519_key(pk_hex: Any) -> tuple[Ed25519PublicKey, bytes] | None:
    if not _is_hex(pk_hex, 64):
        return None
    if pk_hex in _WEAK_KEYS:
        return None
    raw = bytes.fromhex(pk_hex)
    y = int.from_bytes(raw, "little") & _Y_MASK
    if y >= _ED25519_P:
        return None
    try:
        return Ed25519PublicKey.from_public_bytes(raw), raw
    except Exception:
        return None


def _verify_ed25519(key: Ed25519PublicKey, sig_bytes: bytes, message: bytes) -> bool:
    if len(sig_bytes) != 64:
        return False
    try:
        key.verify(sig_bytes, message)
        return True
    except Exception:
        return False


def _check_trust(trust: Any) -> bool:
    if type(trust) is not dict or trust.keys() != _TRUST_KEYS:
        return False
    warrant = trust["warrant"]
    if type(warrant) is not str or warrant != "trust/3":
        return False
    keys = trust["keys"]
    if type(keys) is not dict:
        return False
    for actor, key_list in keys.items():
        if not _is_valid_actor(actor):
            return False
        if not _is_strictly_ascending_hex64_list(key_list):
            return False
    return _canon(trust) is not None


def _check_record(rec: Any) -> bytes | None:
    """Validate a Warrant 3 record (section 4) and return its canonical bytes, or None."""
    if type(rec) is not dict or rec.keys() != _RECORD_KEYS:
        return None

    warrant = rec["warrant"]
    if type(warrant) is not str or warrant != "3":
        return None

    kind = rec["kind"]
    if type(kind) is not str or kind not in _RECORD_KINDS:
        return None

    if not _is_valid_actor(rec["actor"]):
        return None

    at = rec["at"]
    if type(at) is not int or at < 0 or at > _MAX_SAFE_INT:
        return None

    prev = rec["prev"]
    if prev is not None and not _is_hex(prev, 64):
        return None

    lineage = rec["lineage"]
    if lineage is not None and not _is_hex(lineage, 64):
        return None

    refs = rec["refs"]
    if not _is_strictly_ascending_hex64_list(refs):
        return None

    body = rec["body"]
    if type(body) is not dict:
        return None

    schema = rec["schema"]
    if kind == "schema":
        if schema is not None:
            return None
    elif kind == "entity":
        if type(schema) is not str or not (1 <= len(schema) <= 100):
            return None
    else:
        if schema is not None and (
            type(schema) is not str or not (1 <= len(schema) <= 100)
        ):
            return None

    guard = rec["guard"]
    if guard is not None:
        if type(guard) is not dict or guard.keys() != _GUARD_KEYS:
            return None
        quorum = guard["quorum"]
        if type(quorum) is not int or quorum < 0 or quorum > _MAX_SAFE_INT:
            return None
        roles = guard["roles"]
        if type(roles) is not list:
            return None
        prev_role: str | None = None
        for role in roles:
            if not _is_valid_actor(role):
                return None
            if prev_role is not None and not (prev_role < role):
                return None
            prev_role = role
        if type(guard["match"]) is not dict:
            return None
        if not _is_strictly_ascending_hex64_list(guard["requires"]):
            return None

    if kind in ("attest", "challenge"):
        if lineage is not None or guard is not None:
            return None
        target = body.get("target")
        if not _is_hex(target, 64):
            return None
        idx = bisect_left(refs, target)
        if idx >= len(refs) or refs[idx] != target:
            return None

    # Check canon(body) <= 16384 bytes before canonicalizing the full record.
    if _canon(body, max_bytes=_MAX_BODY_BYTES) is None:
        return None

    return _canon(rec)


def verify(envelope: Any, signers: Any, trust: Any) -> str:
    """Verify an acceptance-v1 DSSE envelope.

    Returns "OK" on success, or the specification's refusal code on failure.
    Never raises.
    """
    try:
        # 0. RECEIVER (only with a trust; anything other than None is checked)
        if trust is not None:
            if not _check_trust(trust):
                return "RECEIVER"

        # 1. ENVELOPE
        if type(envelope) is not dict:
            return "ENVELOPE"
        payload_type = envelope.get("payloadType")
        if type(payload_type) is not str or payload_type != _PAYLOAD_TYPE:
            return "ENVELOPE"
        payload_bytes = _decode_base64(envelope.get("payload"))
        if payload_bytes is None:
            return "ENVELOPE"
        signatures = envelope.get("signatures")
        if type(signatures) is not list or len(signatures) == 0:
            return "ENVELOPE"

        # 2. SIGNATURE
        if signers is None:
            raw_signers: list[Any] = []
        elif isinstance(signers, (list, tuple)):
            raw_signers = list(signers)
        else:
            raw_signers = []

        if len(raw_signers) == 0 and trust is not None:
            effective_signers: list[Any] = [
                k for ks in trust["keys"].values() for k in ks
            ]
        else:
            effective_signers = raw_signers

        if len(effective_signers) == 0:
            return "SIGNATURE"

        loaded_keys: list[Ed25519PublicKey] = []
        seen_signers: set[str] = set()
        for s in effective_signers:
            if type(s) is str and s not in seen_signers:
                seen_signers.add(s)
                loaded = _load_ed25519_key(s)
                if loaded is not None:
                    loaded_keys.append(loaded[0])

        pae = (
            b"DSSEv1 "
            + str(len(_PAYLOAD_TYPE_BYTES)).encode("ascii")
            + b" "
            + _PAYLOAD_TYPE_BYTES
            + b" "
            + str(len(payload_bytes)).encode("ascii")
            + b" "
            + payload_bytes
        )

        sig_verified = False
        for entry in signatures:
            if type(entry) is not dict or "sig" not in entry:
                return "ENVELOPE"
            sig_bytes = _decode_base64(entry["sig"])
            if sig_bytes is None:
                return "ENVELOPE"
            if len(sig_bytes) == 64:
                for key in loaded_keys:
                    if _verify_ed25519(key, sig_bytes, pae):
                        sig_verified = True
                        break
            if sig_verified:
                break

        if not sig_verified:
            return "SIGNATURE"

        # 3. STATEMENT
        ok, stmt = _parse_json_bytes(payload_bytes)
        if not ok or type(stmt) is not dict:
            return "STATEMENT"
        stmt_type = stmt.get("_type")
        if type(stmt_type) is not str or stmt_type != _STATEMENT_TYPE:
            return "STATEMENT"
        pred_type = stmt.get("predicateType")
        if type(pred_type) is not str or pred_type != _PREDICATE_TYPE:
            return "STATEMENT"

        # 4. PREDICATE (shape: exactly the twelve members)
        pred = stmt.get("predicate")
        if type(pred) is not dict or pred.keys() != _PREDICATE_KEYS:
            return "PREDICATE"

        # 5. RECORD
        rec_wrap = pred["record"]
        if type(rec_wrap) is not dict or rec_wrap.keys() != _RECORD_WRAP_KEYS:
            return "RECORD"
        rec_r = rec_wrap["record"]
        canon_r = _check_record(rec_r)
        if canon_r is None:
            return "RECORD"
        if rec_r["kind"] != "attest":
            return "RECORD"
        verdict = rec_r["body"].get("verdict")
        if type(verdict) is not str or verdict != "accept":
            return "RECORD"

        id_r_bytes = hashlib.sha256(canon_r).digest()
        id_r = id_r_bytes.hex()

        # 6. ACTOR_SIG
        sig_s = rec_wrap["sig"]
        if type(sig_s) is not dict or sig_s.keys() != _SIG_KEYS:
            return "ACTOR_SIG"
        ed25519_hex = sig_s["ed25519"]
        if not _is_hex(ed25519_hex, 128):
            return "ACTOR_SIG"
        actor_key = pred["actorKey"]
        loaded_actor = _load_ed25519_key(actor_key)
        if loaded_actor is None:
            return "ACTOR_SIG"
        actor_pub, actor_pub_raw = loaded_actor
        expected_key_id = hashlib.sha256(actor_pub_raw).hexdigest()
        sig_key = sig_s["key"]
        if type(sig_key) is not str or sig_key != expected_key_id:
            return "ACTOR_SIG"
        if not _verify_ed25519(
            actor_pub, bytes.fromhex(ed25519_hex), _ACTOR_SIG_PREFIX + id_r_bytes
        ):
            return "ACTOR_SIG"

        # 7. TARGET
        rec_t = pred["targetRecord"]
        canon_t = _check_record(rec_t)
        if canon_t is None:
            return "TARGET"
        id_t = hashlib.sha256(canon_t).hexdigest()
        target_id = rec_r["body"]["target"]
        if id_t != target_id:
            return "TARGET"

        # 8. PREDICATE (derived values + repository)
        repo = pred["repository"]
        if type(repo) is not str or _canon(repo) is None:
            return "PREDICATE"

        if rec_t["kind"] == "entity" and rec_t["lineage"] is None:
            derived_lineage: Any = target_id
        else:
            derived_lineage = rec_t["lineage"]

        derived_fields = (
            ("actorKey", actor_key),
            ("warrant", "3"),
            ("verdict", "accept"),
            ("acceptance", id_r),
            ("actor", rec_r["actor"]),
            ("at", rec_r["at"]),
            ("target", target_id),
            ("schema", rec_t["schema"]),
            ("lineage", derived_lineage),
        )
        for field_name, expected_val in derived_fields:
            if not _is_same(pred[field_name], expected_val):
                return "PREDICATE"

        # 9. SUBJECT
        if "subject" not in stmt:
            return "SUBJECT"
        derived_subject: list[dict[str, Any]] = [
            {
                "name": "warrant:record:" + target_id,
                "digest": {"sha256": target_id},
            }
        ]
        if rec_t["kind"] == "entity":
            t_body = rec_t["body"]
            commit = t_body.get("commit")
            if _is_hex(commit, 40):
                digest: dict[str, str] = {"gitCommit": commit}
                tree = t_body.get("tree")
                if _is_hex(tree, 40):
                    digest["gitTree"] = tree
                derived_subject.append(
                    {
                        "name": "git:" + repo + "@" + commit,
                        "digest": digest,
                    }
                )
        derived_subject.sort(key=lambda item: item["name"])
        if not _is_same(stmt["subject"], derived_subject):
            return "SUBJECT"

        # 10. UNBOUND (only with a trust)
        if trust is not None:
            allowed_keys = trust["keys"].get(rec_r["actor"])
            if allowed_keys is None or actor_key not in allowed_keys:
                return "UNBOUND"

        return "OK"
    except Exception:
        return "ENVELOPE"
