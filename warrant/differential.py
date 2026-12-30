"""Differential assessment (roadmap G12): the published release n and this package assess one store under its
receiver (`.warrant/v3.json`), and their reports must be the same bytes but for the engine's identity.

    python -m warrant.differential --python N_PYTHON [--root DIR] [--declared FILE] [--release VERSION]

N_PYTHON is a Python whose site-packages hold the published warrant-graph n (installed from PyPI); it runs isolated
(-I: no script directory, no PYTHONPATH, no user site), from outside the checkout, so it imports n and never this
tree. Each report is canonical JSON. `code` (the digest of the engine's files) and `assessment` (the digest of the
operands, `code` among them) name the engine and differ whenever the engine does; every other member is compared
as bytes, after checking that each report's `assessment` is the digest of its own operands. A difference is admitted
only when FILE declares it: {"warrant": "differential/1", "differs": [MEMBER, ...], "because": TEXT}, naming exactly
the members that differ (an undeclared difference is refused, and so is a declared one that did not occur).

With --release VERSION, release n must also admit n+1 (roadmap G12, release.yml): n's own engine assesses the store and
finds an obligation@1 or obligation@2 lineage whose effective version is closed (`done`, its guard met: an acceptor accepted it), relied
on (ELIGIBLE), and lists `warrant-graph==VERSION` among its refs (`roadmap close --ref`). None: REFUSED. And n's
history must still be here: every record line and every blob of the store at n's tag (`v` + the version N_PYTHON's
warrant-graph names) is in this checkout's store. Release n+1 may challenge a record of n's history (a challenge, a new
version: the receiver's reliance answers it), never rewrite it; a missing line or blob is REFUSED, a missing tag UNMADE.

A pre-release (PEP 440) does not wait for a reviewer who is away (G19, G20): its duty's closure, filed and still
waiting for the word of an acceptor who is not its author and for nothing else, is enough once it has stood on the base branch for SILENCE_HOURS with no challenge by anyone.
Silence is not acceptance: the closure stays PENDING, a reviewer is still asked for it, and the verdict names it under
`release.silent`. What it needs is in `silent`. A stable release waits for the acceptance.

Prints the verdict as JSON; exit 0 SAME or DECLARED, 1 REFUSED, 2 when a report could not be made."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import engine as E
from . import jcs as C
from . import records as R
from . import sources
from .gate import PRERELEASE
from .pins import linked, mended
from .store import Args, Refused, Snapshot, Store, dot_of, read_inside, rules_file

FORMAT = "differential/1"
IDENTITY = ("assessment", "code")            # what names the engine, not what it found
OPERANDS = ("snapshot", "trust", "profile", "as_of", "code")
# run by N_PYTHON: the store and its receiver from argv, the report on stdout
SCRIPT = """import json, sys
from warrant import engine as E
from warrant.store import Store
dot, receiver = sys.argv[1], json.loads(sys.argv[2])
rep = E.assess(Store(dot).snapshot(), receiver["trust"], receiver["profile"], None)
sys.stdout.write(json.dumps(rep, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
"""

# run by N_PYTHON: the release duties n itself finds closed, accepted and relied on for one version
RELEASE_SCRIPT = """import json, sys
from warrant import engine as E, records as R
from warrant.store import Store
dot, receiver, want = sys.argv[1], json.loads(sys.argv[2]), sys.argv[3]
rep = E.assess(Store(dot).snapshot(), receiver["trust"], receiver["profile"], None)
recs = {}
with open(dot + "/records.jsonl", "rb") as f:
    for line in f:
        if line.strip():
            r = json.loads(line)["record"]
            recs[R.rid(r)] = r
found = sorted(lin["effective"] for lin in rep["lineages"].values()
               if lin["schema"] in ("obligation@1", "obligation@2") and lin["effective"] and lin["state"] == "done"
               and lin["reliance"] == "ELIGIBLE" and want in (recs.get(lin["effective"], {}).get("body", {}).get("refs") or []))
sys.stdout.write(json.dumps({"release": want, "accepted": found}))
"""
# run by N_PYTHON: the closures of one version's release duty that wait for nothing but a reviewer's word, by n's own
# assessment, and that no record of the store challenges, counted or not. PENDING alone is not that (Codex
# 69fca01b36d6): nothing it requires is open, and somebody but its author may accept it and has not spoken of it yet
WAITING_SCRIPT = """import json, sys
from warrant import engine as E, records as R
from warrant.store import Store
dot, receiver, want = sys.argv[1], json.loads(sys.argv[2]), sys.argv[3]
rep = E.assess(Store(dot).snapshot(), receiver["trust"], receiver["profile"], None)
recs = {}
with open(dot + "/records.jsonl", "rb") as f:
    for line in f:
        if line.strip():
            r = json.loads(line)["record"]
            recs[R.rid(r)] = r
against = {r["body"].get("target") for r in recs.values() if r["kind"] == "challenge"}
spoke = {(r["actor"], r["body"].get("target")) for r in recs.values() if r["kind"] == "attest"}
def asked(leaf):
    row = rep["versions"][leaf]
    could = {a for role in row["roles"] for a in receiver["profile"]["roles"].get(role, []) if (a, leaf) not in spoke} - {recs[leaf]["actor"]}
    return row["guard"] == "PENDING" and not row["open"] and bool(could)
found = sorted(lin["leaf"] for lin in rep["lineages"].values()
               if lin["schema"] in ("obligation@1", "obligation@2") and lin["reliance"] == "ELIGIBLE" and lin["leaf"] in recs
               and recs[lin["leaf"]]["body"].get("state") == "done" and want in (recs[lin["leaf"]]["body"].get("refs") or [])
               and lin["leaf"] not in against and asked(lin["leaf"]))
sys.stdout.write(json.dumps({"release": want, "waiting": found}))
"""
SILENCE_HOURS = 24                       # a day: every reviewer's usual limit ends within it
RELEASE_REF = "warrant-graph=={}"
# run by N_PYTHON: the version of the warrant-graph it imports, whose tag holds n's history
VERSION_SCRIPT = """import importlib.metadata, json, sys
sys.stdout.write(json.dumps(importlib.metadata.version("warrant-graph")))
"""
TAG = "refs/tags/v{}"                    # a tag only, never a branch of its name (Codex finding 9b3268821dd4)
VERSION = re.compile(r"\d+(?:\.\d+)*(?:(?:a|b|rc|\.post|\.dev)\d+)*\Z", re.ASCII)   # PEP 440's public characters


class Unmade(Exception):
    pass


def receiver(root):
    dot = dot_of(root)
    return dot, rules_file(dot)


def as_read(root):
    """(the store's own snapshot, that with the sources it names, its rules): a challenge that lies in a source stands against a release too
    (antigravity, reading #582)."""
    dot, doc = receiver(root)
    own = Store(dot).snapshot()
    return own, sources.with_sources(root, own, sources.config_doc(root), trust=doc["trust"], profile=doc["profile"])[0], doc


def head_report(root):
    _, snap, doc = as_read(root)
    return E.assess(snap, doc["trust"], doc["profile"], None)


def _laid(snap, at):
    """The directory `at` as a store of `snap`: n reads a store's own records alone, so the sources are laid beside them for it."""
    st = Store(at).init()
    st.write_lines(snap.raw)
    for b in snap.blobs.values():
        st.put_blob(b)
    return at


def published(python, root, script, *args, run=subprocess.run):
    """What `script` prints as JSON, run by the warrant-graph N_PYTHON imports on this store and its receiver."""
    own, snap, doc = as_read(root)
    if os.sep in str(python):                                   # a path names it from here, not from where it runs
        python = os.path.abspath(python)                        # (Codex finding 30154b8b64e1); a bare name: PATH
    with tempfile.TemporaryDirectory() as away, tempfile.TemporaryDirectory() as beside:       # its directory: nothing of the checkout to import
        dot = dot_of(root) if snap is own else _laid(snap, Path(beside).resolve() / ".warrant")
        r = run([str(python), "-I", "-c", script, str(dot), json.dumps({"trust": doc["trust"], "profile": doc["profile"]}),
                 *args], capture_output=True, cwd=away, check=False, timeout=3600)
    if r.returncode:
        raise Unmade(f"{python} exited {r.returncode}: {r.stderr.decode(errors='replace').strip()[-400:]}")
    try:
        return json.loads(r.stdout)
    except ValueError as e:
        raise Unmade(f"{python} printed no report: {e}") from None


def published_report(python, root, run=subprocess.run):
    """The report of the warrant-graph N_PYTHON imports, on the same store and receiver."""
    return published(python, root, SCRIPT, run=run)


def release_duties(python, root, version, run=subprocess.run):
    """[closure id]: the release duties of `version` that n's own engine finds closed, accepted and relied on."""
    got = published(python, root, RELEASE_SCRIPT, RELEASE_REF.format(version), run=run)
    if not (isinstance(got, dict) and isinstance(got.get("accepted"), list)):
        raise Unmade(f"{python} printed no release duties")
    return got["accepted"]


def silent(python, root, version, now=None, run=subprocess.run):
    """{closure, since} of a pre-release whose closed duty nobody answered, or the reason it is none (a str).

    `since` is when the commit that brought the closure to the base branch was made: of its first-parent history, so a
    merge made on GitHub and dated there, never the record's own `at`, which its author writes. The base branch is
    read as this clone last fetched it: a record there that names the closure and is not in this checkout (a challenge
    filed after the tagged commit) is an answer this checkout has not assessed, and refuses."""
    if not PRERELEASE.fullmatch(version):
        return "a stable release waits for the acceptance"
    got = published(python, root, WAITING_SCRIPT, RELEASE_REF.format(version), run=run)
    waiting = got.get("waiting") if isinstance(got, dict) else None
    if not (isinstance(waiting, list) and all(isinstance(x, str) for x in waiting)):
        raise Unmade(f"{python} printed no waiting closures")
    if len(waiting) != 1:
        return f"{len(waiting)} unchallenged closures of its duty wait for an acceptance, and one is needed"
    closure, = waiting
    dot = dot_of(root)
    base = "refs/remotes/origin/" + json.loads(read_inside(dot / "merge.json", dot))["base"]
    here = {x for x in (dot / "records.jsonl").read_bytes().split(b"\n") if x.strip()}
    whole(root, base)
    there = [x for x in git_bytes(root, "show", f"{base}:.warrant/records.jsonl").split(b"\n") if x.strip()]
    if any(closure.encode() in x and x not in here for x in there):
        return f"{base} holds a record about its closure {closure[:12]} that this checkout does not"
    line = [x for x in there if R.rid(json.loads(x)["record"]) == closure]
    if not line:
        return f"its closure {closure[:12]} is not on {base}"
    when = git_bytes(root, "log", base, "--", ".warrant/records.jsonl",
                     options=("-m", "--first-parent", "--max-count=1", "--format=%ct", "-S" + line[0].decode())).split()
    if not when:
        raise Unmade(f"no commit of {base} brings the closure {closure[:12]}")
    since = max([int(when[0]), *mended(root, base, "--first-parent").values()])      # nobody answers in a store nobody can read
    left = SILENCE_HOURS * 3600 - ((time.time() if now is None else now) - since)
    if left > 0:
        return f"its closure {closure[:12]} has stood unanswered on {base} for less than {SILENCE_HOURS} h ({left / 3600:.1f} h left)"
    return {"closure": closure, "since": since}


def published_version(python, root, run=subprocess.run):
    """The version of the warrant-graph N_PYTHON imports, refused unless it has a public PEP 440 version's form: it
    names the tag whose store is n's history, and a git argument is never anything else."""
    n = published(python, root, VERSION_SCRIPT, run=run)
    if not (isinstance(n, str) and VERSION.match(n)):
        raise Unmade(f"{python} named no warrant-graph version: {n!r}"[:200])
    return n


def git_bytes(root, cmd, *args, options=()):
    r = subprocess.run(["git", "--no-replace-objects", cmd, *options, "--end-of-options", *args], capture_output=True, cwd=root, check=False)
    if r.returncode:
        raise Unmade(f"git {cmd} {' '.join(args)}: {r.stderr.decode(errors='replace').strip()[-300:]}")
    return r.stdout


def whole(root, ref):
    """Refuse the store at `ref` where a link is in it, as every reader of a store does (V3 §8)."""
    try:
        link = linked(root, ref)
    except subprocess.CalledProcessError as e:
        raise Unmade(f"git ls-tree {ref}: {e.stderr.decode(errors='replace').strip()[-300:]}") from None
    if link is not None:
        raise Unmade(f"{link} at {ref} is a link; a store holds its files themselves")


def tag_blobs(root, ref):
    """{name: bytes} of the blobs the store at `ref` holds (.warrant/blobs/), read from Git's objects."""
    rows = git_bytes(root, "ls-tree", ref, ".warrant/blobs/", options=("-z",)).split(b"\0")      # no "--" after --end-of-options: a path to Git
    out = {}
    for row in rows:
        meta, tab, path = row.partition(b"\t")
        if not tab:
            continue
        kind, oid = meta.split()[1:3]
        if kind == b"blob":
            out[Path(path.decode()).name] = git_bytes(root, "cat-file", "blob", oid.decode())
    return out


def _named(snap, doc, rules):
    """The sources a store reads, in its sources.json `doc` and by its own records under its `rules`."""
    return [s for s in sources.all_declared(snap, doc, rules["trust"], rules["profile"]) if s["ref"]]


def _at_tag(root, ref):
    """The sources the store at `ref` read."""
    held = {}
    for name in ("v3.json", "sources.json"):
        if git_bytes(root, "ls-tree", ref, f".warrant/{name}"):
            held[name] = C.parse(git_bytes(root, "show", f"{ref}:.warrant/{name}"))
    doc = held.get("sources.json", {})
    if "v3.json" not in held:
        return sources.declared(doc)
    lines = [x + b"\n" for x in git_bytes(root, "show", f"{ref}:.warrant/records.jsonl").split(b"\n") if x.strip()]
    return _named(Snapshot(lines, tag_blobs(root, ref), sort=True), doc, held["v3.json"])


def rewritten(root, ref):
    """{records: [line], blobs: [name], sources?: [unavailable name]}: what the store at `ref` (n's tag) holds that
    this checkout's store does not. The store is the repository's as it is read: its own records with those its
    declared sources hold by their actors (warrant/sources.py), so a record moved to a source (the claims checker's
    acceptances, 2026-11-18) is kept, not gone (Codex on the 3.0.0a9 closure, 40e9bfb0). A source whose ref this
    clone lacks, or whose store holds a blob not named by its hash, is named unavailable, never read as empty. A blob
    is kept only by a copy, here or in a source, whose bytes are the tag's: a file of its name with other bytes is lost
    history too (Codex a38145f2 on the 3.0.0a9 closure)."""
    dot, doc = receiver(root)
    whole(root, ref)
    then = {x for x in git_bytes(root, "show", f"{ref}:.warrant/records.jsonl").split(b"\n") if x.strip()}
    now = {x for x in (dot / "records.jsonl").read_bytes().split(b"\n") if x.strip()}
    blobs = tag_blobs(root, ref)
    copies = {}                                 # name -> every byte string a copy of that name holds here: one the tag lacks may be brought home from a source it read
    if (dot / "blobs").is_dir():
        for p in (dot / "blobs").iterdir():
            if p.is_file() and not p.is_symlink():
                copies.setdefault(p.name, []).append(p.read_bytes())
    unavailable = []

    def held_by(src):
        """(commit or None, its actors' lines, its blobs) of a source; None too of one that is not the store it is named as."""
        try:
            commit, lines, held, _ = sources.read(root, src)
            return (None, [], {}) if sources._other(root, src, commit) else (commit, lines, held)
        except Refused:
            return None, [], {}
    sound = {name: data for name, had in copies.items() for data in had if C.digest(data) == name}       # a file under another's name is named lost, below
    named = _named(Snapshot([x + b"\n" for x in now], sound, sort=True), sources.config_doc(root), doc)
    for src in _at_tag(root, ref):              # one that n read and this store reads no longer, or not for all its actors, or as another store: what it holds is n's history too
        if not any(src["ref"] == s["ref"] and set(src["actors"]) <= set(s["actors"]) and src.get("identity") in (None, s.get("identity")) for s in named):
            commit, lines, held = held_by(src)
            if commit is None:
                unavailable.append(src["name"])
            then |= {x.rstrip(b"\n") for x in lines}
            blobs = {**held, **blobs}
    for src in named:
        commit, lines, held = held_by(src)
        if commit is None:
            unavailable.append(src["name"])
        now |= {x.rstrip(b"\n") for x in lines}
        for name, data in held.items():
            copies.setdefault(name, []).append(data)
    lost = sorted(n for n, data in blobs.items() if data not in copies.get(n, []))
    out = {"records": sorted(x.decode() for x in then - now), "blobs": lost}
    if unavailable:
        out["sources"] = sorted(unavailable)
    return out


def compare(n, head, declared=None):
    """{verdict: SAME|DECLARED|REFUSED, differs: [member], why?}."""
    for name, rep in (("n", n), ("head", head)):
        if not isinstance(rep, dict) or rep.get("assessment") != C.doc_id({k: rep.get(k) for k in OPERANDS}):
            return {"verdict": "REFUSED", "differs": [], "why": f"the {name} report's assessment is not its operands' digest"}
    members = sorted((set(n) | set(head)) - set(IDENTITY))
    differs = [m for m in members if m not in n or m not in head or C.canon(n[m]) != C.canon(head[m])]
    if not differs and not (declared or {}).get("differs"):
        return {"verdict": "SAME", "differs": []}
    named = sorted((declared or {}).get("differs") or [])
    if named == differs:
        return {"verdict": "DECLARED", "differs": differs, "because": declared.get("because")}
    return {"verdict": "REFUSED", "differs": differs,
            "why": f"undeclared: {sorted(set(differs) - set(named))}; declared but the same: {sorted(set(named) - set(differs))}"}


def declaration(path):
    doc = json.loads(Path(path).read_text())
    if not (isinstance(doc, dict) and set(doc) == {"warrant", "differs", "because"} and doc["warrant"] == FORMAT
            and isinstance(doc["differs"], list) and all(isinstance(m, str) for m in doc["differs"]) and doc["differs"]
            and isinstance(doc["because"], str) and doc["because"].strip()):
        raise Unmade(f"{path} is not a {FORMAT} declaration {{warrant, differs: [member, ...], because}}")
    return doc


def admit(python, root, version, out):
    """`out` (compare's verdict) with release n's admission of `version`: a release duty of it accepted, as n assesses
    the store, and n's history (the store at n's tag) kept whole; REFUSED with every reason otherwise."""
    tag = TAG.format(published_version(python, root))
    gone = rewritten(root, tag)
    out = dict(out, release={"version": version, "accepted": release_duties(python, root, version),
                             "history": {"of": tag, **{k: len(v) for k, v in gone.items()}}})
    why = [out["why"]] if out["verdict"] == "REFUSED" else []
    if not out["release"]["accepted"]:
        quiet = silent(python, root, version)
        if isinstance(quiet, dict):
            out["release"]["silent"] = quiet
        else:
            why.append(f"no release duty of {version} is closed and accepted, as n assesses the store (an "
                       f"obligation@1 or @2 closure with the ref {RELEASE_REF.format(version)}), and {quiet}")
    if gone["records"] or gone["blobs"]:
        why.append(f"the store at {tag} holds {len(gone['records'])} record line(s) and "
                   f"{len(gone['blobs'])} blob(s) this one does not: n's history is challenged, never rewritten")
    if gone.get("sources"):
        why.append(f"the declared source(s) {', '.join(gone['sources'])} are not in this clone: n's history is read "
                   f"with them or not at all")
    return dict(out, verdict="REFUSED", why="; ".join(why)) if why else out


def main(argv=None):
    ap = Args(prog="python -m warrant.differential", description=__doc__.split("\n\n")[0])
    ap.add_argument("--python", required=True, help="a Python with the published warrant-graph n installed")
    ap.add_argument("--root", default=".", help="the repository whose .warrant/ both releases assess")
    ap.add_argument("--declared", help=f"a {FORMAT} declaration of the members that differ")
    ap.add_argument("--release", help="also require a release duty of this version accepted, as n assesses it")
    a = ap.parse_args(argv)
    try:
        declared = declaration(a.declared) if a.declared is not None else None
        out = compare(published_report(a.python, a.root), head_report(a.root), declared)
        if a.release is not None:
            out = admit(a.python, a.root, a.release, out)
    except (Unmade, OSError, ValueError) as e:
        print(json.dumps({"verdict": "UNMADE", "why": str(e)}))
        return 2
    print(json.dumps(out, sort_keys=True))
    return 0 if out["verdict"] in ("SAME", "DECLARED") else 1


if __name__ == "__main__":
    sys.exit(main())
