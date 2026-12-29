"""A store with one writer, or none: what the bridge (warrant.bridge), the merge gate's receipts (warrant.receipt) and a
commons (warrant.commons) keep their records in.

Its trust binds one name to one key, or nobody, and it gives nobody a role, so nothing in it can count in any store. An
existing store is written to only when its configuration is that one: a voice or a receipt never lands in a store that
trusts anyone else. Each of the three says in its own words why another store is refused."""
import json
import os
from pathlib import Path

from . import keys as K
from .engine import _authentic
from .store import Store

V3 = "v3.json"


class Broken(Exception):
    """The store's own writer cannot file (its seed, its store): an error of the run."""


def doc_for(name, actor=None, public=None):
    """The configuration of a store called `name`: `actor` bound to one key, or nobody, and no roles."""
    return {"warrant": "repository/3", "repository": name,
            "trust": {"warrant": "trust/3", "keys": {} if actor is None else {actor: [public]}},
            "profile": {"warrant": "profile/3", "roles": {}}}


def is_own(doc, actor=None, public=None):
    """Whether a store's configuration trusts `actor` alone, bound to `public` among its keys (or nobody, when no actor
    is named), and gives nobody a role."""
    if not (isinstance(doc, dict) and doc.get("warrant") == "repository/3" and isinstance(doc.get("trust"), dict)
            and isinstance(doc.get("profile"), dict) and doc["profile"].get("roles") == {}):
        return False
    keys = doc["trust"].get("keys")
    if actor is None:
        return keys == {}
    return isinstance(keys, dict) and set(keys) == {actor} and isinstance(keys[actor], list) and public in keys[actor]


def init(store, doc, own, foreign):
    """(its `.warrant`, its configuration) of the store at `store`, a directory: made with `doc` when absent, and an
    existing one only when `own` says its configuration is ours, else `foreign(directory)` is raised."""
    dot = Path(store).resolve() / ".warrant"   # NOSONAR S8707: the caller names its own store; any other is refused below
    made = Store(dot)                          # refused before anything is written: a link in it, or in place of it
    if (dot / V3).exists():
        try:
            held = json.loads((dot / V3).read_text())
        except ValueError:
            held = None
        if not own(held):
            raise foreign(dot.parent)
        return dot, held
    dot.mkdir(parents=True, exist_ok=True)
    (dot / V3).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    made.init()
    return dot, doc


def signed(dot, trust, actor):
    """{id: record} of what the store holds, all of it signed by its writer. A line that is not (unsigned, signed by another
    key, another actor's) makes the store not its writer's: Broken, so that a forged line neither stands for the writer's
    own nor is written after."""
    snap = Store(dot).snapshot()
    recs, basis, _, _ = _authentic(snap, trust, None)
    if set(snap.lines) - {i for i in recs if basis[i] == "SIGNED" and recs[i]["actor"] == actor}:
        raise Broken(f"the store holds a line that is not signed under {actor}'s key: it is not its writer's alone")
    return recs


def key_from(env):
    """The key whose seed the environment variable `env` holds."""
    seed = os.environ.get(env, "").strip()
    if not seed:
        raise Broken(f"no {env} in the environment")
    return K.Key.from_seed_hex(seed)
