"""Ending a key (docs/V3.md §10): the trust names, for a key it no longer takes, the records signed by it that still count.

    warrant end PUBLIC [--except ID ...] [--sign-again SEED]          # in the repository's .warrant/v3.json

The list is every record this store, its sources and their archives hold signed by the key, but those `--except` names and
each later one of the same key whose chain runs through them, by whatever key the links between were signed: whoever took the key went on from
there. What a thief signed beside the chain, or after a link that is not here, has to be named by itself: no reader can tell it from its owner's
(`after_a_gap` in the answer names the first that still counts after a record that is nowhere here, by whatever key the links between were signed). Ending a key again takes away and never gives back.
A source that names one of the key's actors and cannot be read here, or that HEAD alone names, stops the command, and so does a record that HEAD holds and the checkout's file
does not: it would leave the list unseen, and for good.

`--sign-again SEED`, another key of the same actor, signs those records of this store that still count once more, and the list need not name them:
a record is authentic by any of its lines (docs/V3.md §8), so a key of any number of records can end."""
import json
import subprocess
from pathlib import Path

from . import engine as E
from . import jcs as C
from . import records as R
from . import shapes as S
from . import removed as RV
from . import sources as SRC
from .graph import RULES
from .store import Refused, Snapshot, Store, dot_of, replace_file, shelved


def read_lines(snap, archived=()):
    """[(id, envelope)] of every line of `snap` and of the raw lines `archived`, whoever signed it."""
    lines = [(i, e) for i, envs in snap.lines.items() for e in envs]
    for raw in archived:
        env, key, _ = snap.reading.line(raw)
        if env is not None:
            lines.append((key[0], env))
    return lines


def signed_by(snap, trust, public, archived=()):
    """{id: record} of the records whose line `public` signed, in `snap` and among the raw lines `archived`."""
    found = {}
    for i, e in read_lines(snap, archived):
        r = e["record"]
        if e["sig"] is not None and public in E.bound(trust, r) and snap.reading.verifies(r, i, e["sig"], public):
            found[i] = r
    return found


def after(recs, ids, until=()):
    """`ids` and every record of `recs` whose chain of `prev` runs through one of them, no further than one of `until`. A link is an id, so it holds
    whoever signed the record that names it."""
    following = {}
    for i, r in recs.items():
        following.setdefault(r["prev"], []).append(i)
    out, todo = set(), list(ids)
    while todo:
        i = todo.pop()
        if i not in out:
            out.add(i)
            todo += () if i in until else following.get(i, [])
    return out


def _committed(root, snap):
    """The raw lines of the records file that HEAD holds and `snap` lacks."""
    return sorted(RV.own_lines(root) - set(snap.raw))


def unread(root, snap, doc, trust, profile, public, rows):
    """Of the sources `rows` (sources.with_sources) says were not read, or not whole, those that may hold a record signed by `public`; `snap`: the store's own.
    One that HEAD names and this checkout does not was not read either: HEAD's sources.json and its records are assessed as they stand there, and once more
    beside the checkout's, since either may have dropped what the other reads (Codex on #898). The rules are the checkout's: the end is written into those."""
    declared = SRC.all_declared(snap, doc, trust, profile)
    speaks = lambda s: any(public in trust["keys"].get(a, []) for a in s["actors"])      # noqa: E731
    mine = {s["name"] for s in declared if speaks(s)}
    try:
        said, lines = RV.own_sources(root), RV.own_lines(root)
    except (OSError, subprocess.CalledProcessError) as e:
        raise Refused(f"cannot read what HEAD holds in this checkout ({RV.why(e)}). A source named there could be missed, so nothing was written. "
                      "Repair the repository and run this again") from None
    said = {} if said is None else C.parse(said)
    held = {(s["ref"], *s["actors"]): s for raw in (lines, lines.union(snap.raw))
            for s in SRC.all_declared(Snapshot(raw, snap.blobs, sort=True, known=snap), said, trust, profile)}
    here = {(s["ref"], a) for s in declared for a in s["actors"]}
    away = [f"{s['name']} (HEAD names it, and this checkout does not: bring {RV.SOURCES} and the records back, or commit that it is gone)"
            for s in held.values() if speaks(s) and not {(s["ref"], a) for a in s["actors"]} <= here]
    rows = [x for x in rows if x["name"] in mine]
    return away + SRC.unread(rows) + [f"{x['name']} (its branch here and origin's copy have parted, and one alone is read: bring them together)"
                               for x in rows if x["commit"] and not x.get("why") and SRC.parted(root, x["ref"])]


def _on_shelves(root, sources):
    """(the raw lines of the archives, those of the records file that HEAD holds). The archives: this store's, as they lie here and as HEAD holds
    them (a sparse checkout leaves the files out; Codex on #898), and of each source's what its actors wrote."""
    whose = "what this checkout's HEAD holds"
    try:
        committed, held = RV.own_lines(root), RV.own_archive(root).union(shelved(dot_of(root)))
        whose = "a source's archive"
        return sorted(held.union(*(RV.archive_at(root, commit, actors) for commit, actors, *_ in sources))), committed
    except (OSError, subprocess.CalledProcessError) as e:
        raise Refused(f"cannot read {whose} ({RV.why(e)}). The records there would stop counting, so nothing was written. "
                      "Repair the repository and run this again") from None


def _fits(snap, doc, listed):
    """Refused where the store's rules are a record and `doc`, whose list holds `listed` ids, is longer than its body may be."""
    size = len(C.canon(dict(doc, state="in force")))         # the body of the version of the rules that has to say this
    if size > R.BODY_MAX and any(e["record"]["schema"] == RULES for envs in snap.lines.values() for e in envs):
        raise Refused(f"TOO_LONG: the list would name {listed} records, and the {RULES} record that has to hold it would be {size} bytes (at most {R.BODY_MAX}). "
                      "Add --sign-again SEED with another key of the same actor: it signs those records once more, and the list can leave them out")


def end(root, snap, doc, public, but=(), again=None, sources=()):
    """(v3.json's document with `public` ended, {"key", "actors", "counts", "signed_again", "left_out", "after_a_gap", "keys_left"}, the lines to add);
    `snap` is the store as it is read, sources included, and `sources` where those lie (sources.places), for their archives. The lines: what still counts of this store's own, signed by `again`, a key that counts for the same actor."""
    trust, but = doc["trust"], frozenset(but)
    actors = sorted(a for a, ks in trust["keys"].items() if public in ks)
    if not S.hex64(public) or not actors:
        raise Refused(f"the trust binds no key {public[:64]!r}: name the public key, 64 hex digits, as v3.json does")
    archived, committed = _on_shelves(root, sources)
    lost = sorted(committed - set(snap.raw))
    recs = signed_by(snap, trust, public, archived)
    absent = {i: r for i, r in signed_by(Snapshot([], {}, known=snap), trust, public, lost).items() if i not in recs}      # committed, and in no store here
    named = set(trust.get("ended", {}).get(public, ()))
    away = named - set(recs) - but                      # counted when the list was written, and not here now
    strange = sorted(i for i in but if i not in recs and i not in named and i not in absent)
    if strange:
        raise Refused(f"--except {strange[0][:64]}: this key signed no such record in this store")
    if away and but:
        raise Refused(f"{len(away)} record(s) of the key's list are not in this store ({min(away)[:12]}), so it is unknown whether they came after a record "
                      "given to --except. Restore them, or give their ids with --except too")
    here = {i: e["record"] for i, e in read_lines(snap, [*archived, *lost])}                 # HEAD's lines whoever signed them: a link is a link
    gone = after(here, but) if but else set()
    kept = set(recs) - gone
    lacking = set(absent) - gone
    if lacking and public not in trust.get("ended", {}):
        raise Refused(f"{len(lacking)} record(s) signed by this key are committed in HEAD and missing from the checkout ({min(lacking)[:12]}). They would stop "
                      "counting, so nothing was written. Restore .warrant/records.jsonl, or give their ids with --except")
    if public in trust.get("ended", {}):
        kept = kept & named | away
    if again is not None and (again.public == public or not any(E.may_sign(trust, a, again.public) for a in actors)):
        raise Refused(f"the key to sign again with is not another key the trust binds to {', '.join(actors)} and has not ended")
    twice = set() if again is None else {i for i in Store(dot_of(root)).snapshot().lines if i in kept and E.may_sign(trust, recs[i]["actor"], again.public)}
    ended = dict(trust.get("ended", {}), **{public: sorted(kept - twice)})
    doc = dict(doc, trust=dict(trust, ended=ended))
    _fits(snap, doc, len(kept - twice))
    gaps = {i for i, r in here.items() if r["prev"] and r["prev"] not in here}
    said = {"key": public, "actors": actors, "counts": len(kept), "signed_again": len(twice), "left_out": sorted(set(recs) - kept),
            "after_a_gap": sorted(after(here, gaps, kept) & kept),
            "keys_left": {a: [k for k in trust["keys"][a] if k not in ended] for a in actors}}
    return doc, said, [R.line(recs[i], again)[1] for i in sorted(twice)]


def write(root, decide):
    """Put an end into v3.json, the lines signed again into the store before it, and return what `end` says of it. `decide()` reads all that the answer rests on
    and gives `end`'s. It is asked once before the writers' lock and once under it, and the two have to be the same: else the end of another key would be
    undone, or a record that came meanwhile, here, in a source, an archive or HEAD, would be named nowhere (Codex on #898). Git takes no lock of ours, so
    what it changes is seen by reading it again."""
    dot, made = dot_of(Path(root)), decide()
    store = Store(dot)
    with store.locked():
        if decide() != made:
            raise Refused("CHANGED: v3.json, the store's records or what lies beside them were changed by another writer meanwhile. Nothing was written: run this again")
        doc, said, lines = made
        if lines:                                # before the key ends: stopped between the two, the store holds a second line that harms nothing
            store.add_held(lines, readable=(doc["trust"], doc["profile"], SRC.joined(Path(root))))
        replace_file(dot / "v3.json", (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode(), dot, ".v3.")
    return said
