"""Operator configuration. Chosen by the operator, never by a request: the workspaces (a repository
checkout, or a store with its trust and profile), the signer and the limits. Requests name a workspace
only by its handle.

    {"agent_api": "warrant-agent/3",
     "workspaces": {NAME: {"repo": DIR}                                   # DIR/.warrant and DIR/.warrant/v3.json
                         | {"store": DIR, "trust": FILE, "profile": FILE},
                    ... "signer": {"actor": A, "key": SEED}?, "operations": [...]?, "limits": {...}?}},
     "gate": {"policy": FILE, "operators": FILE}?}                        # what each action may rest on (warrant_agent.gate)

A configuration `warrant-agent-mcp init` wrote for Warrant 2 (agent_api warrant-agent/1, its store a
repository's `.warrant/store`) is read as the same repository with the same signer: an operator's
existing configuration, and the seed it names, keep working across the switch. Its operations stay the
operator's: those that still exist, and graph only where read was granted, a read. Its init wrote no
limits; a configuration that sets them is refused, since Warrant 2's limits have no Warrant 3 reading.

With no configuration named, the operator's Home (warrant.home, docs/HOME.md) is the configuration: one workspace
per registered repository, under its name, signing as its signer with that identity's seed."""
import os
import re
from pathlib import Path

from warrant import jcs as C
from warrant import engine as E
from warrant import home as H
from warrant import shapes as S
from warrant.sources import checkout_of
from warrant.store import Refused, Store, dot_of, rules_file

from . import AGENT_API
from . import gate as GT
from .errors import AgentError, need

V2_API = "warrant-agent/1"
HANDLE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}\Z")
OPERATIONS = ("context", "read", "graph", "handoff", "prepare", "commit")
ALWAYS = ("workspace", "explain")            # read the configuration and a static table only
REPOSITORY = "repository/3"
STORE_DIR = ".warrant"                       # a repository's store, with its v3.json
DEFAULT_LIMITS = {"store_bytes": 64 << 20, "context_bytes": 64 << 10, "read_bytes": 256 << 10}


def repository_config(repo):
    """(trust, profile, name) of a repository: its `.warrant/v3.json`, checked."""
    try:
        dot = dot_of(repo)
        doc = rules_file(dot)
    except (OSError, ValueError) as e:
        raise AgentError("BAD_REQUEST", f"repository configuration: {type(e).__name__}: {e}") from None
    need(doc.get("warrant") == REPOSITORY and set(doc) == {"warrant", "repository", "trust", "profile"},
         "BAD_REQUEST", f".warrant/v3.json is a {REPOSITORY} document {{warrant, repository, trust, profile}}")
    for why in (E.trust_problem(doc["trust"]), E.profile_problem(doc["profile"])):
        need(why is None, "BAD_REQUEST", f".warrant/v3.json: {why}")
    return doc["trust"], doc["profile"], doc["repository"]


# What a server with no workspace answers to whoever asks for one: from nothing to records of one's own (agent_test SR1 runs these lines).
SETUP = (("python3 -m pip install --pre 'warrant-graph[mcp]'", "the program itself"),
         ("warrant init --as me", "an empty store in .warrant/, a block in AGENTS.md and .mcp.json: commit first, then read the diff. Your private key in ~/.warrant/me.seed, outside every "
                                  "repository and kept nowhere else: back it up. Your name (`me`, or another) and key in .warrant/v3.json, the kinds of record, and this server told of both. "
                                  "It prints each command it ran"))
COLD = {"note": "No workspace is configured, so no store of yours was read: an empty answer here says nothing. warrant_remote reads any public store by its address and needs none "
                "(op=status, then find, context or rely). To keep records of your own, whoever started this server runs `setup` in a terminal, in the directory of their git repository; "
                "this server sees it at the next call. No tool here can do these steps: they say whose key counts.",
        "setup": [{"run": run, "why": why} for run, why in SETUP],
        "then": "File a first goal with warrant_prepare {workspace, kind: entity, schema: goal@1, body: {state: open, key: G1, text: what you want}} and warrant_commit. Nobody accepts their own "
                "work, so a second actor is needed to close anything: in the same repository they run `warrant key` and `warrant trust --bind them=THEIR_SEED_FILE --role roadmap/acceptor=them`."}


class Workspace:
    def __init__(self, name, doc, legacy=False):
        need(isinstance(doc, dict), "BAD_REQUEST", f"workspace {name!r} is an object")
        self.name = name
        if legacy:                   # Warrant 2's init output: {store: <repo>/.warrant/store, trust, profile, signer, ...}
            store = Path(str(doc.get("store", "")))
            need(store.name == "store" and store.parent.name == STORE_DIR, "UNSUPPORTED_VERSION",
                 f"workspace {name!r}: a {V2_API} configuration is read only for a repository's .warrant/store")
            need("limits" not in doc, "UNSUPPORTED_VERSION",
                 f"workspace {name!r}: a {V2_API} configuration's limits have no reading here; run init again and set them")
            ops = [o for o in doc.get("operations", OPERATIONS) if o in OPERATIONS]
            doc = {"repo": str(store.parent.parent), "signer": doc.get("signer"),
                   "operations": ops + ["graph"] * ("read" in ops)}
        else:                        # a member dropped in silence is a bound that nobody holds: `operatons` left the workspace every operation
            named = {"repo"} if "repo" in doc else {"store", "trust", "profile"}
            odd = sorted(set(doc) - named - {"signer", "operations", "limits"})
            need(not odd, "BAD_REQUEST", f"workspace {name!r}: {', '.join(odd)} is not read beside {' and '.join(sorted(named))}; signer, operations and limits are")
        if "repo" in doc:
            self.repo = Path(doc["repo"])
            self.store, self.trust_path, self.profile_path = self.repo / STORE_DIR, None, None
        else:
            need({"store", "trust", "profile"} <= set(doc), "BAD_REQUEST",
                 f"workspace {name!r}: give repo, or store, trust and profile")
            self.repo, self.store = None, Path(doc["store"])
            self.trust_path, self.profile_path = Path(doc["trust"]), Path(doc["profile"])
        signer = doc.get("signer")
        if "signer" in doc and not (legacy and signer is None):      # an empty one is no signer left out: the workspace would sign nothing, in silence
            need(isinstance(signer, dict) and (legacy or set(signer) == {"actor", "key"}) and S.is_actor(signer.get("actor")) and isinstance(signer.get("key"), str),
                 "BAD_REQUEST", f"workspace {name!r}: signer is {{actor, key}} with an actor id")
        self.signer = (signer["actor"], Path(signer["key"])) if signer else None
        ops = list(dict.fromkeys(doc.get("operations", OPERATIONS)))
        need(set(ops) <= set(OPERATIONS), "BAD_REQUEST", f"workspace {name!r}: operations are of {list(OPERATIONS)}")
        self.operations = tuple(ops)
        self.limits = dict(DEFAULT_LIMITS, **doc.get("limits", {}))
        need(all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in self.limits.values())
             and set(self.limits) == set(DEFAULT_LIMITS), "BAD_REQUEST", f"workspace {name!r}: limits {sorted(DEFAULT_LIMITS)}")

    def permit(self, op):
        need(op in ALWAYS or op in self.operations, "NOT_PERMITTED", f"operation {op!r} is not permitted for workspace {self.name!r}")

    def receiver(self):
        """(trust, profile), read again for every call."""
        if self.repo is not None:
            return repository_config(self.repo)[:2]
        try:
            trust, profile = (C.parse(p.read_bytes()) for p in (self.trust_path, self.profile_path))
        except (OSError, ValueError) as e:
            raise AgentError("BAD_REQUEST", f"workspace {self.name!r}: {type(e).__name__}: {e}") from None
        for why in (E.trust_problem(trust), E.profile_problem(profile)):
            need(why is None, "BAD_REQUEST", f"workspace {self.name!r}: {why}")
        return trust, profile

    def admit(self, size):
        """Refused where a store of `size` bytes is more than this workspace reads."""
        need(size <= self.limits["store_bytes"], "RESOURCE_LIMIT",
             f"the store holds {size} bytes; this workspace admits {self.limits['store_bytes']}")

    def open(self):
        """The store, admitted by size before a byte is parsed (the workspace's bound; the engine's LIMITS
        bound the rest of the assessment)."""
        try:
            if self.repo is None:
                checkout_of(self.store)              # a repository's own store, reached through a link: refused as the repository itself is
            st = Store(self.store)
        except Refused as e:
            raise AgentError("BAD_REQUEST", f"workspace {self.name!r}: {e}") from None
        self.admit(held(st))
        return st

    def holds(self, st, lines, blobs=()):
        """Refused where the store `st` with `lines` and `blobs` ({name: bytes}) in it is more than this workspace reads: a write that fits no
        next reading would be this workspace's last. Asked under the writers' lock, so that nothing comes between."""
        size = held(st, set(st.lines()) | set(lines)) + sum(len(blobs[h]) for h in blobs if not (st.blobs / h).is_file())
        need(size <= self.limits["store_bytes"], "RESOURCE_LIMIT",
             f"the store would hold {size} bytes; this workspace admits {self.limits['store_bytes']}. Nothing was written")


def held(st, lines=None):
    """The bytes of the store `st` on the disk, its records and its blobs; with `lines`, as it is once the file is written anew with them: each line
    once and with its end, whatever the file held twice or without one (Codex on #906)."""
    records = sum(map(len, lines)) if lines is not None else st.file.stat().st_size if st.file.is_file() else 0
    return records + (sum(p.stat().st_size for p in st.blobs.iterdir()) if st.blobs.is_dir() else 0)


def bounds(cfg):
    """What a read that belongs to no one workspace may take: the narrowest of the configured ones' limits, and the default where none is configured."""
    return {k: min([ws.limits[k] for ws in cfg.workspaces.values()] or [n]) for k, n in DEFAULT_LIMITS.items()}


def _stamp():
    """What tells one state of the Home's file from another."""
    try:
        st = os.stat(H.path())
    except OSError:
        return None, 0, 0
    return st.st_ino, st.st_size, st.st_mtime_ns


class Config:
    def __init__(self, doc, bare=False):
        api = doc.get("agent_api") if isinstance(doc, dict) else None
        need(api in (AGENT_API, V2_API), "UNSUPPORTED_VERSION", f"configuration must declare agent_api {AGENT_API!r}")
        need(isinstance(doc.get("workspaces"), dict) and (doc["workspaces"] or bare), "BAD_REQUEST", "workspaces is a non-empty object")
        odd = sorted(set(doc) - {"agent_api", "workspaces", "remote", "gate"}) if api == AGENT_API else []
        need(not odd, "BAD_REQUEST", f"a configuration has no {', '.join(odd)}; it holds agent_api, workspaces, remote? and gate?")
        rem = doc.get("remote", {})
        need(isinstance(rem, dict) and set(rem) <= {"allow_hosts"} and isinstance(rem.get("allow_hosts", []), list)
             and all(isinstance(h, str) and h for h in rem.get("allow_hosts", [])), "BAD_REQUEST",
             "remote is {allow_hosts?: [host names this server may read a store from over a non-public address]}")
        self.remote = {"allow_hosts": list(rem.get("allow_hosts", []))}
        self.gate = GT.files(doc.get("gate"), "gate")
        self.home = None                         # what Home was when this was read from it
        self.workspaces = {}
        for name, w in doc["workspaces"].items():
            need(HANDLE.match(name) is not None, "BAD_REQUEST", "workspace names are local handles")
            self.workspaces[name] = Workspace(name, w, legacy=api == V2_API)

    @classmethod
    def load(cls, path):
        """The configuration at `path`; the operator's Home when `path` is None."""
        if path is None:
            at = _stamp()                        # before it is read: what changes while it is being read is read again
            cfg = cls.from_home(H.load())
            cfg.home = at
            return cfg
        return cls(C.parse(Path(path).read_text()))  # NOSONAR S8707: the operator's --config, read before any request

    def fresh(self):
        """This configuration, or, where it is the operator's Home and that changed since, the Home as it is now: a repository
        registered after the server started was not seen by it, and an agent cannot start its own server again (experiments/flow,
        2027-01-01). What the command line gave (the gate) stays."""
        if self.home is None or self.home == (now := _stamp()):
            return self
        try:
            cfg = type(self).from_home(H.load())
        except ValueError as e:                  # what was read before stands for nothing
            raise AgentError("BAD_REQUEST", f"the operator's Home cannot be read: {e}") from None
        cfg.home, cfg.gate, cfg.remote = now, self.gate, self.remote
        return cfg

    @classmethod
    def from_home(cls, home):
        """The workspaces of a Home: each registered repository under its name, with its operations, and its signer's
        seed when it has one. A Home that lists none, or none there at all, is no fault: whoever
        starts the server cold (the MCP registry's entry) reads public stores by address (`remote`) and files nothing."""
        ws = {}
        for name, r in sorted(home["repositories"].items()):
            w = {"repo": os.path.expanduser(r["path"]), "operations": r.get("operations", list(OPERATIONS))}
            if r.get("signer"):
                w["signer"] = {"actor": r["signer"], "key": home["identities"][r["signer"]]["seed"]}
            ws[name] = w
        return cls({"agent_api": AGENT_API, "workspaces": ws}, bare=True)

    def workspace(self, name):
        if not (isinstance(name, str) and name in self.workspaces):
            raise AgentError("UNKNOWN_WORKSPACE", "workspace is not configured" + ("" if self.workspaces else ": none is. warrant_workspace says how one is made; warrant_remote needs none"))
        return self.workspaces[name]
