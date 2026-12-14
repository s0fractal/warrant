"""Signed store subscriptions as records (`store@1`, obligation da1c408c).

A `store@1` entity in a reader's or repository's OWN store names another store by its `rules@1` genesis identity,
where to read it (`where`), and which roles/lenses to read it as (`roles`). Assessing only the reader's own
snapshot (never a fetched source) enforces that a source cannot declare further sources."""
import os
import re

from . import engine as E
from . import shapes as S

SCHEMA = "store@1"
STORE_SCHEMA = {
    "name": SCHEMA,
    "fields": {
        "state": "str",
        "identity": "ref",
        "where": "strs",
        "roles": "strs",
        "name": "str?",
        "actors": "strs?",
    },
    "states": {"active": None, "retired": None},
    "closed": ["retired"],
    "successors": {"active": ["active", "retired"]},
}

GIT_REF = re.compile(r"refs/(heads|warrant)/[A-Za-z0-9._/-]{1,200}\Z")
NAME_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")


def _valid_strs(xs):
    return isinstance(xs, list) and all(isinstance(x, str) and bool(x) for x in xs)


def _valid_actors(xs):
    return isinstance(xs, list) and len(xs) > 0 and all(S.is_actor(a) for a in xs)


def _valid_entry(root, lin, rec):
    """Normalized subscription dict from an active ELIGIBLE `store@1` effective record, or None if malformed."""
    if lin.get("schema") != SCHEMA or lin.get("state") != "active" or lin.get("reliance") != "ELIGIBLE":
        return None
    body = rec.get("body") if isinstance(rec, dict) else None
    if not isinstance(body, dict):
        return None
    ident = body.get("identity")
    where = body.get("where")
    roles = body.get("roles")
    if not (S.hex64(ident) and _valid_strs(where) and len(where) > 0 and isinstance(roles, list)
            and all(isinstance(r, str) and bool(r) for r in roles)):
        return None
    name = body.get("name")
    if name is not None and not (isinstance(name, str) and NAME_RE.match(name)):
        return None
    actors = body.get("actors")
    if actors is not None and not _valid_actors(actors):
        return None
    return {
        "lineage": root,
        "version": lin.get("effective"),
        "identity": ident,
        "where": list(where),
        "roles": list(roles),
        "name": name,
        "actors": list(actors) if actors is not None else None,
    }


def subscriptions(snap, trust, profile):
    """Sorted active, ELIGIBLE `store@1` subscriptions read solely from `snap` under `(trust, profile)`."""
    if snap is None or trust is None or profile is None:
        return []
    view = E.View(snap, trust, profile)
    rep = view.report()
    out = []
    for root, lin in sorted(rep["lineages"].items()):
        eff = lin.get("effective")
        if not eff or eff not in view.recs:
            continue
        item = _valid_entry(root, lin, view.recs[eff])
        if item is not None:
            out.append(item)
    return sorted(out, key=lambda x: (x["identity"], x["lineage"]))


def _is_git_ref(w):
    return bool(GIT_REF.match(w) and ".." not in w)


def _is_remote_url(w):
    return w.startswith(("http://", "https://"))


def _local_path(w):
    if _is_git_ref(w) or _is_remote_url(w):
        return None
    return os.path.realpath(os.path.expanduser(w))


def _normalize_handle(raw, fallback, max_len=63):
    clean = re.sub(r"[^a-z0-9_.-]", "-", (raw or "").lower()).lstrip("-_.")
    return (clean or fallback)[:max_len]


def unique_name(raw, used, fallback, *, first=None, max_len=63):
    """Return a handle of at most `max_len` chars not in `used`, recording it in `used`."""
    base = _normalize_handle(raw, fallback, max_len=max_len)
    cand = _normalize_handle(first, base, max_len=max_len) if first else base
    n = 2
    while cand in used:
        suffix = f"-{n}"
        cand = f"{base[:max_len - len(suffix)]}{suffix}"
        n += 1
    used.add(cand)
    return cand


def sources_from_store(snap, trust, profile):
    """Source dicts `{name, ref, actors, identity, roles}` derived from active ELIGIBLE `store@1` subscriptions.

    Only entries that name a valid Git ref (`refs/heads/...` or `refs/warrant/...`) and a non-empty list of
    allowed `actors` become local sources (a source still cannot speak for other actors)."""
    out = []
    used_names = set()
    for sub in subscriptions(snap, trust, profile):
        actors = sub["actors"]
        if not actors:
            continue
        refs = [w for w in sub["where"] if _is_git_ref(w)]
        fallback = f"store-{sub['identity'][:12]}"
        base = sub["name"] or fallback
        for idx, ref in enumerate(refs):
            first = base if idx == 0 else f"{base[:50]}-{idx + 1}"
            cand = unique_name(base, used_names, fallback, first=first)
            out.append({
                "name": cand,
                "ref": ref,
                "actors": list(actors),
                "identity": sub["identity"],
                "roles": list(sub["roles"]),
            })
    return out


def home_entries_from_store(snap, trust, profile):
    """Per-`identity` local store subscriptions `{identity, paths, roles, name}` with `roles` merged so one store
    can be read under several roles without duplicating copies."""
    grouped = {}
    for sub in subscriptions(snap, trust, profile):
        ident = sub["identity"]
        entry = grouped.setdefault(ident, {"identity": ident, "paths": [], "roles": [], "name": sub["name"]})
        if entry["name"] is None and sub["name"]:
            entry["name"] = sub["name"]
        for r in sub["roles"]:
            if r not in entry["roles"]:
                entry["roles"].append(r)
        entry["roles"].sort()
        for w in sub["where"]:
            p = _local_path(w)
            if p and p not in entry["paths"]:
                entry["paths"].append(p)
    return dict(sorted(grouped.items()))
