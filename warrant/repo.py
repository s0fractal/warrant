"""What the review loop's commands share (`python -m warrant.review`, `.gate`, `.claims`, `.roadmap`): the store and
receiver configuration (.warrant/v3.json) of the repository they run on, filing records as a configured actor, and
what a checker's attest says about the code that ran (docs/V3.md §6): `code`, the digest of the package's modules,
and `env`, the interpreter's and signature library's versions.

The repository is the one named by `--root`, else WARRANT_REPO_ROOT, else the Git checkout around the current
directory: its `.warrant/` and its Git data, never this package's own tree. The domain rules are the schema
records'; nothing here decides a verdict. A command reads the store, assesses it with the package's engine and
shows or files records."""
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

from . import engine as E
from . import graph as G
from . import sources as SRC
from . import jcs as C
from . import keys as K
from . import plain as PL
from . import records as R
from .pins import git
from .store import ONE_OPENING, OPENS, Refused, Snapshot, Store, dot_of, rules_file

PACKAGE = Path(__file__).resolve().parent        # the checker's code: every module of this package
NAME = PACKAGE.name                              # its path in a repository that carries its source
OUTSIDE = ("build", ".venv")      # ignored by Git: an interpreter's environment there is not the repository's code


def default_root():
    """WARRANT_REPO_ROOT, else the top of the Git checkout around the current directory, else that directory."""
    if os.environ.get("WARRANT_REPO_ROOT"):
        return Path(os.environ["WARRANT_REPO_ROOT"])
    r = subprocess.run(["git", "--no-replace-objects", "rev-parse", "--show-toplevel"], capture_output=True, check=False)
    top = os.fsdecode(r.stdout.removesuffix(b"\n"))
    return Path(top) if r.returncode == 0 and top else Path.cwd()


class Failed(Exception):
    """A refusal of a tool's run: printed as `REFUSED <code> <detail>`, exit 2."""

    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


# what makes two new lineages of a schema one thing begun twice, by whomever; of a schema not named here, the same body by the same actor
ONE_THING = {ONE_OPENING: OPENS, "claim@1": ("id",), "goal@1": ("key",), "obligation@1": ("answers", "statement"),
             "obligation@2": ("answers", "statement")}
# an actor's account, of which it keeps one: of what these members name (another store; one state of this one), or of this store alone
ONE_EACH = {"anchor@1": ("store",), "public-anchor@1": ("store", "records", "log"), "rules@1": (), "snapshot@1": ()}


def begun_twice(r, other):
    """Whether `other` begins what `r` is about to begin."""
    if any(x["kind"] != "entity" or x["lineage"] is not None for x in (r, other)) or r["schema"] != other["schema"]:
        return False
    names = ONE_THING.get(r["schema"])
    if names is None:
        names = ONE_EACH.get(r["schema"])
        if r["actor"] != other["actor"] or names is None:
            return r["actor"] == other["actor"] and _same(r["body"], other["body"])
    return all(_same(r["body"].get(n), other["body"].get(n)) for n in names)


def _same(a, b):
    """Whether two values are written alike: in Python True == 1, and a body that says one does not say the other."""
    return a is b or C.canon(a) == C.canon(b)


def begun(records, *views):
    """Why `records` may not begin what they begin, or None: another began it (ONE_THING), as one of `views` sees it, whoever it was and on whatever chain, and the
    record does not name it in `refs`, as one prepared with that before its author does. No date tells what an author had seen: a record is
    dated when it is prepared and stands in the store later (Codex on #906). A review has one opening, named or not: the store's to refuse (store._all_counted)."""
    seen = {i: x for v in views for i, x in v.recs.items()}
    for k, r in enumerate(records):
        for i, x in [*seen.items(), *((R.rid(x), x) for x in records[:k])]:
            if begun_twice(r, x) and i not in r["refs"]:
                return (f"BEGUN_TWICE: {i} begins the same {r['schema']} already: go on from it"
                        + ("" if r["schema"] == ONE_OPENING else ". One that begins beside it all the same names it in refs (`put --ref`), as prepare does"))
    return None


class Repo:
    def __init__(self, root=None):
        self.root = (Path(root) if root is not None else default_root()).resolve()  # a relative --root, once (Codex 89aaf813e35e)
        self.dot = dot_of(self.root)
        self.store = Store(self.dot)
        self._taken = None                              # the last snapshot `now` took: the next goes on with its reading
        self._seen = None                               # the records, a source's among them, as first read since this object last filed: what a tool decides by

    def config(self):
        """(trust, profile, repository name) of .warrant/v3.json."""
        doc = rules_file(self.dot)
        if "repository" not in doc:
            raise Failed("CONFIG", ".warrant/v3.json: it names no repository")
        for why in (E.trust_problem(doc["trust"]), E.profile_problem(doc["profile"])):
            if why:
                raise Failed("CONFIG", f".warrant/v3.json: {why}")
        return doc["trust"], doc["profile"], doc["repository"]

    def now(self):
        """The store's own records as they are now. What one tool's run read and checked before is not read and checked again (store.Reading): the
        file is, and only its new lines cost anything."""
        self._taken = self.store.snapshot(self._taken)
        return self._taken

    def read(self):
        """The snapshot `view` and `report` go by: the store with the sources it names beside it. What is compared with a report, or looked up for
        a record of one, is taken from here: `store.snapshot()` is the store's own records alone, and lacks what a source brought."""
        trust, profile, _ = self.config()
        whole = SRC.joined(self.root)(self.now(), trust, profile)
        if self._seen is None:
            self._seen = frozenset(whole.lines)
        return whole

    def view(self, snap=None):
        """The store under its receiver; read now (no `snap`), with the sources .warrant/sources.json names beside it."""
        trust, profile, _ = self.config()
        snap = self.read() if snap is None else snap
        return snap.reading.view(snap, trust, profile)          # one assessment, when the call made it before

    def report(self, snap=None):
        v = self.view(snap)
        return dict(G.reported(v), _profile=v.profile)

    def _both(self, here, into):
        """`here`, and beside it the store at `into`: what an actor's chain is read across when it files there."""
        if into is None:
            return here
        return Snapshot(sorted(set(here.raw) | set(Store(Path(into)).snapshot(here).raw), key=here.reading.key), {}, known=here)

    def head(self, actor, into=None):
        """The id the actor's next record is chained on when `file` files it: a source's branch of its chain is not here."""
        return E.head(self._both(self.now(), into), self.config()[0], actor)["id"]

    def next_at(self, actor):
        """The second the actor's next record would be dated: never before the head of its chain, whatever the clock says."""
        return max(int(time.time()), E.head(self.now(), self.config()[0], actor)["at"] or 0)

    def _after(self, here, records):
        """The dates of the versions `records` succeed: the next one is never dated before, though the clock that dated the last ran ahead of this one."""
        nexts = {r["lineage"] for r in records if r["lineage"] is not None}
        if not nexts <= set(here.lines):
            here = SRC.joined(self.root)(here, *self.config()[:2])
        return [here.lines[i][0]["record"]["at"] for i in nexts if i in here.lines]

    def file(self, actor, key, records, into=None, unfit=None):
        """Append `records` (dicts as records.record makes them, actor and prev filled here) signed by `key` as
        `actor`, each dated now, or at the actor's head, the version they succeed or the latest date they bring (chains.join_records)
        when that is later; the ids. `into`: the .warrant directory of another store (a
        checkout of a source's ref, warrant/sources.py) to file there instead, the actor's chain read across both."""
        trust, profile, _ = self.config()
        if not E.may_sign(trust, actor, key.public):
            raise Failed("SIGNER", f"the key {key.id[:12]} is not one .warrant/v3.json binds to {actor!r}")
        records = list(records)
        if not records:
            return []
        dest = self.store if into is None else Store(Path(into))
        here = self.now()
        h = E.head(self._both(here, into), trust, actor)
        at = max(int(time.time()), h["at"] or 0, *(r["at"] for r in records), *self._after(here, records))
        seen = self._seen if into is None else None

        def admit(snap, chained):
            """Another began the same thing between this tool's reading and its write, here or in a source: two lineages would claim to be it."""
            late = [] if seen is None else [e[0]["record"] for i, e in SRC.joined(self.root)(snap, trust, profile).lines.items() if i not in seen]
            twice = [r["schema"] for k, r in enumerate(chained) if any(begun_twice(r, x) for x in chained[:k])]
            return (unfit(chained) if unfit else []) + [f"BEGUN_TWICE: two of the records begin the same {s}. Nothing was written: name it once" for s in twice[:1]] + [
                f"BEGUN_TWICE: another writer filed the same {r['schema']} meanwhile. Nothing was written: run this again, on what the store holds now"
                for r in chained if any(begun_twice(r, x) for x in late)][:1]
        ids = dest.extend([dict(r, actor=actor, at=at, prev=None) for r in records], key, trust, expect_head=h["id"] or "", admit=admit,
                          beside=None if into is None else here, known=here, profile=profile, joined=SRC.joined(self.root))
        self._seen = None
        return ids


def offer(rep, actor, serves, how):
    """Say on stderr which findings `actor` answered last, where the work just filed names none: whether findings bring findings is
    counted from these links, and nobody but who files the work knows what brought it (experiments/cone, CONE-2)."""
    got = [] if any(x in rep["challenges"] for x in serves) else G.unnamed(rep, actor, int(time.time()))[:3]
    if got:
        what = "; ".join(f"{c} ({PL.cut(PL.line(str(rep['_recs'][c]['body'].get('statement') or '')), 80)})" for c in got)
        print(f"NOTE {actor} answered these last, and no work names them: {what}. If one of them brought this work, say so: {how}", file=sys.stderr)


def least_guard(rep, schema, state):
    """The guard the schema in force asks at least of a version in `state`; None where it asks for none: of that state, of any, or no schema of the
    name is counted, and then the write says so (docs/V3.md §4)."""
    i = rep["schemas"].get(schema)
    return (rep["_recs"][i]["body"]["states"] or {}).get(state) if i else None


def enters(schema, opener, profile, state):
    """(who may file the next version, in `state`, of a lineage `opener` began under the schema of this body, the roles its `successors` names for the state):
    the holders of those roles, and where it names none (None) the opener alone (docs/V3.md §3); nobody where the schema has no such state."""
    roles = schema["successors"].get(state)
    if schema["states"] is not None and state not in schema["states"]:
        return set(), []
    return {opener} if roles is None else {x for role in roles for x in profile["roles"].get(role, [])}, roles


def inside(path, root=None):
    """The real path of a file a tool reads or writes on an operator's word, refused unless it lies in the checkout."""
    real, base = os.path.realpath(path), os.path.realpath(root if root is not None else default_root())
    if not real.startswith(base + os.sep):
        raise Failed("PATH", f"{path}: a tool reads and writes files of the checkout only")
    return Path(real)


def load_key(arg, root=None):
    """A seed from standard input ("-") or a file outside the repository."""
    if arg == "-":
        text = sys.stdin.readline()
    else:
        p = Path(arg).expanduser().resolve()
        if p.is_relative_to(Path(root if root is not None else default_root()).resolve()):
            raise Failed("SEED", "a seed lives outside the repository")
        text = p.read_text()
    try:
        return K.Key.from_seed_hex(text.strip())
    except ValueError as e:
        raise Failed("SEED", f"not a seed: {e}") from None


def _digest(contents):
    """The code digest of {path relative to the repository: bytes}."""
    return C.doc_id({"files": {p: hashlib.sha256(b).hexdigest() for p, b in sorted(contents.items())}})


def _modules():
    return sorted(PACKAGE.glob("*.py"))


def package_code():
    """The code digest of this package as loaded: its modules, each named `warrant/<module>.py`."""
    return _digest({f"{NAME}/{p.name}": p.read_bytes() for p in _modules()})


def identity(root=None):
    """{code, env} of a checker run on the repository `root`: `code` the digest of this package's modules (wherever it
    was loaded from), refused when a module this process loaded from the repository or from the package's directory
    is not among them (the digest names the whole import closure: a tools/ shim, a test module or a subpackage is
    outside it); `env` the versions the digest leaves out."""
    import cryptography
    root = Path(root if root is not None else default_root()).resolve()
    hashed = {p.resolve() for p in _modules()}
    for m in sys.modules.copy().values():       # a snapshot: an import while it runs never changes what it reads
        loc = getattr(m, "__file__", None)
        if not loc:
            continue
        f = Path(loc).resolve()
        mine = f.is_relative_to(PACKAGE)
        ours = f.is_relative_to(root) and f.relative_to(root).parts[0] not in OUTSIDE
        if (mine or ours) and f not in hashed:
            raise Failed("IDENTITY", f"{f.relative_to(root if ours else PACKAGE.parent)} is imported and not in the identity")
    return {"code": package_code(), "env": {"python": platform.python_version(), "cryptography": cryptography.__version__}}


def code_at(commit, root):
    """The code digest of the package's modules in the tree of `commit` (`warrant/*.py`), read from Git objects: what
    `identity` gives a checkout of that commit."""
    contents = {}
    for row in git(root, "ls-tree", "--full-tree", commit, "--", f"{NAME}/").splitlines():
        meta, path = row.split("\t", 1)
        if meta.split()[1] == "blob" and path.endswith(".py"):
            contents[path] = git(root, "cat-file", "blob", meta.split()[2], raw=True)
    return _digest(contents)


def checker_code(commit, root):
    """The code a checker's attest at `commit` must name: the package's modules at that commit when its tree carries
    the package's source (`warrant/__init__.py`: this package's own repository), else this package as installed (a
    repository that runs a released checker: re-executing its result needs the same code)."""
    carried = git(root, "ls-tree", "--full-tree", commit, "--", f"{NAME}/__init__.py")
    return code_at(commit, root) if carried else package_code()


def code_tree(root, commit):
    """`commit`'s tree outside .warrant/ (as `git ls-tree -r` rows): the code a test runs against. Records added
    after a result do not change it. The whole tree, also from a directory inside the checkout (the mutant
    harness's copy under build/): without --full-tree Git lists paths below that directory only."""
    rows = git(root, "ls-tree", "-r", "--full-tree", commit).splitlines()
    return "\n".join(r for r in rows if not r.split("\t", 1)[1].startswith(".warrant/"))


def checker_problem(body, root):
    """Why a checker's attest body does not name the code it ran, or None: `commit` must be a commit of this
    repository, `tree` its tree, `code` the checker's code there (checker_code, CODE_DIFFERS) and `env` the versions."""
    x = body.get("commit")
    if not (isinstance(x, str) and len(x) == 40 and all(c in "0123456789abcdef" for c in x)):
        return "names no commit"
    try:
        tree, code = git(root, "rev-parse", f"{x}^{{tree}}"), checker_code(x, root)
    except subprocess.CalledProcessError:
        return f"names {x[:12]}, not a commit of this repository"
    env = body.get("env")
    if body.get("tree") != tree:
        return f"names the tree {str(body.get('tree'))[:12]}, not {x[:12]}'s"
    if body.get("code") != code:
        return f"CODE_DIFFERS: names the code {str(body.get('code'))[:12]}, {x[:12]} holds {code[:12]}"
    if not (isinstance(env, dict) and set(env) == {"python", "cryptography"} and all(isinstance(v, str) for v in env.values())):
        return "names no env {python, cryptography}"
    return None


def tree_id(root):
    """(commit, tree) of a clean checkout, refused when anything tracked or untracked differs from HEAD: a result
    named by a commit holds for that whole tree (the hermetic identity)."""
    if git(root, "status", "--porcelain", "--untracked-files=all"):
        raise Failed("DIRTY", "the checkout differs from HEAD: a checker runs on a commit's whole tree")
    return git(root, "rev-parse", "HEAD"), git(root, "rev-parse", "HEAD^{tree}")


def main(run, argv=None):
    """Run a tool's `run(argv)`: a Failed or a store refusal prints `REFUSED <code> <detail>` and exits 2."""
    try:
        return run(argv)
    except Failed as e:
        print(f"REFUSED {e.code} {PL.line(e)}", file=sys.stderr)
        return 2
    except (Refused, R.Invalid) as e:
        print(f"REFUSED STORE {PL.line(e)}", file=sys.stderr)
        return 2
    except ValueError as e:                      # what a file named on the command line, or one of the store's own, holds and cannot be read as
        print(f"REFUSED INPUT {PL.line(e)}", file=sys.stderr)
        return 2
    except OSError as e:                         # a file named on the command line that cannot be read or written
        print(f"REFUSED IO {PL.line(e)}", file=sys.stderr)
        return 2


def dump(obj):
    print(json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False))


def emit(text, out, root):
    """A view's `text` to the file `out` (inside the repository `root`), or to standard output when none is named."""
    if out:
        path = inside(out, root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    else:
        sys.stdout.write(text)


def env_root(argv):
    """--root DIR before the command (the waker runs a base tree's tool on another tree). It is read here, before the tool's parser
    (store.Args), so an empty one is refused here too: `Path("")` is the current directory, another store than the caller meant."""
    if argv[:1] != ["--root"] and not (argv and argv[0].startswith("--root=")):
        return default_root(), argv
    if argv == ["--root"]:
        raise Failed("USAGE", "--root names a directory")
    root, rest = (argv[1], argv[2:]) if argv[0] == "--root" else (argv[0][len("--root="):], argv[1:])
    if root == "":
        raise Failed("--root", "is given as an empty string: an unset variable?")
    return Path(root), rest
