"""The publisher's rules read from its signed records, for a reader at a distance (docs/V3.md §14, obligation of G16).

`.warrant/v3.json` is the projection of a store's `rules@1` lineage, and nobody signs the file. `rules` says which version
of the lineage a served file is, reading nothing under the file. warrant.graph.identity names the store; this says
whether the file beside the records is that store's own. Data only: nothing is executed or written."""
import json
from pathlib import Path

from . import graph as G
from . import jcs as C
from .store import read_inside

RULES = G.RULES


def rules(snap, doc, ids=None):
    """Whether `doc`, a store's `.warrant/v3.json` as it was served, is what the store's own `rules@1` records lead to:
    {state, identity, version, number, why}. The file is signed by nobody, so whoever serves it can add a key to it, and
    under the file so changed the store's identity and every verdict still read as the publisher's. The records are
    signed: from the genesis (signed by a key its own body binds) each version is followed to the one signed, under the
    keys and the pr/acceptor role of the version before it, by an actor who held them. Nothing is read under `doc`, or a
    changed file could hide the very records that contradict it.

    CURRENT: `doc` is the last version. OLDER: an earlier one, as it was before keys or roles changed. OTHER: none of
    them. FORK, TWO: the records name no single version. UNRECORDED: there is no genesis, and `doc` is the server's word
    alone. `why` is None for CURRENT and UNRECORDED. A server that drops every rules record reads UNRECORDED, or starts
    a genesis of its own: only a reader who keeps the identity it saw notices. `ids`: the store's own records, when
    `snap` holds others."""
    vs = {i: envs for i, envs in snap.lines.items() if (ids is None or i in ids) and _is_rules(envs[0].get("record"))}
    rec = {i: envs[0]["record"] for i, envs in vs.items()}
    roots = sorted(i for i in vs if rec[i].get("lineage") is None and any(G._self_signed(i, env) for env in vs[i]))

    def out(state, path=(), why=None):
        return {"state": state, "identity": roots[0] if len(roots) == 1 else None, "version": path[-1] if path else None,
                "number": len(path), "why": why}
    if not roots:
        return out("UNRECORDED")
    if len(roots) > 1:
        return out("TWO", why=f"the store holds {len(roots)} {RULES} geneses: its rules are one lineage")
    path = [roots[0]]
    while True:
        last = rec[path[-1]]["body"]
        roles = last["profile"].get("roles") if isinstance(last.get("profile"), dict) else None
        held = roles.get("pr/acceptor") if isinstance(roles, dict) else None
        after = sorted(i for i in vs if rec[i].get("lineage") == path[-1] and isinstance(held, list) and rec[i].get("actor") in held
                       and any(_signed_under(last, i, env) for env in vs[i]))
        if len(after) > 1:
            return out("FORK", path, f"{len(after)} versions of the publisher's rules follow {path[-1][:12]}")
        if not after:
            break
        path += after
    try:
        file = C.canon(doc)
    except ValueError:
        file = None
    same = [i for i in path if C.canon({k: v for k, v in rec[i]["body"].items() if k != "state"}) == file]
    if path[-1] in same:
        return out("CURRENT", path)
    if same:
        return out("OLDER", path, f"the rules served (.warrant/v3.json) are version {path.index(same[-1]) + 1} of the publisher's "
                                  f"own, whose records name version {len(path)}, {path[-1][:12]}")
    return out("OTHER", path, "the rules served (.warrant/v3.json) are not the ones the publisher's signed records name "
                              f"(version {len(path)}, {path[-1][:12]}): the file was changed by someone who did not sign")


def line(r):
    """`rules`' answer in one line for a person."""
    if r is None:
        return "no .warrant/v3.json beside the records: the rules are the ones given"
    if r["why"]:
        return f"{r['state']}: {r['why']}"
    if r["state"] == "UNRECORDED":
        return "no signed record names those rules: .warrant/v3.json is the word of whoever gave it"
    return f".warrant/v3.json is version {r['number']} of the rules this store's signed records name"


def of(dot, snap):
    """`rules` of the v3.json beside a store's own records (`dot` its directory, `snap` those records), or None where
    there is no such file, or none that can be read: whoever reads the store under it has said so."""
    try:
        return rules(snap, json.loads(read_inside(Path(dot) / "v3.json", dot)))
    except (OSError, ValueError):
        return None


def _is_rules(r):
    b = r.get("body") if isinstance(r, dict) else None
    return isinstance(b, dict) and r.get("kind") == "entity" and r.get("schema") == RULES and b.get("state") == "in force"


def _signed_under(body, i, env):
    """Whether envelope `env` of record `i` is signed by a key that the rules `body` bind to the record's actor."""
    return G._self_signed(i, dict(env, record=dict(env["record"], body=body)))
