"""Warrant Home: the operator's one configuration for the repositories on this machine (docs/HOME.md).

    {"warrant": "warrant-home/1",
     "identities": {ACTOR: {"seed": FILE, "public": HEX64}},
     "repositories": {NAME: {"path": DIR, "signer": ACTOR?, "operations": [OP, ...]?}}}

The file is the operator's: $WARRANT_HOME, else $XDG_CONFIG_HOME/warrant/home.json, else
~/.config/warrant/home.json. It is never read from a repository, and no request names it. Each repository keeps its
own `.warrant/` (its records, its blobs and its receiver configuration v3.json): Home lists where they are and who
signs in each, and writes nothing into any of them. A seed is named, never copied, and never lies inside a
registered repository; Home reads one only to derive its public key when the operator registers the identity."""
import json
import os
import re
from pathlib import Path

from . import engine as E
from . import keys as K
from . import shapes as S
from . import subscriptions as SUB
from .store import Refused, Store, confined, dot_of, read_inside

FORMAT = "warrant-home/1"
NAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}\Z")        # a repository's handle, as the agent interface's workspaces
OPERATIONS = ("context", "read", "graph", "handoff", "prepare", "commit")   # warrant_agent's, which it checks again
RECEIVER = "repository/3"


def path():
    """Where this operator's Home is: $WARRANT_HOME, else $XDG_CONFIG_HOME/warrant/home.json, else
    ~/.config/warrant/home.json."""
    if os.environ.get("WARRANT_HOME"):
        return Path(os.environ["WARRANT_HOME"]).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "warrant" / "home.json"


def empty():
    return {"warrant": FORMAT, "identities": {}, "repositories": {}}


def problem(doc):
    """Why `doc` is not a Home, or None."""
    if not (isinstance(doc, dict) and set(doc) == {"warrant", "identities", "repositories"} and doc["warrant"] == FORMAT):
        return f"a Home is {{warrant: {FORMAT}, identities, repositories}}"
    ids, repos = doc["identities"], doc["repositories"]
    if not (isinstance(ids, dict) and isinstance(repos, dict)):
        return "identities and repositories are objects"
    for actor, i in ids.items():
        if not (S.is_actor(actor) and isinstance(i, dict) and set(i) == {"seed", "public"} and isinstance(i["seed"], str)
                and S.hex_of(i["public"], 64)):
            return f"identity {actor!r} is {{seed: FILE, public: HEX64}} under an actor id"
    for name, r in repos.items():
        if not (isinstance(name, str) and NAME.match(name) and isinstance(r, dict) and isinstance(r.get("path"), str)
                and set(r) <= {"path", "signer", "operations"}):
            return f"repository {name!r} is {{path, signer?, operations?}} under a plain name"
        if "signer" in r and r["signer"] not in ids:
            return f"repository {name!r}: its signer {r['signer']!r} is no identity of this Home"
        ops = r.get("operations", list(OPERATIONS))
        if not (isinstance(ops, list) and set(ops) <= set(OPERATIONS) and len(set(ops)) == len(ops)):
            return f"repository {name!r}: operations are of {list(OPERATIONS)}"
    paths = [os.path.realpath(os.path.expanduser(r["path"])) for r in repos.values()]
    if len(set(paths)) != len(paths):
        return "two repositories name one directory"
    for actor, i in ids.items():
        inside = _inside_any(i["seed"], paths)
        if inside:
            return f"identity {actor!r}: its seed lies inside the registered repository {inside}"
    return None


def _inside_any(seed, repo_paths):
    s = os.path.realpath(os.path.expanduser(seed))
    return next((p for p in repo_paths if s == p or s.startswith(p + os.sep)), None)


def _private(path, what):
    """Refuse `path` unless this user owns it and no other user may write it: whoever may write a Home's directory
    may replace the Home itself, whatever the file's own mode (Codex finding 3f75f9921074; as OpenSSH's StrictModes
    holds a key file and its directory)."""
    st = os.stat(path)
    if st.st_uid != os.getuid():
        raise Refused(f"{path}: {what} belongs to another user")
    if st.st_mode & 0o022:
        raise Refused(f"{path}: other users may write {what} (chmod go-w)")


def load(p=None):
    """The Home at `p` (path()), checked; an empty Home when there is no file. A link, or a file other users may
    write, is refused: the configuration that says who signs where is the operator's alone."""
    p = Path(p) if p is not None else path()
    if not os.path.lexists(p):
        return empty()
    if p.is_symlink() or not p.is_file():
        raise Refused(f"{p}: a Home is a regular file, not a link")
    _private(p.parent, "the Home's directory")
    _private(p, "the Home")
    doc = json.loads(p.read_text())
    why = problem(doc)
    if why:
        raise Refused(f"{p}: {why}")
    return doc


def save(doc, p=None):
    """Write the Home whole, 0600, its directory 0700; never through a link."""
    why = problem(doc)
    if why:
        raise Refused(why)
    p = Path(p) if p is not None else path()
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _private(p.parent, "the Home's directory")         # an existing directory keeps its mode: it is checked, not set
    if p.is_symlink():
        raise Refused(f"{p}: a Home is a regular file, not a link")
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, p)
    return p


def update(change, p=None):
    """Apply `change` (a function from a Home to a Home) to the Home at `p` (path()) and save the result, under an
    exclusive lock on `<home>.lock` held from the read to the write: two changes made at once both take effect, in
    some order, and neither saves a document read before the other's write (Codex finding 773e7e02f857). The
    saved Home."""
    import fcntl
    p = Path(p) if p is not None else path()
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(p.with_name(p.name + ".lock"), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        doc = change(load(p))
        save(doc, p)
        return doc
    finally:
        os.close(fd)                                    # closing the descriptor releases the lock


def receiver(repo_path):
    """(trust, profile, repository name) of a repository directory: its .warrant/v3.json."""
    dot = dot_of(repo_path)
    doc = json.loads(read_inside(dot / "v3.json", dot))         # never through a link out of the store (d6127c0fd71d)
    if not (isinstance(doc, dict) and doc.get("warrant") == RECEIVER and isinstance(doc.get("trust"), dict)
            and isinstance(doc.get("profile"), dict)):
        raise Refused(f"{repo_path}/.warrant/v3.json is not a {RECEIVER} document")
    return doc["trust"], doc["profile"], doc.get("repository")


def add_repository(doc, repo_path, name=None, signer=None, operations=None):
    """`doc` with the repository at `repo_path` registered: a directory holding .warrant/v3.json, under `name` (its
    directory's name by default) and with `signer`, an identity of this Home."""
    real = os.path.realpath(os.path.expanduser(repo_path))
    receiver(real)
    name = name or re.sub(r"[^a-z0-9_.-]", "-", os.path.basename(real).lower()).lstrip("-_.")
    if name in doc["repositories"]:
        raise Refused(f"a repository is registered as {name!r}")
    entry = {"path": real}
    if signer is not None:
        entry["signer"] = signer
    if operations is not None:
        entry["operations"] = list(operations)
    out = dict(doc, repositories=dict(doc["repositories"], **{name: entry}))
    why = problem(out)
    if why:
        raise Refused(why)
    return out


def add_identity(doc, actor, seed):
    """`doc` with `actor`'s identity: the seed's path (absolute, read once here for its public key) and that key. The
    seed must be the operator's alone (no permission for others) and outside every registered repository."""
    real = os.path.realpath(os.path.expanduser(seed))
    if os.stat(real).st_mode & 0o077:
        raise Refused(f"{seed}: others may read or write it (chmod 600)")
    public = K.Key.from_seed_hex(Path(real).read_text().strip()).public
    out = dict(doc, identities=dict(doc["identities"], **{actor: {"seed": real, "public": public}}))
    why = problem(out)
    if why:
        raise Refused(why)
    return out


def remove(doc, name):
    if name not in doc["repositories"]:
        raise Refused(f"no repository is registered as {name!r}")
    return dict(doc, repositories={k: v for k, v in doc["repositories"].items() if k != name})


def store_of(doc, name):
    """The `.warrant/` directory of the registered repository `name`, confined by real path to that repository: a
    `.warrant` link out of it is refused (as warrant.cli confines a store it finds; Codex finding 24b91d75f065)."""
    if name not in doc["repositories"]:
        raise Refused(f"no repository is registered as {name!r} (warrant home add DIR)")
    root = os.path.expanduser(doc["repositories"][name]["path"])
    return confined(os.path.join(root, ".warrant"), root)


_IDENTITY_CACHE = {}  # {(snap.digest, trust_id, profile_id): identity or None}


def identity_of(store_path, trust, profile, *, snap=None):
    """The identity of the store at `store_path` under its own receiver configuration (warrant.graph.identity: the
    root of its one self-signed rules@1 lineage), or None. Cached per (snapshot digest, trust, profile) so
    resolve.Place and home.listing assess each snapshot at most once (obligation 72e71e44)."""
    from . import graph as G                                # late: the engine reads no Home
    from . import jcs as C
    from .store import Store
    snap = Store(store_path).snapshot() if snap is None else snap
    key = (snap.digest, C.doc_id(trust), C.doc_id(profile), None if snap.own is None else frozenset(snap.own))
    if key in _IDENTITY_CACHE:
        return _IDENTITY_CACHE[key]
    ident = G.identity(snap.reading.view(snap, trust, profile).report(), snap)["identity"]
    if len(_IDENTITY_CACHE) >= 256:
        _IDENTITY_CACHE.clear()
    _IDENTITY_CACHE[key] = ident
    return ident


def subscriptions_of(store_root):
    """Per-`identity` `store@1` subscriptions read ONLY from `store_root`'s own store under its v3.json."""
    real = os.path.realpath(os.path.expanduser(store_root))
    trust, profile, _ = receiver(real)
    snap = Store(dot_of(real)).snapshot()
    return SUB.home_entries_from_store(snap, trust, profile)


def _known_identities(doc):
    idents = set()
    for name, r in doc["repositories"].items():
        try:
            trust, profile, _ = receiver(r["path"])
            ident = identity_of(store_of(doc, name), trust, profile)
            if ident:
                idents.add(ident)
        except Exception:  # NOSONAR S112: unreadable home entries stay ignored when deduping
            continue
    return idents


def _pick_home_path(ident, paths):
    """(the first of `paths` that holds the store `ident`, why each one before it does not): a location says where to
    look, and the identity found there says which store it is (Codex 4fba13d5)."""
    why = []
    for p in paths:
        try:
            trust, profile, _ = receiver(p)
            got = identity_of(confined(os.path.join(p, ".warrant"), p), trust, profile)
        except Exception as e:             # NOSONAR S112: a location that cannot be read is named, and the next one tried
            why.append(f"{p}: {getattr(e, 'code', type(e).__name__)}")
            continue
        if got == ident:
            return p, why
        why.append(f"{p}: its identity is {got[:12] if got else 'none'}")
    return None, why


def _unique_sub_name(entry, ident, used):
    fallback = f"store-{ident[:12]}"
    return SUB.unique_name(entry.get("name"), used, fallback)


def with_store(doc, store_root=None):
    """`(merged_doc, subs_by_identity)`: extend Home `doc` with `store@1` subscriptions from `store_root`'s
    own store, deduplicated by `rules@1` identity so one store is read without copies. A subscription whose store is at
    none of its locations has `unread` there: {name, why}."""
    if not store_root:
        return doc, {}
    subs = subscriptions_of(store_root)
    if not subs:
        return doc, {}
    merged = dict(doc, repositories=dict(doc["repositories"]))
    idents = _known_identities(merged)
    used_names = set(merged["repositories"])
    for ident, entry in sorted(subs.items()):
        if ident in idents:
            continue
        if not entry["paths"]:
            continue                                        # only refs or addresses: nothing here for Home to open
        p, why = _pick_home_path(ident, entry["paths"])
        name = _unique_sub_name(entry, ident, used_names)
        if p:
            merged["repositories"][name] = {"path": p}
            idents.add(ident)
        else:
            entry["unread"] = {"name": name, "why": f"no location holds the store {ident[:12]}: " + "; ".join(why)}
    return merged, subs


def unread(subs):
    """[(name, why)] of the subscriptions whose store none of their locations holds."""
    return sorted((x["unread"]["name"], x["unread"]["why"]) for x in subs.values() if x.get("unread"))


def listing(doc, store_root=None):
    """One row per registered repository: where it is, the repository its v3.json names, its store's identity (the root
    of its one self-signed rules@1 lineage, or None), how many record lines its store holds, and its signer with whether
    that repository's trust binds the identity's key to it. Rows of one identity name each other under `same`: one
    store registered at two places, whatever each calls itself (obligation ec6d1ebe). `rules`: why its v3.json is not
    the file its own signed rules@1 records name (warrant.rules), only when it is not."""
    from . import rules as RU                               # late: the graph and the store read no Home
    from .store import Store
    doc, subs = with_store(doc, store_root)
    rows = []
    for name, r in sorted(doc["repositories"].items()):
        p = os.path.expanduser(r["path"])
        row = {"name": name, "path": p, "signer": r.get("signer"), "operations": r.get("operations", list(OPERATIONS))}
        try:
            trust, profile, repository = receiver(p)
            f = dot_of(p) / "records.jsonl"
            row.update(repository=repository, records=sum(1 for _ in f.open("rb")) if f.is_file() else 0,
                       bound=None if not r.get("signer") else E.may_sign(trust, r["signer"], doc["identities"][r["signer"]]["public"]))
            snap = Store(store_of(doc, name)).snapshot()
            row["identity"] = identity_of(store_of(doc, name), trust, profile, snap=snap)
            ruled = RU.of(dot_of(p), snap)
            row.update({"rules": ruled["why"]} if ruled and ruled["why"] else {})
            if row["identity"] in subs:
                row["roles"] = list(subs[row["identity"]]["roles"])
        except (OSError, ValueError) as e:
            row["problem"] = f"{type(e).__name__}: {e}"
        except Exception as e:           # NOSONAR S112: the engine refusing a store names it, and leaves the other rows
            row["problem"] = f"{getattr(e, 'code', type(e).__name__)}: {e}"
        rows.append(row)
    for row in rows:
        same = sorted(x["name"] for x in rows if x is not row and row.get("identity") and x.get("identity") == row["identity"])
        row.update({"same": same} if same else {})
    return rows + [{"name": n, "path": None, "signer": None, "operations": [], "problem": why} for n, why in unread(subs)]
