"""Assessment (docs/V3.md §§3-7, 10): one pure pass over a snapshot under the receiver's trust and
profile. Authentication, actor chains, schemas, lineages with FORK, guards, challenges, reliance
and the graph come out of the same View."""
import json
import bisect
import hashlib
import unicodedata
from pathlib import Path

from warrant import jcs as C
from warrant import shapes as S

from . import records as R
from .records import LIMITS

NONE, MET, PENDING = "NONE", "MET", "PENDING"
# Every word a report answers with, for the agent's glossary (warrant_agent/glossary.py is held to these).
GUARDS = (NONE, MET, PENDING)
RELIANCE = ("ELIGIBLE", "PENDING", "CHALLENGED", "FORK")
BASES = ("SIGNED", "MIGRATED")
PROBLEMS = ("INVALID", "LINEAGE_BACKDATED", "LINEAGE_BROKEN", "LINEAGE_NOT_AUTHOR", "MIGRATION_MAP", "SCHEMA_CONFLICT",
            "SCHEMA_NOT_COUNTED")
REJECTIONS = ("line", "BAD_SIGNATURE", "UNSIGNED", "INVALID")
REPLAY = ("reproduces", "does_not_reproduce", "no_result", "does_not_apply")
SCHEMA_AUTHOR = "schema/author"
_CODE = []


def code_identity():
    """The digest of every file that decides a verdict: this package, whole (the core imports nothing
    outside it but the standard library and the signature library), with that library's version and the version of
    the interpreter's Unicode tables, which decide whether an actor id is in NFC and of an allowed category (minds #94,
    2026-11-13: "\U00016D67\U00016D67" was an actor under Unicode 14 and 15, not under 16 and 17, so a schema counted
    under one interpreter was not under another with the same digest of files). Since 2026-11-15 the format fixes
    Unicode 14.0.0 for actor ids (shapes.UNICODE14_ASSIGNED), under which those verdicts agree; the version stays named."""
    if not _CODE:
        import cryptography
        files = sorted(Path(__file__).resolve().parent.glob("*.py"))
        h = {f"warrant/{p.name}": hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        _CODE.append(C.doc_id({"files": h, "cryptography": cryptography.__version__, "unicode": unicodedata.unidata_version}))
    return _CODE[0]


def trust_problem(t):
    ok = isinstance(t, dict) and {"warrant", "keys"} <= set(t) <= {"warrant", "keys", "ended"} and t["warrant"] == "trust/3" and isinstance(t["keys"], dict) \
        and all(S.is_actor(a) and R.is_list(ks, S.hex64, True) for a, ks in t["keys"].items()) \
        and isinstance(t.get("ended", {}), dict) and all(S.hex64(k) and R.is_list(ids, S.hex64, True) for k, ids in t.get("ended", {}).items())
    return None if ok else "trust is {warrant: trust/3, keys: {actor: [sorted public hex]}, ended?: {public hex: [sorted record ids]}}"


def bound(trust, r):
    """The keys whose signature `trust` takes for the actor of record `r`: the ones it binds to that name, and the one a challenge names itself by."""
    return trust["keys"].get(r["actor"], []) + ([R.named_key(r)] if R.named_key(r) else [])


def counts(trust, public, i):
    """Whether a signature by `public` still counts under the record whose id is `i`: one by a key the trust ended counts under the records the
    trust names there and no other. The bound is that list and no time: a record's `at` is the word of whoever holds the key."""
    ids = trust.get("ended", {}).get(public)
    n = 0 if ids is None else bisect.bisect_left(ids, i)
    return ids is None or ids[n:n + 1] == [i]


def signers(trust, r, i):
    """Those of `bound` whose signature counts under record `r`, whose id is `i`."""
    return [k for k in bound(trust, r) if counts(trust, k, i)]


def may_sign(trust, actor, public):
    """Whether a new record signed by `public` counts for `actor`: the trust binds the key and has not ended it."""
    return public in trust["keys"].get(actor, []) and public not in trust.get("ended", {})


def profile_problem(p):
    ok = isinstance(p, dict) and {"warrant", "roles"} <= set(p) <= {"warrant", "roles", "quorum"} and p["warrant"] == "profile/3" \
        and isinstance(p["roles"], dict) and all(isinstance(k, str) and R.is_list(v, S.is_actor, True) for k, v in p["roles"].items()) \
        and isinstance(p.get("quorum", {}), dict) and all(R.is_int(k) and k >= 1 for k in p.get("quorum", {}).values())
    return None if ok else "profile is {warrant: profile/3, roles: {role: [sorted actors]}, quorum?: {role: k >= 1}}"


def _authentic(snap, trust, as_of, only=None):
    """({id: record}, {id: basis}, {id: why}, later): SIGNED by a trusted key of the actor, or
    UNSIGNED pending a migration voucher; records after as_of are left out (counted). `only`: read
    one actor's records alone (a writer's head verifies no other signature)."""
    recs, basis, bad, later = {}, {}, {}, 0
    for i, envs in snap.lines.items():
        r = envs[0]["record"]
        if only is not None and r["actor"] != only:
            continue
        if as_of is not None and r["at"] > as_of:
            later += 1
            continue
        sigs = [e["sig"] for e in envs if e["sig"] is not None]
        keys = signers(trust, r, i)
        if any(snap.reading.verifies(r, i, s, k) for s in sigs for k in keys):
            recs[i], basis[i] = r, "SIGNED"
        elif any(e["sig"] is None for e in envs):          # a bad signature beside it never revokes the unsigned line's basis
            recs[i], basis[i] = r, "UNSIGNED"
        elif any(snap.reading.verifies(r, i, s, k) for s in sigs for k in bound(trust, r)):
            bad[i] = "KEY_ENDED: signed by a key the trust has ended, and not among the records of it that still count"
        else:
            bad[i] = "BAD_SIGNATURE: no signature verifies under a key the trust binds to the actor, or a challenge's own"
    return recs, basis, bad, later


def tips_of(mine):
    """[(at, id)] of the chained records of one writer (`mine`: its signed records) no other of them names, oldest first.
    Chained as §7 says, by the links themselves: records of one second follow their chain, never their time."""
    named = {r["prev"] for r in mine.values()}
    return sorted((r["at"], i) for i, r in mine.items() if i not in named
                  and (r["prev"] is None or (r["prev"] in mine and mine[r["prev"]]["at"] <= r["at"])))


def head(snap, trust, actor):
    """The writer's head (§7): the latest of the actor's chained signed records no other names."""
    recs, basis, _, _ = _authentic(snap, trust, None, only=actor)
    mine = {i: r for i, r in recs.items() if basis[i] == "SIGNED"}
    tips = tips_of(mine)
    return {"id": tips[-1][1], "at": tips[-1][0]} if tips else {"id": None, "at": None}


def _within_requires(deps):
    """R.Invalid when a chain of `deps` ({lineage: the lineages it requires}) is longer than LIMITS["requires"]."""
    depth = {}
    for start in sorted(deps):
        if start in depth:
            continue
        stack, on = [(start, iter(deps[start]))], {start}
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                stack.pop()
                on.discard(node)
                depth[node] = 1 + max((depth[c] for c in deps[node] if c in depth), default=0)
            elif nxt not in depth and nxt not in on:
                on.add(nxt)
                stack.append((nxt, iter(deps[nxt])))
    if max(depth.values(), default=0) > LIMITS["requires"]:
        raise R.Invalid(f"store beyond limits: lineages require lineages {max(depth.values())} deep, "
                        f"more than {LIMITS['requires']}")


def _lineage_depth(recs):
    """Refuse the store (§8) when a lineage of `recs` is longer than LIMITS["depth"] links, before anything is assessed, so no
    verdict depends on where a bounded walk would have stopped (the order of record ids). Without recursion; a
    `lineage` naming no record of the view ends the walk, and ids make the links acyclic."""
    depth = {}
    for i in sorted(recs):
        path, cur = [], i
        while cur in recs and cur not in depth and recs[cur]["lineage"] is not None:
            path.append(cur)
            cur = recs[cur]["lineage"]
        d = depth.get(cur, 0)
        for x in reversed(path):
            d += 1
            depth[x] = d
        if d > LIMITS["depth"]:
            raise R.Invalid(f"store beyond limits: a lineage {d} links deep, more than {LIMITS['depth']}")


def readable(snap, trust, profile=None):
    """R.Invalid when a reader under `trust` and `profile` would refuse the whole of `snap` for a limit of §8. A writer asks this
    of the store as its record would leave it, and gets the reader's own answer, by the reader's own code: a check apart, which only
    looked upward from the new record, was wrong three times (antigravity on warrant#885). Few stores have as many records with
    `requires` as the shortest chain past the limit needs; only those are assessed whole here. Without a profile the chains of
    `requires` are not weighed: which records count in them is the profile's to say."""
    recs = _authentic(snap, trust, None)[0]
    _lineage_depth(recs)
    if profile is not None and sum(bool((r["guard"] or {}).get("requires")) for r in recs.values()) >= LIMITS["requires"]:
        View(snap, trust, profile)


class View:
    def __init__(self, snap, trust, profile, as_of=None):
        for why in (trust_problem(trust), profile_problem(profile)):
            if why:
                raise R.Invalid(why)
        self.snap, self.trust, self.profile = snap, trust, profile
        self.as_of = as_of if as_of is not None else max((e[0]["record"]["at"] for e in snap.lines.values()), default=0)
        self.recs, self.basis, self.bad, self.later = _authentic(snap, trust, self.as_of)
        self.problems = []
        _lineage_depth(self.recs)
        self._vouch()
        self._chains()
        self._index_attests()
        self._schemas()
        self._bodies()
        self._pins()
        self._index_attests()
        ents = {i for i, r in self.recs.items() if r["kind"] == "entity"}
        self.root_of, self.lineages = self._lineages(ents, self._may_succeed)
        self._requires_depth()
        self._guards, self._effective = self._resolve()

    def _index_attests(self):
        self.attests = {}
        for i, r in sorted(self.recs.items(), key=lambda kv: (kv[1]["at"], kv[0])):
            if r["kind"] == "attest":
                self.attests.setdefault(r["body"]["target"], []).append(i)

    def holds(self, actor, *roles):
        return any(actor in self.profile["roles"].get(x, []) for x in roles)

    def problem(self, code, rid, detail=""):
        self.problems.append([code, rid, detail])

    def drop(self, i, why):
        self.bad[i] = why
        self.recs.pop(i, None)
        self.basis.pop(i, None)

    # -- authentication of migrated records (§9)

    def _vouch(self):
        vouched = {}
        for i, r in sorted(self.recs.items()):
            if not (r["kind"] == "attest" and r["schema"] == R.MIGRATION and self.basis[i] == "SIGNED"
                    and self.holds(r["actor"], "migrator")):
                continue
            rows = _map_rows(self.snap.json_blob(r["body"]["target"]))
            if rows is None:
                self.problem("MIGRATION_MAP", i, "its target is not a map blob in the view")
                continue
            for row in rows:
                vouched.setdefault(row[0], i)
        self.vouched_by = {}
        for i in [i for i, b in self.basis.items() if b == "UNSIGNED"]:
            by = vouched.get(i)
            if by is not None:
                self.basis[i], self.vouched_by[i] = "MIGRATED", by
            else:
                self.drop(i, "UNSIGNED: no signature, and no migration the profile accepts lists it")

    # -- actor chains (§7)

    def _chains(self):
        signed = {i: r for i, r in self.recs.items() if self.basis[i] == "SIGNED"}
        self.chain_forks, by_prev, self.unanchored = [], {}, []
        for i, r in sorted(signed.items()):
            by_prev.setdefault((r["actor"], r["prev"]), []).append(i)
            p = signed.get(r["prev"]) if r["prev"] else None
            if r["prev"] is not None and not (p and p["actor"] == r["actor"] and p["at"] <= r["at"]):
                self.unanchored.append(i)
        self.chain_forks = [[a, p, ids] for (a, p), ids in sorted(by_prev.items(), key=lambda kv: (kv[0][0], kv[0][1] or ""))
                            if len(ids) > 1]

    # -- schemas (§4)

    def _schemas(self):
        self.schemas, self.pending, cand = {}, [], {}
        self.schema_clashes = {}                  # {a name: the lineages that name it; a version: those that succeed it}, where there is more than one
        for i, r in sorted(self.recs.items()):
            if r["kind"] == "schema":
                why = _schema_problem(r["body"])
                if why:
                    self.problem("SCHEMA_NOT_COUNTED", i, why)
                elif len(self.backers(i)) < self.quorum(SCHEMA_AUTHOR):
                    self.pending.append(i)          # waits for backers (schemas_pending): not a problem of the store
                else:
                    cand[i] = r
        self.schema_root, lins = self._lineages(set(cand), lambda r, root: r["actor"] == root["actor"])
        by_name = {}
        for root, lin in lins.items():
            if lin["leaf"] is None:
                self.problem("SCHEMA_CONFLICT", root, "its lineage forks")
                self.schema_clashes.update(lin["forks"])
                continue
            by_name.setdefault(self.recs[lin["leaf"]]["body"]["name"], []).append((root, lin["leaf"]))
        for name, leaves in sorted(by_name.items()):
            if len(leaves) > 1:
                self.problem("SCHEMA_CONFLICT", name, f"{len(leaves)} schema lineages name it")
                self.schema_clashes[name] = [root for root, _ in leaves]
            else:
                self.schemas[name] = {"id": leaves[0][1], **self.recs[leaves[0][1]]["body"]}

    def quorum(self, role):
        return self.profile.get("quorum", {}).get(role, 1)

    def backers(self, i):
        """The schema/author actors behind schema record i: its filer and each that attests it with accept. Only an
        attest without a schema counts: it is admitted whatever the schemas are, so none that the body check
        drops later (INVALID) stands behind a schema, and no schema rests on a record read under a schema."""
        out = {self.recs[a]["actor"] for a in self.attests.get(i, [])
               if self.recs[a]["schema"] is None and self.recs[a]["body"].get("verdict") == "accept"}
        out.add(self.recs[i]["actor"])
        return sorted(a for a in out if self.holds(a, SCHEMA_AUTHOR))

    def _pins(self):
        """§4: a schema's `pinned` member of a lineage's root is an object, and each closing version's guard matches at
        least that. Decided over the bodies that passed and before any is dropped, so record ids decide nothing."""
        bad = {}
        for i, r in sorted(self.recs.items()):
            s = self.schemas.get(r["schema"]) if r["kind"] == "entity" else None
            if s is None or "pinned" not in s:      # by presence, as _schema_problem admits it: "" is a member name too
                continue
            root, seen = r, {i}
            while root["lineage"] in self.recs and root["lineage"] not in seen:
                seen.add(root["lineage"])
                root = self.recs[root["lineage"]]
            pin = root["body"].get(s["pinned"])
            if pin is not None and not isinstance(pin, dict):
                bad[i] = f"the root's {s['pinned']} is not an object"
            elif pin is None or r["body"].get("state") not in s["closed"]:      # by presence: {} is a pin, of no member
                continue
            elif any((r["guard"] or {"match": {}})["match"].get(k, object()) != v for k, v in pin.items()):
                bad[i] = f"its guard matches less than its root's {s['pinned']}"
            elif not r["guard"] or r["guard"]["quorum"] < 1:
                bad[i] = f"its guard needs no attest under its root's {s['pinned']}"
        for i, why in bad.items():
            self.problem("INVALID", i, why)
            self.drop(i, f"INVALID: {why}")

    def _bodies(self):
        for i, r in sorted(self.recs.items()):
            # migration@1 is the migration's attest alone (§9); no counted schema bears the name, so any other record of it is INVALID
            if r["kind"] == "schema" or (r["schema"] is None and r["kind"] != "entity") or (r["schema"] == R.MIGRATION and r["kind"] == "attest"):
                continue
            s = self.schemas.get(r["schema"])
            why = f"schema {quote(r['schema'])} is not one this receiver counts" if s is None else _body_problem(r, s)
            if why:
                self.problem("INVALID", i, why)
                self.drop(i, f"INVALID: {why}")

    # -- lineages (§3)

    def _may_succeed(self, r, root):
        """A state the schema's successors name is entered only by those roles; any other by the root's actor."""
        roles = self.schemas[r["schema"]]["successors"].get(r["body"].get("state"))
        return r["actor"] == root["actor"] if roles is None else self.holds(r["actor"], *roles)

    def _lineages(self, ids, may_succeed):
        """({id: root}, {root: lineage}) over `ids`; successors that break the rules are excluded."""
        root_of = {}
        for i in sorted(ids):
            for x in reversed(self._climb(i, ids, root_of)):
                self._succeed(x, root_of, may_succeed)
        lins = {}
        for i in sorted(ids, key=lambda i: (self.recs[i]["at"], i)):
            rt = root_of.get(i)
            if rt is None:
                continue
            lin = lins.setdefault(rt, {"versions": [], "succ": {}})
            lin["versions"].append(i)
            if i != rt:
                lin["succ"].setdefault(self.recs[i]["lineage"], []).append(i)
        for rt, lin in lins.items():
            _settle(rt, lin)
        return {i: rt for i, rt in root_of.items() if rt is not None and i in ids}, lins

    def _climb(self, i, ids, root_of):
        """The versions from i up its lineage links to the first one rooted already or outside `ids` (rooted here:
        itself when it is a root in `ids`, else none), nearest first."""
        path, cur = [], i
        while cur not in root_of and cur in ids and self.recs[cur]["lineage"] is not None and len(path) < 4096:
            path.append(cur)
            cur = self.recs[cur]["lineage"]
        if cur not in root_of:
            root_of[cur] = cur if cur in ids and self.recs[cur]["lineage"] is None else None
        return path

    def _succeed(self, x, root_of, may_succeed):
        """Put version x in its predecessor's lineage (root_of[x] its root), or in none when it breaks the rules."""
        p, r, rt = self.recs[x]["lineage"], self.recs[x], root_of[self.recs[x]["lineage"]]
        if rt is None or self.recs[p]["kind"] != r["kind"] or self.recs[p]["schema"] != r["schema"]:
            root_of[x] = None
            self.problem("LINEAGE_BROKEN", x, f"it succeeds {p[:12]}, which is no admitted version of its kind and schema")
        elif not may_succeed(r, self.recs[rt]):
            root_of[x] = None
            self.problem("LINEAGE_NOT_AUTHOR", x, f"filed by {quote(r['actor'])}; the lineage is {quote(self.recs[rt]['actor'])}'s")
        else:
            root_of[x] = rt
            if r["at"] < self.recs[p]["at"]:
                self.problem("LINEAGE_BACKDATED", x, "dated before the version it succeeds")

    # -- guards (§6)

    def _requires_depth(self):
        """Refuse the store (§8) when a chain of lineages requiring lineages is longer than LIMITS["requires"]: a
        bound on the input, as the other limits are (guards are resolved without recursion, _resolve). The depth is
        the structure's (every version's requires, cycles cut), so it does not depend on the order in which
        versions are evaluated. Computed without recursion."""
        deps = {L: sorted({x for v in lin["versions"] for x in (self.recs[v]["guard"] or {}).get("requires", [])
                           if x in self.lineages}) for L, lin in self.lineages.items()}
        _within_requires(deps)

    def schema_of(self, i):
        return self.schemas[self.recs[i]["schema"]]

    def _resolve(self):
        """Every version's guard (§6) and every lineage's effective version (§3), at once and without recursion.
        Rule 2 is a least fixpoint: a version closing with requires starts unmet, and is met only once each lineage
        it requires has a closing effective version met before it; the met set only grows, until nothing changes.
        Nothing depends on the order of record ids, and a cycle of requires that nothing outside it closes stays
        PENDING (a version never satisfies what requires it through itself)."""
        part, closing = self._attested()
        users, short = {}, {}
        for v, ls in closing.items():
            short[v] = len(ls)
            for L in ls:
                users.setdefault(L, []).append(v)
        met = {v for v, (_, waiting) in part.items() if not waiting and not short.get(v)}
        at = {v: n for lin in self.lineages.values() for n, v in enumerate(lin["path"])}
        eff = {L: next((v for v in reversed(lin["path"]) if v in met), None) for L, lin in self.lineages.items()}
        # Only closing versions join `met` from here on, so a lineage once closed stays closed: each closes once.
        shut, todo = set(), sorted(eff)
        while todo:
            L = todo.pop()
            if L in shut or eff[L] is None or self.recs[eff[L]]["body"].get("state") not in self.schema_of(L).get("closed", []):
                continue
            shut.add(L)
            todo += self._release(users.get(L, []), short, part, met, eff, at)
        guards = {v: self._guard_of(v, acc, waiting, closing.get(v, []), shut) for v, (acc, waiting) in part.items()}
        return guards, eff

    def _attested(self):
        """({version: (accepted by, waiting)}, {closing version: lineages it requires}): each version's guard by its
        attests alone, and the versions whose state closes."""
        part, closing = {}, {}
        for v in sorted(self.root_of):
            r, g = self.recs[v], self.recs[v]["guard"]
            acc, waiting = [], []
            if g is not None:
                acc = sorted({self.recs[a]["actor"] for a in self.attests.get(v, [])
                              if self.recs[a]["actor"] != r["actor"] and self.holds(self.recs[a]["actor"], *g["roles"])
                              # a member the attest does not have equals nothing, null included (as _weaker and _pins read it)
                              and all(self.recs[a]["body"].get(k, object()) == x for k, x in g["match"].items())})
                if len(acc) < g["quorum"]:
                    waiting.append(f"{g['quorum'] - len(acc)} attest(s) by {', '.join(g['roles'])} matching {C.canon(g['match']).decode()}")
            part[v] = (acc, waiting)
            if r["body"].get("state") in self.schema_of(v).get("closed", []):       # with or without a guard (Codex #3)
                closing[v] = self.requires(v)
        return part, closing

    def _release(self, users, short, part, met, eff, at):
        """A lineage closed: each of its `users` (the versions requiring it) is short one less; a user short of
        nothing whose attests are in is met, and its lineage's effective version when later on that lineage's path.
        The lineages whose effective version moved, to be looked at again."""
        moved = []
        for u in users:
            short[u] -= 1
            if short[u] == 0 and not part[u][1]:
                met.add(u)
                U = self.root_of[u]
                if u in at and (eff[U] is None or at[u] > at[eff[U]]):
                    eff[U] = u
                    moved.append(U)
        return moved

    def _guard_of(self, v, acc, waiting, requires, shut):
        g = self.recs[v]["guard"]
        still_open = [L for L in requires if L not in shut]
        waiting = waiting + [f"requires {L} closed" for L in still_open]
        return {"guard": _guard_word(waiting, g), "waiting": waiting, "accepted_by": acc,
                "roles": g["roles"] if g else [], "short": max(0, g["quorum"] - len(acc)) if g else 0, "open": still_open}

    def guard(self, v):
        return self._guards[v]

    def requires(self, v):
        out, cur = set(), v
        while cur is not None:
            out.update((self.recs[cur]["guard"] or {}).get("requires", []))
            cur = self.recs[cur]["lineage"]
        return sorted(out)

    def effective(self, lineage):
        return self._effective[lineage]

    # -- challenges (§5)

    def challenge(self, c):
        r = self.recs[c]
        x = r["body"]["target"]
        t = self.recs.get(x)
        replays = [[self.recs[a]["body"].get("on"), self.recs[a]["body"].get("verdict"), self.recs[a]["actor"]]
                   for a in self.attests.get(c, []) if self.holds(self.recs[a]["actor"], "replayer")
                   and self.recs[a]["body"].get("verdict") in REPLAY]
        why = None
        if t is not None and r["actor"] == t["actor"]:
            why = "its target's actor"
        elif t is not None and t["guard"] and self.holds(r["actor"], *t["guard"]["roles"]):
            why = "holds a role of its target's guard"
        elif self.holds(r["actor"], "challenger"):
            why = "holds the challenger role"
        elif any(on == x and v == "reproduces" for on, v, _ in replays):
            why = "reproduced by a replayer"
        stands = why is not None and t is not None
        if stands and x in self.root_of:
            lin = self.lineages[self.root_of[x]]
            eff = self.effective(self.root_of[x])
            # §5: it stands until a version after x in its lineage is effective; a forked lineage has none, so it stands
            stands = eff is None or (x in lin["path"] and lin["path"].index(eff) <= lin["path"].index(x))
        return {"target": x, "counted": why is not None, "why": why or "thesis: its actor's challenge does not count here",
                "replays": sorted(replays, key=lambda z: (str(z[0]), str(z[1]), z[2])), "stands": stands}

    # -- the report (§10)

    def report(self):
        challenges = {c: self.challenge(c) for c, r in sorted(self.recs.items()) if r["kind"] == "challenge"}
        standing = {}
        for c, x in challenges.items():
            if x["stands"]:
                standing.setdefault(x["target"], []).append(c)
        versions = {v: dict(self.guard(v), challenged_by=standing.get(v, [])) for v in sorted(self.root_of)}
        lineages = {}
        for L, lin in sorted(self.lineages.items()):
            eff = self.effective(L)
            reliance = _reliance(lin, eff, standing)
            lineages[L] = {"schema": self.recs[L]["schema"], "actor": self.recs[L]["actor"], "versions": lin["versions"],
                           "path": lin["path"], "leaf": lin["leaf"], "effective": eff,
                           "state": self.recs[eff]["body"].get("state") if eff else None,
                           "verdict": "FORK" if lin["forks"] else "OK", "forks": lin["forks"], "reliance": reliance}
        operands = {"snapshot": self.snap.digest, "trust": C.doc_id(self.trust), "profile": C.doc_id(self.profile),
                    "as_of": self.as_of, "code": code_identity()}
        return {"warrant": "3", "assessment": C.doc_id(operands), **operands, "completeness": "UNATTESTED",
                "canonical": self.snap.canonical, "later": self.later,
                "basis": {b: sum(1 for x in self.basis.values() if x == b) for b in ("SIGNED", "MIGRATED")},
                "rejected": dict(sorted({**self.snap.rejected, **self.bad}.items())),
                "duplicates": sorted(i for i, e in self.snap.lines.items() if len(e) > 1 and i in self.recs),
                "chains": {"forks": self.chain_forks, "unanchored": self.unanchored},
                "schemas": {n: s["id"] for n, s in sorted(self.schemas.items())},
                "schemas_pending": {i: {"name": self.recs[i]["body"]["name"], "backed_by": self.backers(i),
                                        "need": self.quorum(SCHEMA_AUTHOR)} for i in self.pending},
                "lineages": lineages, "versions": versions, "challenges": challenges,
                "problems": sorted(self.problems), "graph": self.graph()}

    def graph(self):
        nodes, edges = [], []
        for i, r in sorted(self.recs.items()):
            nodes.append([i, r["kind"], r["schema"], r["actor"], r["at"], self.basis[i]])
            t = r["body"].get("target") if r["kind"] in ("attest", "challenge") else None
            edges += [[i, "lineage", r["lineage"]]] if r["lineage"] else []
            edges += [[i, "prev", r["prev"]]] if r["prev"] else []
            edges += [[i, r["kind"], t]] if t else []
            edges += [[i, "requires", x] for x in (r["guard"] or {}).get("requires", [])]
            edges += [[i, "ref", x] for x in r["refs"] if x != t]
        return {"nodes": nodes, "edges": sorted(edges)}


def _map_rows(doc):
    """The rows of a migration's map blob ([[id, ...], ...], three members each), or None when `doc` is not one."""
    rows = doc.get("map") if isinstance(doc, dict) else None
    return rows if isinstance(rows, list) and all(isinstance(x, list) and len(x) == 3 and S.hex64(x[0]) for x in rows) else None


def _settle(rt, lin):
    """A lineage's forks, and its path from the root `rt` and its leaf when it has none."""
    forks = {p: c for p, c in lin["succ"].items() if len(c) > 1}
    lin["forks"] = [[p, c] for p, c in sorted(forks.items())]
    if forks:
        lin["path"], lin["leaf"] = [], None
        return
    path = [rt]
    while path[-1] in lin["succ"]:
        path.append(lin["succ"][path[-1]][0])
    lin["path"], lin["leaf"] = path, path[-1]


def _guard_word(waiting, g):
    if waiting:
        return PENDING
    return NONE if g is None else MET


def _reliance(lin, eff, standing):
    if lin["leaf"] is None:
        return "FORK"
    if eff is None:
        return "PENDING"
    return "CHALLENGED" if standing.get(eff) else "ELIGIBLE"


SCHEMA_MEMBERS = {"name", "fields", "states", "closed", "successors"}


def quote(v):
    """A value as a reason quotes it: JSON with every character past ASCII escaped, no spaces, keys in code point order.
    It reads the same under every interpreter (repr follows the interpreter's Unicode tables: R-INTERPRETER) and never
    raises, whatever the record carried."""
    return json.dumps(v, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _schema_problem(b):
    ok = isinstance(b, dict) and SCHEMA_MEMBERS <= set(b) <= SCHEMA_MEMBERS | {"pinned"} \
        and isinstance(b["name"], str) and 0 < len(b["name"]) <= 100 and b["name"] != R.MIGRATION \
        and isinstance(b["fields"], dict) and all(isinstance(t, str) and t.rstrip("?") in R.TYPES for t in b["fields"].values()) \
        and (b["states"] is None or (isinstance(b["states"], dict) and b["fields"].get("state") == "str"
                                     and all(g is None or R.guard_problem(g) is None for g in b["states"].values()))) \
        and R.is_list(b["closed"], lambda s: isinstance(s, str) and isinstance(b["states"], dict) and s in b["states"], True) \
        and isinstance(b["successors"], dict) and all(isinstance(b["states"], dict) and st in b["states"]
                                                      and R.is_list(rs, S.is_actor, True) for st, rs in b["successors"].items()) \
        and ("pinned" not in b or (isinstance(b["pinned"], str) and b["fields"].get(b["pinned"]) in ("obj", "obj?")))
    return None if ok else ("a schema body is {name, fields: {member: type}, states: {state: guard|null}|null, closed, "
                            "successors: {state: [roles]}, pinned?: a member of type obj}")


def _body_problem(r, s):
    b, f = r["body"], s["fields"]
    if r["kind"] in ("attest", "challenge") and "target" not in f:
        f = dict(f, target="ref")
    extra, missing = set(b) - set(f), {k for k, t in f.items() if not t.endswith("?")} - set(b)
    if extra or missing:
        return f"members {quote(sorted(extra))} are not in {s['name']}, or {quote(sorted(missing))} are missing"
    bad = [k for k, v in b.items() if not R.type_ok(f[k], v)]
    if bad:
        return f"members {quote(bad)} do not have their types in {s['name']}"
    if not R.body_refs(f, b) <= set(r["refs"]):
        return "a reference in the body is not in refs"
    if r["kind"] != "entity":
        return None
    if not isinstance(s["states"], dict) or b.get("state") not in s["states"]:
        return f"state {quote(b.get('state'))} is not a state of {s['name']}"
    need = s["states"][b["state"]]
    if need is not None and _weaker(r["guard"], need):
        return f"its guard is weaker than {s['name']}'s for state {quote(b['state'])}"
    return None


def _weaker(g, need):
    if g is None:
        return True
    return (g["quorum"] < need["quorum"] or (need["quorum"] > 0 and not set(g["roles"]) <= set(need["roles"]))
            or any(g["match"].get(k, object()) != v for k, v in need["match"].items())
            or not set(need["requires"]) <= set(g["requires"]))


def assess(snap, trust, profile, as_of=None):
    return View(snap, trust, profile, as_of).report()
