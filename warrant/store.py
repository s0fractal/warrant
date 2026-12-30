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


ENDED = "KEY_ENDED: the trust has ended this key, and nothing it signs now counts"


def _terms(dot, trust, profile, stand_in=None):
    """[(trust, profile)] of those who read the store at `dot`: the writer's and, where they are others, the store's own. `stand_in` (actor, key, the keys it stands for):
    a key that signs only to try what a write would say counts in the store's own rules where one it stands for does (Codex on #906)."""
    from .engine import may_sign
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
        from .engine import head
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
