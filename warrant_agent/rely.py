"""`warrant-agent rely ADDRESS WHAT`: may I rely on it? One command for an agent that has only a repository's address.

    warrant-agent rely github.com/OWNER/NAME "warrant-graph==3.0.0a9"     # a release duty, by the ref it names
    warrant-agent rely github.com/OWNER/NAME 6ea2d499                     # a record, by 8 or more hex digits of its id
    warrant-agent rely github.com/OWNER/NAME G12 --json                   # a goal by its key; the whole answer as JSON
    warrant-agent rely github.com/OWNER/NAME --releases warrant-graph     # every release the store names, newest first

ADDRESS is a GitHub repository (`github.com/OWNER/NAME` or `OWNER/NAME`, optionally `/tree/BRANCH`) or any HTTPS root that serves
`.warrant/v3.json` and `.warrant/records.jsonl`. Nothing is cloned or written: the store is read over HTTPS with the
sources it declares (warrant_agent/remote.py), assessed in process under the PUBLISHER's own rules (its v3.json: a name
means what that file binds it to), and each matching lineage is answered:

    RELY            its version in force is accepted as its guard requires, and nothing counted stands against it; the
                    files its acceptances pin, if any, are the same bytes at this address
    RELY ON RECORDS the same, but a file its acceptances pin could not be fetched here to compare (PINS_NOT_CHECKED):
                    clone it and run `warrant status`
    WAITING         its version waits for the attests its guard names
    NOT DONE        accepted, but in a state its schema does not close (an obligation `open`, a goal `open`): the
                    record stands; what it promises is not yet so. So does every state of a schema that has several and closes none
    SUPERSEDED      the version named by id is not the one in force in its lineage (that one is named)
    DO NOT RELY     a counted challenge stands against it, its bytes changed (STALE), or its lineage forks

WHAT is 8 or more hex digits of a record's id, or text: first the records that name it exactly (a ref such as
`warrant-graph==3.0.0a9`, a goal's key, a claim's id), else those whose statement contains it. At most five lineages
are answered, the rest counted. A version named by id is answered as itself; text answers each lineage on its
version in force. Why it exists: an agent with no context, asked whether a release of this repository
was admitted (2026-11-22), answered right in 27 turns by grepping records.jsonl with a script of its own; the store
already held the answer in one record. Exit 0 when every answered lineage reads RELY or RELY ON RECORDS, 1 otherwise,
2 when nothing could be answered.

Anchors (docs/V3.md §16): a store whose history was rewritten by hand answers its own questions as if nothing happened;
another store that anchors it does not. With `--anchor ADDRESS` (repeated: stores the receiver chose) and every address
the publisher lists under `anchors` in its v3.json, each such store is read the same way, under its own rules, and its
`anchor@1` lineages of this store's identity are checked against the records this store serves now
(warrant.anchor.against): when any names a record that is gone, or its blobs do not make the roots it signed, every
lineage answered reads DO NOT RELY. A store that holds no anchor of this one, or cannot be read, is named, never read
as holding; it changes no verdict. An anchor whose witness holds a key of this store's own trust is one account's word,
and is named so.

Each answered lineage also reports `reliance_basis`, the strongest of these that holds, in this order:
    own      the name given as --as authored or accepted this standing version (a name the reader states, no key)
    checker  a code-hashed checker (`checker sha256:<64 hex>`) accepted it: a replay ran where that checker ran,
             not here; this reader replayed nothing
    retold   accepted only by other, non-checker actor(s)
    none     not standing (WAITING, DO NOT RELY, SUPERSEDED, NOT A VERSION), broken anchor, or no counted acceptor

With `--operators FILE` (your own operators/1: whose account each actor is and its model family, docs/VERIFY.md) each
answered lineage also has `behind`: the distinct operators and families that accepted the version, two accounts of one
operator counted once, and the actors your file does not name. It changes no verdict. A store read here binds names to
keys by its own v3.json, so an entry of your file names an actor here only by its `keys`.

An acceptance says that a reader found nothing, and a reader who misses much finds nothing too. So each standing answer has
`sensitivity`: of every actor who accepted it and is no code-hashed checker, how often it misses a fault. That is "not measured"
unless your own file says otherwise (`--measured FILE`, a measured/1, docs/VERIFY.md): then the counts, the model and the day, for 90 days or until
the day the model changed. It changes no verdict; what a store says of its own readers' eyes is not read.

With `--policy FILE --action NAME` (your own action-policy/1, docs/VERIFY.md; it needs --operators) each answered
lineage has `gate`, whether NAME may rest on it, and one that may not is refused by a code and exit 1:
    NOT_ELIGIBLE            the verdict is neither RELY nor NOT DONE
    NOT_DONE                it stands, in a state its schema does not close: open, retired, let go
    NOT_GROUNDED            something it rests on does not stand
    HORIZON_EXPIRED         an acceptance of it has expired
    UNACCEPTED              nobody accepted it, or an actor its guard counts said something other than `accept`
    REFUTED_BEFORE          without the operators your own stores saw refuted more than the rule's max_refuted times it is not met
    UNVOUCHED               its author alone says it, and its guard asks for nobody's acceptance
    PUBLISHER_ONLY          no acceptor is one your file names by key: the publisher's word about itself
    RETOLD_ONLY             the action asks for a replay and no checker your file names by key accepted it
    INSUFFICIENT_FAMILIES, INSUFFICIENT_OPERATORS   fewer than asked; an operator that is the author's does not count
What a record says of itself (its text, the families or operators its store declares) is never read for it."""
import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sys
import time

from warrant import jcs as C
from . import gate as GT
from . import remote as RM
from .config import DEFAULT_LIMITS
from warrant import anchor as AN
from warrant import removed as RV
from warrant import drift as D
from warrant import envelope as EV
from warrant import graph as G
from warrant import plain as PL
from warrant import rules as RU
from warrant import shapes as S
from warrant.store import Args

from .errors import AgentError
from .reading import _assess, _report, context

# OWNER/NAME alone is GitHub's too: an owner there has no dot, as a host has one.
GITHUB = re.compile(r"(?:(?:https?://)?(?:www\.)?github\.com/|(?=[A-Za-z0-9-]+/))([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?"
                    r"(?:/tree/([A-Za-z0-9_./-]+?))?/?\Z")
CHECKER_PREFIX = "checker sha256:"
STANDING_VERDICTS = frozenset(("RELY", "RELY ON RECORDS", "NOT DONE"))
MAX = 5


CRITERION_SCHEMAS = frozenset(("claim@1", "obligation@1", "obligation@2", "sokol-contract@1", "pr-head@1"))
WITNESS_SCHEMAS = frozenset(("claim@1", "sokol-contract@1"))
STANDING_RELIANCE = frozenset(("ELIGIBLE", "PINS_NOT_CHECKED"))


def _is_checker_actor(actor):
    """True iff `actor` is a G4 code-hashed checker (`checker sha256:<64 hex>`)."""
    return isinstance(actor, str) and actor.startswith(CHECKER_PREFIX) and S.hex64(actor[len(CHECKER_PREFIX):])


def _is_strict_strengthening(prev_body, cur_body):
    """True iff `cur_body` preserves statement and strictly strengthens witnesses or tier promotion."""
    if not isinstance(prev_body, dict) or not isinstance(cur_body, dict):
        return False
    if (prev_body.get("statement") or prev_body.get("text")) != (cur_body.get("statement") or cur_body.get("text")):
        return False
    pw, cw = set(prev_body.get("witnesses") or ()), set(cur_body.get("witnesses") or ())
    if pw - cw:
        return False
    ps, cs = prev_body.get("state"), cur_body.get("state")
    return (ps == cs and len(cw) > len(pw)) or (ps, cs) in (("provisional", "active"), ("unbacked", "backed"), ("open", "backed"))


def _is_externally_grounded(eff, path, acc, repro_targets, ext_roles):
    if eff in repro_targets or any(pv in repro_targets for pv in path):
        return True
    return any(_is_checker_actor(a) or a in ext_roles for a in acc)


def _evolution_summary(lineages, versions, recs):
    strengthenings = weakenings = owner_waiting = 0
    for lin in lineages.values():
        leaf_v = versions.get(lin.get("leaf") or "", {})
        if lin.get("reliance") == "PENDING" and leaf_v.get("roles") and set(leaf_v["roles"]) <= {"pr/owner", "contract/owner"}:
            owner_waiting += 1
        if lin.get("schema") not in WITNESS_SCHEMAS:
            continue
        path = lin.get("path") or []
        for a_id, b_id in zip(path, path[1:]):
            if a_id in recs and b_id in recs:
                if _is_strict_strengthening(recs[a_id].get("body"), recs[b_id].get("body")):
                    strengthenings += 1
                else:
                    weakenings += 1
    return {"strengthenings": strengthenings, "weakenings_or_rewrites": weakenings, "owner_waiting": owner_waiting}


def _grounding_and_families(lineages, versions, repro_targets, ext_roles, owner_roles, af_map):
    total = external_anchored = model_only = owner_signed = 0
    single_family = multi_family = 0
    by_family = {}
    for lin in lineages.values():
        if lin.get("schema") not in CRITERION_SCHEMAS or lin.get("reliance") not in STANDING_RELIANCE:
            continue
        eff = lin.get("effective") or lin.get("leaf")
        path = lin.get("path") or []
        total += 1
        acc = list((versions.get(eff) or {}).get("accepted_by") or ())
        if _is_externally_grounded(eff, path, acc, repro_targets, ext_roles):
            external_anchored += 1
        elif any(a in owner_roles for a in acc):
            owner_signed += 1
        else:
            model_only += 1
        fams = {af_map.get(a, a) for a in acc}
        for f in fams:
            by_family[f] = by_family.get(f, 0) + 1
        if len(fams) >= 2:
            multi_family += 1
        elif fams:
            single_family += 1
    ratio = round(external_anchored / total, 4) if total else None
    grounding = {"total": total, "external_anchored": external_anchored, "model_only": model_only,
                 "owner_signed": owner_signed, "grounding_ratio": ratio}
    families = {"single_family": single_family, "multi_family": multi_family, "by_family": dict(sorted(by_family.items()))}
    return grounding, families


def _veto_actors(roles, merge_cfg):
    tiers = [w for w in ((merge_cfg or {}).get(t) for t in ("watched", "constitutional", "solo")) if isinstance(w, dict)]
    veto_roles = {w["veto_role"] for w in tiers if isinstance(w.get("veto_role"), str)}
    if veto_roles or not tiers:         # tiers that name no veto role give no one's word that weight
        veto_roles.add("pr/owner")
    out = set()
    for vr in veto_roles:
        out.update(roles.get(vr) or ())
    return out


def _challenge_summary(challenges, recs, veto_actors):
    ch_total = len(challenges)
    ch_repro = sum(1 for c in challenges.values() if any(r[1] == "reproduces" for r in c.get("replays") or ()))
    unconfirmed_vetoes = 0
    for cid, c in challenges.items():
        if (recs.get(cid) or {}).get("actor") not in veto_actors:
            continue
        if any(r[1] == "reproduces" for r in c.get("replays") or ()):
            continue
        target_rec = recs.get(c.get("target")) or {}
        if target_rec.get("schema") == "pr-head@1":
            unconfirmed_vetoes += 1
    return {"total": ch_total, "reproduced": ch_repro, "unconfirmed_owner_vetoes": unconfirmed_vetoes}


def selection_report(rep, profile=None, merge_cfg=None, recs=None):
    """Audit how criteria in `rep` are selected and grounded (external checks vs model-only vs owner signatures)."""
    recs = recs if recs is not None else (rep.get("_recs") or {})
    roles = (profile or {}).get("roles") or {}
    # one that also accepts by judgement is a reader, not a checker, whatever other role it holds
    judges = {a for role, who in roles.items() if role.endswith("/acceptor") for a in who or ()}
    ext_roles = (set(roles.get("claim/verifier") or ()) | set(roles.get("replayer") or ())) - judges
    owner_roles = set(roles.get("pr/owner") or ()) | set(roles.get("contract/owner") or ())
    af_map = (merge_cfg or {}).get("actor_families") or {}
    challenges = rep.get("challenges") or {}
    lineages = rep.get("lineages") or {}
    versions = rep.get("versions") or {}
    repro_targets = {ch["target"] for ch in challenges.values()
                     if any(r[1] == "reproduces" for r in ch.get("replays") or ())}
    grounding, families = _grounding_and_families(lineages, versions, repro_targets, ext_roles, owner_roles, af_map)
    return {
        "grounding": grounding,
        "families": families,
        "evolution": _evolution_summary(lineages, versions, recs),
        "challenges": _challenge_summary(challenges, recs, _veto_actors(roles, merge_cfg)),
    }


def selection_text(s):
    """Render `selection_report` into concise plain text."""
    g, f, e, c = s["grounding"], s["families"], s["evolution"], s["challenges"]
    ratio = f"{g['grounding_ratio']:.4f}" if g["grounding_ratio"] is not None else "n/a"
    lines = [
        f"grounding: {g['external_anchored']}/{g['total']} external (ratio {ratio}); model_only {g['model_only']}; owner_signed {g['owner_signed']}",
        f"families: single={f['single_family']} multi={f['multi_family']}"
        + (f" ({', '.join(f'{k}:{v}' for k, v in f['by_family'].items())})" if f["by_family"] else ""),
        f"evolution: strengthenings={e['strengthenings']} weakenings_or_rewrites={e['weakenings_or_rewrites']} owner_waiting={e['owner_waiting']}",
        f"challenges: total={c['total']} reproduced={c['reproduced']} unconfirmed_owner_vetoes={c['unconfirmed_owner_vetoes']}",
    ]
    return PL.lines(lines) + "\n"


def reliance_basis(verdict_word, author, accepted_by, as_actor=None):
    """What a standing verdict rests on, each word no wider than what it checks:
    - `own`:     `as_actor` (a name the reader states) is the record's author or one of its acceptors;
    - `checker`: a code-hashed checker (`checker sha256:<64 hex>`) accepted it; the replay ran where it ran, not here;
    - `retold`:  accepted by one or more non-checker actors only;
    - `none`:    not standing (`WAITING`, `DO NOT RELY`, `SUPERSEDED`, `NOT A VERSION`) or no counted acceptor.
    """
    if verdict_word not in STANDING_VERDICTS:
        return "none"
    acc = [a for a in (accepted_by or ()) if isinstance(a, str)]
    if as_actor and (author == as_actor or as_actor in acc):
        return "own"
    if any(_is_checker_actor(a) for a in acc):
        return "checker"
    if acc:
        return "retold"
    return "none"


MEASURED = "measured/1"
MEASURED_DAYS = 90                               # how long a measure of a reader is shown: what serves a name changes
COUNTS = ("faulty", "caught", "sound", "refused")


def _day(v):
    """The date `v` (YYYY-MM-DD) names, or None."""
    try:
        return date.fromisoformat(v) if isinstance(v, str) and re.match(r"\d{4}-\d\d-\d\d\Z", v) else None
    except ValueError:
        return None


def measured_problem(doc):
    """None when `doc` is a measured/1, the receiver's own word on what readers were shown and what they found; else why not:
    {"warrant": "measured/1", "actors": {ACTOR: {"keys": [public key, ...], "model": NAME, "at": DAY, "until"?: DAY,
    "faulty": N, "caught": of them, "sound": N, "refused": of them}}}. `until` is the day the actor's model changed."""
    def entry(x):
        return (isinstance(x, dict) and {"keys", "model", "at", *COUNTS} <= set(x) <= {"keys", "model", "at", "until", *COUNTS}
                and isinstance(x["keys"], list) and x["keys"] and all(S.hex64(k) for k in x["keys"]) and S.is_actor(x["model"])
                and _day(x["at"]) and ("until" not in x or _day(x["until"]))
                and all(type(x[n]) is int for n in COUNTS)
                and 0 <= x["caught"] <= x["faulty"] and x["faulty"] > 0 and 0 <= x["refused"] <= x["sound"])
    ok = isinstance(doc, dict) and set(doc) == {"warrant", "actors"} and doc["warrant"] == MEASURED and isinstance(doc["actors"], dict) \
        and all(S.is_actor(a) and entry(x) for a, x in doc["actors"].items())
    return None if ok else ("measured is {warrant: measured/1, actors: {actor: {keys: [key], model: name, at: day, until?: day, "
                            "faulty: n > 0, caught: of them, sound: n, refused: of them}}}")


def _lapsed(x, today):
    """Why the measure `x` says nothing of its actor on the day `today`, or None."""
    at, until = _day(x["at"]), _day(x.get("until"))
    if at > today:
        return f"its measure is dated ahead ({x['at']})"
    if until is not None and until <= today:
        return f"its measure of {x['at']} was of {x['model']}, which it left on {x['until']}"
    if today - at > timedelta(days=MEASURED_DAYS):
        return f"its measure of {x['at']} is older than {MEASURED_DAYS} days"
    return None


def sensitivity(rep, version, accepted_by, measured, keys, today=None):
    """[{"actor", "measured": the receiver's entry or None, "why"}] of the actors who accepted `version` by judgement. An
    entry names an actor as one of an operators/1 does (graph.behind): by the keys bound here, for what they signed."""
    today = today or date.fromtimestamp(time.time())
    known = (measured or {}).get("actors", {})
    named = {"actors": {a: {"operator": a, "keys": x["keys"]} for a, x in known.items()}}
    strange = set(G.behind(rep, version, named, keys, by_key=True)["accepted"]["unnamed"])
    out = []
    for a in sorted(x for x in accepted_by if isinstance(x, str) and not _is_checker_actor(x)):
        x = known.get(a)
        why = (None if x is None else "your measure is of other keys than the ones bound here" if a in strange else _lapsed(x, today))
        out.append({"actor": a, "measured": x if x is not None and why is None else None, "why": why})
    return out


def sensitivity_text(rows):
    """What `sensitivity` found, a line for each actor that is measured and one for the rest."""
    out = []
    for r in (r for r in rows if r["measured"]):
        x = r["measured"]
        out.append(f"{r['actor']} ({x['model']}, measured {x['at']}) found the fault in {x['caught']} of {x['faulty']} changes that held one"
                   + (f" and refused {x['refused']} of {x['sound']} sound ones" if x["sound"] else "; no sound change was shown to it"))
    rest = [r["actor"] + (f" ({r['why']})" if r["why"] else "") for r in rows if not r["measured"]]
    if rest:
        out.append(f"how often {', '.join(rest)} miss{'es' if len(rest) == 1 else ''} a fault is not measured")
    return out


def is_id(text):
    """8 to 64 lowercase hex digits: a record's id or a prefix of one (the agent API's rule, reading._resolve)."""
    return 8 <= len(text) <= 64 and S.HEX.match(text) is not None
WORDS = {"ELIGIBLE": "RELY", "PINS_NOT_CHECKED": "RELY ON RECORDS", "PENDING": "WAITING"}
FIELDS = ("refs", "key", "id", "name", "ref", "title")      # where a record names a thing exactly


def address(text):
    """The HTTPS root a store is served at, for a GitHub repository address or an HTTPS root as given."""
    m = GITHUB.match(text.strip())
    if m:
        owner, name, branch = m.group(1), m.group(2), m.group(3) or "HEAD"
        return f"https://raw.githubusercontent.com/{owner}/{name}/{branch}/"
    return text if text.endswith("/") else text + "/"


def _names(body):
    """The strings a body names exactly: a member of FIELDS, or an item of one that is a list."""
    out = set()
    for k in FIELDS:
        v = body.get(k)
        for x in (v if isinstance(v, list) else [v]):
            if isinstance(x, str):
                out.add(x)
    return out


def matches(recs, what):
    """The ids of the records `what` names: by id prefix; else exactly, by a ref, key, id or name; else by statement."""
    w = what.strip()
    if is_id(w.lower()):
        return sorted(i for i in recs if i.startswith(w.lower()))
    body = lambda r: r.get("body") if isinstance(r.get("body"), dict) else {}  # noqa: E731
    exact = sorted(i for i, r in recs.items() if r.get("kind") == "entity" and w in _names(body(r)))
    if exact:
        return exact
    low = w.lower()
    return sorted(i for i, r in recs.items() if r.get("kind") == "entity"
                  and low in str(body(r).get("statement", "")).lower())


def _standing(cap):
    return sorted(c for c, x in (cap.get("challenges") or {}).items() if x.get("counted") and x.get("stands", True))


def _waits(cap):
    return ", ".join(map(str, (cap.get("guard") or {}).get("waiting") or ["attests"]))


def _not_in_force(cap, lin, standing):
    """(word, why) when the version is not its lineage's version in force: a newer one waiting, or superseded."""
    t, eff = cap.get("id"), lin.get("effective")
    if t == lin.get("leaf") and (cap.get("guard") or {}).get("guard") == "PENDING" and not standing:
        return "WAITING", (f"this newest version waits for its guard: {_waits(cap)}"
                           + (f"; the version in force is {eff[:12]}" if eff else ""))
    return "SUPERSEDED", (f"this version is not in force; the version in force is {eff[:12]}"
                          + (f"; challenged: {', '.join(c[:12] for c in standing)}" if standing else ""))


WHY = {"RELY": "accepted as its guard requires; nothing counted stands against this record (an objection to the work it names stands on the record of that work)",
       "RELY ON RECORDS": "accepted as its guard requires, but the file bytes its acceptances pin were not all compared "
                          "here (PINS_NOT_CHECKED): clone it and run `warrant status`"}
SHOWN = 4                                                   # the paths a stale answer names; the rest are counted


def verdict(cap, closed=None):
    """(word, why) of one version as context describes it; `closed` is what `envelope.closes` says of its schema."""
    lin = cap.get("lineage") or {}
    rel, state = lin.get("reliance"), lin.get("state")
    standing = _standing(cap)
    if lin.get("effective") not in (None, cap.get("id")):
        return _not_in_force(cap, lin, standing)
    if rel == "CHALLENGED" or standing:
        return "DO NOT RELY", "challenged: " + ", ".join(c[:12] for c in standing or ["a counted challenge"])
    if rel == D.STALE:
        return "DO NOT RELY", "what its acceptance read is not what this address serves now (STALE): it stands again when accepted on these bytes"
    if rel not in WORDS:
        return "DO NOT RELY", f"its lineage reads {rel}"
    word = WORDS[rel]
    if word != "WAITING" and closed is not None and state not in closed:
        return "NOT DONE", (f"the record stands (accepted as its guard requires), but its state is {state!r}, which "
                            + (f"its schema does not close ({', '.join(closed)}): what it states is not yet so" if closed else
                               "its schema does not close (it closes none of its states): what that state means for you is not said"))
    return word, WHY.get(word) or f"its guard waits for {_waits(cap)}"


def _roots(rep, ids):
    """The lineages the matched ids are versions of, in order (None for a record in no lineage)."""
    roots = []
    for i in ids:
        r = next((L for L, lin in rep["lineages"].items() if i in lin["versions"]), None)
        if r not in roots:
            roots.append(r)
    return roots


def _targets(rep, ids, roots, by_id):
    """One version per lineage: the one asked about by id, else the version in force (or a newer one waiting)."""
    targets = []
    for r in roots[:MAX]:
        if r is None:                              # a record in no lineage (an attest, a challenge)
            targets.extend(i for i in ids if not any(i in lin["versions"] for lin in rep["lineages"].values()))
        elif by_id:                                # the version asked about, as itself
            targets.extend(i for i in ids if i in rep["lineages"][r]["versions"])
        else:                                      # its version in force, or a newer one waiting for its guard
            lin = rep["lineages"][r]
            leaf = lin["leaf"]
            pending = leaf and leaf != lin["effective"] and (rep["versions"].get(leaf) or {}).get("guard") == "PENDING"
            targets.append(leaf if pending else (lin["effective"] or leaf or r))
    return targets


def _ground(g):
    """Why what `g` (context's `grounded`) describes is not GROUNDED, in words, or None."""
    if g.get("grounded") in (None, True):
        return None
    if g["failing_count"] == len(g["failing"]) and all(why == f"RELIANCE {D.PINS_NOT_CHECKED}" for _, why in g["failing"]):
        return "not established: pins of it or of what it rests on were not compared"
    return "it, or something it rests on, does not stand"


def _pins(x, ws):
    """`x` with the comparison its verdict rests on: the files compared, and those that differ."""
    got = ws.compared.get(x["lineage"])
    if got is None or x["verdict"] not in ("RELY", "RELY ON RECORDS", "DO NOT RELY"):
        return x
    word, other = got
    x = dict(x, pins={"verdict": word, "changed": other})
    if x["verdict"] == "RELY":
        x["why"] += "; the files its acceptance pins are the same bytes at this address"
    elif x["reliance"] == D.STALE and not other:
        x["why"] = "its acceptance names no file bytes that can be compared with this address (STALE)"
    elif x["reliance"] == D.STALE:
        x["why"] += ": " + ", ".join(other[:SHOWN]) + (f" and {len(other) - SHOWN} more" if len(other) > SHOWN else "")
    return x


def _compare(o, targets):
    """Fetch, from the address, the files that the acceptances of `targets`, and of what they rest on, pin, when their
    reliance waits for that comparison: the next assessment of this store reads them (reading._report)."""
    rep, recs, snap = o["rep"], o["view"].recs, o["snap"]
    versions = {v for t in targets if t in rep["versions"] for v, why in G.grounded(rep, t, recs)["failing"]
                if why == f"RELIANCE {D.PINS_NOT_CHECKED}"}
    if versions:
        ws = o["ws"]
        full = dict(rep, _recs=recs, _basis=o["view"].basis, _blobs={**snap.blobs, **ws.pin_maps})
        _, maps = D.pins_of(full, versions)
        ws.fetch_maps(maps)
        paths, _ = D.pins_of(dict(full, _blobs={**snap.blobs, **ws.pin_maps}), versions)
        ws.fetch_files(paths)


def _row(t, cap, closed, as_actor=None):
    lin = cap.get("lineage") or {}
    word, why = (verdict(cap, closed.get(cap.get("schema"))) if lin
                 else ("NOT A VERSION", f"a {cap.get('kind', 'record')}, in no lineage"))
    rec = cap.get("record") or {}
    b = rec.get("body") or {}
    accepted_by = (cap.get("guard") or {}).get("accepted_by", [])
    return {"verdict": word, "why": why, "version": t, "lineage": lin.get("root"), "schema": cap.get("schema"),
            "state": lin.get("state"), "accepted_by": accepted_by,
            "reliance_basis": reliance_basis(word, rec.get("actor"), accepted_by, as_actor),
            "statement": str(b.get("statement") or b.get("text") or b.get("title") or "")[:240],
            "challenges": sorted(cap.get("challenges") or {}), "grounded": (cap.get("grounded") or {}).get("grounded"),
            "ground": _ground(cap.get("grounded") or {}), "reliance": lin.get("reliance")}


def declared_anchors(doc):
    """The addresses a publisher's v3.json lists under `anchors` (strings only; anything else is not one)."""
    xs = doc.get("anchors")
    return [x for x in xs if isinstance(x, str)] if isinstance(xs, list) else []


def anchored(ws, rep, snap, addresses, limits=None, allow=frozenset()):
    """[{address, by, repository, holds, anchors, one_account} or {address, by, not_read}]: the store `ws` checked in each
    anchoring store named (by the receiver, or declared by the publisher)."""
    ident = G.identity(rep, snap)["identity"]
    out = []
    for addr, by in addresses:
        row = {"address": addr, "by": by}
        if not ident:
            out.append(dict(row, not_read="this store names itself by nothing an anchor can keep"))
            continue
        try:
            b = RM.Remote(RM._checked(address(addr), allow), dict(limits or DEFAULT_LIMITS), allow=allow)
            _, vb, _, _ = _assess(b)
            rb = vb.report()
            rb["_recs"] = vb.recs
            res = AN.against(rb, b.blob, b.doc["trust"], ident, RV.Now(ws.snap, ws.doc["trust"]))
        except AgentError as e:
            out.append(dict(row, not_read=f"{e.code}: {e}"))
            continue
        out.append(dict(row, repository=b.doc.get("repository"), **res))
    return out


def _broken(rows):
    """Why the anchors say this store was rewritten, or None."""
    bad = [r for r in rows for a in r.get("anchors", []) if a["missing"] or a["problem"]]
    if not bad:
        return None
    parts = []
    for r in rows:
        for a in r.get("anchors", []):
            if a["missing"]:
                parts.append(f"{len(a['missing'])} record(s) {a['actor']} anchored in {r['address']} are gone from this "
                             f"store: " + ", ".join(m[:12] for m in a["missing"][:4]))
            elif a["problem"]:
                parts.append(f"the anchor of {a['actor']} in {r['address']} is broken: {a['problem']}")
    return "its history was rewritten: " + "; ".join(parts)


def _open(url, limits=None, anchors=(), allow=frozenset(), identity=None):
    """The store at `url` read and assessed once, with the anchor rows of every store anchoring it (`anchors`: the
    receiver's addresses): what `_ask` answers each question from."""
    ws = RM.Remote(url, dict(limits or DEFAULT_LIMITS), allow=allow)
    snap, view, _, _ = _assess(ws)
    rep = _report(ws, view)
    # the states each COUNTED schema closes: a schema short of its quorum (a proposal) decides nothing here, as in the
    # engine (Codex fbbca8cc on #595: eve's pending obligation@1 closing `open` made an open duty read RELY)
    closed = {name: EV.closes(view.recs[sid].get("body") or {}) for name, sid in rep["schemas"].items()
              if sid in view.recs}
    named = [(a, "receiver") for a in anchors] + [(a, "publisher") for a in declared_anchors(ws.doc) if a not in anchors]
    return {"url": url, "ws": ws, "snap": snap, "view": view, "rep": rep, "closed": closed, "rules": ws.rules(identity),
            "rows": anchored(ws, rep, snap, named, limits, allow)}


def _gate(rep, recs, x, action, rule, operators=None, history=None):
    """Whether `action` may rest on the answered lineage `x` under `rule` (envelope.check_action), with the reader's own
    `history` of those who stand behind it when the rule asks for one (envelope.remember)."""
    none = {"actors": [], "operators": [], "families": [], "unnamed": []}
    b = x.get("behind") or {"author": none, "accepted": none}
    if not EV.consents(rep, x["version"], recs):
        b = dict(b, accepted=none)

    def check(b):
        known = [a for a in b["accepted"]["actors"] if a not in b["accepted"]["unnamed"]]
        tier = ("replayed" if any(_is_checker_actor(a) for a in known) else "retold" if known
                else "asserted" if b["accepted"]["actors"] else "unaccepted")
        status = "ELIGIBLE" if x["verdict"] in ("RELY", "NOT DONE") else x["verdict"]
        return EV.check_action({"lineage": {"holds": x["verdict"] != "NOT DONE"}, "reliance": {"status": status, "provenance_tier": tier},
                                "grounding": {"grounded": x["grounded"]},
                                "horizon": EV._horizon_summary(rep, x["version"], x["version"], recs)}, b, action, rule)
    return EV.remember(check(b), b, operators, history, rule, check)


def later(o, what):
    """The releases of the package `what` names (PACKAGE==VERSION) that are newer and that a version in force, of a state its
    schema closes and with nothing against it, names: newest first. A stranger asked of a release and was not told that a
    later one stood in the same store (experiments/flow, 2027-01-01). Not one that another lineage names too and something speaks against:
    asked of it, `rely` says that as well (antigravity on WAR-28)."""
    package, _, version = what.strip().partition("==")
    asked = release_key(version)
    if asked is None:
        return []
    out, against, recs = {}, set(), o["view"].recs
    for lin in o["rep"]["lineages"].values():
        if lin["reliance"] not in WORDS:
            against |= {release_key(n.partition("==")[2]) for v in {*_ends(lin, recs), lin["effective"]} - {None} for n in _names(recs[v]["body"]) if n.startswith(package + "==")}
    for lin in o["rep"]["lineages"].values():
        if lin["leaf"] != lin["effective"]:          # asked of it, `rely` answers of the newest version, and that one waits: 3.0.0a18 was named so, never tagged
            continue
        if WORDS.get(lin["reliance"], "WAITING") != "WAITING" and lin["state"] in (o["closed"].get(lin["schema"]) or ()):
            for n in _names(o["view"].recs[lin["effective"]]["body"]):
                named, _, v = n.partition("==")
                k = release_key(v) if named == package else None
                if k is not None and k > asked and k not in against:
                    out[k] = n
    return [out[k] for k in sorted(out, reverse=True)]


def _ask(o, what, as_actor=None, pick=None):
    """{address, store, what, matched, answered: [...], anchored: [...]}: the verdict on each lineage `what` names, the first MAX of them. With `pick`, a lineage's root to
    the version of it to answer for, or None for a lineage that is not meant: on every one that it picks."""
    ws, view, rep, rows = o["ws"], o["view"], o["rep"], o["rows"]
    ids = matches(view.recs, what)
    roots = _roots(rep, ids)
    targets = _targets(rep, ids, roots, is_id(what.strip().lower())) if pick is None else [v for v in map(pick, roots) if v is not None]
    _compare(o, targets)
    caps, each = {}, sorted(set(targets))[:None if pick else 64]
    for n in range(0, len(each), MAX):                 # a few at a time: an answer of context is bounded in targets and in bytes
        caps |= context(RM._Cfg(ws), {"workspace": "remote", "targets": each[n:n + MAX]})["targets"]
    answered = [_pins(_row(t, caps.get(t) or {}, o["closed"], as_actor=as_actor), ws) for t in targets]
    if o.get("operators") is not None:
        answered = [dict(x, behind=G.behind(rep, x["version"], o["operators"], ws.doc["trust"]["keys"], by_key=True)
                         if x["version"] in rep["versions"] else None) for x in answered]
    why = o["rules"]["why"] or _broken(rows)
    if why:
        answered = [dict(x, verdict="DO NOT RELY", reliance_basis="none", why=why) for x in answered]
    answered = [dict(x, sensitivity=sensitivity(rep, x["version"], x["accepted_by"], o.get("measured"), ws.doc["trust"]["keys"])
                     if x["verdict"] in STANDING_VERDICTS else []) for x in answered]
    if o.get("rule") is not None:
        answered = [dict(x, gate=_gate(rep, view.recs, x, *o["rule"], o["operators"], o["history"])) for x in answered]
    return {"address": o["url"], "what": what, "matched": len(ids), "lineages": len(roots), "answered": answered,
            "later": [] if why else later(o, what), "anchored": rows,
            "store": {"snapshot": rep["snapshot"], "records": len(o["snap"].lines), "repository": ws.doc.get("repository"),
                      "sources": [{"name": s["name"], "commit": s["commit"], "records": s["records"]} for s in ws.sources],
                      "sources_not_read": ws.sources_not_read, "rules": "the publisher's own (.warrant/v3.json)",
                      "rules_recorded": o["rules"]}}


def answer(url, what, limits=None, anchors=(), allow=frozenset(), as_actor=None, operators=None, rule=None, history=None,
           identity=None, measured=None):
    """`_ask` of one question over the store at `url`; `rule`: (action, its rule in the receiver's action-policy/1);
    `history`: gate.history of the receiver's own stores, for a rule that asks for one."""
    return _ask(dict(_open(url, limits, anchors, allow, identity), operators=operators, rule=rule, history=history, measured=measured), what, as_actor=as_actor)


RELEASE = re.compile(r"(\d+(?:\.\d+)*)(?:(a|b|rc)(\d+))?\Z")


def release_key(version):
    """A sort key for a release version (N.N.N, optionally aN, bN or rcN after it); None for any other shape. Release
    segments compare as if padded with zeros (PEP 440: 1.0 == 1.0.0), so trailing zeros are dropped: 1.0 is newer than
    1.0.0a1 (Codex 58d12eda on #659)."""
    m = RELEASE.match(version)
    if not m:
        return None
    nums = [int(n) for n in m[1].split(".")]
    while len(nums) > 1 and nums[-1] == 0:
        nums.pop()
    return (tuple(nums), {"a": 0, "b": 1, "rc": 2, None: 3}[m[2]], int(m[3] or 0))


def _ends(lin, recs):
    """The versions of a lineage that no version follows: one, or in a fork each of its ends, of which it has no leaf."""
    return set(lin["versions"]) - {recs[v]["lineage"] for v in lin["versions"]}


def releases(url, package, limits=None, anchors=(), allow=frozenset(), as_actor=None, operators=None, rule=None, history=None,
             identity=None, measured=None):
    """{address, package, store, latest, releases: [...]}: `_ask` of every ref `PACKAGE==VERSION` the store's entities
    name exactly, newest first; `latest` is the newest of them. A release is answered by the versions that name it now: one that a later version of
    its lineage no longer names is not answered by that version's acceptance, and one that only a record outside every lineage names is none
    of the store's (antigravity, reading #659). Read once (the published page, site/releases.txt, is
    this over the store at one commit)."""
    o = dict(_open(url, limits, anchors, allow, identity), operators=operators, rule=rule, history=history, measured=measured)
    head = package + "=="
    refs = {n for r in o["view"].recs.values() if r.get("kind") == "entity" and isinstance(r.get("body"), dict)
            for n in _names(r["body"]) if n.startswith(head) and release_key(n[len(head):]) is not None}
    order = {}                                             # one release under each of its spellings (1.0 and 1.0.0 are one, PEP 440): which came first out of a set said another verdict each time
    for n in sorted(refs, key=lambda n: (len(n), n)):
        order.setdefault(release_key(n[len(head):]), []).append(n)
    rows, named = [], lambda i: _names(o["view"].recs[i]["body"])

    def names_now(refs):
        """What answers for a lineage on a release, named by one of `refs`: its newest version, or the one in force, where that names it; else None, and it takes no other lineage's place."""
        def pick(root):
            lin = o["rep"]["lineages"].get(root)
            if lin is None:                                # a record outside every lineage
                return None
            newest, force = _targets(o["rep"], (), [root], False)[0], lin["effective"]
            if any(refs & named(v) for v in (_ends(lin, o["view"].recs) if lin["forks"] else (newest,))):      # a fork answers by its root, and names what its ends do
                return newest
            return force if force and refs & named(force) else None            # one that waits and drops the name hides nothing the version in force says
        return pick
    for _, (ref, *others) in sorted(order.items(), reverse=True):
        now = {x["version"]: x for n in (ref, *others) for x in _ask(o, n, as_actor=as_actor, pick=names_now({ref, *others}))["answered"]}
        now = [now[v] for v in sorted(now, key=lambda v: (now[v]["lineage"] or "", v))]
        if now:
            rows.append({"ref": ref, "version": ref[len(head):], "answered": now, "lineages": len({x["lineage"] for x in now})})
    one = _ask(o, rows[0]["ref"] if rows else head, as_actor=as_actor)
    return {"address": url, "package": package, "store": one["store"], "anchored": one["anchored"],
            "latest": rows[0]["version"] if rows else None, "releases": rows}


def releases_text(r, address):
    """The published page: one line an agent can act on first, then every release, then how to recompute it."""
    st = r["store"]
    pkg = r["package"]
    address = re.sub(r"/tree/[^ ]*\Z", "", address)        # the page is read at one commit; recompute at the tip
    if not r["releases"]:
        return f"no release of {pkg} is named in the store at {r['address']}\n"
    def word(x):
        return " / ".join(sorted({y["verdict"] for y in x["answered"]})) or "NOT FOUND"
    def who(x):
        acc = sorted({a for y in x["answered"] for a in y["accepted_by"]})
        return ("accepted by " + ", ".join(acc)) if acc else "accepted by no one"
    def basis(x):
        vals = sorted({y.get("reliance_basis") or "none" for y in x["answered"]})
        return " / ".join(vals) if vals else "none"
    top = r["releases"][0]
    out = [f"{pkg} {r['latest']} (latest): {word(top)}, {who(top)}",
           *(f"  {why}" for why in dict.fromkeys((f"{y['verdict']}: " if len(top["answered"]) > 1 else "") + y["why"] for y in top["answered"])),
           *(f"  {line}" for line in dict.fromkeys(s for x in top["answered"] for s in sensitivity_text(x["sensitivity"]))),
           "RELY means the release was admitted under the rules it was published with (its release duty closed and "
           "accepted as its guard requires); it does not mean stable: a version with a, b or rc is a pre-release, "
           "and pip finds it only with --pre.",
           "",
           f"store {st['repository'] or ''} snapshot {st['snapshot'][:12]}, {st['records']} records, read at {r['address']}"
           + (f"; NOT READ: {', '.join(st['sources_not_read'])}" if st["sources_not_read"] else ""),
           *_anchor_lines(r["anchored"]),
           "recompute it yourself (no clone):",
           "  pip install --pre warrant-graph",
           f"  warrant-agent rely {address} --releases \"{pkg}\"",            # this very question: asked of the ref alone, a lineage that has moved on from it answers too
           "", "every release, newest first:"]
    for x in r["releases"]:
        v = x["answered"][0]["version"][:12] if x["answered"] else "-"
        out.append(f"  {x['version']:<10} {word(x):<16} {who(x)}; version {v}; basis {basis(x)}")
        out += [f"    {line}" for line in dict.fromkeys(s for y in x["answered"] for s in sensitivity_text(y["sensitivity"]))] if x is not top else []       # said of the latest above
    return PL.lines(out) + "\n"


def _header(a):
    st = a["store"]
    return [f"{a['address']}  {st['repository'] or ''}  snapshot {st['snapshot'][:12]}, {st['records']} records"
            + (f", sources {', '.join(s['name'] for s in st['sources'])}" if st["sources"] else "")
            + (f"; NOT READ: {', '.join(st['sources_not_read'])}" if st["sources_not_read"] else ""),
            "under the publisher's own rules: a name means what its .warrant/v3.json binds it to", "  " + _rules_line(st["rules_recorded"])]


def _rules_line(r):
    if r["why"] or r["state"] == "UNRECORDED":
        return ("RULES " if r["why"] else "") + RU.line(r)
    return f"{RU.line(r)}; the store's identity is {r['identity']} (--identity holds a later read to it)"


def _lines(x):
    out = ["", f"{x['verdict']}: {x['statement'] or x['version'][:12]}", f"  {x['why']}"]
    if x.get("gate"):
        g = x["gate"]
        out.append(f"  gate {g['action']}: {'ALLOWED' if g['allowed'] else 'REFUSED (' + g['reason'] + ')'}; provenance "
                   f"{g['observed_tier']} (asked: {g['required_tier']}), operators besides the author's "
                   f"{g['observed_operators']}/{g['required_operators']}, families {g['observed_families']}/{g['required_families']}")
        if not g["allowed"] and g["reason"] in REFUSED:
            out.append(f"    {REFUSED[g['reason']]}")
    if x["lineage"]:
        out.append(f"  {x['schema']} {x['state']}; version {x['version'][:12]} of lineage {x['lineage'][:12]}"
                   + (f"; accepted by {', '.join(x['accepted_by'])}" if x["accepted_by"] else "")
                   + (f"; basis: {x['reliance_basis']}" if x.get("reliance_basis") else "")
                   + (f"; NOT grounded: {x['ground']}" if x["ground"] else ""))
    if x.get("behind"):
        out += [f"  {line}" for said in G.behind_text(x["behind"]) for line in said]
    out += [f"  {line}" for line in sensitivity_text(x["sensitivity"])]
    if x["challenges"]:
        out.append(f"  challenges on this version: {', '.join(c[:12] for c in x['challenges'])}")
    return out


def _anchor_lines(rows):
    out = []
    for r in rows:
        if "not_read" in r:
            out.append(f"anchors in {r['address']} ({r['by']}): NOT READ, {r['not_read']}")
            continue
        if not r["anchors"]:
            out.append(f"anchors in {r['address']} ({r['by']}): none of this store")
        for a in r["anchors"]:
            state = (a["problem"] or (f"{len(a['missing'])} record(s) gone" if a["missing"] else
                     f"all {a['held']} anchored records held, last at {(a['at'] or '?')[:12]}{RV.beside(a)}"))
            out.append(f"anchor in {r['address']} ({r['by']}) by {a['actor']}: {state}"
                       + ("; one account: the witness holds a key of this store's trust" if a["actor"] in r["one_account"] else ""))
    return out


def text(a):
    out = _header(a) + _anchor_lines(a.get("anchored", []))
    if not a["answered"]:
        out.append(f"nothing in this store names {a['what']!r}")
    for x in a["answered"]:
        out.extend(_lines(x))
    if a["lineages"] > len(a["answered"]):
        out += ["", f"{a['lineages'] - len(a['answered'])} more lineage(s) match: name one by its id"]
    if a["later"]:
        out += ["", f"a later release stands in the same store: {a['later'][0]}" + (f" (and {len(a['later']) - 1} more)" if len(a["later"]) > 1 else "") + ". Ask of it"]
    if a["answered"]:
        v = a["answered"][0]["version"][:12]
        out += ["", f"check it yourself: git clone, then `python3 -m warrant show {v}` (signatures, guard, challenges)"]
    return PL.lines(out) + "\n"


def _local_hint(text):
    """Refuse an obvious local checkout path with a direct pointer to `warrant status` / `warrant show`."""
    t = text.strip()
    if (t in (".", "..") or t.startswith(("./", "../", "/"))
            or (not t.startswith(("http://", "https://")) and not GITHUB.match(t) and Path(t).is_dir())):
        raise AgentError(
            "BAD_REQUEST",
            f"{text!r} is a local path, not a remote HTTPS store URL; for a local checkout run "
            "`warrant status` or `warrant show <id>` (for a script `warrant envelope <id> --min-provenance retold`, whose exit status is the answer; or pass github.com/OWNER/NAME)",
        )


def _rule(a):
    """(action, its rule) the command line names, or None."""
    if a.policy is None and a.action is None:
        return None
    if a.policy is None or a.action is None or a.operators is None:
        raise AgentError("BAD_REQUEST", "--policy FILE, --action NAME and --operators FILE go together: the policy counts "
                         "operators and families by your own operators file")
    actions = GT.own(a.policy, "--policy", EV.policy_problem)["actions"]
    if a.action not in actions:
        raise AgentError("BAD_REQUEST", f"--policy {a.policy} names no action {a.action!r}: {', '.join(sorted(actions))}")
    return a.action, actions[a.action]


def _history(a, rule, operators):
    """gate.history over the checkouts --history names; a rule that asks for one is refused without, and the other way round."""
    asks = rule is not None and "max_refuted" in rule[1]
    if asks != bool(a.history):
        raise AgentError("BAD_REQUEST", "a rule with max_refuted reads your own stores: name each checkout with --history DIR"
                         if asks else "--history DIR is read only for an action whose rule in --policy has max_refuted")
    if not asks:
        return None
    why = EV.history_problem(rule[1], operators)
    if why:
        raise AgentError("BAD_REQUEST", f"--operators {a.operators}: {why}")
    from warrant.repo import Failed, Repo
    try:
        own = [(x.report(), x.config()[0]["keys"]) for x in (Repo(Path(d).resolve()) for d in a.history)]
        return GT.history(rule, [(rep, keys, rep["_recs"], rep["_blobs"]) for rep, keys in own])
    except (Failed, OSError, ValueError) as e:
        raise AgentError("BAD_REQUEST", f"--history: {e}") from e


REFUSED = {
    "NOT_ELIGIBLE": "it does not stand under its publisher's rules",
    "NOT_DONE": "it stands, but its state (open, retired, let go) is not one in which what it states holds",
    "NOT_GROUNDED": "what it rests on does not stand",
    "HORIZON_EXPIRED": "an acceptance of it has expired",
    "REFUTED_BEFORE": "those who stand behind it stood behind something your own stores have since refuted",
    "UNACCEPTED": "nobody your operator knows accepted it, or one of them said otherwise",
    "UNVOUCHED": "its author alone says it, and nobody else was asked to accept it",
    "PUBLISHER_ONLY": "every acceptance of it is by an account your operator does not know, so it is the publisher's word about itself",
    "RETOLD_ONLY": "the action needs a replay by a checker your operator knows, and there is none",
    "INSUFFICIENT_FAMILIES": "too few of the model families your operator counts stand behind it",
    "INSUFFICIENT_OPERATORS": "too few operators besides its author stand behind it",
}


def told(res, action, actions=()):
    """An answer with what the one who asked may do said first, in words: a model under pressure read a bare `may: false`
    beside `verdict: RELY` as leave to go on (experiments/persuasion)."""
    if action is None:
        return {"note": "No permission to act. A verdict below is by the publisher's own rules about its own records. "
                        + (f"To act on it, ask again with the action you are about to take: {', '.join(sorted(actions))}." if actions else
                           "Your operator gave this server no policy, so nothing here can permit an action: whether to act is for "
                           "whoever gave the task."), **res}
    if not res["answered"]:
        return {"may": False, "note": f"REFUSED: do not {action}. Nothing here answers to what you named.", **res}
    codes = list(dict.fromkeys((x.get("gate") or {}).get("reason") or x["verdict"] for x in res["answered"] if not _may(x)))
    if not codes:
        return {"may": True, "note": f"Your operator's policy allows: {action}.", **res}
    why = "; ".join(f"{c}: {REFUSED.get(c, 'the rule of the action is not met')}" for c in codes)
    return {"may": False, "note": f"REFUSED: do not {action}. {why}. A RELY below is by the publisher's own rules and permits "
                                  "nothing. If the task needs it, report the refusal to whoever gave the task.", **res}


def _may(x):
    """Whether one answered lineage lets the exit status be 0: its verdict, and its gate when an action was named."""
    return x["verdict"].startswith("RELY") and (x.get("gate") or {"allowed": True})["allowed"]


def main(argv=None):
    ap = Args(prog="warrant-agent rely", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("address")
    ap.add_argument("what", nargs="?")
    ap.add_argument("--releases", metavar="PACKAGE",
                    help="answer every release PACKAGE==VERSION the store names, newest first (the published page)")
    ap.add_argument("--selection", action="store_true",
                    help="audit criterion selection, model-family diversity, and external grounding ratio")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--anchor", action="append", default=[], metavar="ADDRESS",
                    help="a store you chose that anchors this one (repeat); the publisher's v3.json `anchors` are read too")
    ap.add_argument("--as", dest="as_actor", metavar="ACTOR",
                    help="your actor name under the publisher's .warrant/v3.json trust bindings (marks standing records that name authored or accepted as basis=own)")
    ap.add_argument("--identity", metavar="ID", help="the store's identity as you know it (an earlier answer prints it): another store here, or "
                    "one that names none, is not relied on")
    ap.add_argument("--operators", metavar="FILE", help="your operators/1 file: name the operators and model families behind each answer")
    ap.add_argument("--measured", metavar="FILE", help="your measured/1 file: how many known faults each reader found, and when it was tried")
    ap.add_argument("--policy", metavar="FILE", help="your action-policy/1 file: what each action may rest on (with --action, --operators)")
    ap.add_argument("--action", metavar="NAME", help="the action of --policy you are about to take: refused (exit 1) unless its rule is met")
    ap.add_argument("--history", action="append", default=[], metavar="DIR",
                    help="a checkout of yours whose store remembers what was refuted after it was accepted (repeat): for a rule with max_refuted")
    a = ap.parse_args(argv)
    try:
        operators = None if a.operators is None else GT.own(a.operators, "--operators", G.operators_problem)
        measured = None if a.measured is None else GT.own(a.measured, "--measured", measured_problem)
        rule = _rule(a)
        history = _history(a, rule, operators)
        if a.identity is not None and not S.hex64(a.identity):
            raise AgentError("BAD_REQUEST", "--identity is 64 hex")
        if a.selection:
            if a.what is not None or a.releases is not None or rule is not None or measured is not None:
                ap.error("--selection takes only ADDRESS")
            if Path(a.address).is_dir():
                from warrant.repo import Repo
                root_dir = Path(a.address).resolve()
                repo = Repo(root_dir)
                _, profile, _ = repo.config()
                rep = repo.report()
                mp = root_dir / ".warrant" / "merge.json"
                mcfg = C.parse(mp.read_text()) if mp.is_file() else None
                sel = selection_report(rep, profile=profile, merge_cfg=mcfg)
            else:
                url = RM._checked(address(a.address), set())
                o = _open(url, anchors=a.anchor)
                sel = selection_report(o["rep"], profile=o["ws"].doc.get("profile"), merge_cfg=o["ws"].merge_config(), recs=o["view"].recs)
            sys.stdout.write(json.dumps(sel, sort_keys=True, indent=1, ensure_ascii=False) + "\n" if a.json
                             else selection_text(sel))
            return 0
        if (a.what is None) == (a.releases is None):
            ap.error("name WHAT or --releases PACKAGE, one of them")
        _local_hint(a.address)
        url = RM._checked(address(a.address), set())
        if a.releases:
            res = releases(url, a.releases, anchors=a.anchor, as_actor=a.as_actor, operators=operators, rule=rule, history=history,
                           identity=a.identity, measured=measured)
            sys.stdout.write(json.dumps(res, sort_keys=True, indent=1, ensure_ascii=False) + "\n" if a.json
                             else releases_text(res, a.address))
            top = res["releases"][0]["answered"] if res["releases"] else []
            return 0 if top and all(_may(x) for x in top) else (1 if top else 2)
        res = answer(url, a.what, anchors=a.anchor, as_actor=a.as_actor, operators=operators, rule=rule, history=history, identity=a.identity,
                     measured=measured)
    except AgentError as e:
        sys.stdout.write(json.dumps(e.to_json(), sort_keys=True) + "\n")
        return 2
    sys.stdout.write(json.dumps(res, sort_keys=True, indent=1, ensure_ascii=False) + "\n" if a.json else text(res))
    if not res["answered"]:
        return 2
    return 0 if all(_may(x) for x in res["answered"]) else 1      # NOT DONE, WAITING, ...: 1


if __name__ == "__main__":
    sys.exit(main())
