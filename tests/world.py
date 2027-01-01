"""Shared fixtures of the test files: deterministic keys, a check list that a mutant run reads, and a
repository directory with a Warrant 3 store (.warrant/records.jsonl, blobs/, v3.json) built through the
package's own Store, so every record is a real signed line."""
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from warrant import bootstrap as B          # noqa: E402
from warrant import engine as E             # noqa: E402
from warrant import jcs as C                # noqa: E402
from warrant import keys as K               # noqa: E402
from warrant import merkle as M             # noqa: E402
from warrant import records as R            # noqa: E402
from warrant.store import Refused, Store    # noqa: E402

FAILS = []
ACTORS = ("alice", "bob", "carol", "eve", "dave")
KEYS = {a: K.Key.from_seed_hex(f"{i + 1:02x}" * 32) for i, a in enumerate(ACTORS)}
ROLES = {"schema/author": ["alice"], "claim/verifier": ["carol"], "roadmap/acceptor": ["bob"], "roadmap/owner": ["dave"],
         "pr/acceptor": ["bob"], "pr/owner": ["dave"], "replayer": ["carol"]}


# The mutant harness (tests/mutants.py) runs one section of a test file, not all of it, and stops at its case's FAIL:
#   WARRANT_SECTION=a,b   run_sections runs only the sections (functions) of these names;
#   WARRANT_CASE_MAP=FILE  each check appends "<case id>\t<section>\n" to FILE: the map a clean run builds;
#   WARRANT_STOP=X,Y      the process ends (status 1) right after printing `FAIL X` or `FAIL Y`.
# Unset, a test file runs whole and nothing changes. The verdict is the printed `FAIL <case>` line either way.
SECTION = "main"


def check(name, ok, detail="", extra=None):
    """One case's verdict: `ok   ID ...` or `FAIL ID ...`; a mutant is killed only by a FAIL line of its case.
    check(ID, ok, what, detail) is the form with the id and its text apart."""
    if extra is not None:
        name, detail = f"{name} {detail}", extra
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": {str(detail)[:2000]}"), flush=True)
    case = str(name).split()[0] if str(name).split() else ""
    if os.environ.get("WARRANT_CASE_MAP"):
        with open(os.environ["WARRANT_CASE_MAP"], "a", encoding="utf-8") as f:
            f.write(f"{case}\t{SECTION}\n")
    if not ok:
        FAILS.append(name)
        if case in os.environ.get("WARRANT_STOP", "").split(","):
            sys.stdout.flush()
            os._exit(1)


def run_sections(sections):
    """Run a test file's sections (its *_cases functions) in order, or only those WARRANT_SECTION names; then
    finish(). A name that is no section of this file is refused (status 2), never a silent full run."""
    global SECTION
    if os.environ.get("WARRANT_LIST_SECTIONS"):
        print("SECTIONS " + " ".join(f.__name__ for f in sections), flush=True)
        return 0
    only = [x for x in os.environ.get("WARRANT_SECTION", "").split(",") if x]
    names = {f.__name__ for f in sections}
    unknown = [x for x in only if x not in names]
    if unknown:
        print(f"NO_SUCH_SECTION {unknown}", flush=True)
        return 2
    for f in sections:
        if only and f.__name__ not in only:
            continue
        SECTION = f.__name__
        f()
    SECTION = "main"
    return finish()


def finish(_name=None):
    print("all passed" if not FAILS else f"FAILED {len(FAILS)}: {' '.join(f.split()[0] for f in FAILS)}")
    return 1 if FAILS else 0


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True,
                          env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                                   GIT_COMMITTER_EMAIL="t@t", GIT_AUTHOR_DATE="2026-10-27T00:00:00Z",
                                   GIT_COMMITTER_DATE="2026-10-27T00:00:00Z")).stdout.strip()


class Repo:
    """A repository directory: `.warrant/v3.json` (trust of ACTORS' keys, profile `roles`), the bootstrap
    schemas filed by alice (schema/author, quorum 1), and records appended through Store.append."""

    def __init__(self, roles=None, base=None, git_init=False, name="s0fractal/warrant"):
        self.tmp = tempfile.TemporaryDirectory(dir=base)
        self.home = Path(os.path.realpath(self.tmp.name))
        self.root = self.home / "repo"
        self.dot = self.root / ".warrant"
        self.dot.mkdir(parents=True)
        self.store = Store(self.dot).init()
        self.roles = roles or ROLES
        self.trust = {"warrant": "trust/3", "keys": {a: [k.public] for a, k in sorted(KEYS.items())}}
        self.profile = {"warrant": "profile/3", "roles": {r: sorted(a) for r, a in sorted(self.roles.items())}}
        self.write_config(name)
        self.t = 1_800_000_000
        self.schemas = {s["name"]: self.put("alice", "schema", s) for s in B.SCHEMAS}
        if git_init:
            git(self.root, "init", "-q", "-b", "master")
            self.commit("base")

    def write_config(self, name="s0fractal/warrant"):
        doc = {"warrant": "repository/3", "repository": name, "trust": self.trust, "profile": self.profile}
        (self.dot / "v3.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")

    def seed(self, actor):
        p = self.home / "keys" / f"{actor}.seed"
        p.parent.mkdir(exist_ok=True)
        p.write_text(KEYS[actor].seed_hex())
        return p

    def put(self, actor, kind, body, schema=None, lineage=None, refs=(), guard=None, at=None):
        self.t += 1
        r = R.record(kind, actor, self.t if at is None else at, body, schema, lineage, refs, guard)
        return self.append(r, KEYS[actor])

    def append(self, r, key):
        """One Reading for the world: a store of hundreds of records is not parsed whole again for each."""
        self.known = getattr(self, "known", None) or self.store.snapshot()
        try:
            return self.store.append(r, key, self.trust, known=self.known, profile=self.profile)
        except Refused as e:
            if not str(e).startswith(("LINEAGE_", "INVALID")) and "A reader would list the record as a problem" not in str(e):
                raise
        # no writer forks a lineage or files what no reader counts: a store holds either when branches are united, line by line
        i, line = R.line(dict(r, prev=E.head(self.store.snapshot(), self.trust, r["actor"])["id"]), key)
        self.store.add_lines([line])
        return i

    def attest(self, actor, target, **body):
        return self.put(actor, "attest", dict({"verdict": "accept"}, **body, target=target), refs=[target])

    def entity(self, actor, schema, body, lineage=None, refs=(), guard="default", requires=()):
        s = next(x for x in B.SCHEMAS if x["name"] == schema)
        g = (s["states"] or {}).get(body.get("state")) if guard == "default" else guard
        if g is not None and requires:
            g = dict(g, requires=sorted(set(g["requires"]) | set(requires)))
        refs = sorted(set(refs) | R.body_refs(s["fields"], body))
        return self.put(actor, "entity", body, schema, lineage, refs, g)

    def blob(self, data):
        return self.store.put_blob(data if isinstance(data, bytes) else json.dumps(data, sort_keys=True).encode())

    def report(self):
        return E.assess(self.store.snapshot(), self.trust, self.profile)

    def commit(self, msg):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--allow-empty", "-m", msg)
        return git(self.root, "rev-parse", "HEAD")


def moved_to_source(r, base, actor):
    """What `r` (a Git repository) holds beyond the lines `base` moves to a source of `actor`, with the blobs only it needs; `base` stays its own."""
    held = {p.name for p in (r.dot / "blobs").iterdir()}
    git(r.root, "update-ref", f"refs/heads/stores/{actor}", r.commit(f"what the source of {actor} holds"))
    r.store.write_lines(base)
    needed = {b for b in held if any(b.encode() in ln for ln in base)}
    for b in held - needed:
        (r.dot / "blobs" / b).unlink()
    (r.dot / "sources.json").write_text(json.dumps({"warrant": "sources/1", "sources": [{"name": actor, "actors": [actor], "ref": f"refs/heads/stores/{actor}"}]}))
    r.known = None
    r.commit("the source is named")


def signed_sources_store():
    """(publisher, source, obligation, closure, challenge): the publisher's own signed store@1 records name the source twice, once
    by no identity for bob and once by its identity for carol, once by another store's identity for dave, and a place that is no
    ref for eve; bob's challenge of
    the publisher's accepted closure, carol's and dave's words are only there. For the remote reader and the browser's (Codex 0920af2e)."""
    from warrant import gate as GT
    from warrant import subscriptions as SUB
    r, side = Repo(), Repo()
    for x in (r, side):
        x.put("alice", "schema", GT.RULES_SCHEMA)
    r.attest("alice", r.put("bob", "schema", SUB.STORE_SCHEMA))
    ident = side.put("bob", "entity", dict(json.loads((side.dot / "v3.json").read_text()), state="in force"), GT.RULES)
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "ship", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "ship", "serves": []}, lineage=o)
    r.attest("bob", d)
    ch = side.put("bob", "challenge", {"target": d, "statement": "counterexample"}, refs=[d])
    for who in ("carol", "dave"):
        side.attest(who, d, verdict="seen")
    for who, i in (("bob", None), ("carol", ident), ("dave", "ab" * 32)):
        r.put("alice", "entity", dict({"state": "read", "where": ["refs/heads/stores/side", "/elsewhere"], "name": "side", "actors": [who]},
                                      **({"identity": i} if i else {})), SUB.SCHEMA)
    r.put("alice", "entity", {"state": "read", "where": ["/elsewhere", "https://example.org/x/"], "name": "away", "actors": ["eve"]}, SUB.SCHEMA)
    r.put("alice", "entity", {"state": "dropped", "where": ["refs/heads/stores/side"], "name": "gone", "actors": ["eve"]}, SUB.SCHEMA)
    return r, side, o, d, ch


# ---------------------------------------------------------------- a transparency log of the tests' own (warrant/tlog.py)

LOG, LOG_KEY = "log.test", K.Key.from_seed_hex("c7" * 32)


def b64(raw):
    return base64.b64encode(raw).decode()


def note(text, key=LOG_KEY, name=LOG):
    """`text` signed as a C2SP note by `key` under `name`."""
    hint = hashlib.sha256(name.encode() + b"\n\x01" + bytes.fromhex(key.public)).digest()[:4]
    return f"{text}\n\u2014 {name} {b64(hint + bytes.fromhex(key.sign(text.encode())))}\n"


def entry_of(digest, **over):
    return C.canon(dict({"apiVersion": "0.0.2", "kind": "hashedrekord", "spec": {"hashedRekordV002": {
        "data": {"algorithm": "SHA2_256", "digest": b64(digest)}, "signature": {"content": "", "verifier": {}}}}}, **over))


def logged(bodies, i, name=LOG, key=LOG_KEY, more=""):
    """The answer of a log of this file's own, which holds `bodies`, about entry i."""
    text = f"{name}\n{len(bodies)}\n{b64(bytes.fromhex(M.root(bodies)))}\n{more}"
    return {"logIndex": str(i), "canonicalizedBody": b64(bodies[i]), "inclusionProof": {
        "hashes": [b64(bytes.fromhex(h)) for h in M.path(bodies, i)], "checkpoint": {"envelope": note(text, key, name)}}}


def linked_stores(r):
    """For each place in the store of `r` (made with git_init) that a link can take, inside the repository or out of it: put it there, yield the place's
    name, and take it back."""
    from pathlib import Path
    (r.dot / "archive" / "2026-12").mkdir(parents=True, exist_ok=True)
    (r.dot / "archive" / "2026-12" / "records.jsonl").touch()
    blob = r.store.put_blob(b"a blob of the linked stores")
    for part in ("", "records.jsonl", "blobs", f"blobs/{blob}", "v3.json", "archive", "archive/2026-12", "archive/2026-12/records.jsonl"):
        for base in (Path(r.root), Path(r.home)):
            there, here = base / "kept-elsewhere", r.dot / part if part else r.dot
            here.rename(there)
            here.symlink_to(os.path.relpath(there, here.parent), target_is_directory=there.is_dir())
            yield (part.split("/")[0] + "/…" * part.count("/") or ".warrant", base == Path(r.root))
            here.unlink()
            there.rename(here)
