"""The store (docs/V3.md §8): `records.jsonl`, one canonical line per record, and `blobs/<sha256>`.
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

from . import keys as K
from . import records as R

LIMITS = {"records": 200_000, "bytes": 256 << 20, "refs": 4096, "depth": 4096, "requires": 128}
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
    1c3f12bcf1a9)."""
    return Path(confined(Path(root) / ".warrant", root))


def read_inside(path, base):
    """The bytes of `path`, refused unless its real path lies in `base`: a configuration a repository holds (its
    `.warrant/v3.json`) is read from that repository only, never through a link to a file outside it (Codex finding
    d6127c0fd71d)."""
    return Path(confined(path, base)).read_bytes()


def rules_file(dot):
    """The v3.json of the store in `dot`: a document that holds a trust and a profile. Whatever else is there is refused, never raised as the
    accident it happens to cause in the reader; whether the two are well formed is the engine's to say (trust_problem, profile_problem)."""
    try:
        doc = C.parse(read_inside(Path(dot) / "v3.json", dot))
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
        from . import engine as E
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
        self.own = None                     # the ids of the store's own records, set where others' were read beside them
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
    from .engine import profile_problem, trust_problem
    if not os.path.lexists(dot / "v3.json"):
        return None
    try:
        doc = rules_file(dot)
    except Refused:
        return None
    trust, profile = doc["trust"], doc["profile"]
    return None if trust_problem(trust) or profile_problem(profile) else (trust, profile)


def weigh(dot, snap, data, trust, profile, joined=None, beside=None):
    """_read_back under the terms the writer goes by and, where they are not the store's own (`--trust FILE`), under the store's own too: whoever
    opens the store reads it by those, and a chain too short to count under the writer's may stand at its limit there (Codex on #898).
    `dot` None: the store of a source, which is read by the terms of the repository it stands beside."""
    _read_back(snap, data, trust, profile, joined, beside)
    own = None if dot is None else _own_terms(dot)
    if own not in (None, (trust, profile)):
        _read_back(snap, data, *own, joined, beside)


def _no_fork(snap, beside, records, trust, profile, joined=None):
    """Refused where one of `records` succeeds a version that already has a successor which counts: another writer filed it after this one read
    the store. Two of them fork the lineage for good (docs/V3.md §3), and what was one obligation has no state from then on. Read with the sources
    beside the store (`joined`): the version succeeded may be a source's, and without it its next version, filed here, counts for nothing."""
    nexts = [r["lineage"] for r in records if r["lineage"] is not None]
    after = set(nexts)
    if len(nexts) > len(after):
        raise Refused("LINEAGE_FORK: two of the records are the next version of one. Nothing was written: chain the second on the first")
    if profile is None or not after:
        return
    from .engine import View
    whole = Snapshot(sorted(set(snap.raw) | set(beside.raw), key=_line_id), {}, known=snap) if beside else snap
    whole = joined(whole, trust, profile) if joined else whole
    if not any(e[0]["record"]["lineage"] in after for e in whole.lines.values()):
        return
    view = View(whole, trust, profile)
    for i in sorted((*view.root_of, *view.schema_root)):
        x = view.recs[i]
        if x["lineage"] in after:
            raise Refused(f"LINEAGE_FORK: {x['lineage'][:12]} already has a next version, {i[:12]}. A second one would fork it for good. "
                          "Nothing was written: run this again, on what the store holds now")


def _no_new_conflict(snap, beside, records, data, trust, profile, joined=None):
    """Refused where `records` would leave a schema with no version in force that has one now: two next versions of one, or two first ones of one
    name, may both wait for a second author, and it is the word given to the second that forks them for good (Codex on #906)."""
    whole = Snapshot(sorted(set(snap.raw) | set(beside.raw), key=_line_id), {}, known=snap) if beside else snap
    said = {r["body"]["target"] for r in records if r["kind"] == "attest" and r["schema"] is None}
    if profile is None:
        return
    seen = whole.lines if not joined or said <= set(whole.lines) else joined(whole, trust, profile).lines       # a source may hold the schema the word is of
    if not any(r["kind"] == "schema" for r in [*records, *(seen[i][0]["record"] for i in said if i in seen)]):
        return
    from .engine import View

    def read(lines):
        s = Snapshot(lines, {}, sort=True, known=snap)
        v = View(joined(s, trust, profile) if joined else s, trust, profile)
        return {tuple(p[1:]) for p in v.problems if p[0] == "SCHEMA_CONFLICT"}, {root: bool(lin["forks"]) for root, lin in v.lineages.items()}
    (had, before), (has, after) = read(whole.raw), read([*whole.raw, *data])
    new = has - had
    if new:
        raise Refused(f"SCHEMA_CONFLICT: with this {', '.join(f'{x[:12]}: {why}' for x, why in sorted(new))}, and the schema would count for nothing from then on. "
                      "Nothing was written: another version of it is in force")
    torn = sorted(root for root, forks in after.items() if forks and before.get(root) is False)        # a schema that lets more actors write a next version counts what they wrote
    if torn:
        raise Refused(f"LINEAGE_FORK: under the schema this puts in force, {', '.join(x[:12] for x in torn[:5])} would have two next versions and no state for good. Nothing was written")


def _after(snap, beside, data):
    """The store `snap`, with what is read beside it, as the lines `data` would leave it."""
    return Snapshot([*snap.raw, *(beside.raw if beside else ()), *data], {**(beside.blobs if beside else {}), **snap.blobs}, sort=True, known=snap)


def _not_dropped(snap, beside, records, data, trust, profile, joined=None):
    """Refused where a reader would leave one of `records` out for what its schema says, or for having none that counts. Such a record was told to its writer as
    filed and was there for nobody; and one filed under a schema that still waits for its second author could not be held to rules nobody can read yet: two
    openings of one review, or two next versions of one duty, all counted the moment the schema did (Codex on #906)."""
    if profile is None or not any(r["kind"] == "entity" or (r["kind"] != "schema" and r["schema"] is not None) for r in records):
        return
    after = _after(snap, beside, data)
    if joined:
        after = joined(after, trust, profile)
    view = after.reading.view(after, trust, profile)
    for r in records:
        why = view.bad.get(R.rid(r), "")
        if why.startswith("INVALID"):
            raise Refused(f"{why}. No reader would count the record, so nothing was written")


def _read_back(snap, data, trust, profile, joined=None, beside=None):
    """Refused where a reader would not read the store `snap` with the lines `data` in it: a line it rejects, or a limit that refuses the whole."""
    from .engine import readable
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


def takes(dot, snap, records, data, trust, profile, joined=None, beside=None):
    """Refused where the store `snap` at `dot` is not to take `records`, whose lines are `data`: what every write is held to, and what a tool that only
    prepares a record asks, so that it offers none the write would refuse (Codex on #906)."""
    own = None if profile is not None else _own_terms(dot)
    terms = profile if own is None else own[1]
    joined = _once(joined) if joined else None
    _no_fork(snap, beside, records, trust, terms, joined)
    _no_new_conflict(snap, beside, records, data, trust, terms, joined)
    weigh(None if beside else dot, snap, data, trust, profile, joined, beside)
    _not_dropped(snap, beside, records, data, trust, terms, joined)


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.file, self.blobs = self.root / "records.jsonl", self.root / "blobs"

    def init(self):
        self.blobs.mkdir(parents=True, exist_ok=True)
        self.file.touch()
        return self

    def put_blob(self, data):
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
            yield
        finally:
            os.close(fd)

    def lines(self):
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
        from .engine import head
        out, data, chained = [], [], []
        with self.locked():
            own = _own_terms(self.root)                         # as they are now: the key may have ended since the caller read them
            if any(key.public in t.get("ended", {}) for t in (trust, own[0] if own else {})):
                raise Refused("KEY_ENDED: the trust has ended this key, and nothing it signs now counts")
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
        lines = set(lines)
        if any(not x[:-1] or b"\n" in x[:-1] or x[-1:] != b"\n" for x in lines):
            raise Refused("a line to be written is not one line with its end")
        out = b"".join(sorted(lines, key=key))
        replace_file(self.file, out, self.root, ".records.")
