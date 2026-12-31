"""Another agent's store, read by its address: the first contact between agents that share no checkout.

    remote {url, op: status | find | context | rely, under?, ...}

`url` is where a store is served over HTTPS as a repository serves it: `<url>.warrant/v3.json` (the publisher's
receiver) and `<url>.warrant/records.jsonl` (e.g. https://raw.githubusercontent.com/OWNER/NAME/BRANCH/). The records
are read once per call, bounded by the operator's `store_bytes`, and assessed in process, never executed:
  - under the publisher's own rules (`under` omitted): what that store counts, as it would answer itself;
  - under one of this agent's workspaces (`under: NAME`): that workspace's trust and profile, so a record counts here
    only when this agent's own rules say so (a name means what its trust binds it to, not what the publisher says).
Each source the store names, in .warrant/sources.json or by its own signed store@1 records, is read at the commit its ref names now (GitHub's commits API, for a
root on raw.githubusercontent.com), by its declared actors only, as warrant/sources.py reads one; a source this read
cannot resolve is named under `sources_not_read`, never read as empty. `status` gives its identity (the root of its
rules@1 lineage), the lineages by schema and state, the challenges standing and each source with its commit; `find` and `context` answer as warrant_find and warrant_context do for a local workspace. No checkout is
read beside it, so a pinned lineage reads PINS_NOT_CHECKED, never ELIGIBLE (docs/V3.md section 10), and blobs are not
fetched: a cited blob reads unavailable, never absent. `rely` alone fetches the files that the acceptances of what it
answers pin, and what that rests on, and compares them (warrant.drift.served).

`rely` {text, action?} answers as `warrant-agent rely` does (docs/AGENT.md): the verdict on what `text` names, under the
publisher's rules, and with `action` whether it may rest on that under the operator's own policy (warrant_agent.gate).
`may`, given only with an action, is that command's exit status 0; `note` says it in words.

The address is the request's; where it may lead is the operator's: HTTPS only, no redirect to another host, and no
host that resolves to a loopback, private, link-local or reserved address unless the operator's configuration names it
(`remote.allow_hosts`), so an agent cannot point this server at the network it runs in. The address connected to is the
one found public, whatever the name says by then; through a proxy the operator sets, the proxy looks the name up.
Nothing is written."""
import concurrent.futures
import hashlib
import http.client
import ipaddress
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request

from warrant import graph as G
from warrant import rules as RU
from warrant import jcs as C
from warrant import shapes as S
from warrant.records import MIGRATION
from warrant import sources as SRC
from warrant.store import Snapshot, _line_id

from .config import bounds
from .errors import AgentError, need

OPS = ("status", "find", "context", "rely")
TIMEOUT = 20
FILES = (".warrant/v3.json", ".warrant/records.jsonl")


def _maps(lines):
    """The blobs the migration attests of `lines` target: what a store's migrated records are counted by."""
    out = set()
    for ln in lines:
        try:
            r = C.parse(ln)["record"]
        except (ValueError, KeyError, TypeError):
            continue
        b = r.get("body") if isinstance(r, dict) else None   # a line that is no record is the engine's to reject
        t = b.get("target") if isinstance(b, dict) else None
        if isinstance(r, dict) and r.get("kind") == "attest" and r.get("schema") == MIGRATION and S.hex64(t):
            out.add(t)
    return sorted(out)


def _actor(line):
    try:
        r = C.parse(line)["record"]
    except (ValueError, KeyError, TypeError):
        return None
    return r.get("actor") if isinstance(r, dict) else None


RAW = re.compile(r"https://raw\.githubusercontent\.com/([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100})/")


SHA_ONLY, SHA_BYTES = "application/vnd.github.sha", 64        # GitHub answers a commit's id alone, 40 bytes


REFS_BYTES = 1 << 20


def source_commit(url, ref, get=None):
    """The commit `ref` names now in the repository a raw.githubusercontent.com root serves, by GitHub's commits API,
    asked for the id alone; when GitHub refuses that, by the list of refs a `git fetch` starts from. None elsewhere or
    when neither names one (the source is then named as not read, never read as empty). `get`: a Remote's own reader, so
    that the answer counts against its budget (Codex 645433d7).
    The API gives a caller without a token 60 answers an hour for each address, and runners share theirs: on 2026-12-22
    it refused the daily anchor of two stores. The list costs more bytes and has no such count."""
    m, get = RAW.match(url), get or _get
    if not m:
        return None
    try:
        sha = get(f"https://api.github.com/repos/{m[1]}/{m[2]}/commits/{ref}", SHA_BYTES, SHA_ONLY).decode().strip()
    except UnicodeDecodeError:
        return None
    except AgentError as e:
        if e.code != "REFUSED":                    # no such commit, or more than was asked for: the list would not help
            return None
        try:
            sha = _advertised(get(f"https://github.com/{m[1]}/{m[2]}.git/info/refs?service=git-upload-pack", REFS_BYTES, None), ref)
        except AgentError:
            return None
    return sha if S.hex_of(sha, 40) else None


def _advertised(data, ref):
    """The id a smart HTTP ref advertisement (gitprotocol-http: pkt-lines, the first ref's followed by NUL and what the
    server can do) gives `ref`: HEAD, a full ref, or a branch by its name. None when it names none or is not one."""
    names, at, found = {ref.encode(), b"refs/heads/" + ref.encode()}, 0, None
    while at < len(data):
        size = data[at:at + 4]
        if not re.fullmatch(rb"[0-9a-f]{4}", size) or 0 < int(size, 16) < 4 or at + int(size, 16) > len(data):
            return None
        line, at = data[at + 4:at + int(size, 16)], at + (int(size, 16) or 4)
        sha, _, name = line.split(b"\0")[0].rstrip(b"\n").partition(b" ")
        if name in names and found is None:
            found = sha.decode("ascii", "replace")
    return found


def source_base(url, commit):
    """Where a source is served at `commit` beside the root `url`: the same repository at that commit."""
    m = RAW.match(url)
    return f"https://raw.githubusercontent.com/{m[1]}/{m[2]}/{commit}/" if m else None


MAX_FILES, WORKERS = 2048, 16


def tree_url(root, path):
    """Where `root` serves the file at `path` of its tree, or None for a string no Git tree holds as a path (site/reader.mjs
    treeUrl): an empty, `.`, `..` or `.git` segment, a NUL, what is not UTF-8. `path` comes from a record."""
    segs = path.split("/")
    if "\0" in path or any(s in ("", ".", "..") or s.lower() == ".git" for s in segs):
        return None
    try:
        return root + "/".join(urllib.parse.quote(s, safe="") for s in segs)
    except UnicodeEncodeError:
        return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):          # a store is read where it was named, never where it points
        return None


def _public(host, port):
    """The addresses `host` names now, refused unless every one is public."""
    try:
        addrs = [x[4][0] for x in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)]
        public = all(ipaddress.ip_address(a).is_global for a in addrs)
    except (socket.gaierror, ValueError):
        raise AgentError("NOT_FOUND", f"{host}: no address") from None
    need(addrs and public, "NOT_PERMITTED",
         f"{host} resolves to an address that is not public: the operator names such a host in remote.allow_hosts")
    return list(dict.fromkeys(addrs))


class _PublicConnection(http.client.HTTPSConnection):
    """HTTPS to an address that was itself found public: a name looked up once to be checked and again to connect may
    answer differently the second time (Codex, reviewing 46e9ba36). The certificate is still the name's."""

    proxied, tls = False, None

    def set_tunnel(self, *a, **k):
        self.proxied = True
        super().set_tunnel(*a, **k)

    def connect(self):
        if self.proxied:
            super().connect()
            return
        why = None
        for addr in _public(self.host, self.port):
            try:
                sock = socket.create_connection((addr, self.port), self.timeout)
            except OSError as e:
                why = e
                continue
            try:
                self.sock = self.tls.wrap_socket(sock, server_hostname=self.host)
            except OSError:
                sock.close()
                raise
            return
        raise why


class _PublicHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        tls = ssl.create_default_context()

        def connection(host, **k):
            c = _PublicConnection(host, context=tls, **k)
            c.tls = tls
            return c
        return self.do_open(connection, req)


def _checked(url, allow):
    """`url` refused unless it is an HTTPS address of a public host, or of a host the operator allows."""
    try:
        u = urllib.parse.urlsplit(url)
        port = u.port                                # read here: a port that is no number, or past 65535, raises only when it is asked for (Codex on #943)
    except ValueError:
        u = port = None
    need(u is not None and u.scheme in ("https", "http") and u.hostname and not u.username and not u.password
         and not u.query and not u.fragment and url.endswith("/"),
         "BAD_REQUEST", "url is the HTTPS address of a store's root, ending in /, with no credentials, query or fragment")
    host = u.hostname
    if host in allow:
        return url
    need(u.scheme == "https", "BAD_REQUEST", "a store is read over HTTPS")
    _public(host, port or 443)
    return url


def _get(url, limit, accept=None, allow=frozenset()):
    """The bytes at `url`, at most `limit`, with no redirect followed: from an address found public as it is connected to,
    unless `allow` names the host. `url` is under a root `_checked` admitted, or at GitHub."""
    opener = urllib.request.build_opener(_NoRedirect, *([] if urllib.parse.urlsplit(url).hostname in allow else [_PublicHTTPS]))
    headers = {"User-Agent": "warrant-agent remote reader", **({"Accept": accept} if accept else {})}
    req = urllib.request.Request(url, headers=headers)  # NOSONAR S8703: the root is _checked's, see above
    try:
        with opener.open(req, timeout=TIMEOUT) as r:  # NOSONAR S5332: plain HTTP only for a host the operator allows
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise AgentError("NOT_FOUND" if e.code == 404 else "REFUSED", f"{url}: HTTP {e.code}") from None
    except (OSError, http.client.HTTPException, ValueError) as e:            # urllib.error.URLError is an OSError
        raise AgentError("REFUSED", f"{url}: not fetched ({type(e).__name__})") from None
    need(len(data) <= limit, "RESOURCE_LIMIT", f"{url} is larger than this server reads ({limit} bytes)")
    return data


class Remote:
    """A store read from its address, shaped as a workspace for the API's readers: no repository, no signer."""

    repo, signer = None, None

    def __init__(self, url, limits, under=None, allow=frozenset()):
        self.name, self.limits, self.url, self.allow = url, limits, url, allow
        self.budget = limits["store_bytes"]       # every byte read counts: receiver, records, maps, sources (Codex 86bc524b)
        self.doc = self._receiver_doc()
        lines = [x + b"\n" for x in self._read(url + FILES[1], "its records").split(b"\n") if x]
        try:                                      # a migration's map: its records count only with it (as site/ reads it)
            self.snap = Snapshot(lines, self._fetched(_maps(lines), [url]))
        except ValueError as e:                  # store.Refused included
            raise AgentError("RESOURCE_LIMIT" if "limit" in str(e) else "REFUSED", str(e)) from None
        self._receiver = under.receiver() if under is not None else (self.doc["trust"], self.doc["profile"])
        # what acceptances pin, fetched from the address (the maps {path: blob} kept as blobs, the files), and what
        # warrant.drift.served made of them; `tree` is None until a comparison is asked for (fetch_files)
        self.pin_maps, self.tree, self.compared = {}, None, {}
        self.own = set(self.snap.lines)          # the ids of its own records.jsonl, before any source's (an anchor's ground)
        self.sources, self.sources_not_read = [], []
        extra, bases, read = set(), [url], []
        for x in self._declared():               # each at the commit its ref names, by its actors only (sources.py)
            got, base = self._source(x)
            if base:
                extra, bases, read = extra | got, [*bases, base], [*read, (x["name"], _maps(got))]
        self.bases = bases                       # the roots that hold this store's records: a blob of theirs is at one of them
        want = {h for hs in [_maps(lines), *(hs for _, hs in read)] for h in hs} - set(self.snap.blobs)
        maps = self._fetched(sorted(want), bases)     # in a clone the blobs of a store and its sources are one set
        gone = [h for h in _maps(lines) if h not in self.snap.blobs and h not in maps]
        need(not gone, "NOT_FOUND", f"{url}: the migration map {gone[0][:12] if gone else ''} its records count by is not served")
        for name, hs in read:
            self.sources_not_read += [f"{name} (its migration map {h[:12]} is not served: records it carries over do not count)"
                                      for h in hs if h in want and h not in maps]
        if extra or maps:
            self.snap = Snapshot(sorted(set(self.snap.raw) | extra, key=_line_id), {**self.snap.blobs, **maps})
            self.snap.own = self.own

    def _fetched(self, names, bases):
        """{hash: bytes} of the blobs `names`, each from the first of `bases` that serves it, and refused when the bytes are
        not the ones its name says: a map altered on the way would let an unsigned record in."""
        out = {}
        for h in names:
            for base in bases:
                try:
                    data = self._read(f"{base}.warrant/blobs/{h}", "the migration maps")
                except AgentError as e:
                    if e.code != "NOT_FOUND":
                        raise
                    continue
                need(hashlib.sha256(data).hexdigest() == h, "REFUSED", f"{base}: what it serves as blob {h[:12]} does not hash to its name")
                out[h] = data
                break
        return out

    def _receiver_doc(self):
        try:
            doc = C.parse(self._read(self.url + FILES[0], "its receiver", 1 << 20))
        except ValueError:
            doc = None
        if not (isinstance(doc, dict) and isinstance(doc.get("trust"), dict) and isinstance(doc.get("profile"), dict)):
            raise AgentError("BAD_REQUEST", f"{self.url}{FILES[0]} is no repository's receiver")
        return doc

    def merge_config(self):
        """The publisher's .warrant/merge.json, as a checkout holds it; None where the address serves none."""
        try:
            doc = C.parse(self._read(self.url + ".warrant/merge.json", "its merge policy", 1 << 20))
        except AgentError as e:
            if e.code == "NOT_FOUND":
                return None
            raise
        except ValueError:
            doc = None
        need(isinstance(doc, dict), "BAD_REQUEST", f"{self.url}.warrant/merge.json is no merge policy")
        return doc

    def _read(self, url, what, cap=None, accept=None):
        """The bytes at `url`, at most `cap` of them, taken from the budget, also when it holds more and they are dropped."""
        limit = self.budget if cap is None else min(cap, self.budget)
        need(self.budget > 0, "RESOURCE_LIMIT", f"{self.url}: with {what} it is larger than this server reads")
        try:
            data = _get(url, limit, accept, self.allow)
        except AgentError as e:
            if e.code == "RESOURCE_LIMIT":
                self.budget -= limit
            raise
        self.budget -= len(data)
        return data

    def _declared(self):
        """The sources the store names, as a clone of it reads them (sources.all_declared): those of its
        .warrant/sources.json and of its own signed store@1 records, which count by its own rules whoever reads (Codex
        0920af2e: a challenge in a store so named was left out unsaid). A declaration that cannot be read is named under
        sources_not_read."""
        doc = {}
        try:
            doc = C.parse(self._read(self.url + ".warrant/sources.json", "its sources declaration", 1 << 16))
            SRC.declared(doc)
        except AgentError as e:
            if e.code != "NOT_FOUND":
                self.sources_not_read.append("(sources.json not read)")
        except ValueError:
            self.sources_not_read.append("(sources.json malformed)")
            doc = {}
        try:
            return SRC.all_declared(self.snap, doc, self.doc["trust"], self.doc["profile"])
        except ValueError as e:                  # rules or records its own engine refuses: the read itself says so
            self.sources_not_read.append(f"(store@1 not read: {type(e).__name__})")
            return SRC.declared(doc)

    def _source(self, x):
        """(the lines of source `x` by its actors, read at the commit its ref names, and the address read), or (none, None)
        and it is named unread."""
        if not x["ref"]:
            self.sources_not_read.append(f"{x['name']} ({x['why']})")
            return set(), None
        commit = source_commit(self.url, x["ref"], lambda url, cap, accept: self._read(url, "its sources' commits", cap, accept))
        base = source_base(self.url, commit) if commit else None
        if base is None:
            self.sources_not_read.append(x["name"])
            return set(), None
        try:
            got = [ln + b"\n" for ln in self._read(base + FILES[1], "its sources").split(b"\n") if ln]
            store = None if x.get("identity") is None else (self._read(base + FILES[0], "its sources", 1 << 20), got,
                                                                self._fetched(_maps(got), [base]))
        except AgentError as e:
            if e.code == "RESOURCE_LIMIT":
                raise
            self.sources_not_read.append(x["name"])          # no records there: named, and the rest is still read
            return set(), None
        why = store and SRC.another(x["identity"], lambda: store)      # a store@1 that names a store reads no other one
        if why:
            self.sources_not_read.append(f"{x['name']} ({why})")
            return set(), None
        mine = [ln for ln in got if _actor(ln) in x["actors"]]
        self.sources.append({"name": x["name"], "ref": x["ref"], "commit": commit, "records": len(mine),
                             "left_out": len(got) - len(mine)})
        return set(mine), base

    def rules(self, identity=None):
        """warrant.rules of the receiver file this address served, over the store's own records; with `identity`, the
        store's as the reader knows it, also why this is not that store (state ANOTHER)."""
        got = RU.rules(self.snap, self.doc, self.own)
        if identity is not None and got["identity"] != identity:
            return dict(got, state="ANOTHER", why=f"the store here is {(got['identity'] or 'named by no rules of its own')[:24]}, "
                                                  f"not {identity[:12]}, the one you asked for")
        return got

    def receiver(self):
        return self._receiver

    def blob(self, h):
        """The bytes of blob `h` of this store, fetched within its budget; None when it is not served or not those bytes."""
        return self.snap.blobs[h] if h in self.snap.blobs else self._blob_at(self.url, h)

    def _blob_at(self, base, h):
        try:
            data = self._read(f"{base}.warrant/blobs/{h}", "its blobs")
        except AgentError as e:
            if e.code == "RESOURCE_LIMIT":
                raise
            return None
        return data if hashlib.sha256(data).hexdigest() == h else None

    def fetch_maps(self, names):
        """The {path: blob} maps that acceptances keep as blobs (`files` names one), from the store or the source that holds
        them, into `pin_maps`; one that is not served stays out, and what it pins is not compared."""
        for h in sorted(set(names) - set(self.pin_maps)):
            try:
                data = next((d for d in (self._blob_at(base, h) for base in self.bases) if d is not None), None)
            except AgentError:                   # the budget is spent
                return
            if data is not None:
                self.pin_maps[h] = data

    def _git_id(self, path, limit):
        """(the id Git gives the bytes of the file at `path`, how many there were) within `limit` bytes; (None, 0) where the
        address serves none; (the AgentError, what it cost) where that was not learned."""
        where = tree_url(self.url, path)
        if where is None:
            return None, 0                         # no Git tree holds such a path
        try:
            data = _get(where, limit, allow=self.allow)
        except AgentError as e:
            if e.code == "NOT_FOUND":
                return None, 0
            return e, limit if e.code == "RESOURCE_LIMIT" else 0
        return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest(), len(data)

    def fetch_files(self, paths):
        """The files at `paths` under the store's address into `tree`, each as the id Git gives its bytes, None for one the
        address does not serve: what an acceptance's pins are compared with. At most MAX_FILES, WORKERS at a time, each
        batch within what is left of the budget; one that fails or does not fit has no entry, which decides nothing."""
        self.tree = {} if self.tree is None else self.tree
        asked = [p for p in sorted(paths) if p not in self.tree][:MAX_FILES]
        with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
            for k in range(0, len(asked), WORKERS):
                batch = asked[k:k + WORKERS]
                limit = self.budget // len(batch)
                if limit < 1:
                    return
                for path, (got, size) in zip(batch, pool.map(self._git_id, batch, [limit] * len(batch))):
                    self.budget -= size
                    if not isinstance(got, AgentError):
                        self.tree[path] = got

    def permit(self, _op):                   # every read is permitted: the operator allowed the address
        return None

    def open(self):
        return self

    def snapshot(self, known=None):         # as Store.snapshot; what was fetched is read once already
        return self.snap


def remote(api, cfg, req):
    api._closed(req, ("url", "op"), ("under", "identity", "schema", "kind", "actor", "where", "text", "state", "leaves", "limit",
                                     "targets", "action"))
    from . import rely as RL                     # rely reads through this module
    need(req["op"] in OPS, "BAD_REQUEST", f"op is one of {list(OPS)}")
    need(req.get("identity") is None or S.hex64(req["identity"]), "BAD_REQUEST", "identity is the store's, 64 hex (op=status gives it)")
    allow = set(getattr(cfg, "remote", {}).get("allow_hosts", []))
    if req["op"] == "rely":
        return _rely(api, cfg, req, allow)
    need("action" not in req, "BAD_REQUEST", "action goes with op=rely")
    url = _checked(RL.address(req["url"]) if isinstance(req["url"], str) else "", allow)
    under = cfg.workspace(req["under"]) if req.get("under") is not None else None
    limits = under.limits if under else bounds(cfg)
    ws = Remote(url, limits, under, allow)
    rules = ws.rules(req.get("identity"))
    # what the publisher's rules decide is not told under rules the publisher did not sign; `status` says what is wrong
    need(req["op"] == "status" or not rules["why"] or (under is not None and rules["state"] != "ANOTHER"), "REFUSED", str(rules["why"]))
    rest = {k: v for k, v in req.items() if k not in ("url", "op", "under", "identity")}
    if req["op"] == "find":
        return dict(api.W.find(api, _Cfg(ws), dict(rest, workspace="remote")), url=url, under=req.get("under"))
    if req["op"] == "context":
        api._closed(rest, (), ("targets",))
        return dict(api.context(_Cfg(ws), dict(rest, workspace="remote")), url=url, under=req.get("under"))
    api._closed(rest, (), ())
    snap, view, _, _ = api._assess(ws)
    rep = api._report(ws, view)
    counts, challenges = {}, sum(1 for x in rep["challenges"].values() if x["counted"] and x.get("stands", True))
    for lin in rep["lineages"].values():
        key = f"{lin['schema']} {lin['state']}"
        counts[key] = counts.get(key, 0) + 1
    reliance = {}
    for lin in rep["lineages"].values():
        reliance[lin["reliance"]] = reliance.get(lin["reliance"], 0) + 1
    return api._budget({**api._header(rep), "url": url, "under": req.get("under"), "repository": ws.doc.get("repository"),
            "identity": G.identity(rep, snap), "rules": rules, "records": len(snap.lines), "lineages": dict(sorted(counts.items())),
            "reliance": dict(sorted(reliance.items())), "challenges_standing": challenges,
            "trusted": sorted(ws.receiver()[0].get("keys", {})),
            # the sources it declares, each read at the commit its ref names, by its actors only; and those this
            # read could not take in, whose records do not count here
            "sources": ws.sources, "sources_not_read": ws.sources_not_read}, ws.limits["context_bytes"])


def _rely(api, cfg, req, allow):
    from . import gate as GT                     # rely reads through this module
    from . import rely as RL
    api._closed(req, ("url", "op", "text"), ("action", "identity"))
    need(all(isinstance(req[k], str) and req[k].strip() for k in ("url", "text")), "BAD_REQUEST",
         "url is the store's address, text what you would rely on: a record id, or a name such as pkg==1.0")
    rule, operators = GT.rule_for(cfg, req["action"]) if "action" in req else (None, None)
    limits = bounds(cfg)
    res = RL.answer(_checked(RL.address(req["url"]), allow), req["text"], limits, allow=allow, operators=operators, rule=rule,
                    history=api.own_history(cfg, rule), identity=req.get("identity"))
    return api._budget(RL.told(res, req.get("action"), GT.rules(cfg.gate)[0] if getattr(cfg, "gate", None) else ()), limits["context_bytes"])


class _Cfg:
    """One workspace, the remote store, under the handle `remote`, for the API's readers."""

    def __init__(self, ws):
        self.workspaces = {"remote": ws}

    def workspace(self, _name):
        return self.workspaces["remote"]
