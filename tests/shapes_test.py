#!/usr/bin/env python3
"""The shapes of warrant/shapes.py, each against the same vectors, and the guard that keeps
them defined once.

Every predicate gets the vectors of the `$`-anchor family (a trailing "\\n", a trailing
"\\r\\n"), non-ASCII digits (\\d would match them), uppercase hex, one character too few and
one too many, and values that are not strings. A predicate must answer False for each one and
must never raise. S6 reads the source of warrant/, warrant_agent/ and tools/. A hex pattern
written anywhere outside shapes.py is a second definition, and S6 fails on it even when the
copy is correct: fourteen copies of one `$` defect (warrant #164) are why.

    python3 tests/shapes_test.py
"""
import ast
import os
import sys
from pathlib import Path

from world import ROOT, check, finish
from warrant import shapes as S

H64, H128, H32 = "a1" * 32, "b2" * 64, "c3" * 16
NOT_STR = {"integer": 5, "null": None, "list": ["a"], "bytes": b"a"}
# Hex patterns that are other shapes, not copies: none since Warrant 3 (a commit id is shapes.hex_of(v, 40)).
OTHER_SHAPES = set()


def answer(pred, v):
    """pred(v), or the exception it raised (a predicate must never raise)."""
    try:
        return pred(v)
    except Exception as e:      # noqa: BLE001
        return f"raised {type(e).__name__}"


def hex_vectors(valid):
    n = len(valid)
    return {"\\n": valid + "\n", "\\r\\n": valid + "\r\n", "\\n inside": valid[:n // 2] + "\n" + valid[n // 2 + 1:],
            "uppercase": valid.upper(), "mixed case": "A" + valid[1:], "short by one": valid[:-1],
            "long by one": valid + "a", "arabic-indic digits": "١" * n, "fullwidth digits": "０" * n,
            "non-ASCII letter": "é" * n, "non-hex": "g" * n, "leading space": " " + valid[1:], "empty": "",
            **NOT_STR}


def table(pred, valid, bad):
    """(ok, wrong): pred is True on every value of `valid` and False on every value of `bad`."""
    wrong = {f"valid {v!r}"[:60]: answer(pred, v) for v in valid if answer(pred, v) is not True}
    wrong.update({k: answer(pred, v) for k, v in bad.items() if answer(pred, v) is not False})
    return not wrong, wrong


def source_roots():
    """The directories S6 reads: the copy under test (WARRANT_IMPL) where it has one."""
    impl = Path(os.environ["WARRANT_IMPL"]) if os.environ.get("WARRANT_IMPL") else None
    return {d: (impl / d if impl is not None and (impl / d).is_dir() else ROOT / d) for d in ("warrant", "warrant_agent", "tools")}


def hex_patterns():
    """[(file, pattern)]: every string constant passed to a call, in the Python source of
    warrant/, warrant_agent/ and tools/, that spells a hex character class."""
    out = []
    for name, d in source_roots().items():
        for p in sorted(d.rglob("*.py")):
            if "__pycache__" in p.parts:
                continue
            rel = f"{name}/{p.relative_to(d).as_posix()}"
            for node in ast.walk(ast.parse(p.read_text())):
                if isinstance(node, ast.Call):
                    for a in node.args:
                        if isinstance(a, ast.Constant) and isinstance(a.value, str) and "0-9a-f" in a.value:
                            out.append((rel, a.value))
    return out


def main():
    ok, wrong = table(S.hex64, [H64, "0" * 64, "f" * 64], hex_vectors(H64))
    check("S1", ok and S.HEX64.pattern.endswith(r"\Z"), "hex64: exactly 64 lowercase hex digits; no newline, CRLF, "
          "uppercase, non-ASCII digit, wrong length or non-string passes, and none raises", wrong)
    ok, wrong = table(S.hex128, [H128], hex_vectors(H128))
    check("S2", ok, "hex128 (a signature): the same vectors at 128 digits", wrong)
    ok, wrong = table(lambda v: isinstance(v, str) and S.HEX32.match(v) is not None, [H32], hex_vectors(H32))
    check("S3", ok, "HEX32 (a view token): the same vectors at 32 digits", wrong)
    bad = {f"id {k}": f"{v}:0" if isinstance(v, str) else v for k, v in hex_vectors(H64).items()}
    bad.update({"index \\n": f"{H64}:0\n", "index \\r\\n": f"{H64}:0\r\n", "leading zero": f"{H64}:01",
                "double zero": f"{H64}:00", "five digits": f"{H64}:10000", "arabic-indic index": f"{H64}:١",
                "negative": f"{H64}:-1", "no index": f"{H64}:", "no colon": H64, "space": f"{H64}: 1"})
    ok, wrong = table(lambda v: S.hex_of(v, 40), ["ab" * 20], hex_vectors("ab" * 20))
    check("S7", ok and not S.hex_of("ab" * 20, 64) and S.hex_of("", 0), "hex_of(v, n): exactly n lowercase hex "
          "digits (a git object id), the same vectors at 40", wrong)
    ok, wrong = table(S.qref, [f"{H64}:0", f"{H64}:7", f"{H64}:9999"], bad)
    check("S4", ok, "qref: <hex64>:<index 0-9999 without leading zeros>, the same hex vectors and the index's own", wrong)
    bad = {f"id {k}": f"s0fractal/time-lab:{v}" if isinstance(v, str) else v for k, v in hex_vectors(H64).items()}
    bad.update({"no store": f":{H64}", "no colon": H64, "\\n after store": f"a\n:{H64}", "space in store": f"a b:{H64}",
                "two colons": f"a:b:{H64}", "leading dot": f".a:{H64}", "leading slash": f"/a:{H64}", "long store": f"{'a' * 129}:{H64}",
                "store non-ASCII": f"é:{H64}"})
    ok, wrong = table(S.citation, [f"s0fractal/time-lab:{H64}", f"time-lab:{H64}", f"a:{H64}", f"{'a' * 128}:{H64}"], bad)
    check("S8", ok and S.CITATION.pattern.endswith(r"\Z"), "citation: <store>:<hex64>, the same hex vectors and the store's own", wrong)
    valid = ["claude", "codex", "checker sha256:" + H64, "Ünïcödé", "a" * 200, "\U0001f600" * 200, "a b"]
    bad = {"\\n": "codex\n", "\\r\\n": "codex\r\n", "\\n inside": "co\ndex", "tab": "co\tdex", "NUL": "co\x00dex",
           "201 code points": "a" * 201, "201 astral": "\U0001f600" * 201, "not NFC": "é",
           "leading space": " codex", "trailing space": "codex ", "trailing NBSP": "codex ",
           "line separator": "codex ", "paragraph separator": " codex", "empty": "", **NOT_STR}
    ok, wrong = table(S.is_actor, valid, bad)
    check("S5", ok and S.actor_problem("a" * 201) == "must be a string ≤ 200", "actor ids (SPEC-3-21): at most 200 code "
          "points, NFC, no Cc, no white space at the ends; a checker named by its code's hash is one", wrong)
    import unicodedata
    later = ["\U00016D67\U00016D67", "\U0001FAE8", "a\U00031350", "\U000E0080", "codex\U0010FFFF", "e\u0301\U000E0080"]
    reasons = {S.actor_problem(x) for x in later}
    spans = [tuple(int(x, 16) for x in r.split("-")) for r in S.UNICODE14_ASSIGNED.split(",")]
    cps = [c for a, b in spans for c in range(a, b + 1)]
    if unicodedata.unidata_version == "14.0.0":
        sys.path.insert(0, str(ROOT / "tests"))
        import unicode14_table as gen
        table_ok, how = S.UNICODE14_ASSIGNED == gen.table(), "equal to this interpreter's Unicode 14.0.0 tables"
    else:
        table_ok, how = all(unicodedata.category(chr(c)) != "Cn" for c in cps), f"assigned under this interpreter's {unicodedata.unidata_version} too"
    check("S9", S.is_actor("\u0870") and S.is_actor("a\u0870b") and reasons == {"must use only code points assigned in Unicode 14.0.0"}
          and (len(spans), len(cps)) == (698, 284278) and table_ok,
          "actor ids use only code points assigned in Unicode 14.0.0, the format's version, checked first so the reason "
          "is one on every interpreter: U+0870 (new in 14.0) is an actor; U+16D67 twice (16.0, minds #94), U+1FAE8 "
          f"(15.0), U+31350 (15.0), an unassigned and a noncharacter are not, nor one also not in NFC; the carried table ({how})", (reasons, len(spans)))
    held = set(cps)
    parted = [hex(c) for c in range(0x110000) if S.assigned14(c) != (c in held)]
    check("S11", not parted, "a code point is assigned when the carried table's ranges hold it, their first and last ones "
          "too: every code point asked", parted[:5])
    cc = {c for c in range(0x110000) if unicodedata.category(chr(c)) == "Cc"}
    zs = {c for c in range(0x110000) if unicodedata.category(chr(c)) in ("Zs", "Zl", "Zp")}
    carried_cc = {c for a, b in S.CONTROL14 for c in range(a, b + 1)}
    check("S10", carried_cc == cc and set(S.SPACE14) == zs and not S.is_actor("a\x85b") and not S.is_actor("codex\u3000")
          and S.is_actor("co\u3000dex"),
          "the categories an actor id is checked for are carried as Unicode 14.0.0 has them (Codex 4fba55d3), not read from "
          f"the interpreter: Cc and Zs/Zl/Zp equal this interpreter's {unicodedata.unidata_version} sets", (len(cc), sorted(zs)))
    found = hex_patterns()
    outside = sorted({(f, p) for f, p in found if f != "warrant/shapes.py"} - OTHER_SHAPES)
    dollar = sorted((f, p) for f, p in found if p.endswith("$"))
    check("S6", not outside and not dollar and any(f == "warrant/shapes.py" for f, _ in found),
          "every hex shape is defined once, in warrant/shapes.py; no other module writes a copy, and none ends in `$`",
          {"copies": outside, "$": dollar})
    return finish("SHAPES")


if __name__ == "__main__":
    sys.exit(main())
