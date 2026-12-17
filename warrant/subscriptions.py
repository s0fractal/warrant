"""Signed store subscriptions as records (`store@1`, obligation da1c408c).

A `store@1` entity in a reader's or repository's OWN store names another store by its `rules@1` genesis identity,
where to read it (`where`), and which roles/lenses to read it as (`roles`). Assessing only the reader's own
snapshot (never a fetched source) enforces that a source cannot declare further sources. `where` only says where to
look: what is found there is read when it holds the identity named, and is named as not read otherwise (Codex 4fba13d5)."""
import os
import re

from . import engine as E
from . import shapes as S

SCHEMA = "store@1"
STORE_SCHEMA = {              # as this repository's store counts it (87f9edba); SB0 holds the two to each other
    "name": SCHEMA,
    "fields": {"state": "str", "name": "str", "where": "strs", "actors": "strs", "identity": "str?", "roles": "strs?", "note": "str?"},
    "states": {"read": None, "dropped": None}, "closed": [], "successors": {},
}

GIT_REF = re.compile(r"refs/(heads|warrant)/[A-Za-z0-9._/-]{1,200}\Z")
NAME_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")


def _valid_strs(xs):
    return isinstance(xs, list) and all(isinstance(x, str) and bool(x) for x in xs)


def _valid_actors(xs):
    return isinstance(xs, list) and len(xs) > 0 and all(S.is_actor(a) for a in xs)


def _valid_entry(root, lin, rec):
    """Normalized subscription dict from an ELIGIBLE `store@1` effective record in state `read`, or None if malformed."""
    if lin.get("schema") != SCHEMA or lin.get("state") != "read" or lin.get("reliance") != "ELIGIBLE":
        return None
    body = rec.get("body") if isinstance(rec, dict) else None
    if not isinstance(body, dict):
        return None
    ident = body.get("identity")
    where = body.get("where")
    roles = body.get("roles", [])
    if not ((ident is None or S.hex64(ident)) and _valid_strs(where) and len(where) > 0 and isinstance(roles, list)
            and all(isinstance(r, str) and bool(r) for r in roles)):
        return None
    name = body.get("name")
    if not (isinstance(name, str) and NAME_RE.match(name)):
        return None
    actors = body.get("actors")
    if not _valid_actors(actors):
        return None
    return {
        "lineage": root,
        "version": lin.get("effective"),
        "identity": ident,
        "where": list(where),
        "roles": list(roles),
        "name": name,
        "actors": list(actors),
    }


def subscriptions(snap, trust, profile):
    """Sorted ELIGIBLE `store@1` subscriptions in state `read`, read solely from `snap` under `(trust, profile)`."""
    if snap is None or trust is None or profile is None or not any(
            (envs[0].get("record") or {}).get("schema") == SCHEMA for envs in snap.lines.values()):
        return []                                           # nothing to assess for: most stores subscribe to none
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
    return sorted(out, key=lambda x: (x["identity"] or "", x["lineage"]))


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
    """Source dicts `{name, ref, actors, identity, roles}` derived from the subscriptions of the store.

    Each valid Git ref named (`refs/heads/...` or `refs/warrant/...`) is a source, read by its `actors` alone (a source
    still cannot speak for other actors). A record that names none is one source with `ref` None and `why`: nothing is read
    for it, and whoever reads the sources names it, so that no declaration is passed over unsaid. An `identity` of None is a branch that names no rules
    of its own, such as a checker's: it is read as `.warrant/sources.json` reads one."""
    out = []
    used_names = set()
    for sub in subscriptions(snap, trust, profile):
        actors = sub["actors"]
        refs = [w for w in sub["where"] if _is_git_ref(w)] or [None]
        fallback = f"store-{(sub['identity'] or 'unnamed')[:12]}"
        base = sub["name"]
        for idx, ref in enumerate(refs):
            first = base if idx == 0 else f"{base[:50]}-{idx + 1}"
            cand = unique_name(base, used_names, fallback, first=first)
            out.append({
                "name": cand,
                "ref": ref,
                "actors": list(actors),
                "identity": sub["identity"],
                "roles": list(sub["roles"]),
                **({} if ref else {"why": f"none of the {len(sub['where'])} location(s) it names is a Git ref, the only kind followed here"}),
            })
    return out


def home_entries_from_store(snap, trust, profile):
    """Per-`identity` local store subscriptions `{identity, paths, roles, name}` with `roles` merged so one store
    can be read under several roles without duplicating copies. One that names no identity is no store to look for."""
    grouped = {}
    for sub in subscriptions(snap, trust, profile):
        ident = sub["identity"]
        if ident is None:
            continue
        entry = grouped.setdefault(ident, {"identity": ident, "paths": [], "roles": [], "name": sub["name"]})
        for r in sub["roles"]:
            if r not in entry["roles"]:
                entry["roles"].append(r)
        entry["roles"].sort()
        for w in sub["where"]:
            p = _local_path(w)
            if p and p not in entry["paths"]:
                entry["paths"].append(p)
    return dict(sorted(grouped.items()))
