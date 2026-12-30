"""Canonical JSON (SPEC §2): RFC 8785 over integers, strings, booleans, null,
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
