"""Ending a key (docs/V3.md §10): the trust names, for a key it no longer takes, the records signed by it that still count.

    warrant end PUBLIC [--except ID ...]          # in the repository's .warrant/v3.json

The list is every record this store, its sources and its own archive hold signed by the key, but those `--except` names and
each later one of the same key whose chain runs through them: whoever took the key went on from there. What a thief signed beside the
chain has to be named by itself: no reader can tell it from its owner's. Ending a key again takes away and never gives back."""
import json
from pathlib import Path

from . import engine as E
from . import jcs as C
from . import records as R
from . import shapes as S
from .graph import RULES
from .store import Refused, dot_of, read_inside, replace_file


def signed_by(snap, trust, public, archived=()):
    """{id: record} of the records whose line `public` signed, in `snap` and among the raw lines `archived`."""
    found = {}
    lines = [(i, e) for i, envs in snap.lines.items() for e in envs]
    for raw in archived:
        env, key, _ = snap.reading.line(raw)
        if env is not None:
            lines.append((key[0], env))
    for i, e in lines:
        r = e["record"]
        if e["sig"] is not None and public in E.bound(trust, r) and snap.reading.verifies(r, i, e["sig"], public):
            found[i] = r
    return found


def after(recs, ids):
    """`ids` and every record of `recs` whose chain of `prev` runs through one of them."""
    following = {}
    for i, r in recs.items():
        following.setdefault(r["prev"], []).append(i)
    out, todo = set(), list(ids)
    while todo:
        i = todo.pop()
        if i not in out:
            out.add(i)
            todo += following.get(i, [])
    return out


def end(root, snap, doc, public, but=()):
    """(v3.json's document with `public` ended, {"key", "actors", "counts", "left_out", "keys_left"}); `snap` is the store as it is read, sources included."""
    trust = doc["trust"]
    actors = sorted(a for a, ks in trust["keys"].items() if public in ks)
    if not S.hex64(public) or not actors:
        raise Refused(f"the trust binds no key {public[:64]!r}: name the public key, 64 hex digits, as v3.json does")
    shelf = sorted(dot_of(root).glob("archive/**/records.jsonl"))
    recs = signed_by(snap, trust, public, [x + b"\n" for f in shelf for x in read_inside(f, dot_of(root)).split(b"\n") if x])
    strange = sorted(i for i in but if i not in recs)
    if strange:
        raise Refused(f"the key signed no record {strange[0][:64]} here")
    gone = after(recs, but)
    kept = set(recs) - gone
    if public in trust.get("ended", {}):
        kept &= set(trust["ended"][public])
    ended = dict(trust.get("ended", {}), **{public: sorted(kept)})
    size = len(C.canon(dict(doc, trust=dict(trust, ended=ended))))
    if size > R.LINE_MAX - 1024 and any(e["record"]["schema"] == RULES for envs in snap.lines.values() for e in envs):
        raise Refused(f"TOO_LONG: {len(kept)} records of this key still count, and with their ids v3.json is {size} bytes: more than the {RULES} "
                      f"record that has to hold it may be ({R.LINE_MAX}), so no version of the rules could name it")
    left = {a: [k for k in trust["keys"][a] if k not in ended] for a in actors}
    return dict(doc, trust=dict(trust, ended=ended)), {"key": public, "actors": actors, "counts": len(kept), "left_out": sorted(set(recs) - kept),
                                                       "keys_left": left}


def write(root, doc):
    dot = dot_of(Path(root))
    replace_file(dot / "v3.json", (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode(), dot, ".v3.")
