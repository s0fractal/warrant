"""Who a voice is: the keys behind a name, not the name (R04 of the observer pack, in part).

An actor's name means what the trust of the store holding the record binds it to: `claude` in one store and `claude`
in another are one source only if a key is bound to both, and two names bound to one key are one source however many
stores repeat it. A `key:<hex>` name (the commons) is its key. A name its store binds to no key, or a record
its store admitted unsigned, is known by (name, store) alone and is no one's voice. `groups` joins voices that share a key; the floor counts groups, and names the joins and splits
a reader would otherwise miss.
What it does not establish: that two keys are two people (one hand can hold many keys), or anything about a source
that fed several stores without signing in them (shared upstream remains unmodelled)."""


def keys_of(trust, actor):
    """The keys `trust` binds to `actor` (a `key:<hex>` name is its own key); empty when unknown."""
    if actor.startswith("key:"):
        return {actor[4:]}
    if not isinstance(trust, dict):
        return set()
    ks = trust.get("keys", {}).get(actor, [])
    return set(ks) if isinstance(ks, list) else set()


def groups(voices):
    """[{"names", "stores", "keys", "members"}] of `voices` [(name, store, keys)] joined where they share a key, in a
    stable order; `members` are the indices of the voices joined.
    A voice with no key is a group of its own unless another voice has its very (name, store)."""
    parent = list(range(len(voices)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    seen = {}
    for i, (name, store, keys) in enumerate(voices):
        for k in sorted(keys) or [("unbound", name, store)]:
            if k in seen:
                parent[find(i)] = find(seen[k])
            else:
                seen[k] = i
    out = {}
    for i, (name, store, keys) in enumerate(voices):
        g = out.setdefault(find(i), {"names": set(), "stores": set(), "keys": set(), "members": set()})
        g["members"].add(i)
        g["names"].add(name)
        g["stores"].add(store)
        g["keys"] |= keys
    return sorted(({k: sorted(v) for k, v in g.items()} for g in out.values()), key=lambda g: (g["names"], g["stores"]))


def notes(gs):
    """[sentence] a reader needs where names mislead: one source under several names, one name for several sources."""
    out = [" = ".join(g["names"]) + ": один ключ" for g in gs if len(g["names"]) > 1]
    by_name = {}
    for g in gs:
        for n in g["names"]:
            by_name.setdefault(n, []).append(g)
    out += [f"{n}: {len(v)} різні джерела (" + ", ".join("/".join(g["stores"]) for g in v) + ")"
            for n, v in sorted(by_name.items()) if len(v) > 1]
    out += [", ".join(g["names"]) + " (у " + ", ".join(g["stores"]) + "): без ключа, яким сховище знає це ім'я"
            for g in gs if not g["keys"]]
    return out


def behavioral(recs, basis, *, threshold=0.85, min_shared=1):
    """Which actors miss the same things, from what they judged rather than from their declared names.

    A judgement is an `attest` of verdict `accept` or a `challenge`, on `body.target`, of a counted record (basis in
    SIGNED or PINNED); any other verdict (merged, joined, decline) says something else and is no judgement. An actor's
    latest on a target, by `(at, id)`, stands. Two actors that both accepted what nobody challenged show nothing about
    each other. So a pair is measured on the targets both judged, at least one of them accepted and someone challenged
    (`shared`), and agrees where both accepted (`agree`): they missed it together. With at least `min_shared` of them
    and `rho = agree / shared` at `threshold` or above the two are linked; single-linkage union-find collapses linked
    actors into one cluster. A pair with fewer is counted in `unmeasured_pairs`: not measured, not independent."""
    if not (isinstance(threshold, (int, float)) and not isinstance(threshold, bool) and 0 < threshold <= 1):
        raise ValueError("threshold must be a number in (0, 1]")
    if not (isinstance(min_shared, int) and not isinstance(min_shared, bool) and min_shared >= 1):
        raise ValueError("min_shared must be an integer >= 1")
    latest = {}
    for i, r in recs.items():
        if basis.get(i) not in ("SIGNED", "PINNED"):
            continue
        b = r.get("body") or {}
        target = b.get("target")
        if not isinstance(target, str):
            continue
        if r.get("kind") == "attest" and b.get("verdict") == "accept":
            stance = "accept"
        elif r.get("kind") == "challenge":
            stance = "challenge"
        else:
            continue
        key = (r["actor"], target)
        stamp = (r.get("at", 0), i)
        if key not in latest or stamp > latest[key][0]:
            latest[key] = (stamp, stance)

    by_actor = {}
    target_actors = {}
    for (actor, target), (_, stance) in latest.items():
        by_actor.setdefault(actor, {})[target] = stance
        target_actors.setdefault(target, set()).add(actor)

    actors = sorted(by_actor)
    shared_targets = sum(1 for s in target_actors.values() if len(s) >= 2)
    parent = {a: a for a in actors}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    pairs, unmeasured = [], 0
    challenged = {t for (_, t), (_, stance) in latest.items() if stance == "challenge"}
    threshold_bps = round(threshold * 10000)
    if threshold_bps < 1 or threshold_bps > 10000:
        raise ValueError("threshold_bps must be in [1, 10000]")
    for idx, a in enumerate(actors):
        ta = by_actor[a]
        for b in actors[idx + 1:]:
            tb = by_actor[b]
            common = [t for t in ta.keys() & tb.keys() & challenged if "accept" in (ta[t], tb[t])]
            if len(common) < min_shared:
                unmeasured += 1
                continue
            agree = sum(1 for t in common if ta[t] == tb[t])
            rho_bps = (agree * 10000) // len(common)
            correlated = agree * 10000 >= threshold_bps * len(common)
            if correlated:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[rb] = ra
            pairs.append({"actors": [a, b], "shared": len(common), "agree": agree,
                          "rho_bps": rho_bps, "correlated": correlated})

    grouped = {}
    for a in actors:
        grouped.setdefault(find(a), []).append(a)
    clusters = sorted(({"members": sorted(ms), "size": len(ms)} for ms in grouped.values()),
                      key=lambda c: (-c["size"], c["members"]))
    return {
        "threshold_bps": threshold_bps,
        "min_shared": min_shared,
        "actors": actors,
        "shared_targets": shared_targets,
        "pairs": pairs,
        "clusters": clusters,
        "effective_voices": len(clusters),
        "raw_voices": len(actors),
        "unmeasured_pairs": unmeasured,
        "monoculture_pairs": [p for p in pairs if p["correlated"]],
        "note": ("effective_voices is an upper bound: an unmeasured pair is not an independent one. A challenge counts "
                 "as filed, one later found wrong too; missing together does not establish a shared identity."),
    }
