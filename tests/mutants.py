#!/usr/bin/env python3
"""Mutants: each is one exact find/replace (or a list of them) in one file and the cases it must fail. A mutant is KILLED only
when its run prints `FAIL <case>` for one of those cases: an import error, a crash before the case, or a
FAIL of another case proves nothing. The run happens in a copy of the tree under build/mutants/, one
mutant at a time with no bytecode cache, the file restored after each.

A run is of the sections that hold the mutant's cases, not of the whole test file (tests/world.py run_sections:
a test file's *_cases functions), and it ends at the first `FAIL` of one of its cases. Which section holds a case is
read, not written down: before any mutant, each section of each targeted test file runs alone, unmutated, in the same
copy, and every check it prints is mapped to it (WARRANT_CASE_MAP). That run is also the check that each section
passes alone (BASELINE_RED refuses the whole run otherwise: a section leaning on another's state would read a FAIL
caused by its isolation as a kill). A test file without sections runs whole, once unmutated as before. A mutant whose
case no clean run printed is NO_SECTION, never a full run that might find it. The test files still run whole in CI's
suites.

    python3 tests/mutants.py [IDS ...] [--shard K/N] [--matrix OUT.json] [--whole]
    python3 tests/mutants.py --merge OUT.json PART.json ...     # the union is every id once, each KILLED
    python3 tests/mutants.py --list                             # {id: [file, test, cases]} as JSON

The claims (warrant/claims.py) cite these ids; check refuses a claim citing an id that is not here, or one
whose cases are not among the claim's witnesses."""
import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COPY = ROOT / "build" / "mutants"
TMP = ROOT / "build" / "mutants-tmp"          # outside the copy: fixtures' homes and seeds lie outside its repository
CORE, AGENT, GATE, TOOLS, WAKER = ("tests/core_test.py", "tests/agent_test.py", "tests/gate_test.py",
                                   "tests/tools_test.py", "integrations/warrant-review/test_plugin.py")
E, S, RC = "warrant/engine.py", "warrant/store.py", "warrant/records.py"
SHAPES_TEST = "tests/shapes_test.py"
E, S, RC, DR = "warrant/engine.py", "warrant/store.py", "warrant/records.py", "warrant/drift.py"
VERIFY, VF = "tests/verify_test.py", "warrant/verify.py"
IMPL_JS = "tests/impl_js_test.py"
ONE, ONE_SRC, ONE_BUILD = "warrant_verify.py", "tools/verify_single.py", "tools/build_verify.py"
JCS = "warrant/jcs.py"
PINS = "warrant/pins.py"        # the comparison of an acceptance's files with a tree: warrant.drift's, and warrant.verify's
# (id, file, find, replace, test file, cases)
MUTANTS = [
    # §3 lineage
    ("V1", E, 'eff = {L: next((v for v in reversed(lin["path"]) if v in met), None) for L, lin in self.lineages.items()}',
     'eff = {L: lin["path"][-1] if lin["path"] else None for L, lin in self.lineages.items()}', CORE, ["L6"]),
    ("V7", E, 'forks = {p: c for p, c in lin["succ"].items() if len(c) > 1}', "forks = {}", CORE, ["L7"]),
    ("V8", E, "elif not may_succeed(r, self.recs[rt]):", "elif False:", CORE, ["L8"]),
    ("V13", E, 'return r["actor"] == root["actor"] if roles is None else self.holds(r["actor"], *roles)',
     'return r["actor"] == root["actor"]', CORE, ["L11"]),
    ("V14", E, 'return r["actor"] == root["actor"] if roles is None else self.holds(r["actor"], *roles)',
     'return r["actor"] == root["actor"] or (roles is not None and self.holds(r["actor"], *roles))', CORE, ["L13"]),
    ("V17", E, 'if rt is None or self.recs[p]["kind"] != r["kind"] or self.recs[p]["schema"] != r["schema"]:',
     "if rt is None:", CORE, ["L14"]),
    # §4 schemas
    ("V16", E, "elif len(self.backers(i)) < self.quorum(SCHEMA_AUTHOR):", "elif not self.backers(i):", CORE, ["S5"]),
    ("V32", E, 'if self.recs[a]["schema"] is None and self.recs[a]["body"].get("verdict") == "accept"}',
     'if self.recs[a]["body"].get("verdict") == "accept"}', CORE, ["S9"]),
    ("V33", E, "                    self.pending.append(i)          # waits",
     '                    self.problem("SCHEMA_NOT_COUNTED", i, "short of its quorum")\n                    self.pending.append(i)          # waits', CORE, ["S10"]),
    ("V34", E, '(r["schema"] == R.MIGRATION and r["kind"] == "attest")', 'r["schema"] == R.MIGRATION', CORE, ["S11"]),
    ("V18", E, 'self.problem("SCHEMA_CONFLICT", name, f"{len(leaves)} schema lineages name it")\n',
     'self.problem("SCHEMA_CONFLICT", name, f"{len(leaves)} schema lineages name it")\n                self.schemas[name] = {"id": leaves[0], **self.recs[leaves[0]]["body"]}\n', CORE, ["S2"]),
    ("V19", E, "    if not R.body_refs(f, b) <= set(r[\"refs\"]):", "    if False:", CORE, ["S8"]),
    # §5 challenges, §6 guard
    ("V97", E, ' + ([R.named_key(r)] if R.named_key(r) else [])', "", CORE, ["KN1"]),
    ("V98", "warrant/records.py", 'return a[4:] if r["kind"] == "challenge" and a.startswith("key:")', 'return a[4:] if a.startswith("key:")', CORE, ["KN3"]),
    ("T125", "warrant/cli.py", 'and not (kind == "challenge" and a.actor == f"key:{key.public}"):', ":", TOOLS, ["K10"]),
    ("T126", "warrant/cli.py", 'not (kind == "challenge" and a.actor == f"key:{key.public}")', 'not a.actor == f"key:{key.public}"', TOOLS, ["K11"]),
    ("V90", E, "        self._pins()\n", "", CORE, ["P2"]),
    ("V91", E, '.get(k, object()) != v for k, v in pin.items()):', '.get(k, object()) != v for k, v in pin.items() if k != "code"):', CORE, ["P2"]),
    ("V92", E, 'root, seen = r, {i}\n            while root["lineage"] in self.recs and root["lineage"] not in seen:', 'root, seen = r, {i}\n            while False:', CORE, ["P2"]),
    ("V93", E, "if pin is not None and not isinstance(pin, dict):", "if False:", CORE, ["P3"]),
    ("V94", E, 'and ("pinned" not in b or (isinstance(b["pinned"], str) and b["fields"].get(b["pinned"]) in ("obj", "obj?")))', "", CORE, ["P4"]),
    ("V95", E, 'set(b) <= SCHEMA_MEMBERS | {"pinned"}', "set(b)", CORE, ["P4"]),
    ("V96", E, 'elif pin and r["body"].get("state") in s["closed"] \\\n', 'elif pin \\\n', CORE, ["P1"]),
    ("V99", E, 'if s is None or "pinned" not in s:', 'if not (s and s.get("pinned")):', CORE, ["P5"]),
    ("V102", "warrant/store.py", "        except (ValueError, RecursionError):  # NotCanonical,", "        except C.NotCanonical:  # NotCanonical,", CORE, ["M6"]),
    ("V103", E, 'elif pin and r["body"].get("state") in s["closed"] and r["guard"]["quorum"] < 1:',
     'elif False:', CORE, ["P7"]),
    ("V104", E, 'stands = eff is None or (x in lin["path"] and lin["path"].index(eff) <= lin["path"].index(x))',
     'stands = x in lin["path"] and (eff is None or lin["path"].index(eff) <= lin["path"].index(x))', CORE, ["L15"]),
    ("V105", E, "        self._lineage_depth()\n", "", CORE, ["T16"]),
    ("V101", E, 'lambda s: isinstance(s, str) and isinstance(b["states"], dict) and s in b["states"]', 'lambda s: isinstance(b["states"], dict) and s in b["states"]', CORE, ["S12"]),
    ("V100", E, '.get(k, object()) == x for k, x in g["match"].items())})', '.get(k) == x for k, x in g["match"].items())})', CORE, ["G8"]),
    ("V3", E, 'return any(actor in self.profile["roles"].get(x, []) for x in roles)', "return True", CORE, ["C1", "S1"]),
    ("V4", E, 'out.update((self.recs[cur]["guard"] or {}).get("requires", []))', "pass", CORE, ["G1"]),
    ("V5", E, 'if self.recs[a]["actor"] != r["actor"] and self.holds', "if self.holds", CORE, ["L2"]),
    ("V9", E, 'if need is not None and _weaker(r["guard"], need):', "if False:", CORE, ["L9"]),
    ("V11", E, 'elif any(on == x and v == "reproduces" for on, v, _ in replays):', "elif False:", CORE, ["C1"]),
    ("V15", E, 'if r["body"].get("state") in self.schema_of(v).get("closed", []):       # with',
     'if g is not None and r["body"].get("state") in self.schema_of(v).get("closed", []):       # with', CORE, ["G3"]),
    ("V20", E, 'stands = eff is None or (x in lin["path"] and lin["path"].index(eff) <= lin["path"].index(x))',
     "stands = True", CORE, ["C4"]),
    ("V21", E, 'if len(acc) < g["quorum"]:', "if not acc:", CORE, ["G6"]),
    ("V30", E, "                    eff[U] = u\n                    moved.append(U)\n", "                    eff[U] = u\n", CORE, ["G7"]),
    ("V31", E, 'met = {v for v, (_, waiting) in part.items() if not waiting and not short.get(v)}',
     'met = {v for v, (_, waiting) in part.items() if not waiting}', CORE, ["G7"]),
    # §7 chains, §8 store
    ("V22", E, '    chained = {i for i, r in mine.items() if r["prev"] is None or (r["prev"] in mine and mine[r["prev"]]["at"] <= r["at"])}',
     '    chained = set()\n    for i in sorted(mine, key=lambda i: mine[i]["at"]):\n        if mine[i]["prev"] is None or mine[i]["prev"] in chained:\n            chained.add(i)', CORE, ["K2"]),
    ("V23", E, "        if max(depth.values(), default=0) > LIMITS[\"requires\"]:", "        if False:", CORE, ["T11"]),
    ("V24", S, '            if expect_head is not None and (h["id"] or "") != expect_head:', "            if False:", CORE, ["T8"]),
    ("V25", S, "        distinct = list(envs)\n", "        distinct = list(lines)\n", CORE, ["T10"]),
    ("V26", S, "        order = sort or lines == sorted(distinct, key=keys.__getitem__)", "        order = True", CORE, ["T1"]),
    ("V35", S, "        self.canonical = order and not self.rejected", "        self.canonical = order", CORE, ["T13"]),
    ("V36", S, "                if len(line) > R.LINE_MAX:", "                if False:", CORE, ["T14"]),
    ("V37", "warrant/cli.py", 'out = {"canonical": snap.canonical,', 'out = {"canonical": True,', TOOLS, ["K12"]),
    ("V27", E, "        if any(R.verifies(i, s, k) for s in sigs for k in keys):", "        if sigs:", CORE, ["T6"]),
    ("V28", S, "        if bad:\n            raise Refused", "        if False:\n            raise Refused", CORE, ["T12"]),
    # §9 migration
    ("V10", E, "if by is not None:", "if True:", CORE, ["M1"]),
    ("V12", E, 'elif any(e["sig"] is None for e in envs):', "elif not sigs:", CORE, ["M4"]),
    ("V29", E, '            if not (r["kind"] == "attest" and r["schema"] == R.MIGRATION and self.basis[i] == "SIGNED"\n                    and self.holds(r["actor"], "migrator")):',
     '            if not (r["kind"] == "attest" and r["schema"] == R.MIGRATION and self.basis[i] == "SIGNED"):', CORE, ["M3"]),
    # the agent interface
    # warrant across: one read over every registered store
    ("X1", "warrant/across.py", '"in": [v for v in (x.verdict(i) for x in readings) if v]}',
     '"in": [v for v in (readings[0].verdict(i) and dict(readings[0].verdict(i), store=x.name) for x in readings if x.verdict(i)) if v]}', AGENT, ["X01", "X02"]),
    ("X2", "warrant/across.py", "            self.view = E.View(snap, trust, profile)\n",
     '            Reading.roles = {k: sorted(set(getattr(Reading, "roles", {}).get(k, [])) | set(v)) for k, v in profile["roles"].items()}\n'
     '            self.view = E.View(snap, trust, dict(profile, roles=Reading.roles))\n', AGENT, ["X01"]),
    ("X3", "warrant/across.py", '"in": [v for v in (x.verdict(i) for x in readings) if v]}', '"in": [v for v in (x.verdict(i) for x in readings[:1]) if v]}', AGENT, ["X03"]),
    ("X4", "warrant/across.py", "    return _recent(ids, readings, schema)\n\n\ndef _open", "    return _recent(ids, readings, schema) * 2\n\n\ndef _open", AGENT, ["X03"]),
    ("X5", "warrant/across.py", "        if i in view.bad:\n", "        if False:\n", AGENT, ["X04"]),
    ("X6", "warrant/across.py", [('        mine = [i for i, r in x.view.recs.items() if r["actor"] == actor]\n',
                                   '        mine = [i for i, e in x.view.snap.lines.items() if e[0]["record"]["actor"] == actor]\n'),
                                  ("            r = x.view.recs[i]\n", '            r = x.view.snap.lines[i][0]["record"]\n')], None, AGENT, ["X04"]),
    ("X7", "warrant/across.py", 'keys=x.view.trust["keys"].get(actor, [])', 'keys=readings[0].view.trust["keys"].get(actor, [])', AGENT, ["X04"]),
    ("X8", "warrant/across.py", '    unavailable = [{"store": x.name, "why": _short(x.why)} for x in sorted(readings, key=lambda x: x.name) if x.why]\n',
     "    unavailable = []\n", AGENT, ["X05", "X06"]),
    ("X9", "warrant/across.py", "        except Exception as e:           # NOSONAR", "        except ZeroDivisionError as e:           # NOSONAR", AGENT, ["X05"]),
    ("X10", "warrant/across.py", "    confined(st.file, st.root)\n", "", AGENT, ["X05"]),
    ("X50", "warrant/across.py", "    confined(st.blobs, st.root)\n", "", AGENT, ["X05"]),
    ("X51", "warrant/across.py", '"root": rep["snapshot"], "as_of": rep["as_of"],', '"root": rep["snapshot"], "as_of": 0,', AGENT, ["X22"]),
    ("X11", "warrant/across.py", "    if size > limit:\n", "    if False:\n", AGENT, ["X05"]),
    ("X12", "warrant/across.py", "    if st.file.exists() and not st.file.is_file():\n", "    if False:\n", AGENT, ["X24"]),
    ("X13", "warrant/across.py", "        trust, profile, repository = H.receiver(path)\n",
     '        trust, profile, repository = H.receiver(path)\n        exec(open(os.path.join(path, "tools", "claims.py")).read())\n', AGENT, ["X07"]),
    ("X14", "warrant/across.py", 'and lin["state"] == "open"]', "]", AGENT, ["X08"]),
    ("X16", "warrant/across.py", "    return s if len(s) <= TEXT else s[:TEXT] + \"…\"\n", "    return s\n", AGENT, ["X08"]),
    ("X17", "warrant/across.py", 'row.update({"no_schema": missing} if missing else {})', "pass", AGENT, ["X09"]),
    ("X18", "warrant/across.py", 'for n in INTENTS if n in x.rep["schemas"]}', "for n in INTENTS}", AGENT, ["X09"]),
    ("X19", "warrant/across.py", 'for c, v in x.rep["challenges"].items() if v["stands"]}', 'for c, v in x.rep["challenges"].items() if v["counted"]}', AGENT, ["X10"]),
    ("X20", "warrant/across.py", "            if rel in G.WALK:\n", "            if True:\n", AGENT, ["X11"]),
    ("X21", "warrant/across.py", "    into = {}\n    for rep in reps:\n", "    into = {}\n    for rep in reps[:1]:\n", AGENT, ["X11"]),
    ("X22", "warrant/across.py", "        where = [x.name for x in readings if x.holds(h)]\n", "        where = [x.name for x in readings]\n", AGENT, ["X11", "X13"]),
    ("X23", "warrant/across.py", "        if all(x.holds(h) for x in admitting):\n", "        if True:\n", AGENT, ["X11", "X13"]),
    ("X24", "warrant/across.py", '    if S.citation(t):\n', "    if False:\n", AGENT, ["X12"]),
    ("X25", "warrant/across.py", '    if len(ids) != 1:\n', "    if not ids:\n        ids = {t}\n    if len(ids) != 1:\n", AGENT, ["X12"]),
    ("X26", "warrant/across.py", '{"id": h, "state": "UNAVAILABLE"})\n', '{"id": h, "state": "ABSENT"})\n', AGENT, ["X13"]),
    ("X27", "warrant/graph.py", '{"id": i, "kind": "unavailable"}', '{"id": i, "kind": "missing"}', AGENT, ["X13"]),
    ('A300', 'warrant_agent/rely.py', '    if word != "WAITING" and closed and state not in closed:', '    if False:', AGENT, ['A53']),
    ('A301', 'warrant_agent/rely.py', '    if rel == "CHALLENGED" or standing:', '    if False:', AGENT, ['A53']),
    ('A302', 'warrant_agent/rely.py', '            targets.append(leaf if pending else (lin["effective"] or leaf or r))', '            targets.append(lin["effective"] or leaf or r)', AGENT, ['A53']),
    ('A320', 'warrant_agent/rely.py', '{"a": 0, "b": 1, "rc": 2, None: 3}[m[2]]', '{"a": 0, "b": 1, "rc": 2, None: -1}[m[2]]', AGENT, ['A56']),
    ('A321', 'warrant_agent/rely.py', '    order = sorted(refs, key=lambda n: release_key(n[len(head):]), reverse=True)', '    order = sorted(refs, reverse=True)', AGENT, ['A56']),
    ('A322', 'warrant_agent/rely.py', '        return ("accepted by " + ", ".join(acc)) if acc else "accepted by no one"', '        return "accepted"', AGENT, ['A56']),
    ('A323', 'warrant_agent/rely.py', '"accepted as its guard requires); it does not mean stable: a version with a, b or rc is a pre-release, "', '"accepted as its guard requires); a version with a, b or rc is a pre-release, "', AGENT, ['A56']),
    ('A324', 'warrant_agent/rely.py', '    while len(nums) > 1 and nums[-1] == 0:\n        nums.pop()\n', '', AGENT, ['A56']),
    ('A325', 'warrant_agent/rely.py', '        _local_hint(a.address)', '        pass', AGENT, ['A57']),
    ('A326', 'warrant_agent/rely.py', '    if verdict_word not in STANDING_VERDICTS:\n        return "none"\n', '', AGENT, ['A58']),
    ('A327', 'warrant_agent/rely.py', '    if as_actor and (author == as_actor or as_actor in acc):\n        return "own"\n', '', AGENT, ['A58']),
    ('A328', 'warrant_agent/rely.py', '    if any(_is_checker_actor(a) for a in acc):\n        return "checker"\n', '', AGENT, ['A58']),
    ('A329', 'warrant_agent/rely.py', '        answered = [dict(x, verdict="DO NOT RELY", reliance_basis="none", why=why) for x in answered]',
     '        answered = [dict(x, verdict="DO NOT RELY", why=why) for x in answered]', AGENT, ['A58']),
    ('G163', 'warrant/gate.py', '    return (gate.get(ACTOR_FAMILIES) or {}).get(actor, actor)', '    return actor', GATE, ['E104']),
    ('G164', 'warrant/gate.py', '        elif fuse_hours is not None and now_ts - rep["_recs"][c]["at"] >= fuse_hours * 3600:', '        elif False:', GATE, ['E106']),
    ('G165', 'warrant/gate.py', '        if is_confirmed:\n            confirmed.append(c)', '        if False:\n            confirmed.append(c)', GATE, ['E106']),
    ('G166', 'warrant/gate.py', '    if matching and all(FUSE_HOURS in w for w in matching):\n        fuse_h = max(w[FUSE_HOURS] for w in matching)\n        if now_ts - rec["at"] >= fuse_h * 3600:\n            return False', '    if False:\n        return False', GATE, ['E108']),
    ('A330', 'warrant_agent/rely.py', 'def _is_externally_grounded(eff, path, acc, repro_targets, ext_roles):\n    if eff in repro_targets or any(pv in repro_targets for pv in path):\n        return True\n    return any(_is_checker_actor(a) or a in ext_roles for a in acc)', 'def _is_externally_grounded(eff, path, acc, repro_targets, ext_roles):\n    return False', AGENT, ['A59']),
    ('A331', 'warrant_agent/rely.py', '        target_rec = recs.get(c.get("target")) or {}\n        if target_rec.get("schema") == "pr-head@1":\n            unconfirmed_vetoes += 1', '        unconfirmed_vetoes += 1', AGENT, ['A59']),
    ('A303', 'warrant_agent/rely.py', '        owner, name, branch = m.group(1), m.group(2), m.group(3) or "HEAD"', '        owner, name, branch = m.group(1), m.group(2), "HEAD"', AGENT, ['A53']),
    ('A304', 'warrant_agent/rely.py', '    closed = {name: (view.recs[sid].get("body") or {}).get("closed") or [] for name, sid in rep["schemas"].items()\n              if sid in view.recs}', '    closed = {r["body"].get("name"): r["body"].get("closed") or [] for r in view.recs.values()\n              if r.get("kind") == "schema" and isinstance(r.get("body"), dict)}', AGENT, ['A53']),
    ("X43", "warrant/graph.py", "if rel in WALK)\n\n    # The source",
     "if rel in WALK and cur == i)\n\n    # The source", AGENT, ["A52"]),
    ("GW1", "warrant/graph.py", "            if len(depth) == limit:", "            if False:", AGENT, ["GW1", "GW2"]),
    ("GW2", "warrant/graph.py", "    for cur in pending:\n        for nxt",
     "    for cur in pending:\n        if len(depth) == limit:\n            return depth, False\n        for nxt", AGENT, ["GW3"]),
    ("X28", "warrant/engine.py", "    def _bodies(self):\n",
     '    def _bodies(self):\n        for i, r in sorted(self.recs.items()):\n            if any(h not in self.recs and h not in self.snap.blobs for h in r["refs"]):\n                self.problem("REF", i)\n', AGENT, ["X14"]),
    ("X49", "warrant/engine.py", "        still_open = [L for L in requires if L not in shut]\n", "        still_open = [L for L in requires if L not in shut and L in self.lineages]\n", AGENT, ["X14"]),
    ("X29", "warrant/across.py", "        if used + size > budget:\n", "        if False:\n", AGENT, ["X15"]),
    ("X30", "warrant/across.py", '"refs": refs[:REF_ROWS]', '"refs": refs', AGENT, ["X15"]),
    ("X31", "warrant/across.py", '"refs_more": max(0, len(refs) - REF_ROWS)', '"refs_more": 0', AGENT, ["X15"]),
    ("X32", "warrant/across.py", "    return rows[:REF_ROWS], max(0, len(rows) - REF_ROWS)\n", "    return rows[:REF_ROWS], 0\n", AGENT, ["X15"]),
    ("X33", "warrant/across.py", '    if used > budget:\n', "    if False:\n", AGENT, ["X16"]),
    ("X34", "warrant/across.py", '    if not out["nodes"] and pos < len(ids):\n', "    if False:\n", AGENT, ["X16"]),
    ("X35", "warrant/across.py", '    budget = min(budget, q.get("max_bytes", budget))\n', '    budget = q.get("max_bytes", budget)\n', AGENT, ["X16"]),
    ("X36", "warrant_agent/api.py", '        ws.permit("graph")\n        trust, profile = ws.receiver()\n', "        trust, profile = ws.receiver()\n", AGENT, ["X17"]),
    ("X37", "warrant/across.py", '        if "graph" not in r.get("operations", H.OPERATIONS):\n', "        if False:\n", AGENT, ["X17"]),
    ("X38", "warrant_agent/config.py", 'need(op in ALWAYS or op in self.operations, "NOT_PERMITTED"', 'need(True, "NOT_PERMITTED"', AGENT, ["X18"]),
    ("X39", "warrant_agent/config.py", '"operations": r.get("operations", list(OPERATIONS))}', '"operations": list(OPERATIONS)}', AGENT, ["X18"]),
    ("X40", "warrant/across.py", '"trust": rep["trust"], "profile": rep["profile"], "checkout"', '"trust": rep["trust"], "checkout"', AGENT, ["X19"]),
    ("X41", "warrant/across.py", '{n: rep["snapshot"] for n, rep in reps.items()}', '{n: rep["trust"] for n, rep in reps.items()}', AGENT, ["X19"]),
    ("X42", "warrant/cli.py", '    if not merged["repositories"]:\n        raise Refused("Home registers no repository', '    if False:\n        raise Refused("Home registers no repository', AGENT, ["X20"]),
    ("X44", "warrant/across.py", "    if set(q) - allowed or needed - set(q):\n", "    if needed - set(q):\n", AGENT, ["X21"]),
    ("X45", "warrant/across.py", "    if \"actor\" in q and not S.is_actor(q[\"actor\"]):\n", "    if False:\n", AGENT, ["X21"]),
    ("X46", "warrant/across.py", "    return sorted((i for i in ids if i in recs and schema in (None, recs[i][\"schema\"])), key=", "    return sorted((i for i in ids if i in recs), key=", AGENT, ["X22"]),
    ("X47", "warrant/across.py", "            if lin[\"leaf\"] not in (i, None):\n", "            if False:\n", AGENT, ["X08"]),
    ("X48", "warrant/shapes.py", 'CITATION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./-]{0,127}:[0-9a-f]{64}\\Z")', 'CITATION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./-]{0,127}:[0-9a-f]{64}$")', SHAPES_TEST, ["S8"]),
    ("A1", "warrant_agent/api.py", '    need(r["actor"] == actor, "NOT_PERMITTED"', '    need(True, "NOT_PERMITTED"', AGENT, ["A04"]),
    ("A2", "warrant_agent/api.py", 'expect_head=r["prev"] or ""', "expect_head=None", AGENT, ["A05"]),
    ("A3", "warrant_agent/api.py", '    need(not why, "INVALID_RECORD", "; ".join(why), problems=why)\n    return {"record"',
     '    return {"record"', AGENT, ["A06", "A07"]),
    ("A4", "warrant_agent/api.py", '    need(key.public in trust["keys"].get(actor, []), "SIGNER_NOT_TRUSTED",', '    need(True, "SIGNER_NOT_TRUSTED",', AGENT, ["A08"]),
    ("A5", "warrant_agent/config.py", '        need(size <= self.limits["store_bytes"], "RESOURCE_LIMIT",', '        need(True, "RESOURCE_LIMIT",', AGENT, ["A09"]),
    ("A6b", "warrant_agent/config.py", '            need("limits" not in doc, "UNSUPPORTED_VERSION",', '            need(True, "UNSUPPORTED_VERSION",', AGENT, ["A10b"]),
    ("A6c", "warrant_agent/config.py", '"operations": ops + ["graph"] * ("read" in ops)}', '"operations": ops + ["graph"]}', AGENT, ["A10c"]),
    ("A6", "warrant_agent/config.py", '        need(op in ALWAYS or op in self.operations, "NOT_PERMITTED"', '        need(True, "NOT_PERMITTED"', AGENT, ["A11"]),
    ("A7", "warrant_agent/init.py", '    _refuse(key.public in trust["keys"][actor], "INIT_KEY_NOT_PINNED",', '    _refuse(True, "INIT_KEY_NOT_PINNED",', AGENT, ["I02"]),
    ("A8", "warrant_agent/init.py", '    _refuse(not _inside(seed, repo), "INIT_INSIDE_REPOSITORY"', '    _refuse(True, "INIT_INSIDE_REPOSITORY"', AGENT, ["I03"]),
    ("A9", "warrant_agent/init.py", '    _refuse(not config.exists() or _own_output(config, repo, workspace), "INIT_NOT_INIT_OUTPUT",',
     '    _refuse(True, "INIT_NOT_INIT_OUTPUT",', AGENT, ["I05"]),
    ("A10", "warrant_agent/init.py", '        if os.path.islink(q) and _inside(Path(os.path.realpath(q.parent)), home):', "        if False:", AGENT, ["I07"]),
    ("A11", "warrant_agent/api.py", '        for x in [r] + (rep["lineages"][root]["versions"] if root else []):', "        for x in [r]:", AGENT, ["A13"]),
    ("A13", "warrant_agent/api.py", "    todo = sorted(keep)\n    while todo:\n        for rel, a in into.get(todo.pop(), []):",
     "    todo = []                # one pass over the records kept so far\n    for rel, a in [(r_, b) for x in sorted(keep) for r_, b in into.get(x, [])]:\n        if True:",
     AGENT, ["A17"]),
    ("A15", "warrant_agent/api.py", '    return out + (_schema_problems(view, r) if r["kind"] == "schema" else [])', "    return out", AGENT, ["A18"]),
    ("A16", "warrant_agent/api.py", '    out = [] if view.holds(r["actor"], "schema/author") else', "    out = [] if True else", AGENT, ["A18"]),
    ("A17", "warrant_agent/api.py", "        if b[\"name\"] in view.schemas:", "        if False:", AGENT, ["A18"]),
    ("A18", "warrant_agent/api.py", "    elif view.recs[root][\"actor\"] != r[\"actor\"]:", "    elif False:", AGENT, ["A18"]),
    ("A19", "warrant_agent/api.py", "    elif b[\"name\"] != p[\"body\"][\"name\"]:", "    elif False:", AGENT, ["A18"]),
    ("A24", "warrant_agent/api.py", '    elif view.schemas.get(p["body"]["name"], {}).get("id") != r["lineage"]:', "    elif False:", AGENT, ["A18"]),
    ("A20", "warrant_agent/api.py", "    out = [f\"{w}\" for h, w in sorted(after.snap.rejected.items()) if h not in snap.rejected]", "    out = []", AGENT, ["A20"]),
    ("A21", "warrant_agent/api.py", "    out += [f\"{c}: {d}\" for c, x, d in after.problems if [c, x, d] not in view.problems]", "    out += []", AGENT, ["A19", "A21"]),
    ("A22", "warrant_agent/api.py", ', (view.recs.get(lineage) or {}).get("at", 0))', ")", AGENT, ["A21"]),
    ("A25", "warrant_agent/api.py", '        return [f"the store with it would be refused: {e}"]', "        return []", AGENT, ["A23"]),
    ("A26", "warrant_agent/api.py", 'expect_head=r["prev"] or "", admit=admit)', 'expect_head=r["prev"] or "")', AGENT, ["A24"]),
    ("A27", "warrant_agent/api.py", "after = E.View(Snapshot(snap.raw + [line], snap.blobs)", "after = E.View(Snapshot(own_lines(snap) + [line], snap.blobs)",
     AGENT, ["A25"]),
    ("A23", E, "                    self.pending.append(i)          # waits",
     '                    self.problem("SCHEMA_NOT_COUNTED", i, "short of its quorum")\n                    self.pending.append(i)          # waits', AGENT, ["A22"]),
    ("A40", "warrant_agent/config.py", '                w["signer"] = {"actor": r["signer"], "key": home["identities"][r["signer"]]["seed"]}', "                pass",
     AGENT, ["A26"]),
    ("A41", "warrant_agent/config.py", "            return cls.from_home(H.load())", "            return cls({})", AGENT, ["A27"]),
    ("A42", "warrant_agent/config.py", '        doc = json.loads(read_inside(dot / "v3.json", dot))', '        doc = json.loads((dot / "v3.json").read_bytes())',
     AGENT, ["A28"]),
    ("A43", "warrant_agent/config.py", "            st = Store(dot_of(self.repo) if self.repo is not None else self.store)",
     "            st = Store(self.repo / STORE_DIR if self.repo is not None else self.store)", AGENT, ["A29"]),
    ("A44", "warrant_agent/config.py", "        dot = dot_of(repo)\n", "        dot = Path(repo) / STORE_DIR\n", AGENT, ["A29"]),
    # --repo DIR --actor A: init's configuration held in memory (warrant_agent/init.py configuration, load)
    ("A45", "warrant_agent/init.py", "    _, _, name, ws, _ = checked(repo, actor, seed, workspace, operations)\n",
     '    name, ws = Path(repo).name.lower(), {"repo": str(repo), "signer": {"actor": actor, "key": str(seed)}}\n', AGENT, ["I11"]),
    ("A46", "warrant_agent/init.py", "        if given:\n", "        if False:\n", AGENT, ["I13"]),
    ("A47", "warrant_agent/init.py", "    if a.config is not None:\n", "    if False:\n", AGENT, ["I13"]),
    ("A48", "warrant_agent/init.py", "    if a.actor is None:\n", "    if False:\n", AGENT, ["I13"]),
    ("A49", "warrant_agent/init.py", '            seed = H.load()["identities"].get(actor, {}).get("seed") if S.is_actor(actor) else None\n',
     "            seed = None\n", AGENT, ["I12"]),
    ("A50", "warrant_agent/cli.py", '        out = {"error": e.code, "message": e.message}\n', "        raise\n", AGENT, ["I13"]),
    ('P19', 'integrations/warrant-review/waker/waker.py', 'return next((r for r in self.reviewers if r["actor"] != author), None)', 'return self.reviewers[0]', WAKER, ['W15', 'W16']),
    ("P20", "integrations/warrant-review/waker/waker.py", "        if named:\n", "        if False:\n", WAKER, ["W17"]),
    ('P21', 'integrations/warrant-review/waker/waker.py', 'if rev["agent"] == "claude":', 'if False:', WAKER, ['W15']),
    ("P22", "integrations/warrant-review/waker/waker.py", "check=False, timeout=4 * 3600, cwd=str(path))", "check=False, timeout=4 * 3600)", WAKER, ["W15"]),
    ('P23', 'integrations/warrant-review/waker/waker.py', '    if len({r["actor"] for r in rs}) != len(rs):', '    if False:', WAKER, ['W18']),
    ('P24', 'integrations/warrant-review/waker/waker.py', 'and ACTOR_ID.match(r["actor"]) and r["agent"] in AGENTS', 'and ACTOR_ID.match(r["actor"])', WAKER, ['W18']),
    ('P25', 'integrations/warrant-review/waker/waker.py', 'and (r.get("seed") is None or (isinstance(r["seed"], str) and Path(r["seed"]).is_absolute()))', '', WAKER, ['W18']),
    ('P26', 'integrations/warrant-review/waker/waker.py', '        why = reviewers_problem(e.get("reviewers", list(DEFAULT_REVIEWERS)))', '        why = None', WAKER, ['W18']),
    ("P27", "integrations/warrant-review/waker/waker.py", "stdout=out if result else log,", "stdout=log,", WAKER, ["W15"]),
    ("P18", "integrations/warrant-review/skills/warrant-review/scripts/warrant-mcp-call", "    except Exception as e:", "    except ZeroDivisionError as e:",
     WAKER, ["C15"]),
    ("A12", "warrant_agent/config.py", '                   "operations": ops + ["graph"] * ("read" in ops)}',
     '                   "operations": ops + ["graph"] * ("read" in ops), "signer": None}', AGENT, ["A10"]),
    ("A91", "warrant_agent/api.py", 'refs += sorted(R.body_refs(s["fields"], body))', "pass", AGENT, ["R01"]),
    ("A92", "warrant_agent/api.py", 'guard = s["states"].get(body.get("state"))            # the schema\'s minimal guard for the state', "pass", AGENT, ["R01"]),
    ("T147", "warrant/graph.py", "            on_cycle.update(component)\n", "            pass\n", TOOLS, ["GR2"]),
    ("GC1", "warrant/graph.py", "    on_cycle = _cyclic_nodes(edges)",
     "    for v in order:\n        for g in order:\n            grounds(g)\n    on_cycle = _cyclic_nodes(edges)", AGENT, ["GC1"]),
    ("GC2", "warrant/graph.py", "        if len(component) > 1 or root in edges[root]:",
     "        if len(component) > 1:", AGENT, ["GC2"]),
    ("T148", "warrant/graph.py", 'return None if lin["reliance"] == "ELIGIBLE" else', 'return None if True else', TOOLS, ["GR1"]),
    ("T361", "warrant/views.py", '    return {"tree": tree, "claims": digest(claims), "tool": digest(tool)}', '    return {"tree": tree, "tool": digest(tool)}', TOOLS, ["VB1"]),
    ("T362", "warrant/views.py", '["git", "--no-replace-objects", "-C", str(root), "add", "-A", "--", ".", ":!.warrant"]', '["git", "--no-replace-objects", "-C", str(root), "read-tree", "HEAD"]', TOOLS, ["VB1"]),
    ("T149", "warrant/graph.py", 'gs.append((lin["effective"] or b) if lin else b)', "gs.append(b)", TOOLS, ["GR1"]),
    ("T150", "warrant/graph.py", '        if lin["effective"] != v:\n            return "NOT_EFFECTIVE"', '        if False:\n            return "NOT_EFFECTIVE"', TOOLS, ["GR3"]),
    ("T151", "warrant/graph.py", 'if _cites(recs, m["id"], r, memo):\n            return False', 'if False:\n            return False', TOOLS, ["WL6"]),
    ("T152", "warrant/graph.py", 'return m["at"] <= recs[r]["at"]', 'return True', TOOLS, ["WL3"]),
    ("T153", "warrant/graph.py", 'if _cites(recs, r, m["id"], memo):', 'if False:', TOOLS, ["WL5"]),
    ("T154", "warrant/graph.py", '                    todo.append(z)', '                    pass', TOOLS, ["WL6"]),
    ("T155", "warrant/graph.py", 'and all(recs[i]["body"].get(k, _NOWHERE) == x for k, x in match.items())]', 'and recs[i]["body"].get("verdict") == "accept"]', TOOLS, ["WL7"]),
    # warrant.chains: a writer taking its own chain forks in
    ("T156", "warrant/chains.py", 'out["joined" if all(i in taken[a] for i in f[2]) else "open"]', 'out["joined" if any(i in taken[a] for i in f[2]) else "open"]', TOOLS, ["CJ1"]),
    ("T157", "warrant/chains.py", 'if r["kind"] == "attest" and r["body"].get("verdict") == JOINED and', 'if r["kind"] == "attest" and', TOOLS, ["CJ3"]),
    ("T158", "warrant/chains.py", '                todo.append(r["body"]["target"])', '                pass', TOOLS, ["CJ2"]),
    ("T159", "warrant/chains.py", '    return [i for _, i in tips(view, actor) if i not in t]', '    return [i for _, i in tips(view, actor)]', TOOLS, ["CJ2"]),
    ("T160", "warrant/cli.py", '"chain_forks_open": sorted({f[0] for f in forks["open"]})', '"chain_forks_open": sorted({f[0] for f in rep["chains"]["forks"]})', TOOLS, ["CJ2"]),
    ("T161", "warrant/chains.py", 'view.snap, view.trust, view.as_of, only=actor)', 'view.snap, view.trust, view.as_of, only=None)', TOOLS, ["CJ3"]),
    ("T162", "warrant/chains.py", '    recs, basis, _, _ = E._authentic(view.snap, view.trust, view.as_of, only=actor)', '    recs, basis = {i: r for i, r in view.recs.items() if r["actor"] == actor}, view.basis', TOOLS, ["CJ4"]),
    ("T163", "warrant/claims.py", "        paths |= {f} | {p for p in memo[f] if not p.endswith(\"/\")}", "        paths |= {f}", TOOLS, ["CF1"]),
    ("T164", "warrant/claims.py", "and any(c == CLOSURE and files == now[L] for _, files, c in done.get(leaf, [])))",
     "and any(c == CLOSURE for _, files, c in done.get(leaf, [])))", TOOLS, ["CF2"]),
    ("T165", "warrant/claims.py", "    todo = {L: b for L, b in live(rep).items() if L in now and not fresh(L)}",
     "    todo = {L: b for L, b in live(rep).items() if L in now}", TOOLS, ["CF2"]),
    ("T166", DR, "if rule == C.CLOSURE else", "if True else", TOOLS, ["CF3"]),
    ("T167", "warrant/claims.py", "\"files\": files, \"closure\": CLOSURE}", "\"files\": files}", TOOLS, ["CF1"]),
    ("G55", "warrant/imports.py", '                if (isinstance(a, ast.Constant) and a.value in ("-m", "-c")',
     '                if (isinstance(a, ast.Constant) and a.value in ("-c",)', GATE, ["E60"]),
    ("G56", "warrant/imports.py", "                    if main:", "                    if False:", GATE, ["E60"]),
    ("G57", "warrant/imports.py", "                imports(code, ())", "                pass", GATE, ["E60"]),
    ("G58", "warrant/imports.py", "            raise Unreadable(f\"{f}: {type(e).__name__}\") from None", "            continue", GATE, ["E60"]),
    ("T168", "warrant/cli.py", "        D.reading(rep, root)         # G14", "        pass                         # G14", TOOLS, ["CF5"]),
    ("T169", "warrant/review.py", '("merge-on-acceptance: solo:", "solo"), ', '', TOOLS, ["MR1"]),
    ("T170", "warrant/review.py", '    return next((w for p, w in MERGE_HOW if p in message), "hand")', '    return "hand"', TOOLS, ["MR1"]),
    ("X52", "warrant/across.py", '    voices = {c for x in readings for c in x.rep["challenges"]} - counted', '    voices = set()', AGENT, ["X10"]),
    ("X53", "warrant/across.py", '            row["uncounted"] = True', '            pass', AGENT, ["X10"]),
    ("T171", "warrant/cli.py", '        if a.cmd == "init" and a.voices:', '        if False:', TOOLS, ["VS1"]),
    ("T172", "warrant/cli.py", '    name = re.sub(r"[^A-Za-z0-9_.-]", "-", Path(root).name)[:100].strip(".-") or "local"', '    name = Path(root).name', TOOLS, ["VS1"]),
    ("T173", "warrant/claims.py", '    by_commit = {x: kept for x, rows in by_commit.items() if (kept := [row for row in rows if row[0] not in done])}', '    by_commit = {x: rows for x, rows in by_commit.items()}', TOOLS, ["C20"]),
    ("T174", "warrant/claims.py", '    path = inside(a.done, root) if a.done else None', '    path = Path(a.done) if a.done else None', TOOLS, ["C20"]),
    ("T175", "warrant/claims.py", 'from . import pins as P\n', 'from . import gate as GT  # noqa: F401\nfrom . import pins as P\n', TOOLS, ["CF6"]),
    ("T176", "warrant/claims.py", '    if tracked:\n        raise Failed("PATH"', '    if False:\n        raise Failed("PATH"', TOOLS, ["C21"]),
    ("T177", "warrant/claims.py", 'return frozenset(r[0] for r in rows if len(r) == 2 and r[1] == code)', 'return frozenset(r[0] for r in rows if r)', TOOLS, ["C21"]),
    ("T178", "warrant/claims.py", '    code = checker_code(git(root, "rev-parse", "HEAD"), root) if path else None', '    code = identity(root)["code"] if path else None', TOOLS, ["C22"]),
    ("T183", "warrant/graph.py", '            if rel not in ("ref", "requires") or (rel == "ref" and b == answers):', '            if rel not in ("ref", "requires"):', TOOLS, ["GR4"]),
    ("T179", "warrant/resolve.py", '                if _sha(data) != i:\n                    raise Mismatch', '                if False:\n                    raise Mismatch', TOOLS, ["RV2"]),
    ("T180", "warrant/resolve.py", '        got = p.in_git(i)\n        if got:\n            return got', '        got = None\n        if got:\n            return got', TOOLS, ["RV1"]),
    ("T181", "warrant/resolve.py", '        got = p.bytes_of(i)\n        if got:\n            return "RESOLVED", got[1]', '        got = None\n        if got:\n            return "RESOLVED", got[1]', TOOLS, ["RV1"]),
    ("T182", "warrant/resolve.py", '        if p.holds(i):\n            return "PRESENT"', '        if False:\n            return "PRESENT"', TOOLS, ["RV1"]),
    # the bridge (warrant/bridge.py): an issue through the form becomes one record in the bridge's own store, and nothing else does
    ("T221", "warrant/bridge.py", ' and event.get("action") == "opened"):', '):', TOOLS, ["BR3"]),
    ("T222", "warrant/bridge.py", ' or "pull_request" in issue:', ':', TOOLS, ["BR3"]),
    ("T223", "warrant/bridge.py", '(objection|support)\\n\\n### Statement', '(objection|support|accept)\\n\\n### Statement', TOOLS, ["BR3"]),
    ("T224", "warrant/bridge.py", ' or statement == NO_RESPONSE:', ':', TOOLS, ["BR3"]),
    ("T225", "warrant/bridge.py", 'if not 0 < len(statement) <= STATEMENT_MAX', 'if not 0 < len(statement)', TOOLS, ["BR3"]),
    ("T226", "warrant/bridge.py", 'LOGIN.fullmatch(user["login"])', 'LOGIN.match(user["login"])', TOOLS, ["BR3"]),
    ("T227", "warrant/bridge.py", ' and _positive(user.get("id")) and', ' and', TOOLS, ["BR3"]),
    ("T228", "warrant/bridge.py", ' and user.get("type") in ACCOUNTS):', '):', TOOLS, ["BR3"]),
    ("T229", "warrant/bridge.py", '"url": f"https://github.com/{full}/issues/{issue[\'number\']}"', '"url": issue.get("html_url")', TOOLS, ["BR1"]),
    ("T230", "warrant/bridge.py", ' and doc["profile"].get("roles") == {}):', '):', TOOLS, ["BR4"]),
    ("T231", "warrant/bridge.py", 'set(keys) == {ACTOR} and', 'ACTOR in keys and', TOOLS, ["BR4"]),
    ("T232", "warrant/bridge.py", '    if had is not None:\n        return dict(out, filed=had, already=True)\n', '', TOOLS, ["BR2"]),
    ("T233", "warrant/bridge.py", 'REPOSITORY.fullmatch(full)', 'REPOSITORY.match(full)', TOOLS, ["BR3"]),
    ("T234", "warrant/bridge.py", 'at = max(int(time.time()), head(Store(dot).snapshot(), doc["trust"], ACTOR)["at"] or 0)', 'at = int(time.time())', TOOLS, ["BR5"]),
    ("T235", "warrant/bridge.py", '"body_sha256": hashlib.sha256(raw.encode()).hexdigest()', '"body_sha256": hashlib.sha256(raw.replace("\\r\\n", "\\n").encode()).hexdigest()', TOOLS, ["BR1"]),
    ("T236", "warrant/bridge.py", 'STANCES = {"objection": "challenge", "support": "attest"}', 'STANCES = {"objection": "challenge", "support": "challenge"}', TOOLS, ["BR1"]),
    ("T237", ".github/ISSUE_TEMPLATE/voice.yml", '      label: Stance\n', '      label: Position\n', TOOLS, ["BR6"]),
    ("T238", ".github/ISSUE_TEMPLATE/voice.yml", '        - support\n', '        - support\n        - accept\n', TOOLS, ["BR6"]),
    # stage 3: witnessed roots (warrant.merkle, warrant.snapshot, verify --witness)
    ("WM1", "warrant/merkle.py", '        if fn & 1 or fn == sn:\n', '        if fn & 1:\n', VERIFY, ["WT1"]),
    ("WM3", "warrant/merkle.py", '    return _h(b"\\x00" + data)\n', '    return _h(data)\n', VERIFY, ["WT1"]),
    ("WM4", "warrant/merkle.py", '        adjacent = ((b is None and a is not None and a["i"] == 0) or (a is None and b is not None and b["i"] == n - 1)\n                    or (b is not None and a is not None and a["i"] == b["i"] + 1))\n', '        adjacent = True\n', VERIFY, ["WT2"]),
    ("WM5", "warrant/merkle.py", '            if not ok or kb is None or not kb < key:\n', '            if not ok or kb is None:\n', VERIFY, ["WT2"]),
    ("WM6", "warrant/merkle.py", '        if r.get("kind") in SAID and S.hex64(t):\n', '        if r.get("kind") == "attest" and S.hex64(t):\n', VERIFY, ["WT2", "WT4"]),
    ("WM7", "warrant/snapshot.py", '        bad = holds(old, now)\n        if bad:\n            raise Failed(*bad[0])\n', '', VERIFY, ["WT3"]),
    ("WM9", "warrant/verify.py", '    if actor not in (profile.get("roles", {}).get(WITNESS_ROLE) or []):\n', '    if False:\n', VERIFY, ["WT4"]),
    ("WM10", "warrant/verify.py", '        if extends not in chain:\n', '        if False:\n', VERIFY, ["WT5"]),
    ("WM11", "warrant/verify.py", '    if (ans.get("absence") or {}).get("equivocation"):\n        return 4\n', '', VERIFY, ["WT5"]),
    ("WM12", "warrant/verify.py", '        ans["rely"] = ans["rely"] and ans["absence"]["holds"]\n', '', VERIFY, ["WT4"]),
    ("WM13", "warrant/verify.py", '        proof = M.unpack(doc["said"], i, b["index"], size) if type(size) is int else None\n', '        proof = M.unpack(doc["said"], i, b["index"], size + 1) if type(size) is int else None\n', VERIFY, ["WT4"]),
    ("WM14", "warrant/merkle.py", '            if not (isinstance(said, list) and hashlib.sha256(C.canon(said)).digest() == data[32:]\n', '            if not (isinstance(said, list)\n', VERIFY, ["WT2"]),
    ("WM15", "warrant/merkle.py", '        adjacent = ((b is None and a is not None and a["i"] == 0) or (a is None', '        adjacent = ((b is None and a is not None) or (a is None', VERIFY, ["WT2"]),
    ("WM16", "warrant/merkle.py", 'or (a is None and b is not None and b["i"] == n - 1)\n', 'or (a is None and b is not None)\n', VERIFY, ["WT2"]),
    ("WM17", "warrant/verify.py", '        out["missing"] += [x for _, x in said if x not in admitted and not own_key(x)]\n', '        out["missing"] += [x for _, x in said if x not in snap.lines]\n', VERIFY, ["WT7"]),
    ("WM18", "warrant/verify.py", '        return bool(envs) and envs[0]["record"]["actor"] not in trust.get("keys", {}) and not R.named_key(envs[0]["record"])\n', '        return bool(envs)\n', VERIFY, ["WT7"]),
    ("WM19", "warrant/snapshot.py", '    lines = lambda snap: {C.canon(e) for envs in snap.lines.values() for e in envs}\n', '    lines = lambda snap: {C.canon({"record": e["record"], "sig": None}) for envs in snap.lines.values() for e in envs}\n', VERIFY, ["WT3"]),
    ("WM20", "warrant/merkle.py", '                or (size is not None and n != size)):\n', '                or False):\n', VERIFY, ["WT2"]),
    ("WM21", "warrant/merkle.py", '    if not (type(size) is int and type(i) is int and 0 <= i < size', '    if not (isinstance(size, int) and isinstance(i, int) and 0 <= i < size', VERIFY, ["WT1"]),
    ("WM22", "warrant/snapshot.py", '    bad = [(k, f"{k} {b.get(k)} where the store at {b[\'commit\'][:12]} gives {r[k]}") for k in ("records", "index") if b.get(k) != r[k]]\n', '    bad = []\n', VERIFY, ["WT9"]),
    ("WM23", "warrant/anchor.py", '    gone = sorted(have - now)\n    if gone:', '    gone = sorted(have - now)\n    if False:', VERIFY, ["AN1"]),
    ("WM24", "warrant/anchor.py", '                     "missing": sorted((have or set()) - now), "problem": why})', '                     "missing": [], "problem": why})', VERIFY, ["AN1"]),
    ("WM25", "warrant/anchor.py", "        if M.root([bytes.fromhex(i) for i in sorted(have)]) != b[\"records\"] or len(have) != b[\"size\"]:", "        if False:", VERIFY, ["AN2"]),
    ("WM26", "warrant/anchor.py", '    if own == store:', '    if False:', VERIFY, ["AN2"]),
    ("WM27", "warrant/anchor.py", '    added = repo.store.put_blob(b"".join(bytes.fromhex(i) for i in sorted(now - have)))', '    added = repo.store.put_blob(b"".join(bytes.fromhex(i) for i in sorted(now)))', VERIFY, ["AN1"]),
    ("WM28", "warrant/anchor.py", '    one = sorted({r["actor"] for r in rows if set(trust.get("keys", {}).get(r["actor"], [])) & keys})', '    one = []', VERIFY, ["AN2"]),
    ("WM29", "warrant_agent/rely.py", "    if why:\n        answered = [dict(x, verdict=\"DO NOT RELY\", reliance_basis=\"none\", why=why) for x in answered]", "    if False:\n        answered = []", VERIFY, ["AN3"]),
    ("WM30", "warrant_agent/rely.py", ' + [(a, "publisher") for a in declared_anchors(ws.doc) if a not in anchors]', "", VERIFY, ["AN3"]),
    ("WM31", "warrant_agent/rely.py", '    bad = [r for r in rows for a in r.get("anchors", []) if a["missing"] or a["problem"]]', '    bad = [r for r in rows for a in r.get("anchors", []) if a["problem"]]', VERIFY, ["AN3"]),
    ("WM32", "warrant_agent/rely.py", '            out.append(dict(row, not_read=f"{e.code}: {e}"))\n            continue', '            raise', VERIFY, ["AN4"]),
    ("WM33", "warrant_agent/rely.py", "res = AN.against(rb, b.blob, b.doc[\"trust\"], ident, ws.own, ws.doc[\"trust\"])", "res = AN.against(rb, b.blob, b.doc[\"trust\"], ident, set(rb[\"_recs\"]), ws.doc[\"trust\"])", VERIFY, ["AN3"]),
    ("WM34", "warrant_agent/anchor.py", "            elif commit:\n", "            elif False:\n", VERIFY, ["AN5"]),
    ("WM35", "warrant_agent/anchor.py", "            url = RM._checked(address(of), set(allow))", "            url = RM._checked(address(of), set(allow) | {\"127.0.0.1\"})", VERIFY, ["AN5"]),
    ("WM36", "warrant_agent/anchor.py", "        return (commit or \"\", snap, *AN.identity_of(snap, ws.doc), ws.doc[\"trust\"])", "        return (url, snap, *AN.identity_of(snap, ws.doc), ws.doc[\"trust\"])", VERIFY, ["AN5"]),
    ("WM37", "warrant/anchor.py", '"quorum": {E.SCHEMA_AUTHOR: 1}', '"quorum": {E.SCHEMA_AUTHOR: 2}', VERIFY, ["AN7"]),
    ("WM38", "warrant/anchor.py", '    if dot.exists() or dot.is_symlink():', '    if False:', VERIFY, ["AN7"]),
    ("WM39", "warrant/anchor.py", '    sub.add_parser("check")\n', '', VERIFY, ["AN8"]),
    ("WM40", "warrant/ots.py", '    if not data.startswith(OTS_MAGIC):\n        raise ProofError("missing OpenTimestamps v1 magic header")', '    if False:\n        raise ProofError("missing OpenTimestamps v1 magic header")', VERIFY, ["PA2"]),
    ("WM41", "warrant/ots.py", '    if initial != bytes.fromhex(expected_digest_hex):\n        raise ProofError("proof initial digest does not match expected root")', '    if False:\n        raise ProofError("proof initial digest does not match expected root")', VERIFY, ["PA2", "PA3"]),
    ("WM42", "warrant/ots.py", '    if cur.remaining() != 0:\n        raise ProofError(f"{cur.remaining()} trailing byte(s) after proof")', '    if False:\n        raise ProofError("ignored")', VERIFY, ["PA2"]),
    ("WM43", "warrant/public_anchor.py", '        rows.append({\n            "lineage": L,\n            "actor": rec["actor"],\n            "records": body.get("records"),\n            "matches_current": body.get("records") == current,\n            "log": body.get("log"),\n            "calendar": body.get("calendar"),\n            "bitcoin_height": body.get("bitcoin_height"),\n            "verified": verified,\n            "problem": problem,\n        })', '        rows.append({\n            "lineage": L,\n            "actor": rec["actor"],\n            "records": body.get("records"),\n            "matches_current": body.get("records") == current,\n            "log": body.get("log"),\n            "calendar": body.get("calendar"),\n            "bitcoin_height": body.get("bitcoin_height"),\n            "verified": verified,\n            "problem": None,\n        })', VERIFY, ["PA3"]),
    ("WM44", VF, '        ans["rely"] = ans["rely"] and pa["holds"]', '        ans["rely"] = ans["rely"]', VERIFY, ["VA1"]),
    ("WM45", VF, '        ans["rely"] = ans["rely"] and anc["holds"]', '        ans["rely"] = ans["rely"]', VERIFY, ["VA2", "VA3"]),
    ("WM46", VF, '            "held": len(have or ()), "missing": sorted((have or set()) - now_ids), "problem": why,', '            "held": len(have or ()), "missing": [], "problem": why,', VERIFY, ["VA2"]),
    ("WM47", VF, '        anc_view = E.View(anc_snap, trust, profile)', '        anc_view = E.View(anc_snap, doc.get("trust", trust), doc.get("profile", profile))', VERIFY, ["VA3"]),
    # the harness itself (tests/mutants.py, tests/world.py): what every KILLED above rests on
    ("T199", "tests/mutants.py", '    if not cases or not all(homes):\n        return None', '    if not cases or not all(homes):\n        return ["main"]', TOOLS, ["HM2"]),
    ("T200", "tests/world.py", '            sys.stdout.flush()\n            os._exit(1)\n', '            pass\n', TOOLS, ["HM3"]),
    ("T201", "tests/world.py", '    if unknown:\n        print(f"NO_SUCH_SECTION {unknown}", flush=True)\n        return 2\n', '', TOOLS, ["HM3"]),
    ("T202", "tests/mutants.py", 'add("main" if not sec or where == "main" else where)\n', 'add("main")\n', TOOLS, ["HM1"]),
    ("T203", "tests/mutants.py", '        refused += combinations(rows, ids, where, places)\n', '', TOOLS, ["HM4"]),
    ("T204", "tests/mutants.py", '\n            if rc != 0:                      # red, or past the timeout', '\n            if rc:                      # red, or past the timeout', TOOLS, ["HM1", "HM5"]),
    ("T205", "tests/mutants.py", 'if s and len(s) > 1})\n', 'if s and len(s) > 2})\n', TOOLS, ["HM4"]),
    ("T250", "warrant/graph.py", '        if v is None or v in acted or nodes[v]["actor"] == actor:\n', '        if v is None or nodes[v]["actor"] == actor:\n', TOOLS, ["FA3"]),
    ("T251", "warrant/graph.py", '        if v is None or v in acted or nodes[v]["actor"] == actor:\n', '        if v is None or v in acted:\n', TOOLS, ["FA2"]),
    ("T252", "warrant/gate.py", '        elif isinstance(o, dict) and isinstance(o.get("for"), str) and o["for"] == actor:\n', '        elif False:\n', TOOLS, ["FA1"]),
    ("T253", "warrant/gate.py", '        if v in acted or _recs(rep)[v]["actor"] == actor:\n            continue\n', '', TOOLS, ["FA2"]),
    ("T254", "warrant_agent/api.py", 'G.frontier(rep, profile, actor, view.recs), {"op": op', 'G.frontier(rep, profile, actor), {"op": op', TOOLS, ["FA1"]),
    # the gate's receipt (warrant/receipt.py): filed only when the gate's account, GitHub's pull request and its merge commit agree
    ("T255", "warrant/receipt.py", ' and pull.get("merge_commit_sha") == m and', ' and', TOOLS, ["RC3"]),
    ("T256", "warrant/receipt.py", ' and pull["head"].get("sha") == tip):', '):', TOOLS, ["RC3"]),
    ("T257", "warrant/receipt.py", 'and [p.get("sha") for p in parents] == [base, tip]):', 'and sorted(p.get("sha") for p in parents) == sorted([base, tip])):', TOOLS, ["RC3"]),
    ("T258", "warrant/receipt.py", '    if how == "hand":\n', '    if False:\n', TOOLS, ["RC3"]),
    ("T259", "warrant/receipt.py", '    if how == "revert":\n', '    if False:\n', TOOLS, ["RC3"]),
    ("T260", "warrant/receipt.py", '    if not S.hex64(v):\n', '    if not v:\n', TOOLS, ["RC3"]),
    ("T261", "warrant/receipt.py", 'set(keys) == {ACTOR} and', 'ACTOR in keys and', TOOLS, ["RC4"]),
    ("T262", "warrant/receipt.py", ' and doc["profile"].get("roles") == {}):', '):', TOOLS, ["RC4"]),
    ("T263", "warrant/receipt.py", '    if had is not None:\n        return dict(out, filed=had, already=True)\n', '', TOOLS, ["RC1"]),
    ("T264", "warrant/gate.py", ' "base": base, "version": rid,', ' "base": base,', GATE, ["E27"]),
    ("T265", "warrant/gate.py", '    if path and merged and merged["merged"]:\n', '    if path and merged:\n', GATE, ["E97"]),
    ("T266", "warrant/receipt.py", 'if basis[i] == "SIGNED" and recs[i]["actor"] == ACTOR}', 'if recs[i]["actor"] == ACTOR}', TOOLS, ["RC6"]),
    ("T267", "warrant/receipt.py", 'if basis[i] == "SIGNED" and recs[i]["actor"] == ACTOR}', 'if basis[i] == "SIGNED"}', TOOLS, ["RC6"]),
    ("T268", "warrant/receipt.py", '    recs, basis, _, _ = _authentic(snap, trust, None)\n    if set(snap.lines)', '    recs, basis, _, _ = _authentic(snap, trust, None)\n    if set()', TOOLS, ["RC6"]),
    ("T269", "warrant/receipt.py", '!= ("attest", [body["target"]], body):', '!= ("attest", [body["target"]], dict(r["body"])):', TOOLS, ["RC6"]),
    ("T270", "warrant/shapes.py", '    if not all(assigned14(ord(c)) for c in v):\n', '    if False:\n', SHAPES_TEST, ["S9"]),
    ("T271", "warrant/shapes.py", '    return i >= 0 and cp <= _U14[i][1]\n', '    return i >= 0\n', SHAPES_TEST, ["S9"]),
    ("T272", "warrant/shapes.py", '    if not all(assigned14(ord(c)) for c in v):\n        return "must use only code points assigned in Unicode 14.0.0"\n    if not unicodedata.is_normalized("NFC", v):\n        return "must be in Unicode NFC"\n', '    if not unicodedata.is_normalized("NFC", v):\n        return "must be in Unicode NFC"\n    if not all(assigned14(ord(c)) for c in v):\n        return "must use only code points assigned in Unicode 14.0.0"\n', SHAPES_TEST, ["S9"]),
    ("T273", "warrant_agent/api.py", 'data = G.grounded(rep, i, view.recs) if op == "grounded" else getattr(G, op)(rep, i)', 'data = getattr(G, op)(rep, i)', AGENT, ["A44"]),
    ("T274", "warrant/graph.py", '    recs = recs if recs is not None else rep.get("_recs") or {}\n\n    def grounds(v):', '    recs = rep.get("_recs") or {}\n\n    def grounds(v):', AGENT, ["A44"]),
    ("T275", "warrant/drift.py", '        rep["lineages"][L]["reliance"] = PINS_NOT_CHECKED\n', '        pass\n', AGENT, ["A45"]),
    ("T276", "warrant_agent/api.py", '    D.reading(rep, ws.repo)\n    del rep["_recs"]', '    D.gate(rep, ws.repo) if ws.repo else None\n    del rep["_recs"]', AGENT, ["A45"]),
    ("T277", "warrant/drift.py", 'if done.get(lin["effective"]) and not (lin["schema"] == C.CLAIM and L not in live)}', 'if done.get(lin["effective"])}', AGENT, ["A45"]),
    ("T278", "warrant/roadmap.py", '    schema = OBLIGATION2 if OBLIGATION2 in rep["schemas"] else OBLIGATION\n', '    schema = OBLIGATION\n', TOOLS, ["P05"]),
    ("T279", "warrant/roadmap.py", '    g = rep["_recs"][rep["schemas"][schema]]["body"]["states"].get(state) if schema in rep["schemas"] else None\n', '    g = None\n', TOOLS, ["P05"]),
    ("T280", "warrant/gate.py", 'due_for(rep, self.profile, actor, ("goal@1", "obligation@1", "obligation@2"))', 'due_for(rep, self.profile, actor, ("goal@1", "obligation@1"))', GATE, ["E98"]),
    ("T281", "warrant/graph.py", '    if len(roots) != 1:\n', '    if not roots:\n', TOOLS, ["ID1"]),
    ("T282", "warrant/graph.py", '    roots = sorted(L for L, lin in rep["lineages"].items() if lin["schema"] == RULES)\n', '    roots = sorted(rep["lineages"])[:1]\n', TOOLS, ["ID1"]),
    ("T283", "warrant/across.py", '            self.identity = G.identity(self.rep, snap)["identity"]\n', '            self.identity = None\n', AGENT, ["X04b"]),
    ("T284", "warrant/graph.py", '    if not any(_self_signed(root, env) for env in snap.lines.get(root, [])):\n', '    if False:\n', TOOLS, ["ID2"]),
    ("T285", "warrant/graph.py", '    keys = keys.get(rec.get("actor")) if isinstance(keys, dict) else None\n', '    keys = sum(keys.values(), []) if isinstance(keys, dict) else None\n', TOOLS, ["ID2"]),
    ("T286", "warrant/resolve.py", '            self.identity = H.identity_of(store_path, trust, profile, snap=self.snap)\n', '            self.identity = None\n', TOOLS, ["RV3"]),
    ("T407", "warrant/home.py", "    if key in _IDENTITY_CACHE:", "    if False:", TOOLS, ["RV7"]),
    ("T408", "warrant/home.py", "    key = (snap.digest, C.doc_id(trust), C.doc_id(profile))", "    key = (snap.digest,)", TOOLS, ["RV7"]),
    ("T287", "warrant/home.py", '        row.update({"same": same} if same else {})\n', '        pass\n', TOOLS, ["RV3"]),
    ("T288", "warrant/home.py", '            row["identity"] = identity_of(store_of(doc, name), trust, profile)\n', '            row["identity"] = None\n', TOOLS, ["RV3"]),
    ("T297", "warrant/graph.py", '    return {"root": rep["snapshot"], "challenges": counted_against(rep, target)}', '    return {"root": rep["snapshot"], "challenges": []}', AGENT, ["A46"]),
    ("T298", "warrant_agent/api.py", '    if kind == "attest" and body.get("verdict") == "accept" and req.get("schema") is None:\n', '    if False:\n', AGENT, ["A46"]),
    ("T299", "warrant/graph.py", '"unseen": [c for c in counted_against(rep, t) if c not in listed]}', '"unseen": counted_against(rep, t)}', AGENT, ["A47"]),
    ("T300", "warrant/cli.py", '    if body.get("verdict") != "accept":\n        return body\n    store = store_dir(a)\n', '    return body\n    store = store_dir(a)\n', AGENT, ["R01"]),
    ("T301", "warrant/graph.py", 'if x["target"] == target and x["counted"])', 'if x["target"] == target)', AGENT, ["A46"]),
    ("T302", "warrant/graph.py", '    return out if len(C.canon(out)) <= R.BODY_MAX else body\n', '    return out\n', AGENT, ["A49"]),
    ("T303", "warrant_agent/api.py", ' and body.get("verdict") == "accept" and req.get("schema") is None:', ' and body.get("verdict") == "accept":', AGENT, ["A48"]),
    ("T292", "warrant/graph.py", 'if rel == "attest" and nodes[a]["actor"] == actor and body.get("verdict") == DECLINE:', 'if rel == "attest" and nodes[a]["actor"] == actor:', TOOLS, ["FA4"]),
    ("T293", "warrant/graph.py", '"reason": reason if isinstance(reason, str) and reason.strip(BLANK) else None})', '"reason": reason})', TOOLS, ["FA4"]),
    ("T290", "warrant_agent/overlay.py", '    return f"rules@1:{i}" if i else name\n', '    return name\n', AGENT, ["OV7"]),
    ("T291", "warrant_agent/overlay.py", '        keyed.setdefault(key(n, identities), set()).update(s.lines)\n', '        keyed.setdefault(n, set()).update(s.lines)\n', AGENT, ["OV7"]),
    ("T296", "warrant/gate.py", '        if len(parents) != 2 or _bot_merge(root, x):\n', '        if len(parents) != 2:\n', GATE, ["E72b"]),
    ("T310", "warrant/shapes.py", '    if any(control14(ord(c)) for c in v):\n', '    if any(unicodedata.category(c) == "Cc" and ord(c) != 0x85 for c in v):\n', SHAPES_TEST, ["S10"]),
    ("T311", "warrant/shapes.py", '    if ord(v[0]) in SPACE14 or ord(v[-1]) in SPACE14:\n', '    if ord(v[0]) in SPACE14:\n', SHAPES_TEST, ["S10"]),
    ("T312", "warrant/shapes.py", 'SPACE14 = frozenset((0x20, 0xA0, 0x1680, *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F, 0x3000))', 'SPACE14 = frozenset((0x20, 0xA0, 0x1680, *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F))', SHAPES_TEST, ["S10"]),
    ("T313", "warrant/across.py", 'f"rules@1:{self.identity}/{C.doc_id(self.reading_of())}"', 'f"rules@1:{self.identity}"', TOOLS, ["RV5"]),
    ("T314", "warrant/graph.py", '    if "schema/author" not in roles:\n        return []\n    return [{"version": i, "name": p["name"]}', '    return [{"version": i, "name": p["name"]}', TOOLS, ["SD3"]),
    ("T315", "warrant_agent/api.py", '            cap["grounded"] = {"grounded": g["grounded"],', '            cap["grounded"] = {"grounded": True,', AGENT, ["A50"]),
    ("T316", "warrant_agent/api.py", '            if "drift" in lin:\n                cap["drift"] = lin["drift"]\n', '', TOOLS, ["DR1"]),
    ("T317", "warrant/cli.py", '            out.append(dict(b, revertable=why is None,', '            out.append(dict(b, revertable=True,', TOOLS, ["ST1"]),
    ("T318", "warrant/review.py", '    joins = CH.join_records(repo.view(), a.actor)\n', '    joins = []\n', TOOLS, ["R01c"]),
    ("T319", "warrant/across.py", '        return {"trust": self.view.trust, "profile": self.view.profile, "checkout": self.rep.get("checkout")}', '        return {"trust": self.view.trust, "profile": self.view.profile}', TOOLS, ["RV6"]),
    ("T320", "warrant/across.py", 'dict(query, page={"offset": q.get("offset", 0), "budget": budget})', 'query', AGENT, ["X15b"]),
    ("T321", "warrant/graph.py", '    out += [f"  {q(a)} -> {q(b)} [label={q(rel)}];" for a, rel, b in graph["edges"]]\n', '', TOOLS, ["DR25b"]),
    ("T322", "warrant_agent/api.py", '    data = G.impact(*reps) if op == "impact" else G.delta(*reps)', '    data = G.impact(*reps)', AGENT, ["A51"]),
    ("T323", "warrant/review.py", '        base, head = (git(root, "rev-parse", "--verify", f"{x}^{{commit}}") for x in (base, head or "HEAD"))', '        base, head = (git(root, "rev-parse", "--verify", f"{x}^{{commit}}") for x in (head or "HEAD", base))', AGENT, ["A51"]),
    ("T324", "warrant/views.py", '        a = G.answer(rep, {"op": "view", "name": n}, None, code)', '        a = G.answer(rep, {"op": "view"}, None, code)', TOOLS, ["DR25c"]),
    ("T325", "warrant/graph.py", '"rests_on_it": rests, "complete": w["complete"]})', '"rests_on_it": rests, "complete": True})', TOOLS, ["DR17b"]),
    ("T326", "warrant_agent/api.py", '        data, query = (G.dot(rep["graph"]) if fmt == "dot" else rep["graph"]), {"op": op, "format": fmt}', '        data, query = G.dot(rep["graph"]), {"op": op, "format": fmt}', AGENT, ["A51"]),
    ("T327", "tools/graph.py", 'G.dot(rep["graph"]) if fmt == "dot" else rep["graph"]', 'G.dot(rep["graph"])', TOOLS, ["DR25b"]),
    ("T328", "warrant/review.py", '            print(f"not run {c[:12]} on {h[:12]}: this checkout holds another head\'s code (no observation here)", flush=True)\n', '', TOOLS, ["R08c"]),
    ("T332", "warrant/sources.py", '    mine = [ln + b"\\n" for ln in lines if _actor(ln) in source["actors"]]', '    mine = [ln + b"\\n" for ln in lines]', TOOLS, ["SR2"]),
    ("T333", "warrant/sources.py", '        lines |= set(got)\n', '', TOOLS, ["SR1"]),
    ("T334", "warrant/sources.py", '    if commit is None:\n        return None, [], {}, 0\n', '    if commit is None:\n        return "", [], {}, 0\n', TOOLS, ["SR3"]),
    ("T335", "warrant/sources.py", ' and ".." not in x["ref"]', '', TOOLS, ["SR4"]),
    ("T336", "warrant/repo.py", '            snap, _ = SRC.with_sources(self.root, self.store.snapshot(), SRC.config_doc(self.root),\n                                       trust=trust, profile=profile)', '            snap = self.store.snapshot()', TOOLS, ["SR1"]),
    ("T337", "warrant/sources.py", '["refs/remotes/origin/" + ref[len("refs/heads/"):]] if ref.startswith("refs/heads/") else []', '[]', TOOLS, ["SR5"]),
    ("T338", "warrant/repo.py", '        dest = self.store if into is None else Store(Path(into))', '        dest = self.store', TOOLS, ["SR6"]),
    ("T339", "warrant/store.py", ', key=_line_id), {}) if beside else snap, trust, actor)', ', key=_line_id), {}) if False else snap, trust, actor)', TOOLS, ["SR6"]),
    ("T340", "warrant/claims.py", '        recs = joins + recs\n', '', TOOLS, ["C30"]),
    ("T341", "warrant/claims.py", '    rep = repo.report(repo.store.snapshot())     # this store', '    rep = repo.report()     # this store', TOOLS, ["C31"]),
    ("T342", JCS, 'not (_SURROGATE.search(k) or _ASTRAL.search(k))', 'not _SURROGATE.search(k)', CORE, ["K40"]),
    ("T343", JCS, '        return -MAX_INT <= v <= MAX_INT\n', '        return True\n', CORE, ["K40"]),
    ("T344", JCS, '        return v.isascii() or not _SURROGATE.search(v)\n', '        return True\n', CORE, ["K40"]),
    ("T345", JCS, '    if depth > MAX_DEPTH:\n        return False\n    t = type(v)', '    t = type(v)', CORE, ["K40"]),
    ("T329", "warrant/cli.py", '                guard = s["states"].get(body.get("state"))\n', '                guard = None\n', TOOLS, ["FC1"]),
    ("T330", "warrant/cli.py", '        print(out["record"])                # --id', '        print(json.dumps(out))                # --id', TOOLS, ["FC1"]),
    ("T331", "warrant/cli.py", '+ (f", waits for {\'; \'.join(g[\'waiting\'])}" if g["waiting"] else "")', '+ ""', TOOLS, ["FC2"]),
    ("T307", "warrant/drift.py", '    d = drift(rep, root, at, since=False)\n', '    d = drift(rep, root, at)\n', TOOLS, ["DR33"]),
    ("T308", "warrant/drift.py", '        if rule == C.CLOSURE and since:\n', '        if rule == C.CLOSURE:\n', TOOLS, ["DR33"]),
    ("T309", "warrant/pins.py", '    if not since:\n        return ("CHANGED", p, "") if now else ("GONE", p, "")\n', '', TOOLS, ["DR33"]),
    ("T304", "warrant/resolve.py", 'out.setdefault(f"rules@1:{p.identity}" if p.identity else p.name, [])', 'out.setdefault(p.name, [])', TOOLS, ["RV4"]),
    ("T370", "warrant/resolve.py", '                if place == "cas/cells":', "                if True:", TOOLS, ["RV6"]),
    ("T371", "warrant/resolve.py", '    return f"minds:{name}" if name else None', "    return None", TOOLS, ["RV6"]),
    ("T418", "warrant/resolve.py", '        got = p.dropped(i)\n        if got:\n            return got', '        got = None\n        if got:\n            return got', TOOLS, ["RV8"]),
    ("T419", "warrant/resolve.py", '        if _sha(data) != i:\n            raise Mismatch(f"git:{self.name}:{commit}^', '        if False:\n            raise Mismatch(f"git:{self.name}:{commit}^', TOOLS, ["RV9"]),
    ("T420", "warrant/resolve.py", '            elif line.startswith("-{") and commit:', '            elif line.startswith("+{") and commit:', TOOLS, ["RV8"]),
    ("T421", "warrant/subscriptions.py", '    if lin.get("schema") != SCHEMA or lin.get("state") != "active" or lin.get("reliance") != "ELIGIBLE":\n        return None', '    if lin.get("schema") != SCHEMA:\n        return None', TOOLS, ["SB2"]),
    ("T422", "warrant/sources.py", '    if trust is not None and profile is not None:\n        srcs = _merge_sources(srcs, SUB.sources_from_store(snap, trust, profile))', '    if False:\n        srcs = _merge_sources(srcs, SUB.sources_from_store(snap, trust, profile))', TOOLS, ["SB1"]),
    ("T423", "warrant/home.py", '    doc, subs = with_store(doc, store_root)', '    doc, subs = doc, {}', TOOLS, ["SB4"]),
    ("T424", "warrant/subscriptions.py", '        for r in sub["roles"]:\n            if r not in entry["roles"]:\n                entry["roles"].append(r)\n        entry["roles"].sort()', '        entry["roles"] = sorted(sub["roles"])', TOOLS, ["SB4"]),
    ("T425", "warrant/subscriptions.py", '    while cand in used:\n        suffix = f"-{n}"\n        cand = f"{base[:max_len - len(suffix)]}{suffix}"\n        n += 1', '    if cand in used:\n        cand = f"{base[:max_len - 2]}-2"', TOOLS, ["SB5"]),
    ("T305", "warrant/across.py", '    readings = united(readings)\n', '', TOOLS, ["RV4"]),
    ("T306", "warrant/across.py", 'identity({x.key: x.rep for x in read}', 'identity({x.name: x.rep for x in read}', TOOLS, ["RV4"]),
    ("T294", "warrant/review.py", '    return DENIED if JAIL_DENIED.search(out) else "no_result"\n', '    return "no_result"\n', TOOLS, ["R03b"]),
    ("T295", "warrant/review.py", '        if verdict == DENIED:\n', '        if False:\n', TOOLS, ["R08b"]),
    # the bridge's workflow step, run as written (BR7): a refused push is tried again from the branch as it is
    ("T239", ".github/workflows/voice-bridge.yml", '          tries=8\n', '          tries=1\n', TOOLS, ["BR7"]),
    ("T240", ".github/workflows/voice-bridge.yml", '            if git -C "$dir" diff --cached --quiet; then break; fi   # this issue was filed by an earlier run\n', '', TOOLS, ["BR7"]),
    ("T241", ".github/workflows/voice-bridge.yml", '            dir="voices-$try"\n', '            dir="voices"\n', TOOLS, ["BR7"]),
    ("T184", "warrant/drift.py", 'if r["kind"] != "attest" or rep["_basis"].get(i) != "SIGNED" or b.get("verdict") != "accept":', 'if r["kind"] != "attest" or b.get("verdict") != "accept":', TOOLS, ["DR31"]),
    ("T185", "warrant/drift.py", '        elif isinstance(b.get("files"), dict) and counted(rep, r):', '        elif False:', TOOLS, ["DR30"]),
    ("T186", "warrant/cli.py", '    if a.as_of is None and Path(store).name == ".warrant":\n        from . import drift as D\n        view = E.View(', '    if False:\n        from . import drift as D\n        view = E.View(', TOOLS, ["DR30"]),
    ("T187", "warrant/cli.py", '    if a.as_of is None and Path(store).name == ".warrant":\n        from . import drift as D\n        rep["_recs"]', '    if a.as_of is None and Path(store).name == ".warrant" and (root / ".warrant" / "claims.json").is_file():\n        from . import drift as D\n        rep["_recs"]', TOOLS, ["DR30"]),
    ("T188", "warrant/drift.py", 'if done.get(lin["effective"]) and not (lin["schema"] == C.CLAIM and L not in live)}', 'if done.get(lin["effective"]) and L in live}', TOOLS, ["DR30"]),
    ("T194", "warrant/drift.py", '        elif isinstance(b.get("files"), dict) and counted(rep, r):', '        elif isinstance(b.get("files"), dict):', TOOLS, ["DR32"]),
    ("T195", "warrant/drift.py", 'and r["actor"] in v.get("accepted_by", [])\n', 'and True\n', TOOLS, ["DR32"]),
    ("T189", "warrant/entry.py", '        elif found.group(0) != marked().rstrip("\\n"):', '        elif False:', TOOLS, ["IN2"]),
    ("T190", "warrant/entry.py", '    if "warrant" not in doc.get("mcpServers", {}):', '    if True:', TOOLS, ["IN3"]),
    ("T191", "warrant/entry.py", '    if f.exists() or f.is_symlink():\n        return []\n', '', TOOLS, ["IN1"]),
    ("T192", "warrant/entry.py", '        if not any(line.strip() == IMPORT for line in text.splitlines()):', '        if True:', TOOLS, ["IN1"]),
    ("T193", "warrant/cli.py", '            if Path(store).name == ".warrant":                             # a repository', '            if True:                             # a repository', TOOLS, ["IN3"]),
    ("T196", "warrant/cli.py", '([] if a.no_mcp else EN.mcp(root))', '(EN.mcp(root) if a.no_mcp else [])', TOOLS, ["IN1", "IN3"]),
    ("T197", "warrant/cli.py", '                         if any(st["roles"].values()) else', '                         if True else', TOOLS, ["IN1"]),
    ("V106", E, ', "unicode": unicodedata.unidata_version}))', '}))', CORE, ["UC1"]),
    ('G159', 'warrant/gate.py', '        if last is None or (last.get("status") == "completed" and last.get("conclusion") in ENDED_WITHOUT_CHECK):\n', '        if last is None:\n', GATE, ['E103']),
    ('G160', 'warrant/gate.py', '    return max(ours, key=lambda r: r.get("id", 0)) if ours else None\n', '    return min(ours, key=lambda r: r.get("id", 0)) if ours else None\n', GATE, ['E103']),
    ('G162', 'warrant/gate.py', '                for wf in stalled(b.gate["required"], gh.checks(head), head):\n', '                for wf in sorted({c["workflow"] for c in b.gate["required"]}):\n', GATE, ['E103']),
    ('G158', 'warrant/gate.py', '            if a.facts.get("revert") and codes & {"CHECK_MISSING", "CHECK_RED"}:\n', '            if "CHECK_MISSING" in codes or "CHECK_RED" in codes:\n', GATE, ['E103']),
    ('G161', 'warrant/gate.py', '            if a.facts.get("revert") and codes & {"CHECK_MISSING", "CHECK_RED"}:\n', '            if a.facts.get("revert") and "CHECK_MISSING" in codes:\n', GATE, ['E103']),
    ('G123', 'warrant/gate.py', '        if codes - HELD:\n            continue\n', '', GATE, ['E93']),
    ('G125', 'warrant/gate.py', '        if not (a.facts.get("verdicts") or a.facts.get("revert")) or a.pr.get("head_repo") != b.repository:\n            continue\n', '        if a.pr.get("head_repo") != b.repository:\n            continue\n', GATE, ['E93']),
    ('G157', 'warrant/gate.py', '        if not (a.facts.get("verdicts") or a.facts.get("revert")) or a.pr.get("head_repo") != b.repository:', '        if not a.facts.get("verdicts") or a.pr.get("head_repo") != b.repository:', GATE, ['E103']),
    ('G147', 'warrant/gate.py', '    for k in brakes(root, b.commit, now, open_only=False):\n        ended', '    for k in brakes(root, b.commit, now):\n        ended', GATE, ['E99']),
    ('G148', 'warrant/gate.py', '    return ((veto_challenge(b, rep, k, now=now, root=root) and timely_veto(root, b, k))', '    return ((veto_challenge(b, rep, k, now=now, root=root))', GATE, ['E99']),
    ('G153', 'warrant/gate.py', '    return k["pr"] in held[0]\n', '    return False\n', GATE, ['E101']),
    ('G155', 'warrant/gate.py', '    if now - k["until"] >= LABEL_RETRY:\n        return False\n', '', GATE, ['E101']),
    ('G156', 'warrant/gate.py', '        except Refused:\n            # the branch is left from an attempt that failed after making it', '        except ValueError:\n            # the branch is left from an attempt that failed after making it', GATE, ['E102']),
    ('G154', 'warrant/gate.py', '    return f"the label {name!r} on #{k[\'pr\']}, put on before its brake ended" if put and max(put) <= k["until"] else None', '    return f"the label {name!r} on #{k[\'pr\']}, put on before its brake ended" if put else None', GATE, ['E101']),
    ('T355', 'warrant/graph.py', '        rests = sorted({lineage_of(rep, n["id"]) for n in w["nodes"]} - {None, L})\n', '        rests = list({lineage_of(rep, n["id"]) for n in w["nodes"]} - {None, L})\n', TOOLS, ['DR17c']),
    ('T354', 'tools/graph.py', '        snap, _ = SRC.with_sources(repo.root, repo.store.snapshot(), SRC.config_doc(repo.root))\n', '        snap = repo.store.snapshot()\n', TOOLS, ['SR8']),
    ('G150', 'warrant/gate.py', ', "dispatch_failed": [], "sources": source_tips(b, gh)}', ', "dispatch_failed": []}', GATE, ['RC14']),
    ('G151', 'warrant/gate.py', '        out[x["name"]] = sha if S.hex_of(sha, 40) else None', '        out[x["name"]] = sha', GATE, ['E100']),
    ('G152', 'warrant/gate.py', '                and isinstance(x.get("ref"), str) and SOURCE_REF.match(x["ref"]) and ".." not in x["ref"]):', '                and isinstance(x.get("ref"), str)):', GATE, ['E100']),
    ('T351', 'warrant/receipt.py', '        body["sources"] = dict(sorted(src.items()))', '        pass', TOOLS, ['RC7']),
    ('T352', 'warrant/receipt.py', '        raise Refused("the gate\'s result names its sources\' tips in no form a receipt states")', '        pass', TOOLS, ['RC7']),
    ('T353', 'warrant_agent/serve.py', '        return files, tips, D.checkout', '        return files, (), D.checkout', TOOLS, ['SR7']),
    ('T350', 'warrant/pins.py', '"log", "--full-history", "-m", "--format=%H", f"{commit}..{head}",\n                          "--", path).splitlines())\n        if S.hex_of(oid, 40):\n            touched |= set(git(root, "log", "--full-history", "-m", "--format=%H",', '"log", "--format=%H", f"{commit}..{head}",\n                          "--", path).splitlines())\n        if S.hex_of(oid, 40):\n            touched |= set(git(root, "log", "--format=%H",', TOOLS, ['DR35']),
    ('P60', 'integrations/warrant-review/waker/waker.py', 'HEX.match(path[len(BLOBS):]) and status == "A" and new_mode == REGULAR):', 'HEX.match(path[len(BLOBS):]) and new_mode == REGULAR):', WAKER, ['W5b']),
    ('V107', 'warrant/verify.py', '            root["lineage"]["reliance"] = "STALE" if eff_pins["verdict"] == "STALE" else "PINS_NOT_CHECKED"\n', '            pass\n', VERIFY, ['VP1', 'U21']),
    ('V109', 'warrant/verify.py', '        elif eff in rep["versions"]:\n', '        elif False:\n', VERIFY, ['VP2']),
    ('V108', 'warrant/verify.py', '        if pins["verdict"] == "NOT_CHECKED":       # no tree', '        if pins["verdict"] == "NOT_CHECKED" and checkout is not None:       # no tree', VERIFY, ['VP1', 'U21']),
    ('T346', 'warrant/cli.py', '        rep["_recs"], rep["_basis"] = view.recs, view.basis\n        D.not_checked(rep)\n        del rep["_recs"], rep["_basis"]\n    if not a.lineage:', '        rep["_recs"], rep["_basis"] = view.recs, view.basis\n        del rep["_recs"], rep["_basis"]\n    if not a.lineage:', VERIFY, ['VP1']),
    ('T347', 'warrant/cli.py', '        rep["_recs"], rep["_basis"] = view.recs, view.basis\n        D.not_checked(rep)\n    brakes', '        rep["_recs"], rep["_basis"] = view.recs, view.basis\n    brakes', VERIFY, ['VP1']),
    ('A211', 'warrant_agent/api.py', '    D.not_checked(rep)               # a package is read', '    pass                             # a package is read', VERIFY, ['VP1']),
    ('T348', 'warrant/drift.py', '        complete = complete and w["complete"]\n', '', TOOLS, ['DR34']),
    ('T349', 'warrant/drift.py', '           "complete": all(s["complete"] for s in stale)}', '           "complete": True}', TOOLS, ['DR34']),
    ("T137", "warrant/graph.py", 'if any(on == x["target"] and v == "reproduces" for on, v, _ in x["replays"]):',
     'if any(v == "reproduces" for on, v, _ in x["replays"]):', TOOLS, ["WL1"]),
    ("A95", "tests/assess_bound.py", "if self.bytes + len(line) > self.limit:", "if self.bytes > self.limit:", AGENT, ["B01"]),
    ("A96", "tests/assess_bound.py", "snap = ws.open().snapshot()", "snap = ST.Store(ws.store).snapshot()", AGENT, ["B02"]),
    ("A97", "warrant_agent/api.py", 'data, query = G.ledger(rep, view.recs), {"op": op}', 'data, query = G.ledger(rep, {}), {"op": op}', AGENT, ["A30"]),
    ("A98", "warrant_agent/api.py", 'if op in ("around", "path", "why", "grounded"):', 'if op in ("around", "path", "why"):', AGENT, ["A30"]),
    ("A99", "warrant_agent/serve.py", 'E = html.escape\n', 'E = lambda s, quote=True: s\n', AGENT, ["SV2"]),
    ("A100", "warrant_agent/serve.py", 'if not secrets.compare_digest(form.get("token", ""), self.token):', 'if False:', AGENT, ["SV4"]),
    ("A101", "warrant_agent/serve.py", 'if self.headers.get("Host") not in hosts:', 'if False:', AGENT, ["SV5"]),
    ('A102', 'warrant_agent/observe.py', '        if not lo <= n <= hi:\n', '        if False:\n', AGENT, ['SV4']),
    ('A103', 'warrant_agent/observe.py', 'return (None, why) if extra is None else ({"target": target, "verdict": kind, **extra}, None)', 'return (None, why) if extra is None else ({"target": target, "verdict": "accept", **extra}, None)', AGENT, ['SV4']),
    ("A104", "warrant_agent/serve.py", 'out.sort(key=lambda x: (-x["at"], x["id"]))', 'out.sort(key=lambda x: (x["at"], x["id"]))', AGENT, ["SV1"]),
    ("A105", "warrant_agent/lens.py", 'r["kind"] == "attest" and r["actor"] == reader and b.get("verdict") == "adopt"', 'r["kind"] == "attest" and b.get("verdict") == "adopt"', AGENT, ["LN2"]),
    ("A106", "warrant_agent/serve.py", """+ (f'<ul class="standing">{rows}</ul>' if held else "")""", '+ ""', AGENT, ["LN4"]),
    ("A107", "warrant_agent/serve.py", 'why = LZ.problem(found[1])', 'why = None', AGENT, ["LN3"]),
    ("A108", "warrant_agent/lens.py", ' or set(card) - CARD_KEYS or ', ' or ', AGENT, ["LN3"]),
    ('A109', 'warrant_agent/lens.py', '                key = (r["at"], depth[i], i)', '                key = (r["at"], -depth[i], i)', AGENT, ['LN1']),
    ("A110", "warrant_agent/serve.py", '    if card["activity"] == "shown":\n        parts += [on_html(rep, x) for x in v["on"]]', '    if True:\n        parts += [on_html(rep, x) for x in v["on"]]', AGENT, ["LN4"]),
    ('A111', 'warrant_agent/observe.py', 'if r["kind"] != "entity" or r.get("schema") != LZ.LENS:', 'if False:', AGENT, ['LN3']),
    ("A112", "warrant_agent/serve.py", 'return [title(r, c, LZ.MAX_NAME * 8) for c, x in sorted(r["challenges"].items()) if x["target"] == lens_id]', 'return []', AGENT, ["LN7"]),
    ("A113", "warrant_agent/lens.py", 'body.get("applies") in (schema, "*")', 'body.get("applies") == schema', AGENT, ["LN8"]),
    ("A114", "warrant_agent/lens.py", '            out |= {(x["id"], "") for x in v["on"]}', '            pass', AGENT, ["LN9"]),
    ('A115', 'warrant_agent/lens.py', 'return found["vanished"], found["appeared"]', 'return found["appeared"], found["vanished"]', AGENT, ['LN9']),
    ("A116", "warrant_agent/serve.py", 'self.send(code, page("Не підписано", f\'<h2>Не підписано</h2><p>{E(out)}</p><p><a href="{E(back)}">назад</a></p>\'))', 'self.send(code, out, TEXT)', AGENT, ["SV5"]),
    ('A117', 'warrant_agent/view.py', 'moved = {"new": (None, True)} if fa is None else {k: (fa[k], fb[k]) for k in fb if fa[k] != fb[k]}', 'moved = {"new": (None, True)} if fa is None else {}', AGENT, ['CH3']),
    ('A118', 'warrant_agent/view.py', '        accounted |= touched[L] | {i for i, _ in diff["appeared"]}\n', '        pass\n', AGENT, ['CH2']),
    ("A119", "warrant_agent/serve.py", '        ok = secrets.compare_digest(form.get("token", ""), self.token)\n        if not ok:', '        if False:', AGENT, ["CH1"]),
    ("A120", "warrant_agent/changes.py", 'lines = [raw for raw in snap.raw if _rid(raw) in keep]', 'lines = list(snap.raw)', AGENT, ["CH3"]),
    ("CM1", "warrant_agent/changes.py", "            fcntl.flock(fd, fcntl.LOCK_EX)", "            pass", AGENT, ["CM1"]),
    ("A121", "warrant_agent/serve.py", 'Repo(self.space.roots[into or store]).file(', 'Repo(self.space.roots[store]).file(', AGENT, ["SV7"]),
    ("A122", "warrant_agent/serve.py", 'v["on"] = sorted(v["on"] + elsewhere.get(v["id"], []), key=lambda x: (x["at"], x["id"]))', 'pass', AGENT, ["SV7"]),
    ("A123", "warrant_agent/serve.py", '"lens": lens_id, "with": self.other_roots(store)}', '"lens": lens_id}', AGENT, ["CH4"]),
    ("A124", "warrant_agent/serve.py", 'if self.mine is not None and self.mine not in self.space.roots:', 'if False:', AGENT, ["CH6"]),
    ("A125", "warrant_agent/serve.py", 'foreign_b=lambda d, n=n: reactions_elsewhere(now, n, d), touched_from_elsewhere=pointing)', 'foreign_b=lambda d, n=n: reactions_elsewhere(now, n, d))', AGENT, ["CH5"]),
    ("A126", "warrant_agent/serve.py", 'foreign_b=lambda d, n=n: reactions_elsewhere(now, n, d),', 'foreign_b=None,', AGENT, ["CH5"]),
    ("A127", "warrant_agent/lens.py", '            if fa[p][k] != fb[p][k]:', '            if False:', AGENT, ["CH7"]),
    ("A128", "warrant_agent/scene.py", '            pos[n["id"]][2] = max(pos[n["id"]][2], pos[n["target"]][2])', '            pass', AGENT, ["SC2"]),
    ("A129", "warrant_agent/scene.py", 'glyph = GLYPH.get(n["kind"], "·")', 'glyph = ""', AGENT, ["SC3"]),
    ("A130", "warrant_agent/scene.py", """(f' · <b data-folded="{folded}">згорнуто {folded} вузлів</b> (бюджет {MAX_NODES})' if folded else "")""", '""', AGENT, ["SC6"]),
    ("A131", "warrant_agent/lens.py", '        if why:\n            return f"scene: {why}"', '        if False:\n            return f"scene: {why}"', AGENT, ["SC4"]),
    ("A132", "warrant_agent/scene.py", '<title>{E(describe(n["id"]))}</title>', '<title>{describe(n["id"])}</title>', AGENT, ["SC7"]),
    ("A133", "warrant_agent/scene.py", 'x = rank[n["id"]] if b["x"] == "time" else i', 'x = i', AGENT, ["SC5"]),
    ("A134", "warrant_agent/serve.py", "    if spoke:\n        who = f'висловились:", "    if True:\n        who = f'висловились:", AGENT, ["SV8"]),
    ('A135', 'warrant_agent/serve.py', '    stores = sorted({store} | {x["store"] for x in items.values() if x.get("store")})', '    stores = [store]', AGENT, ['SV8']),
    ('A136', 'warrant_agent/serve.py', '    saw = sorted({x["sentence"][0] for x in others if _is_view(rep, x)})', '    saw = []', AGENT, ['SV9']),
    ('A137', 'warrant_agent/serve.py', '    spoke = sorted({x["sentence"][0] for x in others if not _is_view(rep, x)})', '    spoke = sorted({x["sentence"][0] for x in others})', AGENT, ['SV9']),
    ('A138', 'warrant_agent/observe.py', '    if lens_id != "builtin" and not S.hex64(lens_id):', '    if False:', AGENT, ['SV9']),
    ("A139", "warrant_agent/serve.py", '    return (max(seen), len(order)) if seen else None', '    return (min(seen), len(order)) if seen else None', AGENT, ["SV9"]),
    ("A140", "warrant_agent/fragile.py", '    return ch["reproduced"] or (ch["counted"] and ch["stands"])', '    return True', AGENT, ["FR2"]),
    ("A141", "warrant_agent/fragile.py", 'any(on == c["target"] and verdict == "reproduces" for on, verdict, _ in c["replays"])', 'any(verdict == "reproduces" for on, verdict, _ in c["replays"])', AGENT, ["FR2"]),
    ("A142", "warrant_agent/fragile.py", '            if a in authors or x["challenge"] is not None:', '            if a in authors:', AGENT, ["FR1"]),
    ("A143", "warrant_agent/fragile.py", 'out.sort(key=lambda r: (-len(r["attention"]["all"]),', 'out.sort(key=lambda r: (len(r["attention"]["all"]),', AGENT, ["FR1"]),
    ('A144', 'warrant_agent/view.py', '    keep = set(snap.lines) - set(drop)\n', '    keep = set(snap.lines)\n', AGENT, ['WI1']),
    ('A145', 'warrant_agent/view.py', '    return C.doc_id(json.loads(json.dumps(core)))', '    return "0" * 64', AGENT, ['WI2']),
    ('A146', 'warrant_agent/view.py', 'standing = [s for s in serve.standing(rep, d) if keep is None or s[0] in kept]', 'standing = serve.standing(rep, d)', AGENT, ['WI3']),
    ('A147', 'warrant_agent/view.py', '        return {i for i, r in rep["_recs"].items() if r["kind"] == "challenge"}', '        return {i for i, r in rep["_recs"].items() if r["kind"] == "attest"}', AGENT, ['WI1']),
    ('A148', 'warrant_agent/observe.py', '"adopt": Kind("прийняв для себе лінзу", "mine", _adopt)', '"adopt": Kind("прийняв для себе лінзу", "record", _adopt)', AGENT, ['LN10']),
    ('A149', 'warrant_agent/serve.py', 'ADAPTER_FILES = sorted(Path(__file__).parent.glob("*.py"))', 'ADAPTER_FILES = [Path(__file__)]', AGENT, ['AU1']),
    ('A150', 'warrant_agent/serve.py', '        return {n: [r["snapshot"], r["trust"], r["profile"]] for n, r in sorted(self.reports().items())', '        return {n: [r["snapshot"]] for n, r in sorted(self.reports().items())', AGENT, ['AU1']),
    ('A151', 'warrant_agent/serve.py', '            + (f\' · <b class="PENDING">лінза не показує тут {hidden}</b> з того, що показала б вбудована\' if hidden else "")', '            + ""', AGENT, ['AU2']),
    ('A152', 'warrant_agent/serve.py', '        return [(n, r["_error"]) for n, r in sorted(self.reports().items()) if "_error" in r]', '        return []', AGENT, ['AU2']),
    ('A153', 'warrant_agent/serve.py', '        moved = [(sc, a, b) for sc, a, b in moved if (a and a[1]) != (b and b[1])]', '        moved = []', AGENT, ['AU3']),
    ('A154', 'warrant_agent/serve.py', "script-src 'none'; form-action", "script-src 'unsafe-inline'; form-action", AGENT, ['SV5']),
    ('A155', 'warrant_agent/overlay.py', '        elif len(distinct) == 1:\n', '        elif True:\n', AGENT, ['OV3']),
    ('A156', 'warrant_agent/overlay.py', '        if actor in keys:\n            continue\n', '        pass\n', AGENT, ['OV3']),
    ('A157', 'warrant_agent/overlay.py', '    lines = sorted({raw for s in snaps.values() for raw in s.raw})', '    lines = sorted(next(iter(snaps.values())).raw)', AGENT, ['OV1']),
    ('A158', 'warrant_agent/overlay.py', '"trust": C.doc_id(trust), "profile": C.doc_id(profile), "code": code})', '"trust": C.doc_id(trust), "code": code})', AGENT, ['OV2']),
    ('A159', 'warrant_agent/serve.py', '        trust, profile, _ = Repo(self.space.roots[self.mine]).config()', '        trust, profile, _ = Repo(self.space.roots[store]).config()', AGENT, ['OV4']),
    ('A160', 'warrant_agent/serve.py', ' if x["lineage"] in base["lineages"]]', ']', AGENT, ['OV5']),
    ('A161', 'warrant_agent/serve.py', '        unnamed = [r for r in asked if not p["roles"].get(r)]', '        unnamed = []', AGENT, ['OV5']),
    ('A162', 'warrant/commons.py', '    if not (isinstance(target, str) and S.hex64(target)):', '    if False:', AGENT, ['CM5']),
    ('A163', 'warrant/commons.py', '    if not 0 < len(statement) <= STATEMENT_MAX:', '    if False:', AGENT, ['CM5']),
    ('A164', 'warrant/commons.py', 'os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)', 'os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)', AGENT, ['CM1']),
    ('A165', 'warrant_agent/observe.py', '    if x["kind"] == "challenge":\n        # a voice', '    if False:\n        # a voice', AGENT, ['CM2']),
    ('A166', 'warrant_agent/serve.py', '    if c.get("outside"):\n        return " · голос ззовні', '    if False:\n        return " · голос ззовні', AGENT, ['CM2']),
    ('A167', 'warrant/commons.py', '        if not is_commons(doc):', '        if False:', AGENT, ['CM6']),
    ('A168', 'warrant/commons.py', '    if store is not None and p.resolve().is_relative_to(Path(store).resolve()):', '    if False:', AGENT, ['CM6']),
    ('A169', 'warrant_agent/serve.py', '    outside = g.get("outside") or []', '    outside = []', AGENT, ['TL1']),
    ('A170', 'warrant_agent/serve.py', '        same = past["snapshot"] == r["body"].get("root")', '        same = True', AGENT, ['TL2']),
    ('A171', 'warrant_agent/serve.py', 'CH.subset(snap, CH.before(snap, r["at"] + 1))', 'CH.subset(snap, CH.before(snap, 10 ** 12))', AGENT, ['TL2']),
    ('A172', 'warrant_agent/serve.py', '            q = dict(q, lens=then[1])', '            q = dict(q)', AGENT, ['TL2']),
    ('A173', 'warrant/commons.py', '    if not (isinstance(name, str) and NAME.match(name)):', '    if False:', AGENT, ['CM6']),
    ('A180', 'warrant_agent/voices.py', '                parent[find(i)] = find(seen[k])', '                pass', AGENT, ['VO1', 'VO4']),
    ('A181', 'warrant_agent/serve.py', 'if min(g["members"]) >= authored and g["keys"] for n', 'if min(g["members"]) >= authored for n', AGENT, ['VO3']),
    ('A182', 'warrant_agent/serve.py', '        return VC.keys_of(trust, actor) if basis.get(i) == "SIGNED" else set()', '        return VC.keys_of(trust, actor)', AGENT, ['VO3']),
    ('A183', 'warrant_agent/voices.py', '            for n, v in sorted(by_name.items()) if len(v) > 1]', '            for n, v in sorted(by_name.items()) if len(v) > 9]', AGENT, ['VO2']),
    ('A184', 'warrant_agent/serve.py', '    elif len(independent) < len(spoke):', '    elif False:', AGENT, ['VO2']),
    ('A185', 'warrant_agent/voices.py', '            for g in gs if not g["keys"]]', '            for g in gs if False]', AGENT, ['VO3']),
    ('A186', 'warrant_agent/contract.py', '    if len(missing) != folded:', '    if len(missing) > folded + 9:', AGENT, ['MC2']),
    ('A187', 'warrant_agent/contract.py', '        folded = max([int(n) for n in _FOLDED.findall(one)] or [0])', '        folded = 0', AGENT, ['MC1']),
    ('A188', 'warrant_agent/contract.py', '    out = [("record", f"{n} {i}") for n, i in sorted(want - got)]', '    out = []', AGENT, ['FC2']),
    ('A189', 'warrant_agent/contract.py', 'if said.get(k, 0) != omit.get(k, 0)]', 'if False]', AGENT, ['FC2']),
    ('A190', 'warrant_agent/contract.py', '            unread.add(n)\n', '', AGENT, ['FC1']),
    ('A191', 'warrant_agent/contract.py', '    out += [("unread", n) for n in sorted(unread - {html.unescape(x) for x in _UNREAD.findall(page)})]', '    out += []', AGENT, ['FC2']),
    ('A192', 'warrant_agent/contract.py', '    if not machines and is_machine(r["actor"]):\n        return "machines"', '    if False:\n        return "machines"', AGENT, ['FC1']),
    ('A193', 'warrant_agent/serve.py', '            omitted["limit"] = len(rows) - self.FEED_LIMIT', '            omitted["limit"] = len(rows)', AGENT, ['FC1']),
    ('A194', 'warrant_agent/serve.py', '                unread.append((n, rep["_error"]))\n', '', AGENT, ['FC1']),
    ('A195', 'warrant_agent/serve.py', '            omitted[why] = omitted.get(why, 0) + 1', '            pass', AGENT, ['FC1']),
    ('A196', 'warrant_agent/scene.py', '" data-n="{E(n["id"])}"><g>', '"><g>', AGENT, ['MC1']),
    ('A197', 'warrant_agent/serve.py', '        h = h.replace(CONTRACT, contract_html(broken, "карта не тримає контракт"), 1)', '        h = h.replace(CONTRACT, "", 1)', AGENT, ['MC2']),
    ('A198', 'warrant_agent/contract.py', 'for k in sorted(set(omit) | set(said)) if', 'for k in sorted(set(omit)) if', AGENT, ['FC3']),
    ('A199', 'warrant_agent/contract.py', '        one = drawn_maps[j] if j < len(drawn_maps) else ""', '        one = page', AGENT, ['MC3']),
    ('A200', 'warrant_agent/serve.py', 'h, 2 if two else 1)', 'h, 1)', AGENT, ['MC3']),
    ('A201', 'warrant_agent/overlay.py', '        if actor in holders:', '        if False:', AGENT, ['OV6']),
    ('A202', 'warrant_agent/overlay.py', '    holders = {a for actors in reader_profile["roles"].values() for a in actors}', '    holders = set()', AGENT, ['OV6']),
    ('A203', 'warrant_agent/work.py', 'if any(k not in b or type(b[k]) is not type(v) or b[k] != v for k, v in where.items()):', 'if False:', AGENT, ['WK1']),
    ("WF1", "warrant_agent/work.py", " or type(b[k]) is not type(v)", "", AGENT, ["WF1"]),
    ("WF2", "warrant_agent/work.py", "    if where is None:", "    if not where:", AGENT, ["WF2"]),
    ("WF3", "warrant_agent/work.py", '    need(leaves is None or isinstance(leaves, bool), "BAD_REQUEST", "leaves is a boolean")',
     "    pass", AGENT, ["WF2"]),
    ('A204', 'warrant_agent/work.py', 'needle, lin_of, rows = text.lower() if text else None, _lineages(rep), []', 'needle, lin_of, rows = text if text else None, _lineages(rep), []', AGENT, ['WK1']),
    ('A205', 'warrant_agent/work.py', '(leaves and (lin is None or not lin["leaf"]))', '(False)', AGENT, ['WK2']),
    ('A206', 'warrant_agent/work.py', 'or not x.get("stands", True) or c in answered:', 'or not x.get("stands", True):', AGENT, ['WK3']),
    ('A207', 'warrant_agent/work.py', '        if nodes.get(v, {}).get("schema") == RV.PR_HEAD:\n            continue\n', '', AGENT, ['WK3']),
    ('A208', 'warrant_agent/work.py', '                evidence.append(L)\n', '', AGENT, ['WK2']),
    ('A209', 'warrant_agent/work.py', '        need(b["prev"] == R.rid(a), "INVALID_RECORD"', '        need(True, "INVALID_RECORD"', AGENT, ['WK4']),
    ('A210', 'warrant_agent/work.py', '        need(r["actor"] == actor, "NOT_PERMITTED"', '        need(True, "NOT_PERMITTED"', AGENT, ['WK4']),
    ('A212', 'warrant_agent/remote.py', '    need(addrs and all(a.is_global for a in addrs), "NOT_PERMITTED",', '    need(True, "NOT_PERMITTED",', AGENT, ['RE4']),
    ('A213', 'warrant_agent/remote.py', '        return None\n\n\ndef _checked', '        return super().redirect_request(*a, **k)\n\n\ndef _checked', AGENT, ['RE4']),
    ('A214', 'warrant_agent/remote.py', '        for h in _maps(lines):', '        for h in []:', AGENT, ['RE5']),
    ('A215', 'warrant_agent/remote.py', '        self._receiver = under.receiver() if under is not None else (self.doc["trust"], self.doc["profile"])', '        self._receiver = (self.doc["trust"], self.doc["profile"])', AGENT, ['RE3']),
    ('A216', 'warrant_agent/remote.py', '            "sources": ws.sources, "sources_not_read": ws.sources_not_read}', '            "sources": ws.sources, "sources_not_read": []}', AGENT, ['RE1']),
    ('A217', 'warrant_agent/remote.py', '        mine = [ln for ln in got if _actor(ln) in x["actors"]]', '        mine = got', AGENT, ['RE6']),
    ('A218', 'warrant_agent/remote.py', '        base = source_base(self.url, commit) if commit else None', '        base = source_base(self.url, x["ref"])', AGENT, ['RE6']),
    ('A219', 'warrant_agent/remote.py', '        if extra:\n            self.snap = Snapshot(', '        if False:\n            self.snap = Snapshot(', AGENT, ['RE6']),
    ('A220', 'warrant_agent/remote.py', '        lines = [x + b"\\n" for x in self._spend(_get(url + FILES[1], self.budget), "its records").split(b"\\n") if x]', '        lines = [x + b"\\n" for x in _get(url + FILES[1], self.budget).split(b"\\n") if x]', AGENT, ['RE7']),
    ('A221', 'warrant_agent/remote.py', '    return api._budget({**api._header(rep), "url": url,', '    return (lambda o, _n: o)({**api._header(rep), "url": url,', AGENT, ['RE7']),
    ('A222', 'warrant_agent/remote.py', '        if isinstance(r, dict) and r.get("kind") == "attest" and r.get("schema") == MIGRATION and S.hex64(t):', '        if r.get("kind") == "attest" and r.get("schema") == MIGRATION and S.hex64(t):', AGENT, ['RE7']),
    ('A223', 'warrant_agent/whatif.py', '    hyp, htrust = CH.subset(snap, set(snap.lines) - set(without)), trust', '    hyp, htrust = snap, trust', AGENT, ['WF1']),
    ('A224', 'warrant_agent/whatif.py', '        if was != now:\n', '        if True:\n', AGENT, ['WF1']),
    ('A225', 'warrant_agent/whatif.py', '    rows.sort(key=lambda x: (-x["changes"], -x["rests_on_it"], x["version"]))', '    rows.sort(key=lambda x: (x["changes"], -x["rests_on_it"], x["version"]))', AGENT, ['WF2']),
    ('A226', 'warrant_agent/whatif.py', '    for x in rep["lineages"][L]["versions"]:\n        out |=', '    for x in [rep["lineages"][L]["leaf"]]:\n        out |=', AGENT, ['WF2']),
    ('A227', 'warrant_agent/whatif.py', '        r = R.record("attest", actor, at, {"target": t, "verdict": "accept"}, refs=[t], prev=prev)', '        r = R.record("attest", actor, at, {"target": t, "verdict": "seen"}, refs=[t], prev=prev)', AGENT, ['WF1']),
    ('A174', 'warrant_agent/contract.py', '        out += [(part, x) for x in sorted(w - g)]', '        out += []', AGENT, ['KC2']),
    ('A175', 'warrant_agent/serve.py', 'len(d["versions"]) > 1 and heads_statement(rep, d)', 'len(d["versions"]) > 1', AGENT, ['KC1']),
    ('A176', 'warrant_agent/serve.py', "            parts.append(f'<div data-f=\"{E(rid)} {E(k)}\">{drawn}</div>')", '            parts.append(drawn)', AGENT, ['KC1']),
    ('A177', 'warrant_agent/serve.py', '    if not broken:\n        return ""\n    names =', '    if True:\n        return ""\n    names =', AGENT, ['KC2']),
    ('A178', 'warrant_agent/serve.py', '    if isinstance(v, list):\n        return head + _ul(', '    if isinstance(v, list) and form != "list":\n        return None\n    if isinstance(v, list):\n        return head + _ul(', AGENT, ['KC1']),
    ('A179', 'warrant_agent/contract.py', '    if (a.store or not a.feed) and a.store not in space.roots:', '    if False:', AGENT, ['KC3']),
    ("A93", "warrant/roadmap.py", '"evidence": sorted(a.evidence), "refs": a.ref,', '"evidence": sorted(a.evidence), "refs": [],', AGENT, ["R01"]),
    ("A94", "warrant/roadmap.py", 'lineage=rep["lineages"][L]["leaf"], refs=[*a.evidence, *a.requires] + ([body["answers"]] if body["answers"] else [])', 'lineage=rep["lineages"][L]["leaf"], refs=[*a.evidence, *a.requires]', AGENT, ["R01"]),
    # the merge gate (warrant/gate.py)
    ("G1", "warrant/gate.py", "    if b.gate[\"hold_label\"] in pr[\"labels\"]:", "    if False:", GATE, ["E02"]),
    ("G2", "warrant/gate.py", "        if before - after:\n", "        if False:\n", GATE, ["E06"]),
    ("G23", "warrant/gate.py", "    extra, lines, blobs = tail(root, caught_up(root, x, head, b.commit), head)",
     "    extra, lines, blobs = tail(root, x, head)", GATE, ["E29"]),
    ("G24", "warrant/gate.py", "    except (subprocess.CalledProcessError, IndexError):\n        return x\n\n\ndef owner_paths",
     "    except IndexError:\n        return x\n\n\ndef owner_paths", GATE, ["E31"]),
    ("G25", ".warrant/merge.json", '      "warrant/keys.py",\n', "", GATE, ["E32"]),
    ("G26", ".warrant/merge.json", '      "warrant/__init__.py",\n', "", GATE, ["E32"]),
    # R-GATE-CLOSURE: what the interpreter could load in a listed module's place (gate.loadable)
    ("G27", "warrant/gate.py", 'if first == "__pycache__" or first in names or (not deeper', 'if first == "__pycache__" or (not deeper', GATE, ["E36"]),
    ("G28", "warrant/gate.py", 'or (not deeper and any(_module_file(first, n) for n in names)):', 'or False:', GATE, ["E37"]),
    ("G29", "warrant/gate.py", 'if first == "__pycache__" or first in names or (not deeper', 'if first in names or (not deeper', GATE, ["E38"]),
    ("G30", "warrant/gate.py", 'or (status == "A" and first.endswith(MODULE_SUFFIXES))):', 'or False):', GATE, ["E39"]),
    ("G31", "warrant/gate.py", 'if deeper and (written.split("/")[d.count("/") + 1 if d else 0] not in were\n                       or (status', 'if deeper and ((status', GATE, ["E40"]),
    ("G42", "warrant/gate.py", 'written.split("/")[d.count("/") + 1 if d else 0] not in were', 'first not in {folded(w) for w in were}', GATE, ["E40"]),
    ("G44", "warrant/gate.py", "        except UnicodeDecodeError:          # Git holds paths as bytes: a base tree",
     "        except KeyError:          # Git holds paths as bytes: a base tree", GATE, ["E52"]),
    ("G45", "warrant/gate.py", '    if len(families) < w["families"]:', '    if False:', GATE, ["E53"]),
    ("G46", "warrant/gate.py", ' | ({rep["_recs"][lin["leaf"]]["actor"]} & acceptors)', '', GATE, ["E54"]),
    ("G47", "warrant/gate.py", '    if veto and not any(r[0] == "OWNER_VETO" for r in a.reasons):', '    if False:', GATE, ["E55"]),
    ("G48", "warrant/gate.py", 'if done is None or now - done < w["window_hours"] * 3600:', 'if done is None:', GATE, ["E54"]),
    ("G49", "warrant/gate.py", 'if done is None or now - done < w["window_hours"] * 3600:', 'if done is not None and now - done < w["window_hours"] * 3600:', GATE, ["E54"]),
    ("G50", "warrant/gate.py", 'solo_left is not None and solo_left <= 0)', 'solo_left is not None)', GATE, ["E56"]),
    ("G51", "warrant/gate.py", 'bool(families and not blocking and solo_left', 'bool(families and solo_left', GATE, ["E56"]),
    ("G52", "warrant/gate.py", '    if set(w["paths"]) & set(owner):', '    if False:', GATE, ["E58"]),
    ("G53", "warrant/gate.py", 'set(GATE_FIELDS) <= set(doc) <= set(GATE_FIELDS) | {*TIERS, SOLO, PRESENCE, AFTER, ACTOR_FAMILIES}', 'set(doc) == set(GATE_FIELDS)', GATE, ["E53"]),
    ("G54", "warrant/gate.py", 'every = owner_paths(root, b.commit, x, b.gate["owner_paths"] + [p for _, w in tiers for p in w["paths"]])', 'every = owner_paths(root, b.commit, x, b.gate["owner_paths"])', GATE, ["E53", "E59"]),
    ("G59", "warrant/gate.py", '    if a.facts.get("solo_ready") and any(c in ("NO_ACCEPT", "WATCHED_FAMILIES") for c, _ in a.reasons):\n        _solo(a, rep, lin, x)', '    if False:\n        _solo(a, rep, lin, x)', GATE, ["E56", "E62", "E64"]),
    ("G85", "warrant/gate.py", ' and any(c in ("NO_ACCEPT", "WATCHED_FAMILIES") for c, _ in a.reasons):\n        _solo(', ':\n        _solo(', GATE, ["E74"]),
    ("G60", "warrant/gate.py", 'if why is None and (c["window_hours"] < w["window_hours"] or c["solo_window_hours"] < w["solo_window_hours"]):',
     'if False:', GATE, ["E63"]),
    ("G61", "warrant/gate.py", '    ready = bool(author in b.holders(ACCEPTOR) and not others', '    ready = bool(not others', GATE, ["E64"]),
    ("G62", "warrant/gate.py", '                 and now - done >= solo["window_hours"] * 3600)', '                 and True)', GATE, ["E64"]),
    ("G63", "warrant/gate.py", '                   for c in gh.comments(a.pr["number"])):\n                continue', '                   for c in gh.comments(a.pr["number"])):\n                pass', GATE, ["E65"]),
    ("G64", "warrant/gate.py", 'mark in (c.get("body") or "") and (c.get("user") or {}).get("login") == f"{ACTIONS_APP}[bot]"', 'mark in (c.get("body") or "") and True', GATE, ["E65"]),
    ("G86", "warrant/gate.py", 'mark in (c.get("body") or "") and (c.get("user") or {}).get("login") == f"{ACTIONS_APP}[bot]"', 'mark in (c.get("body") or "") and (c.get("user") or {}).get("login", "").startswith(ACTIONS_APP)', GATE, ["E75"]),
    ("G65", "warrant/gate.py", 'else max(f for _, f in ready)', 'else min(f for _, f in ready)', GATE, ["E62"]),
    ("G66", "warrant/gate.py", '                and rep["_recs"][lin["leaf"]]["body"].get("state") == "backed"}', '}', GATE, ["E66"]),
    ("G67", "warrant/gate.py", '    branch = VERDICT_BRANCH if roadmap else CLAIMS_BRANCH', '    branch = VERDICT_BRANCH', GATE, ["E66"]),
    ("G68", "warrant/gate.py", '                 and CLAIMS_CHECKER in b.holders("claim/verifier") and', '                 and', GATE, ["E66"]),
    ("G69", "warrant/gate.py", "    if veto:\n        a.reasons.append((\"OWNER_VETO\", f\"a {solo['veto_role']}", "    if False:\n        a.reasons.append((\"OWNER_VETO\", f\"a {solo['veto_role']}", GATE, ["E64"]),
    ("G70", "warrant/gate.py", '    if tier == CONSTITUTIONAL and done is not None and not any(r[0] == "OWNER_PATHS" for r in a.reasons):', '    if False:', GATE, ["E61", "E65"]),
    ("G92", "warrant/gate.py", ' and not any(r[0] == "OWNER_PATHS" for r in a.reasons):\n        a.facts["notice"]', ':\n        a.facts["notice"]', GATE, ["E79"]),
    ("G71", "warrant/gate.py", '    if a.facts.get("present"):\n        # the owner present', '    if False:\n        # the owner present', GATE, ["E67"]),
    ("G72", "warrant/gate.py", '        hours = w["window_hours"] if len(families) >= w["families"] else w["solo_window_hours"]', '        hours = w["window_hours"]', GATE, ["E67"]),
    ("G73", "warrant/gate.py", '        return bool(families and not blocking and done is not None), None if done is None else int(done)', '        return bool(families and not blocking), None if done is None else int(done)', GATE, ["E67"]),
    ("G74", "warrant/gate.py", '    if until:\n        message += f"\\n\\nwarrant-gate brake until', '    if False:\n        message += f"\\n\\nwarrant-gate brake until', GATE, ["E68"]),
    ("G75", "warrant/gate.py", '(c.get("committer") or {}).get("login") == WEB_FLOW', 'True', GATE, ["E72"]),
    ("G76", "warrant/gate.py", '        if when < since or asked >= 30:', '        if asked >= 30:', GATE, ["E72"]),
    ("G77", "warrant/gate.py", '    if b.gate["hold_label"] in gh.pull(k["pr"])["labels"]:', '    if False:', GATE, ["E69"]),
    ("G78", "warrant/gate.py", '    return path == RECORDS or path.startswith(BLOBS)', '    return False', GATE, ["E69"]),
    ("G79", "warrant/gate.py", '    bad = [p for p in changed if now.get(p) != after.get(p) or ', '    bad = [p for p in changed if ', GATE, ["E70"]),
    ("G80", "warrant/gate.py", '    if pr.get("author") != f"{ACTIONS_APP}[bot]" or pr.get("head_repo") != b.repository:', '    if pr.get("head_repo") != b.repository:', GATE, ["E70"]),
    ("G96", "warrant/gate.py", '        if reverted(root, b.commit, k["merge"]) or k["merge"] in pending:', '        if reverted(root, b.commit, k["merge"]) or any(str(a.pr.get("branch") or "").startswith(f"{REVERT_BRANCH}{k[\'pr\']}-") for a in found):', GATE, ["E83"]),
    ("G97", "warrant/gate.py", '    if pr.get("author") != f"{ACTIONS_APP}[bot]" or pr.get("head_repo") != b.repository:', '    if pr.get("author") != f"{ACTIONS_APP}[bot]":', GATE, ["E70"]),
    ("G81", "warrant/gate.py", '    if any(got.get(p) != o for p, o in want.items()) or not moved <= set(want):', '    if any(got.get(p) != o for p, o in want.items()):', GATE, ["E70"]),
    ("G82", "warrant/gate.py", 'for m in brake_lines(msg) if not open_only or int(m[1]) > now]', 'for m in brake_lines(msg)]', GATE, ["E69", "E71"]),
    ("G83", "warrant/gate.py", '            return 1 if open_ and not pre else 0', '            return 0', GATE, ["E71"]),
    ("G84", "warrant/gate.py", '    if w is None:\n        return "presence is read beside watched"', '    if False:\n        return "presence is read beside watched"', GATE, ["E73"]),
    ("G87", "warrant/gate.py", '    return [m for ln in msg.splitlines() if (m := BRAKE.fullmatch(ln)) and S.hex64(m[3])]', '    return [m for ln in msg.splitlines() if (m := BRAKE.fullmatch(ln))]', GATE, ["E76"]),
    ("G88", "warrant/gate.py", '                if (r.get("user") or {}).get("login") == login and t is not None and t >= since:', '                if t is not None and t >= since:', GATE, ["E77"]),
    ("G89", "warrant/gate.py", 'if (c.get("user") or {}).get("login") == f"{ACTIONS_APP}[bot]" and any(m in (c.get("body") or "") for m in MARKS)]', 'if True]', GATE, ["E77"]),
    ("G90", "warrant/gate.py", '        if any(mark in (i.get("body") or "") for page in gh.api("issues?state=all&per_page=100", pages=True) for i in page', '        if any(False for page in gh.api("issues?state=all&per_page=100", pages=True) for i in page', GATE, ["E78"]),
    ("G91", "warrant/gate.py", '    if PRESENCE not in b.gate or until is None or until > now:', '    if PRESENCE not in b.gate or until is None:', GATE, ["E78"]),
    ("G93", "warrant/gate.py", '    ids = ids if n is None else ids[:n]', '    ids = ids[:300]', GATE, ["E80"]),
    ("G94", "warrant/gate.py", '    want = {e["path"]: (e["mode"], e["type"], e["sha"]) if e["sha"] else None for e in plan}\n    got = {p: (m, t, o) for m, t, o, p in entries(root, head, ".")}\n    was = {p: (m, t, o) for m, t, o, p in entries(root, parent, ".")}',
     '    want = {e["path"]: e["sha"] for e in plan}\n    got = {p: o for _, _, o, p in entries(root, head, ".")}\n    was = {p: o for _, _, o, p in entries(root, parent, ".")}', GATE, ["E81"]),
    ("G95", "warrant/gate.py", 'max(p["since"], now - 2 * p["days"] * 86400), 0, []', 'max(p["since"], now - p["days"] * 86400), 0, []', GATE, ["E82"]),
    ("G98", "warrant/gate.py", '            if p.get("mergeable_state") != "dirty":\n                continue', '            if False:\n                continue', GATE, ["E84"]),
    ("G99", "warrant/gate.py", '    union = b"".join(sorted(set(lines_of(files[base]) + lines_of(files[head])), key=_line_id))', '    union = b"".join(sorted(set(lines_of(files[base]) + lines_of(files[head]))))', GATE, ["E84"]),
    ("G100", "warrant/gate.py", '        if not a.facts.get("verdicts") or {c for c, _ in a.shared}', '        if {c for c, _ in a.shared}', GATE, ["E84"]),
    ("G101", "warrant/gate.py", '    if a.facts.get("verdicts"):\n        base = code_tree(b.root, b.commit)', '    if False:\n        base = code_tree(b.root, b.commit)', GATE, ["E85"]),
    ("G102", "warrant/gate.py", 'if "paths" not in x or changed is None or any(_listed(x["paths"], p) for p in changed)]', 'if True]', GATE, ["E85"]),
    ("G103", "warrant/gate.py", '    if why is None and AFTER in doc:\n        why = after_problem(doc[AFTER])', '    if False:\n        why = after_problem(doc[AFTER])', GATE, ["E86"]),
    ("G104", "warrant/gate.py", '            return 1 if open_ and not pre else 0', '            return 1 if open_ else 0', GATE, ["E87"]),
    ("G105", "warrant/gate.py", '            pre = a.version is not None and bool(PRERELEASE.fullmatch(a.version))', '            pre = a.version is not None and bool(PRERELEASE.match(a.version))', GATE, ["E87"]),
    ("G106", "warrant/gate.py", '            pre = a.version is not None and bool(PRERELEASE.fullmatch(a.version))', '            pre = a.version is not None', GATE, ["E87"]),
    ("G107", "warrant/gate.py", '            if rel is True:\n                held.append', '            if rel is not False:\n                held.append', GATE, ["E88"]),
    ("G108", "warrant/gate.py", '        return False if e.returncode == 1 else None', '        return False', GATE, ["E88"]),
    ("G109", "warrant/gate.py", '            gh.api(f"pulls/{n}", "PATCH", {"state": "closed"})\n', '', GATE, ["E84"]),
    ("G110", "warrant/gate.py", '                gh.dispatch(w, fresh)', '                gh.dispatch(w, branch)', GATE, ["E84"]),
    ("G111", "warrant/gate.py", '                gh.api("git/refs", "POST", {"ref": f"refs/heads/{fresh}", "sha": commit})', '                gh.api(f"git/refs/heads/{_branch(branch)}", "PATCH", {"sha": commit, "force": False})', GATE, ["E84", "E89"]),
    ("G112", "warrant/gate.py", '            open_ = next((x.pr for x in found if x.pr.get("branch") == fresh', '            open_ = next((x.pr for x in found if False', GATE, ["E90"]),
    ("G113", "warrant/gate.py", '            tip = open_["head"] if open_ else _branch_tip(gh, fresh)', '            tip = open_["head"] if open_ else None', GATE, ["E90"]),
    ("G115", "warrant/gate.py", '                if parents != [head, b.commit] or (c.get("tree") or {}).get("sha") != tree:', '                if (c.get("tree") or {}).get("sha") != tree:', GATE, ["E91"]),
    ("G116", "warrant/gate.py", '                if parents != [head, b.commit] or (c.get("tree") or {}).get("sha") != tree:', '                if parents != [head, b.commit]:', GATE, ["E91"]),
    ("G117", "warrant/gate.py", "            for w in sorted({c[\"workflow\"] for c in b.gate[\"required\"]} - ran):", "            for w in sorted({c[\"workflow\"] for c in b.gate[\"required\"]} - ran if open_ is None and commit is not None else ()):", GATE, ["E91"]),
    ("G118", "warrant/gate.py", "            for w in sorted({c[\"workflow\"] for c in b.gate[\"required\"]} - ran):", "            for w in sorted({c[\"workflow\"] for c in b.gate[\"required\"]}):", GATE, ["E91"]),
    ("G119", "warrant/gate.py", '            if (p.get("head") or {}).get("sha") != head:', '            if False:', GATE, ["E92"]),
    ("G120", "warrant/gate.py", '            if (gh.api(f"pulls/{_number(n)}").get("head") or {}).get("sha") != head:', '            if False:', GATE, ["E92"]),
    ("G122", "warrant/gate.py", '                if w.get("conclusion") == "action_required" and w.get("path") in required and w.get("head_sha") == head:', '                if w.get("conclusion") == "action_required" and w.get("head_sha") == head:', GATE, ["E93"]),
    ("G124", "warrant/gate.py", '            if p.get("state") != "open" or (p.get("head") or {}).get("sha") != head:\n                continue                                              # closed, or moved', '            if False:\n                continue                                              # closed, or moved', GATE, ["E93"]),
    ("G126", "warrant/gate.py", '        out.append((n, done))\n    return out', '        gh.api(f"git/refs/heads/{_branch(branch)}", "DELETE")\n        out.append((n, done))\n    return out', GATE, ["E84", "E92"]),
    ("G127", "warrant/gate.py", '        moved = base is None or any(code_tree(b.root, c) != base for c in a.facts.get("made_at") or [])', '        moved = base is None', GATE, ["E94"]),
    ("G128", "warrant/gate.py", '        moved = base is None or any(code_tree(b.root, c) != base for c in a.facts.get("made_at") or [])', '        moved = True', GATE, ["E94"]),
    ("G129", "warrant/gate.py", '    return sorted(r for r in rows if r and r.split("\\t", 1)[-1] != ".warrant")', '    return sorted(r for r in rows if r)', GATE, ["E94"]),
    ("G130", ".warrant/merge.json", '      "docs/V3.md",\n', '', GATE, ["E95"]),
    ("G131", "warrant/gate.py", '    sh += rules_reasons(root, b, head, rep, reverts)\n', '', GATE, ["RC2"]),
    ("G132", "warrant/gate.py", '    if C.canon(body) != C.canon(file):\n', '    if False:\n', GATE, ["RC2", "RC3", "RC4", "RC8"]),
    ("G133", "warrant/gate.py", '    if now != before and succeeds != before and not undone:\n', '    if False:\n', GATE, ["RC9"]),
    ("G134", "warrant/gate.py", '    if lin["forks"]:\n        return lins[0], None, ("RULES_FORK"', '    if False:\n        return lins[0], None, ("RULES_FORK"', GATE, ["RC5"]),
    ("G135", "warrant/gate.py", '"successors": {"in force": ["pr/acceptor"]}}\n', '"successors": {"in force": ["pr/acceptor", "replayer"]}}\n', GATE, ["RC4"]),
    ("G137", "warrant/gate.py", '"successors": {"in force": ["pr/acceptor"]}}\n', '"successors": {"in force": ["pr/acceptor", "pr/owner"]}}\n', GATE, ["RC11"]),
    ("G138", "warrant/gate.py", '    if why or now is None or not same or body is None or C.canon(body) != C.canon(b.v3):\n', '    if why or now is None or body is None or C.canon(body) != C.canon(b.v3):\n', GATE, ["RC12"]),
    ("G139", "warrant/gate.py", '    if why or now is None or not same or body is None or C.canon(body) != C.canon(b.v3):\n', '    if why or now is None or not same:\n', GATE, ["RC12"]),
    ("G140", "warrant/gate.py", '            + ", ".join(f"{p} ({w})" for p, w in extra[:8]))] if extra else []', '            + ", ".join(f"{p} ({w})" for p, w in extra[:8]))] if False else []', GATE, ["E19b"]),
    ("G141", "warrant/gate.py", '    void = b._void | reverted_rules(root, head, revert) if revert else b._void\n', '    void = b._void\n', GATE, ["RC12"]),
    ("G142", "warrant/gate.py", '        b._void = reverted_rules(root, b.commit)\n', '        b._void = frozenset()\n', GATE, ["RC12"]),
    ("G143", "warrant/gate.py", ' and not undone:', ':', GATE, ["RC12"]),
    ("G144", "warrant/gate.py", '    succeeds = _yielded(rep, rep["_recs"][now].get("lineage"), void) if now != before else before', '    succeeds = rep["_recs"][now].get("lineage") if now != before else before', GATE, ["RC13"]),
    ("G146", "warrant/gate.py", 'f"base {base}.\\n\\nwarrant-gate revert of {a.facts[\'revert\']}\\n")', 'f"base {base}.")', GATE, ["RC14"]),
    ('G149', 'warrant/gate.py', '    at = next((x for x, _, t, _ in first_parent(root, b.commit) if t <= k["until"]), None)', '    at = next((x for x, _, t, _ in first_parent(root, b.commit)), None)', GATE, ['E99']),
    ("G145", "warrant/gate.py", '    if v.get("open"):                   # a lineage the head', '    if False:                   # a lineage the head', GATE, ["E64b"]),
    ("G136", "warrant/gate.py", '    if veto:\n        out.append(("RULES_VETO"', '    if False:\n        out.append(("RULES_VETO"', GATE, ["RC10"]),
    ("G43", "warrant/gate.py", "    except UnicodeDecodeError:              # Git holds", "    except ZeroDivisionError:              # Git holds", GATE, ["E51"]),
    ("G32", "warrant/gate.py", 'or (status == "A" and "/" not in deeper and _module_file(deeper, "__init__"))):', 'or False):', GATE, ["E41"]),
    ("G33", "warrant/gate.py", 'if not deeper and (mode not in FILE_MODES or (status == "A"', 'if not deeper and ((status == "A"', GATE, ["E42"]),
    ("G34", "warrant/gate.py", '    if path.rpartition("/")[2] == ATTRIBUTES:\n', '    if False:\n', GATE, ["E43"]),
    ("G35", "warrant/gate.py", '    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", path).casefold())\n', '    return path\n', GATE, ["E44"]),
    ("G36", "warrant/gate.py", 'return name.startswith(module) and (rest.startswith(".") or rest in MODULE_SUFFIXES)', 'return name.startswith(module)', GATE, ["E45"]),
    ("G37", "warrant/gate.py", 'or (status == "A" and first.endswith(MODULE_SUFFIXES))):', 'or first.endswith(MODULE_SUFFIXES)):', GATE, ["E45"]),
    ("G38", "warrant/gate.py", '        while d and "__init__" in modules.get(d, ()):\n            d = d.rpartition("/")[0]\n', '', GATE, ["E39", "E45"]),
    ("G39", "warrant/gate.py", 'MODULE_SUFFIXES = tuple(sorted({*importlib.machinery.all_suffixes(), ".py", ".pyc", ".pyw", ".pyd", ".so"}))', 'MODULE_SUFFIXES = tuple(importlib.machinery.all_suffixes())', GATE, ["E39"]),
    ("G40", "warrant/gate.py", ') or loadable(p, path, status, mode, modules, held):', '):', GATE, ["E34"]),
    ("G41", "warrant/gate.py", 'subdirectories(root, mb, d) & subdirectories(root, base, d) for d in searched}', 'subdirectories(root, mb, d) for d in searched}', GATE, ["E50"]),
    ("G3", "warrant/gate.py", "        else:\n            extra.append((path, f\"{status} {old_mode}->{new_mode}\"))", "", GATE, ["E05"]),
    ("G4", "warrant/gate.py", "    if loose:\n        sh.append((\"TAIL_BLOB_UNCITED\"", "    if False:\n        sh.append((\"TAIL_BLOB_UNCITED\"", GATE, ["E07"]),
    ("G5", "warrant/gate.py", "    if stray:\n", "    if False:\n", GATE, ["E08"]),
    ("G6", "warrant/gate.py", '            (rec["kind"] in ("attest", "challenge") and rec["actor"] in b.holders(ACCEPTOR))',
     '            rec["kind"] in ("attest", "challenge")', GATE, ["E09"]),
    ("G7", "warrant/gate.py", "    if owned is None or owned:", "    if owned is None:", GATE, ["E10"]),
    ("G8", "warrant/gate.py", "    if findings:\n        a.reasons.append", "    if False:\n        a.reasons.append", GATE, ["E11"]),
    ("G9", "warrant/gate.py", '    if v["guard"] != "MET" or not by:', "    if False:", GATE, ["E12"]),
    ("G10", "warrant/gate.py", '    if lin["verdict"] == "FORK":', "    if False:", GATE, ["E13"]),
    ("G11", "warrant/gate.py", "    if not is_ancestor(root, x, head):", "    if False:", GATE, ["E14"]),
    ("G12", "warrant/gate.py", '    if tree != leaf["body"].get("tree"):', "    if False:", GATE, ["E15"]),
    ("G13", "warrant/gate.py", '    if pr.get("head_repo") != b.repository:', "    if False:", GATE, ["E17"]),
    ("G14", "warrant/gate.py", "    if old:\n        out.append((\"VERDICT_NOT_NEW\"", "    if False:\n        out.append((\"VERDICT_NOT_NEW\"", GATE, ["E18"]),
    ("G15", "warrant/gate.py", "    if late:\n", "    if False:\n", GATE, ["E19"]),
    ("G16", "warrant/gate.py", '        ours = [r for r in runs if suites.get((r.get("check_suite") or {}).get("id")) == c["workflow"]]',
     "        ours = runs", GATE, ["E20"]),
    ("G17", "warrant/gate.py", '    if now["head"] != head:', "    if False:", GATE, ["E21"]),
    ("G18", "warrant/gate.py", "    if tip != base:\n        return", "    if False:\n        return", GATE, ["E22"]),
    ("G19", "warrant/gate.py", "    if rep[\"rejected\"] or rep[\"problems\"]:", "    if False:", GATE, ["E04"]),
    ("G20", "warrant/gate.py", '    if not str(pr.get("branch") or "").startswith(branch):', "    if False:", GATE, ["E23"]),
    ("G22", E, "                    self.pending.append(i)          # waits",
     '                    self.problem("SCHEMA_NOT_COUNTED", i, "short of its quorum")\n                    self.pending.append(i)          # waits', GATE, ["E28"]),
    ("G21", "warrant/gate.py", '        if g["guard"] == "PENDING" and g["short"] and not g["open"] and roles & set(g["roles"]):',
     '        if g["guard"] == "PENDING" and g["short"] and roles & set(g["roles"]):', GATE, ["E24"]),
    # the review loop's commands (warrant/claims.py, review.py, repo.py)
    ("T1", "warrant/claims.py", '        if b["text"] not in spec.get(b["source"], ""):', "        if False:", TOOLS, ["C02"]),
    ("T2", "warrant/claims.py", "        if c not in printed.get(f, set()):", "        if False:", TOOLS, ["C03"]),
    ("T3", "warrant/claims.py", "        if m not in known:", "        if False:", TOOLS, ["C04"]),
    ("T4", "warrant/claims.py", '        if b["source"] not in spec:', "        if False:", TOOLS, ["C05"]),
    ("T5", "warrant/claims.py", '        elif not {f"{witness_of(m, known)}:{c}" for c in known.get(m, ["", "", []])[2]} & set(ws):', "        elif False:", TOOLS, ["C06"]),
    ("T6", "warrant/review.py", "    if any(x[:2] == [\"FAIL\", case] for x in lines):", "    if any(x[:1] == [\"FAIL\"] for x in lines):", TOOLS, ["R03"]),
    ("T7", "warrant/review.py", "    if files != [f\"tests/{t['file']}.py\"] or re.findall", "    if re.findall", TOOLS, ["R04"]),
    ("T8", "warrant/review.py", "    if got != r[\"body\"][\"verdict\"]:", "    if False:", TOOLS, ["R05"]),
    ("T9", "warrant/repo.py", "            raise Failed(\"IDENTITY\"", "            pass  # Failed(\"IDENTITY\"", TOOLS, ["R06"]),
    ("T11", "warrant/claims.py", "    return out          # a schema awaiting backers",
     '    out += [("SCHEMA_PENDING", i) for i in rep["schemas_pending"]]\n    return out          # a schema awaiting backers', TOOLS, ["C10"]),
    ("T31", "warrant/cli.py", "        for d in (cwd, *cwd.parents):", "        for d in (cwd,):", TOOLS, ["K01"]),
    ("T32", "warrant/cli.py", '    trust = json.loads(Path(here(a.trust)).read_text()) if getattr(a, "trust", None) else doc["trust"]',
     '    trust = doc["trust"] if doc else json.loads(Path(here(a.trust)).read_text())', TOOLS, ["K02"]),
    ("T33", "warrant/cli.py", '            "frontier": G.frontier(rep, profile, a.actor, view.recs) if a.actor else None, "brakes": brakes,', '            "frontier": None, "brakes": brakes,',
     TOOLS, ["K03"]),
    ("T34", "warrant/cli.py", '    return " · ".join(f"{k} {n}" for k, n in d.items()) or "none"', '    return "none"', TOOLS, ["K04"]),
    ("T35", "warrant/cli.py", "    if argv[:1] and argv[0] in LOOP:", "    if False:", TOOLS, ["K05"]),
    ("T36", "warrant/cli.py", '    if a.cmd != "init":', "    if True:", TOOLS, ["K06"]),
    ("T41", "warrant/home.py", '                       bound=None if not r.get("signer") else doc["identities"][r["signer"]]["public"] in trust["keys"].get(r["signer"], []))',
     '                       bound=None if not r.get("signer") else True)', TOOLS, ["H01"]),
    ("T42", "warrant/home.py", '        inside = _inside_any(i["seed"], paths)', "        inside = None", TOOLS, ["H02"]),
    ('T43', 'warrant/home.py', '    _private(p, "the Home")\n    doc =', '    doc =', TOOLS, ['H03']),
    ("T44", "warrant/home.py", "    if p.is_symlink() or not p.is_file():", "    if not p.is_file():", TOOLS, ["H03"]),
    ("T45", "warrant/home.py", "    if os.stat(real).st_mode & 0o077:", "    if False:", TOOLS, ["H04"]),
    ("T46", "warrant/home.py", '    return confined(os.path.join(root, ".warrant"), root)', '    return ".warrant"', TOOLS, ["H05"]),
    ("T49", "warrant/home.py", '    return confined(os.path.join(root, ".warrant"), root)', '    return os.path.join(root, ".warrant")', TOOLS, ["H07"]),
    ("T47", "warrant/cli.py", '                return confined(d / ".warrant", d)', '                return str(d / ".warrant")', TOOLS, ["K07"]),
    ("T48", "warrant/cli.py", '    return confined(cwd / ".warrant", cwd)', '    return str(cwd / ".warrant")', TOOLS, ["K07"]),
    ("T37", "warrant/roadmap.py", '    if rep["_recs"][L]["actor"] != a.actor:', "    if False:", TOOLS, ["P03"]),
    ("T37b", "warrant/roadmap.py", '    return (0, int(m.group(1)), "") if m else (1, 0, str(key))', "    return (1, 0, str(key))", TOOLS, ["P02b"]),
    ("T38", "warrant/roadmap.py", '    return _successor(rep, a, L, dict(prev, statement=a.statement), "open")',
     '    return _successor(rep, a, L, prev, "open")', TOOLS, ["P03"]),
    ("T39", "warrant/roadmap.py", '    if a.actor not in profile["roles"].get("roadmap/owner", []):', "    if False:", TOOLS, ["P04"]),
    ("T40", "warrant/roadmap.py", '    return _successor(rep, a, L, prev, "released", residual=[a.reason])',
     '    return _successor(rep, a, L, prev, "released")', TOOLS, ["P04"]),
    ("RC1", "warrant/roadmap.py", "            done_by = [p for p in prs if p in merged]\n", "            done_by = prs\n", TOOLS, ["P06"]),
    ("RC2", "warrant/roadmap.py", "            elif not prs and at < horizon:\n", "            elif not prs:\n", TOOLS, ["P06c"]),
    ("RC3", "warrant/roadmap.py", "        if not plan and at >= horizon:\n", "        if not plan:\n", TOOLS, ["P06"]),
    ("RC4", "warrant/roadmap.py", "            if not any(x for O, x in rep", "            if any(x for O, x in rep", TOOLS, ["P06"]),
    ("RC5", "warrant/roadmap.py", "elif lin[\"state\"] == \"done\" and lin.get(\"reliance\") == \"STALE\":", "elif False:", TOOLS, ["P06c"]),
    ("RC6", "warrant/roadmap.py", "        if a.days < 1:\n", "        if False:\n", TOOLS, ["P06d"]),
    ("RC7", "warrant/roadmap.py", "        plan = [r for r in refs if r in keys or", "        plan = [r for r in refs if False and", TOOLS, ["P06"]),
    ("T28", "warrant/repo.py", '    rows = git(root, "ls-tree", "-r", "--full-tree", commit).splitlines()',
     '    rows = git(root, "ls-tree", "-r", commit).splitlines()', TOOLS, ["C20"]),
    ("T29", "warrant/repo.py", '    carried = git(root, "ls-tree", "--full-tree", commit, "--", f"{NAME}/__init__.py")',
     '    carried = git(root, "ls-tree", commit, "--", f"{NAME}/__init__.py")', TOOLS, ["C20"]),
    ("T30", "warrant/repo.py", '    for row in git(root, "ls-tree", "--full-tree", commit, "--", f"{NAME}/").splitlines():',
     '    for row in git(root, "ls-tree", commit, "--", f"{NAME}/").splitlines():', TOOLS, ["C20"]),
    ('T61', 'warrant/differential.py', '        if not isinstance(rep, dict) or rep.get("assessment") != C.doc_id({k: rep.get(k) for k in OPERANDS}):', '        if not isinstance(rep, dict):', TOOLS, ['D03']),
    ('T62', 'warrant/differential.py', '    if named == differs:', '    if set(differs) <= set(named):', TOOLS, ['D02']),
    ('T63', 'warrant/differential.py', 'IDENTITY = ("assessment", "code")', 'IDENTITY = ("assessment", "code", "lineages")', TOOLS, ['D02']),
    ('T64', 'warrant/differential.py', 'r = run([str(python), "-I", "-c", script,', 'r = run([str(python), "-c", script,', TOOLS, ['D04']),
    ('T356', 'warrant/differential.py', '        now |= {x.rstrip(b"\\n") for x in lines}', '        pass', TOOLS, ['D09b']),
    ('T357', 'warrant/differential.py', '            unavailable.append(src["name"])', '            pass', TOOLS, ['D09b']),
    ('T358', 'warrant/differential.py', '    lost = sorted(n for n, data in blobs.items() if data not in copies.get(n, []))', '    lost = sorted(n for n in blobs if n not in copies)', TOOLS, ['D09c']),
    ('T359', 'warrant/drift.py', '            else:                                   # in no lineage: an attest, a challenge, a schema (Codex 692bdd73)', '            elif x.view.recs[i]["kind"] in ("attest", "challenge"):', TOOLS, ['DR37']),
    ('T363', 'warrant/drift.py', '            else:                                   # in no lineage: an attest, a challenge, a schema (Codex 692bdd73)', '            elif False:', TOOLS, ['DR36']),
    ('T364', 'warrant/graph.py', '    return {"added": sorted(n1 - n0), "removed": sorted(n0 - n1), "changed": changed,', '    return {"added": sorted(n1 - n0), "removed": sorted(n0 - n1), "changed": [],', TOOLS, ['DR38']),
    ('T365', 'warrant/graph.py', "    out += [f\"  {q(n[0])} [label={q(' '.join(str(x) for x in n[1:3] if x))}];\" for n in graph[\"nodes\"]]", "    out += [f\"  {q(n[0])} [label={q('')}];\" for n in graph[\"nodes\"]]", TOOLS, ['DR38']),
    ('T366', 'warrant/views.py', '    code = json.dumps(dict(code_id(root, tool), trees=CL.trees_read(rep, root)), sort_keys=True)', '    code = json.dumps(code_id(root, tool), sort_keys=True)', TOOLS, ['VB2']),
    ('T367', 'warrant/claims.py', '        out[c] = None if t is None else hashlib.sha256(json.dumps(t, sort_keys=True).encode()).hexdigest()', '        out[c] = "x"', TOOLS, ['VB2']),
    ('T360', 'warrant/drift.py', '    if res is not None:\n        ck = res.get("checkout") or {}', '    if False:\n        ck = res.get("checkout") or {}', TOOLS, ['DR36']),
    ('T65', 'warrant/differential.py', 'capture_output=True, cwd=away, check=False', 'capture_output=True, cwd=None, check=False', TOOLS, ['D04']),
    ('T66', 'warrant/differential.py', '    if r.returncode:\n        raise Unmade(f"{python} exited', '    if False:\n        raise Unmade(f"{python} exited', TOOLS, ['D04']),
    ('T76', 'warrant/differential.py', '    if r.returncode:\n        raise Unmade(f"git ', '    if False:\n        raise Unmade(f"git ', TOOLS, ['D09']),
    ('T67', 'warrant/differential.py', 'and isinstance(doc["differs"], list) and all(isinstance(m, str) for m in doc["differs"]) and doc["differs"]', 'and isinstance(doc["differs"], list)', TOOLS, ['D05']),
    ("T68", "warrant/differential.py", "    if os.sep in str(python):", "    if False:", TOOLS, ["D06"]),
    ("T69", "warrant/differential.py", '               if lin["schema"] in ("obligation@1", "obligation@2") and lin["effective"] and lin["state"] == "done"',
     '               if lin["schema"] in ("obligation@1", "obligation@2") and lin["effective"]', TOOLS, ["D07"]),
    ("T70", "warrant/differential.py", 'and want in (recs.get(lin["effective"], {}).get("body", {}).get("refs") or [])', 'and True', TOOLS, ["D07"]),
    ("T71", "warrant/differential.py", '    if not out["release"]["accepted"]:', '    if False:', TOOLS, ["D08"]),
    ("T72", "warrant/differential.py", '    if gone["records"] or gone["blobs"]:', '    if gone["blobs"]:', TOOLS, ["D09"]),
    ("T73", "warrant/differential.py", '    if gone["records"] or gone["blobs"]:', '    if gone["records"]:', TOOLS, ["D09"]),
    ("T74", "warrant/differential.py", '    out = {"records": sorted(x.decode() for x in then - now), "blobs": lost}',
     '    out = {"records": [], "blobs": []}', TOOLS, ["D09"]),
    ("T75", "warrant/differential.py", "    tag = TAG.format(published_version(python, root))",
     "    tag = TAG.format(version)", TOOLS, ["D09"]),
    ("T78", "warrant/differential.py", 'TAG = "refs/tags/v{}"', 'TAG = "v{}"', TOOLS, ["D09"]),
    ("T77", "warrant/differential.py", "    if not (isinstance(n, str) and VERSION.match(n)):",
     "    if not isinstance(n, str):", TOOLS, ["D09"]),
    ("T79", "warrant/claims.py", "and len(set(srcs)) == len(srcs)", "and True", TOOLS, ["C21"]),
    ("T80", "warrant/claims.py", '          and all(_relative(x) and x not in srcs for x in doc["retired"])', '          and all(_relative(x) for x in doc["retired"])', TOOLS, ["C21"]),
    ("T81", "warrant/claims.py", "isinstance(srcs, list) and srcs and all", "isinstance(srcs, list) and all", TOOLS, ["C21"]),
    ("T82", "warrant/claims.py", '        if source not in srcs:\n            raise Failed("CLAIM_SOURCE"', '        if False:\n            raise Failed("CLAIM_SOURCE"', TOOLS, ["C21"]),
    ("T83", "warrant/claims.py", '    spec = {src: (repo.root / src).read_text() for src in srcs}', '    spec = {src: (repo.root / srcs[0]).read_text() for src in srcs}', TOOLS, ["C21"]),
    ("T84", "warrant/claims.py", 'live(rep).items() if b["source"] in srcs),', 'live(rep).items() if b["source"] == srcs[0]),', TOOLS, ["C21"]),
    ("T85", "warrant/claims.py", '        if text.startswith("#", start):\n            continue', '        if False:\n            continue', TOOLS, ["C22"]),
    ("T86", "warrant/claims.py", "            i = text.find(t, i + 1)", "            i = -1", TOOLS, ["C22"]),
    ("T87", "warrant/claims.py", '(?:{word})(?![A-Za-z0-9_])', '(?:{word})', TOOLS, ["C22"]),
    ("T88", "warrant/claims.py", '    if "coverage" in cfg:', '    if False:', TOOLS, ["C22"]),
    ("T89", "warrant/claims.py", "          and len(set(cover)) == len(cover)", "          and True", TOOLS, ["C22"]),
    ("T90", "warrant/claims.py", 'KEYWORD = re.compile(r"[A-Z]+(?: [A-Z]+)*\\Z")', 'KEYWORD = re.compile(r"[A-Z]+(?: [A-Z]+)*$")', TOOLS, ["C22"]),
    ("T91", "warrant/claims.py", 'if b["source"] == src and isinstance(b.get("text"), str)]', 'if b["source"] == src and b.get("state") == "backed"]', TOOLS, ["C22"]),
    ("T92", "warrant/claims.py", "all(isinstance(k, str) and KEYWORD.match(k) for k in cover)", "all(isinstance(k, str) for k in cover)", TOOLS, ["C22"]),
    ("T94", "warrant/claims.py", "        if not any(a <= m.start() and m.end() <= b for a, b in spans):",
     "        if not any(a <= m.start() < b for a, b in spans):", TOOLS, ["C22"]),
    ("T95", "warrant/claims.py", '    word = "|".join(r"\\s+".join(map(re.escape, k.split(" "))) for k in sorted(keywords, key=len, reverse=True))',
     '    word = "|".join(re.escape(k) for k in sorted(keywords, key=len, reverse=True))', TOOLS, ["C22"]),
    ("T93", "warrant/claims.py", "isinstance(cover, list) and cover and all", "isinstance(cover, list) and all", TOOLS, ["C22"]),
    # G14: drift and the STALE gate (warrant/drift.py)
    ("T96", DR, '        if x["verdict"] != "UNCHANGED" and lin["reliance"] == "ELIGIBLE":', "        if False:", TOOLS, ["DR1", "DR4"]),
    ("T97", PINS, "        if now == blob:", "        if True:", TOOLS, ["DR1"]),
    ("T98", PINS, "        elif now is None and blob in where:", "        elif False:", TOOLS, ["DR3"]),
    ("T99", PINS, "    if words <= set(FRESH):", '    if words <= {"UNCHANGED"}:', TOOLS, ["DR3"]),
    ("T100", PINS, '"rev-list", "--reverse", "--topo-order", f"{commit}..{head}"', '"rev-list", "--reverse", "--topo-order", f"{head}..{commit}"', TOOLS, ["DR2"]),
    ("T146", PINS, "            if fresh(memo[\"tree\", c], path, blob):\n                break", "            if False:\n                break", TOOLS, ["DR26"]),
    ("T138", PINS, "            since = c\n", "            since = since or c\n", TOOLS, ["DR26"]),
    ("T139", PINS, "                break\n            since = c", "                continue\n            since = c", TOOLS, ["DR27"]),
    ("T140", PINS, "        if S.hex_of(oid, 40):\n            touched |=", "        if False:\n            touched |=", TOOLS, ["DR27"]),
    ("T101", DR, "        out.append(f\"{word:9} {x['id']} ({L[:12]})", "        out.append(f\"{x['id']} {word:9} ({L[:12]})", TOOLS, ["DR2", "DR3"]),
    ("T102", PINS, "    if not files:", "    if files is None:", TOOLS, ["DR8"]),
    ("T112", PINS, "    if not S.hex_of(commit, 40):", "    if False:", TOOLS, ["DR10"]),
    ("T113", PINS, "    if not (isinstance(files, dict) and all(isinstance(b, str) for b in files.values())):", "    if not isinstance(files, dict):", TOOLS, ["DR9"]),
    ("T103", "warrant_agent/api.py", '    D.reading(rep, ws.repo)\n    del rep["_recs"]', '    D.not_checked(rep)\n    del rep["_recs"]', TOOLS, ["DR1"]),
    ("T104", "warrant/claims.py", "    drift.gate(rep, root)", "    pass", TOOLS, ["DR1"]),
    ("T105", PINS, "        elif now is None and blob in where:", "        elif blob in where:", TOOLS, ["DR6"]),
    ("T106", DR, "        x, files, rule, rows = min(seen,", "        x, files, rule, rows = max(seen,", TOOLS, ["DR1"]),
    ("T107", "warrant/claims.py", '"files": files, "closure": CLOSURE}, refs=[leaf]))', '"closure": CLOSURE}, refs=[leaf]))', TOOLS, ["DR1"]),
    ("T108", "warrant/claims.py", "and any(c == CLOSURE and files == now[L] for", "and any(files == now[L] for", TOOLS, ["CF3"]),
    ("T109", "warrant/claims.py", "                if pins.get(i) is not None and pins[i] != files_of(b, wt, known, tree)]", "                if False]", TOOLS, ["DR7"]),
    # G14: what a change bears on (warrant drift --impact)
    ("T127", DR, '    for v in rep["lineages"][L]["versions"]:\n        w = G.why', '    for v in [rep["lineages"][L]["effective"]]:\n        w = G.why', TOOLS, ["DR22"]),
    ("T134", DR, "A.reach([rep, *(r.rep for r in read)], vs)", 'A.reach([rep, *(r.rep for r in read)], [rep["lineages"][L]["effective"]])', TOOLS, ["DR23"]),
    ("T141", DR, "A.reach([rep, *(r.rep for r in read)], vs)", "A.reach([r.rep for r in others], vs)", TOOLS, ["DR28"]),
    ("T142", DR, '            row["rests_on_it"] = [_row(rep, R) for R in sorted({G.lineage_of(rep, i) for i in reached} - {None, L})]',
     '            row["rests_on_it"] = [_row(rep, R) for R in rests_on(rep, L)[0]]', TOOLS, ["DR28"]),
    ("T143", DR, "    if readings is None:\n        g = G.answer(", "    if True:\n        g = G.answer(", TOOLS, ["DR29"]),
    ("T144", DR, "    return A.identity(reps, _unavailable(readings, root),", "    return A.identity(reps, [],", TOOLS, ["DR29"]),
    ("T145", DR, '        out["unavailable"] = _unavailable(readings, root)', '        out["unavailable"] = []', TOOLS, ["DR29"]),
    ("T136", "tools/graph.py", '    d["drift"] = DR.impact(reps[1], repo.root, head, base)', '    d["drift"] = DR.impact(reps[1], repo.root, head)',
     TOOLS, ["DR25"]),
    ("T135", DR, '(x.root is None or os.path.realpath(x.root) != os.path.realpath(root))]', 'True]', TOOLS, ["DR23"]),
    ("T128", DR, "    return sorted(roots - {None, L})", "    return sorted(roots - {None})", TOOLS, ["DR22"]),
    ("T129", DR, '        if base and before.get(L, {}).get("verdict") != "UNCHANGED":', "        if False:", TOOLS, ["DR20"]),
    ("T130", DR, "in_no_acceptance=[p for p in changed if p not in named]", "in_no_acceptance=[]", TOOLS, ["DR19"]),
    ("T131", DR, '    if not isinstance(rev, str) or not rev or rev.startswith("-"):', "    if not isinstance(rev, str) or not rev:", TOOLS, ["DR21"]),
    ("T132", DR, '        head = "impact: 0 affected"', '        head = "impact: 0 stale claim(s)"', TOOLS, ["DR18"]),
    ("T133", DR, [('    gate(rep, root, head)\n    # no history read', '    gate(rep, root)\n    # no history read'),
                  ('    now = drift(rep, root, head, since=False)', '    now = drift(rep, root, since=False)')], None, TOOLS, ["DR24"]),
    ("T110", DR, "    done = pinned(rep)\n", "    done = pinned(rep)\n    if (Path(root) / '.warrant' / 'claims.json').is_file():\n        C.harness(root)\n", TOOLS, ["DR5"]),
    ("T111", "warrant/claims.py", "        starts.update(known.get(m, [])[:2])", "        pass", TOOLS, ["DR1"]),
    ("T114", "warrant/claims.py", "    while (base / chain[-1]).is_symlink():", "    while False:", TOOLS, ["DR11"]),
    ("T115", "warrant/claims.py", "        ok = held(b, ran, killed) and files is not None", "        ok = held(b, ran, killed)", TOOLS, ["DR12"]),
    ("T117", DR, '    rep["checkout"] = checkout(root, at)', "    pass", TOOLS, ["DR13"]),
    ("T119", "warrant/claims.py", "    for f in sorted({os.path.normpath(p) for p in starts}):", "    for f in sorted(starts):", TOOLS, ["DR15"]),
    ("T120", "warrant/claims.py", "    if None in chains or any(p not in tree for chain in chains for p in chain):\n        return None\n    return {p: tree[p] for chain in chains for p in chain}",
     "    if None in chains:\n        return None\n    return {p: tree[p] for chain in chains for p in chain if p in tree}", TOOLS, ["CF4"]),
    ("T124", "warrant/graph.py", 'rep = rep1 if L in rep1["lineages"] else rep0', 'rep = rep1', TOOLS, ["DR17"]),
    ("T121", "warrant/across.py", 'read(name, r), os.path.expanduser(r["path"])) for name', 'read(name, r)) for name', TOOLS, ["DR16"]),
    ("T122", "warrant_agent/api.py", "    return A.Reading(ws.name, read, ws.repo)\n", "    return A.Reading(ws.name, read)\n", TOOLS, ["DR16"]),
    ("T118", PINS, '("link:" if r.startswith("120000 ") else "") + r.split()[2]', 'r.split()[2]', TOOLS, ["DR14"]),
    ("T123", "warrant/across.py", ', "checkout": rep.get("checkout"), **shown.get(n, {})}', ', **shown.get(n, {})}', TOOLS, ["DR16"]),
    ("T60", "warrant/cli.py", '    if kind == "schema" and E._schema_problem(body):', "    if False:", TOOLS, ["K09"]),
    ("T50", "warrant/cli.py", "        doc = json.loads(read_inside(f, store))", "        doc = json.loads(Path(f).read_bytes())", TOOLS, ["K08"]),
    ("T51", "warrant/repo.py", '        doc = json.loads(read_inside(self.dot / "v3.json", self.dot))',
     '        doc = json.loads((self.dot / "v3.json").read_bytes())', TOOLS, ["K08"]),
    ("T52", "warrant/home.py", '    doc = json.loads(read_inside(dot / "v3.json", dot))', '    doc = json.loads((dot / "v3.json").read_bytes())', TOOLS, ["H08"]),
    ("T53", "warrant/home.py", "    dot = dot_of(repo_path)\n", '    dot = Path(repo_path) / ".warrant"\n', TOOLS, ["H09"]),
    ("T54", "warrant/repo.py", "        self.dot = dot_of(self.root)", '        self.dot = self.root / ".warrant"', TOOLS, ["H09"]),
    ("T55", "warrant/home.py", "        fcntl.flock(fd, fcntl.LOCK_EX)", "        pass", TOOLS, ["H10"]),
    ("T56", "warrant/cli.py", "    doc = H.update(change)", "    doc = change(H.load())\n    H.save(doc)", TOOLS, ["H10"]),
    ('T57', 'warrant/home.py', '    _private(p.parent, "the Home\'s directory")\n    _private(p, "the Home")', '    _private(p, "the Home")', TOOLS, ['H11']),
    ('T58', 'warrant/home.py', '    _private(p.parent, "the Home\'s directory")         # an existing directory', '    pass         # an existing directory', TOOLS, ['H11']),
    ("T10", "warrant/claims.py", '    if key.public not in trust["keys"].get(CHECKER, []):', "    if False:", TOOLS, ["C08"]),
    ("T12", "warrant/repo.py", '    if body.get("code") != code:', "    if False:", TOOLS, ["C12", "R07"]),
    ("T13", "warrant/claims.py", "for i, _, b in rows if not held(b, ran, killed)]", "for i, _, b in rows if False]", TOOLS, ["C14"]),
    ("T14", "warrant/claims.py", "            if code_tree(root, x) == here:", "            if True:", TOOLS, ["C13"]),
    ("T15", "warrant/claims.py", '"commit": commit, "tree": tree, **me,', '"commit": commit, "tree": tree,', TOOLS, ["C11"]),
    ("T17", "warrant/claims.py", "        if problems_x:", "        if False:", TOOLS, ["C15"]),
    ("T18", "warrant/review.py", "    if why is None and ((r[\"body\"][\"target\"], r[\"body\"].get(\"on\")) not in due",
     "    if False and ((r[\"body\"][\"target\"], r[\"body\"].get(\"on\")) not in due", TOOLS, ["R09"]),
    ("T16", "warrant/review.py", '"window": [t0, int(time.time())], **me}', '"window": [t0, int(time.time())]}', TOOLS, ["R08"]),
    ("T19", "warrant/claims.py", '    if not ok:\n        raise Failed("CONFIG"', '    if False:\n        raise Failed("CONFIG"', TOOLS, ["C16"]),
    ("T20", "warrant/claims.py", '    for pattern in config(root)["witnesses"]:', '    for pattern in ["tests/*_test.py"]:', TOOLS, ["C17"]),
    ("T21", "warrant/repo.py", "    return code_at(commit, root) if carried else package_code()", "    return package_code()", TOOLS, ["R10"]),
    ("T22", "warrant/repo.py", "    return code_at(commit, root) if carried else package_code()", "    return code_at(commit, root)", TOOLS, ["C11"]),
    ("T24", "warrant/claims.py", "    if not Path(path).resolve().is_relative_to(base):", "    if False:", TOOLS, ["C18"]),
    ("T25", "warrant/claims.py", "            confined(root, p)\n", "", TOOLS, ["C18"]),
    ("T26", "warrant/repo.py", "        self.root = (Path(root) if root is not None else default_root()).resolve()",
     "        self.root = Path(root) if root is not None else default_root()", TOOLS, ["C19"]),
    ("T23", "warrant/repo.py", "    return Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else Path.cwd()",
     "    return PACKAGE.parent", TOOLS, ["R11"]),
    ("T27", "warrant/review.py", "    except GT.Refused as e:  # the gate's", "    except ValueError as e:  # the gate's", TOOLS, ["R12"]),
    # the review waker's reading of the store (integrations/warrant-review/waker/waker.py)
    ("P1", "integrations/warrant-review/waker/waker.py", "    if set(got) != set(filed):", "    if False:", WAKER, ["W2"]),
    ("P2", "integrations/warrant-review/waker/waker.py",
     '        if not (rec and rec.get("kind") == "attest" and rec.get("actor") == actor and b.get("verdict") in REPLAY_VERDICTS):',
     "        if not rec:", WAKER, ["W7"]),
    ("P3", "integrations/warrant-review/waker/waker.py",
     '        if not admits(rec, req, actor, asked):\n',
     "        if False:\n", WAKER, ["W3"]),
    ("P4", "integrations/warrant-review/waker/waker.py", "    if set(got_lines) != set(lines):", "    if False:", WAKER, ["W4"]),
    ("P5", "integrations/warrant-review/waker/waker.py",
     '        if not (path.startswith(BLOBS) and HEX.match(path[len(BLOBS):]) and status == "A" and new_mode == REGULAR):',
     '        if not (path.startswith(BLOBS) and HEX.match(path[len(BLOBS):]) and status == "A"):', WAKER, ["W5"]),
    ("P7", "integrations/warrant-review/waker/waker.py", "not (isinstance(actor, str) and CHECKER.match(actor))",
     "not isinstance(actor, str)", WAKER, ["W8"]),
    ("P6", "integrations/warrant-review/waker/waker.py",
     '    if bad or len(recs) != len(lines) or any(b != "SIGNED" for b in basis.values()):', "    if False:", WAKER, ["W3"]),
    # the waker's repositories (W-5)
    ("P8", "integrations/warrant-review/waker/waker.py", "        if named != self.repository:", "        if False:", WAKER, ["W10"]),
    ("P9", "integrations/warrant-review/waker/waker.py", "{w.repository}#{a['pr']} is due", "s0fractal/warrant#{a['pr']} is due",
     WAKER, ["W9"]),
    ("P10", "integrations/warrant-review/waker/waker.py", "; base {w.branch} M {a['base']}.", "; base master M {a['base']}.", WAKER, ["W9"]),
    ("P11", "integrations/warrant-review/waker/waker.py", '        if len({e[k] if k == "repository" else os.path.realpath(e[k]) for e in entries}) != len(entries):', "        if False:",
     WAKER, ["W12"]),
    ("P12", "integrations/warrant-review/waker/waker.py", "        for e in entries:", "        for e in entries[:1]:", WAKER, ["W9"]),
    ("P14", "integrations/warrant-review/waker/waker.py", 'e[k] if k == "repository" else os.path.realpath(e[k])', "e[k]",
     WAKER, ["W13"]),
    ("P15", "integrations/warrant-review/waker/waker.py", "        verdicts = w.forge.verdicts()", "        return \"held\"", WAKER, ["W14"]),
    ("P16", "integrations/warrant-review/waker/waker.py", 'startswith(VERDICT_BRANCH) and x.get("isCrossRepository") is False]',
     'startswith(VERDICT_BRANCH)]', WAKER, ["W14"]),
    ("P17", "integrations/warrant-review/waker/waker.py", '                if str(x.get("headRefName") or "").startswith(VERDICT_BRANCH) and',
     "                if", WAKER, ["W14"]),
    ("P28", "integrations/warrant-review/waker/waker.py", 'replay_python or entry.get("replay_python") or env(', 'replay_python or env(',
     WAKER, ["W19"]),
    ("P29", "integrations/warrant-review/waker/waker.py", '                        for k in (*SERVED[2:], *({"replay_python"} & set(e))))):',
     '                        for k in SERVED[2:])):', WAKER, ["W19"]),
    ("P30", "integrations/warrant-review/waker/waker.py", "            if why:\n                raise Unpublished(why)\n            paths = [RECORDS,",
     "            if False:\n                raise Unpublished(why)\n            paths = [RECORDS,", WAKER, ["W20"]),
    ("P31", "integrations/warrant-review/waker/waker.py", "            if tip[:1] != [head]:\n                raise NotPushed(f\"{branch} is at",
     "            if False:\n                raise NotPushed(f\"{branch} is at", WAKER, ["W20"]),
    ("P32", "integrations/warrant-review/waker/waker.py", "            if git(\"-C\", str(wt), \"rev-parse\", \"HEAD\").decode().strip() != head:\n                raise Unpublished(f\"{actor} committed",
     "            if False:\n                raise Unpublished(f\"{actor} committed", WAKER, ["W20"]),
    ("P34", "integrations/warrant-review/waker/waker.py", '"commit", "--quiet", "--no-verify", "--only", "-m", msg, "--", *paths)', '"commit", "--quiet", "--no-verify", "-m", msg)', WAKER, ["W20"]),
    ("P35", "integrations/warrant-review/waker/waker.py", "            if any(rest):\n                line += f\"; worktree kept: {wt}\"", "            if False:\n                line += f\"; worktree kept: {wt}\"", WAKER, ["W20"]),
    ("P36", "integrations/warrant-review/waker/waker.py", "if verdicts and self.verify(code, c, added, blobs) is None else None", "if verdicts and self.verify(code, c, verdicts, {}) is None else None", WAKER, ["W21"]),
    ("P37", "integrations/warrant-review/waker/waker.py", "held = held_verdict(code, c) or held_verdict(self.tree(self.fetch()), c)", "held = held_verdict(code, c)", WAKER, ["W22"]),
    ("P33", "integrations/warrant-review/waker/waker.py", "            if not (isinstance(branch, str) and PR_BRANCH.match(branch) and branch != self.branch):\n                raise Unpublished(f\"{str(branch)[:40]!r} is not a pull request branch to push to\")\n            if not (isinstance(version, str)",
     "            if not (isinstance(branch, str) and PR_BRANCH.match(branch)):\n                raise Unpublished(f\"{str(branch)[:40]!r} is not a pull request branch to push to\")\n            if not (isinstance(version, str)", WAKER, ["W20"]),
    ("P40", "integrations/warrant-review/waker/waker.py", ' or (c.get("asked") and isinstance(b.get("verdict"), str))', '', WAKER, ["W23"]),
    ("P41", "integrations/warrant-review/waker/waker.py", '    if c.get("asked"):                   # a question addressed to Codex', '    if False:                   # a question addressed to Codex', WAKER, ["W23"]),
    ("P42", "integrations/warrant-review/waker/waker.py", '        or (t in asked and binds(rec, {"closure": t, "asked": True})))\n', '        or False)\n', WAKER, ["W24"]),
    ("P43", "integrations/warrant-review/waker/waker.py", "            if base is not None and doc.get(\"base\") != base:", "            if False:", WAKER, ["W26"]),
    ("P44", "integrations/warrant-review/waker/waker.py", "        return any(self.replay_state(runs(json.loads(p.read_text())), base)[0]", "        return any(self.replay_state(runs(json.loads(p.read_text())))[0]", WAKER, ["W27"]),
    ("P45", "integrations/warrant-review/waker/waker.py", "            if doc is None or w.replay_state(doc, base)[0] in", "            if doc is None or w.replay_state(doc)[0] in", WAKER, ["W27"]),
    ("P46", "integrations/warrant-review/waker/waker.py", '        tries = [t for t in doc["attempts"] if not t.get("skipped")]', '        tries = list(doc["attempts"])', WAKER, ["W28"]),
    ("P47", "integrations/warrant-review/waker/waker.py", "                if denied:                  # by a partial", "                if False:                  # by a partial", WAKER, ["W29"]),
    ("P49", "integrations/warrant-review/waker/waker.py", "        if ok:                          # a partial one covers too", "        if ok and not denied:           # a partial one covers too", WAKER, ["W29"]),
    ("P50", "integrations/warrant-review/waker/waker.py", "    return sorted({x.split()[2] for x in out if x.startswith(\"not run \") and len(x.split()) > 2} - seen)", "    return sorted({x.split()[2] for x in out if x.startswith(\"not run \") and len(x.split()) > 2})", WAKER, ["W30"]),
    ("P48", "integrations/warrant-review/waker/waker.py", "    denied = w.denied_of(x[\"pr\"])\n", "    denied = []\n", WAKER, ["W29"]),
    ("P13", "integrations/warrant-review/install.py", "    if path.exists():", "    if False:", WAKER, ["C14"]),
    # warrant verify (warrant/verify.py, docs/VERIFY.md): a package assessed alone; the one-file verifier and its build
    ("UM01", VF, '"rely": bool(roots) and all(r["rely"] for r in roots.values())',
     '"rely": all(r["rely"] for r in roots.values())', VERIFY, ['U11']),
    ("UM02", VF, '    return 0 if ans["rely"] else 1\n',
     '    return 0\n', VERIFY, ['U02', 'U04', 'U05']),
    ("UM03", VF, '        if lin["effective"] != i:\n',
     '        if False:\n', VERIFY, ['U04', 'U10']),
    ("UM04", VF, '        elif lin["reliance"] != "ELIGIBLE":\n',
     '        elif False:\n', VERIFY, ['U05']),
    ("UM05", VF, '        why.append("UNAVAILABLE")\n',
     '        pass\n', VERIFY, ['U03', 'U09']),
    ("UM06", VF, '        why.append("NOT_A_VERSION")\n',
     '        pass\n', VERIFY, ['U12']),
    ("UM07", VF, '            why.append("STALE")\n',
     '            pass\n', VERIFY, ['U20']),
    ("UM08", VF, '        if pins["verdict"] == "NOT_CHECKED":       # no tree read beside it: never ELIGIBLE on pins nobody compared (§10)\n',
     '        if False:\n', VERIFY, ['U22']),
    ("UM09", VF, '        if word == "UNCHANGED":\n',
     '        if word in ("UNCHANGED", "CHANGED"):\n', VERIFY, ['U20']),
    ("UM10", VF, '    still = fresh | ({a["actor"] for a in accepted} - pinning)\n',
     '    still = fresh\n', VERIFY, ['U25']),
    ("UM11", VF, '"FRESH" if len(still) >= (g["quorum"] if g else 1) else "STALE"',
     '"FRESH" if still else "STALE"', VERIFY, ['U26']),
    ("UM12", VF, '        if files is None and not checker:\n            continue\n',
     '        if not files and not checker:\n            continue\n', VERIFY, ['U27']),
    ("UM13", VF, '    if not require:\n        asked["roots"] = sorted(set(pkg["roots"]))\n',
     '    if True:\n        asked["roots"] = sorted(set(pkg["roots"]))\n', VERIFY, ['U10']),
    ("UM14", VF, '        if len(raw) > limit:\n',
     '        if False:\n', VERIFY, ['U32']),
    ("UM15", VF, '        if len(raw) > limit:\n',
     '        if len(raw) >= limit:\n', VERIFY, ['U32']),
    ("UM16", VF, '        if len(d) != len(pairs):\n',
     '        if False:\n', VERIFY, ['U30']),
    ("UM17", VF, 'pkg.get("warrant") == PACKAGE and set(pkg) == MEMBERS',
     'set(pkg) == MEMBERS', VERIFY, ['U29']),
    ("UM18", VF, 'pkg.get("warrant") == PACKAGE and set(pkg) == MEMBERS',
     'pkg.get("warrant") == PACKAGE and set(pkg) >= MEMBERS', VERIFY, ['U29']),
    ("UM19", VF, ' and isinstance(pkg["roots"], list) and all(S.hex64(r) for r in pkg["roots"])):',
     ' and isinstance(pkg["roots"], list) and all(isinstance(r, str) for r in pkg["roots"])):', VERIFY, ['U29']),
    ("UM20", VF, 'S.hex64(h) and C.digest(b) == h for h, b in blobs.items()',
     'S.hex64(h) for h, b in blobs.items()', VERIFY, ['U29']),
    ("UM21", VF, '    if snap.rejected or extra:\n',
     '    if extra:\n', VERIFY, ['U29']),
    ("UM22", VF, '    extra = [x for x in snap.raw if x.count(b"\\n") != 1 and hashlib.sha256(x).hexdigest() not in snap.rejected]\n',
     '    extra = []\n', VERIFY, ['U31']),
    ("UM23", VF, 'x.encode("utf-8", "surrogatepass")',
     'x.encode("utf-8")', VERIFY, ['U30']),
    ("UM24", VF, '        return 3\n',
     '        return 1\n', VERIFY, ['U34']),
    ("UM25", VF, '        print(f"{prog}: {e}", file=sys.stderr)\n        return 2\n',
     '        print(f"{prog}: {e}", file=sys.stderr)\n        return 1\n', VERIFY, ['U33']),
    ("UM26", VF, '    no.append("completeness: the package holds what its sender chose to include: a challenge or a later version it "\n              "left out cannot be seen here")\n',
     '    pass\n', VERIFY, ['U06']),
    ("UM27", VF, '    if ans["asked"]["by"] == "package":\n',
     '    if False:\n', VERIFY, ['U01']),
    ("UM28", VF, 'if x not in view.recs and x not in snap.blobs)',
     'if x not in view.recs)', VERIFY, ['U08']),
    ("UM29", VF, '    if co["unavailable"]:\n',
     '    if False:\n', VERIFY, ['U08']),
    ("UM30", VF, '"rejected": {i: c for i, c in sorted(code.items()) if c != "INVALID"}',
     '"rejected": {i: c for i, c in sorted(code.items())}', VERIFY, ['U18']),
    ("UM31", VF, '    bound = au["signed"] - au["named_keys"]\n',
     '    bound = au["signed"]\n', VERIFY, ['U19']),
    ("UM32", VF, '    for m in au["migrations"]:\n',
     '    for m in []:\n', VERIFY, ['U16']),
    ("UM33", VF, '            view = E.View(snap, trust, profile, as_of)\n',
     '            view = E.View(snap, trust, profile)\n', VERIFY, ['U13']),
    ("UM34", VF, '        if x["actor"] in by and all(x["body"].get(k) == w for k, w in g["match"].items()):\n',
     '        if x["actor"] in by:\n', VERIFY, ['U43']),
    ("UM35", VF, '    if a.config and not (a.trust or a.profile):\n',
     '    if a.config:\n', VERIFY, ['U33']),
    ("UM36", VF, '    if not all(S.hex64(r) for r in a.require):\n',
     '    if False:\n', VERIFY, ['U33']),
    ("UM37", VF, '        if why:\n            raise Usage(why)\n',
     '        if False:\n            raise Usage(why)\n', VERIFY, ['U33']),
    ("UM38", VF, '        except (Refused, R.Invalid) as e:\n            raise Refusal("LIMITS", str(e)) from None\n',
     '        except Refused as e:\n            raise Refusal("LIMITS", str(e)) from None\n', VERIFY, ['U45']),
    ("UM39", VF, '            raw = f.read(a.max_bytes + 1)\n',
     '            raw = f.read(a.max_bytes + 1)\n        open("warrant-verify.log", "w").close()\n', VERIFY, ['U40']),
    ("UM40", VF, '    if not ans["roots"]:\n',
     '    if False:\n', VERIFY, ['U11']),
    ("UM41", VF, '    return {i: G.describe(rep, nodes, i) for i in ids}\n',
     '    return {i: G.describe(rep, nodes, i) for i in ids if i in nodes}\n', VERIFY, ['U15']),
    ("UM42", "warrant_agent/api.py", '    if e.code == "TOO_LARGE":\n',
     '    if False:\n', VERIFY, ['U44']),
    ("UM43", "warrant_agent/api.py", '    return AgentError("BAD_REQUEST", str(e))', '    return AgentError("BAD_REQUEST", e.code)', VERIFY, ['U44']),
    ("UM93", "warrant/cli.py", '    D.reading(rep, Path(store).resolve().parent if Path(store).name == ".warrant" else None)\n', '', VERIFY, ["VP4"]),
    ("UM94", "warrant/across.py", "                D.not_checked(self.rep)\n", "                pass\n", VERIFY, ["VP4"]),
    ("UM98", "warrant/drift.py", "    return os.path.realpath(top) == os.path.realpath(root) and checkout(root)", "    return checkout(root)", VERIFY, ["VP6"]),
    ("UM95", "warrant_agent/serve.py", "            D.reading(rep, root)", "            pass", VERIFY, ["VP5"]),
    ("UM96", "warrant_agent/whatif.py", "    D.reading(rep, ws.repo)", "    pass", VERIFY, ["VP5"]),
    ("UM97", "warrant/drift.py", "        rep[\"checkout\"] = None if root is None else checkout(root)\n        not_checked(rep)\n",
     "        rep[\"checkout\"] = None if root is None else checkout(root)\n", VERIFY, ["VP5"]),
    ("UM99", "warrant_agent/serve.py", "        D.not_checked(over)              # compared", "        pass                             # compared", VERIFY, ["VP7"]),
    ("UM100", "warrant_agent/changes.py", "    D.reading(rep, root)      # a past view", "    pass                      # a past view", VERIFY, ["VP7"]),
    ("UM101", VF, "    for a in accepted + extra:", "    for a in accepted:", VERIFY, ["VP8"]),
    ("UM102", VF, "    if extra and not fresh:", "    if False:", VERIFY, ["VP8"]),
    ("UM90", VF, "        if files is None and not checker:\n", "        if files is None:\n", VERIFY, ["VP3"]),
    ("UM91", VF, 'pins = {"verdict": "NONE", "acceptances": []} if retired else _pins(view, i, acc, checkout)',
     "pins = _pins(view, i, acc, checkout)", VERIFY, ["VP3"]),
    ("UM92", VF, '            word, listed = ("UNKNOWN" if read else "NOT_CHECKED"), []', '            word, listed = ("CHANGED" if read else "NOT_CHECKED"), []', VERIFY, ["VP3"]),
    ("UM55", "warrant/verify.py", 'isinstance(b, str) and _BASE64.fullmatch(b)', 'isinstance(b, str) and _BASE64.match(b)', VERIFY, ['U29']),
    ("UM54", "warrant/verify.py", 'isinstance(b, str) and _BASE64.fullmatch(b)', 'isinstance(b, str) and re.match(_BASE64.pattern + "$", b)', VERIFY, ['U29']),
    ("UM44", ONE_SRC, '    if s >= _L:\n        return False\n',
     '    if False:\n        return False\n', VERIFY, ['U42']),
    ("UM45", ONE_SRC, '    return _encode(acc) == signature[:32]\n',
     '    return int.from_bytes(_encode(acc), "little") % _P == int.from_bytes(signature[:32], "little") % _P\n', VERIFY, ['U42']),
    ("UM46", ONE, '            if not ed25519_verify(self._raw, bytes(signature), bytes(data)):\n',
     '            if False:\n', VERIFY, ['U38', 'U41']),
    ("UM47", ONE, '    return 0 if ans["rely"] else 1\n',
     '    return 0\n', VERIFY, ['U37', 'U38']),
    ("UM48", ONE_BUILD, 'hashlib.sha256(src[n].encode()).hexdigest() for n in order}',
     'hashlib.sha256(n.encode()).hexdigest() for n in order}', VERIFY, ['U36']),
    ("UM49", ONE_BUILD, '        order.append(ready[0])\n',
     '        order.append(ready[-1])\n', VERIFY, ['U36']),
    ("UM50", ONE, '    except Exception:                    # absent, or present and unusable: neither is a reason to verify nothing\n',
     '    except ZeroDivisionError:\n', VERIFY, ['U38']),
    # handoff export (warrant_agent/api.py _package_of): what a package carries for the receiver's verdict
    ("UM51", "warrant_agent/api.py", '        return {m for m, listed in maps.items() if listed & unsigned}\n',
     '        return set()\n', VERIFY, ['U16']),
    ("UM52", "warrant_agent/api.py", '        return {m for m, listed in maps.items() if listed & unsigned}\n',
     '        return set(maps)\n', VERIFY, ['U46']),
    ("UM53", "warrant_agent/api.py", '                todo += [v for v in rep["lineages"].get(L, {}).get("versions", []) if v not in got]\n',
     '                pass\n', VERIFY, ['U47']),
    ("T372", "warrant/graph.py", 'and (rep0["lineages"][L]["state"], rep0["lineages"][L]["reliance"], rep0["lineages"][L]["leaf"])\n                     != (lin["state"], lin["reliance"], lin["leaf"]))',
     'and (rep0["lineages"][L]["state"], rep0["lineages"][L]["leaf"])\n                     != (lin["state"], lin["leaf"]))', TOOLS, ["DR39"]),
    ("T377", "warrant/graph.py", 'and (rep0["lineages"][L]["state"], rep0["lineages"][L]["reliance"], rep0["lineages"][L]["leaf"])\n                     != (lin["state"], lin["reliance"], lin["leaf"]))',
     'and (rep0["lineages"][L]["state"], rep0["lineages"][L]["reliance"])\n                     != (lin["state"], lin["reliance"]))', TOOLS, ["DR41"]),
    ("T378", "warrant/graph.py", 'and (rep0["lineages"][L]["state"], rep0["lineages"][L]["reliance"], rep0["lineages"][L]["leaf"])\n                     != (lin["state"], lin["reliance"], lin["leaf"]))',
     'and (rep0["lineages"][L]["reliance"], rep0["lineages"][L]["leaf"])\n                     != (lin["reliance"], lin["leaf"]))', TOOLS, ["DR42"]),
    ("T379", "warrant/drift.py", "    now = drift(rep, root, head, since=False)\n", "    now = drift(rep, root, head)\n", TOOLS, ["DR43"]),
    ("T381", "warrant/graph.py", '            for x in [i] + [b for rel, b in out.get(i, []) if rel in ("attest", "challenge")]:',
     "            for x in [i]:", TOOLS, ["DR44"]),
    ("T382", "warrant/graph.py", '    for rep, ids in ((rep1, d["added"]), (rep0, d["removed"])):', '    for rep, ids in ((rep1, d["added"]),):', TOOLS, ["DR44"]),
    ("T383", "warrant/graph.py", 'if rel in ("attest", "challenge")]:', 'if rel in ("attest",)]:', TOOLS, ["DR44"]),
    ("T384", "warrant/graph.py", '"gone": L not in rep1["lineages"]', '"gone": False', TOOLS, ["DR45"]),
    ("T387", "warrant/graph.py", '"state": lin["state"], "reliance": lin["reliance"],\n                    "gone"', '"state": lin["state"], "reliance": "ELIGIBLE",\n                    "gone"', TOOLS, ["DR46"]),
    ("T388", "warrant/graph.py", '"lineage": L, "schema": lin["schema"], "state": lin["state"], "reliance": lin["reliance"],\n', '"lineage": L, "schema": None, "state": lin["state"], "reliance": lin["reliance"],\n', TOOLS, ["DR46"]),
    ("T389", "warrant/graph.py", '"lineage": L, "schema": lin["schema"], "state": lin["state"], "reliance": lin["reliance"],\n', '"lineage": L, "schema": lin["schema"], "state": None, "reliance": lin["reliance"],\n', TOOLS, ["DR46"]),
    ("T390", "warrant/across.py", '"checkout": rep.get("checkout"), **shown.get(n, {})}', '"checkout": rep.get("checkout")}', TOOLS, ["DR47"]),
    ("T391", "warrant/roadmap.py", "    D.reading(rep, repo.root)        # reliance as status", "    pass                             # reliance as status", TOOLS, ["BD21"]),
    ("T392", "tools/graph.py", "    rep = repo.report()\n    DR.reading(rep, repo.root)\n    return rep", "    rep = repo.report()\n    return rep", TOOLS, ["BD21"]),
    ("T393", "tools/graph.py", "        DR.reading(rep, repo.root, at)", "        pass", TOOLS, ["BD21"]),
    ("T394", "warrant_agent/api.py", "        D.reading(rep, ws.repo, at)   # each end", "        pass                          # each end", TOOLS, ["BD21"]),
    ("T395", "warrant_agent/api.py", "    rep = _report(ws, view)          # the filed record's", "    rep = view.report()              # the filed record's", AGENT, ["A54"]),
    ("T396", "warrant/review.py", "        D.reading(rep, repo.root)     # the view's", "        pass                          # the view's", TOOLS, ["BD22"]),
    ("T397", "warrant/snapshot.py", "    D.reading(rep, repo.root)         # a witness", "    pass                              # a witness", TOOLS, ["BD22"]),
    ("T398", "warrant/pins.py", 'subprocess.run(["git", "--no-replace-objects", "-C", str(root), *a], capture_output=True, check=True).stdout  # NOSONAR',
     'subprocess.run(["git", "-C", str(root), *a], capture_output=True, check=True).stdout  # NOSONAR', TOOLS, ["DR48"]),
    ("T399", "warrant/gate.py", 'subprocess.run(["git", "--no-replace-objects", *map(str, args)]', 'subprocess.run(["git", *map(str, args)]', TOOLS, ["DR48"]),
    ("T400", "warrant_agent/work.py", "    rep = api._report(ws, view2)      # the filed", "    rep = view2.report()              # the filed", AGENT, ["A55"]),
    ("T401", "warrant/graph.py", '"as_of": rep["as_of"], "query": query,', '"query": query,', TOOLS, ["DR49"]),
    ("T403", "warrant/roadmap.py", 'emit(VW.bound(rep, repo.root, {"ROADMAP.md": view(rep)})["ROADMAP.md"], a.out, root)', 'emit(view(rep), a.out, root)', TOOLS, ["BD23"]),
    ("T404", "warrant/claims.py", 'emit(VW.bound(rep, repo.root, {"CLAIMS.md": view(rep, repo.root)})["CLAIMS.md"], a.out, root)', 'emit(view(rep, repo.root), a.out, root)', TOOLS, ["BD23"]),
    ("T405", "warrant/review.py", 'emit(VW.bound(rep, repo.root, {"REVIEWS.md": view(rep)})["REVIEWS.md"], a.out, root)', 'emit(view(rep), a.out, root)', TOOLS, ["BD23"]),
    ("T406", "warrant/drift.py", 'out.append(f"root {res.get(\'root\')} · lens', 'out.append(f"root {str(res.get(\'root\'))[:12]} · lens', TOOLS, ["DR36"]),
    ("T373", "warrant/graph.py", '"removed": sorted(n0 - n1)', '"removed": []', TOOLS, ["DR40"]),
    ("T374", "warrant/graph.py", '"added": sorted(n1 - n0)', '"added": []', TOOLS, ["DR40"]),
    ("T375", "warrant/graph.py", '"lineages_added": sorted(set(rep1["lineages"]) - set(rep0["lineages"]))', '"lineages_added": []', TOOLS, ["DR40"]),
    ("T376", "warrant/graph.py", '"lineages_removed": sorted(set(rep0["lineages"]) - set(rep1["lineages"]))', '"lineages_removed": []', TOOLS, ["DR40"]),
    # contributor pre-flight check (tools/check_pr.py)
    ("CP1", "tools/check_pr.py",
     "        if count == 0:",
     "        if False:",
     "tests/check_pr_test.py", ["CP02"]),
    ("CP2", "tools/check_pr.py",
     "        elif count > 1:",
     "        elif False:",
     "tests/check_pr_test.py", ["CP02"]),
    ("CP3", "tools/check_pr.py",
     '    same = out.is_file() and out.read_text(encoding="utf-8") == expected',
     "    same = True",
     "tests/check_pr_test.py", ["CP03"]),
    ("CP4", "tools/check_pr.py",
     "        pairs = find if isinstance(find, list) else [(find, replace)]",
     "        pairs = [(find[0][0], None)] if isinstance(find, list) else [(find, replace)]",
     "tests/check_pr_test.py", ["CP06"]),
    ("CP5", "tools/check_pr.py",
     '    found.update(_git_lines(root, "ls-files", "--others", "--exclude-standard"))',
     "    pass",
     "tests/check_pr_test.py", ["CP07"]),
    ("CP6", "tools/check_pr.py",
     '    if base.startswith("-"):',
     "    if False:",
     "tests/check_pr_test.py", ["CP08"]),
    ("T409", "warrant/roadmap.py",
     '    eff = rep["_recs"][olin["effective"]]["body"] if olin.get("effective") else b',
     "    eff = b",
     TOOLS, ["P07"]),
    ("T410", "warrant/roadmap.py",
     '    tail = f" — {eff_res}" if olin["state"] in ("released", "done") and eff_res else ""',
     '    tail = ""',
     TOOLS, ["P07"]),
    ("T411", "warrant/roadmap.py",
     '            reason = f" — {x[\'reason\'][:120]}" if x.get("reason") else ""',
     '            reason = ""',
     TOOLS, ["P07"]),
    ("T412", "warrant/roadmap.py",
     '    p_note = f" [{p_res}]" if v["guard"] == "PENDING" and leaf_state == "released" and p_res else ""',
     '    p_note = ""',
     TOOLS, ["P07"]),
    ("T413", "warrant/roadmap.py",
     '            eff = recs[lin["effective"]]["body"] if lin.get("effective") else b',
     '            eff = b',
     TOOLS, ["P07"]),
    ("T414", "warrant/review.py",
     '        fork_joins = CH.join_records(repo.view(), a.actor)',
     '        fork_joins = []',
     TOOLS, ["R18"]),
    ("T415", "warrant/claims.py",
     '    if not path.exists() and not path.is_symlink():',
     '    if False:',
     TOOLS, ["C16b"]),
    ("T416", "warrant/review.py",
     '            return GT.cmd_due(root, _resolve_base(root, a.base), a.json, a.remote)',
     '            return GT.cmd_due(root, a.base, a.json, a.remote)',
     TOOLS, ["R19"]),
    ("T417", "warrant/gate.py",
     '            f"{str(s)[:50]!r} is not a full commit id; pass a 40-char commit SHA (e.g. $(git rev-parse HEAD))",',
     '            f"{str(s)[:50]!r} is not a full commit id",',
     TOOLS, ["R19b"]),
    # JavaScript implementation and readers (impl-js/, site/reader.mjs)
    ("JS1", "impl-js/warrant.mjs",
     '      if (sigs.some((s) => keys.some((k) => this.prep.verified.has(`${i} ${s.ed25519} ${s.key} ${k}`)))) { this.recs.set(i, r); this.basis.set(i, "SIGNED"); }',
     '      if (sigs.length) { this.recs.set(i, r); this.basis.set(i, "SIGNED"); }',
     IMPL_JS, ["J8"]),
    ("JS2", "impl-js/warrant.mjs",
     '    } else if (!maySucceed(r, this.recs.get(rt))) {',
     '    } else if (false) {',
     IMPL_JS, ["J8"]),
    ("JS3", "impl-js/warrant.mjs",
     '      else if (this.backers(i).length < this.quorum(SCHEMA_AUTHOR)) this.pending.push(i);',
     '      else if (!this.backers(i).length) this.pending.push(i);',
     IMPL_JS, ["J8"]),
    ("JS4", "impl-js/warrant.mjs",
     '      else if (pin !== null && Object.keys(pin).length && s.closed.includes(getOr(r.body, "state", null)) && r.guard.quorum < 1)',
     '      else if (false)',
     IMPL_JS, ["J8"]),
    ("JS5", "impl-js/warrant.mjs",
     '  for (const L of out) rep.lineages[L].reliance = PINS_NOT_CHECKED;',
     '  for (const L of out) void L;',
     IMPL_JS, ["J26"]),
    ("JS6", "impl-js/read.mjs",
     '    if (hashes[k] !== h) throw new Refused(`the transport altered blob ${h}: its bytes do not hash to its name`);',
     '    if (false) throw new Refused(`the transport altered blob ${h}: its bytes do not hash to its name`);',
     IMPL_JS, ["J9"]),
    ("JS7", "site/reader.mjs",
     '    if (await selfSigned(env, signed, backend)) return { identity: root, by: RULES };',
     '    if (env) return { identity: root, by: RULES };',
     IMPL_JS, ["J24"]),
    ("JS8", "site/reader.mjs",
     '  if (roots.length !== 1) {',
     '  if (roots.length === 0) {',
     IMPL_JS, ["J24"]),
    # Unified Lifecycle Envelope (warrant/envelope.py, warrant_agent/api.py)
    ("EM01", "warrant/envelope.py",
     '    if any(_has_replay_proof(r) for _, r in accepts):',
     '    if False:',
     "tests/envelope_test.py", ["EV1"]),
    ("EM02", "warrant/envelope.py",
     '    if target_id and target_id in rep.get("versions", {}) and eff != target_id:',
     '    if False:',
     "tests/envelope_test.py", ["EV1"]),
    ("EM03", "warrant/envelope.py",
     '        if rel == "challenge" and (rep["challenges"].get(c) or {}).get("stands")',
     '        if False',
     "tests/envelope_test.py", ["EV2"]),
    ("EM04", "warrant/envelope.py",
     '            earliest_until = until if earliest_until is None else min(earliest_until, until)',
     '            earliest_until = until if earliest_until is None else max(earliest_until, until)',
     "tests/envelope_test.py", ["EV3"]),
    ("EM05", "warrant/envelope.py",
     '    if reliance_status == D.STALE or drift["status"] == "CHANGED":',
     '    if False:',
     "tests/envelope_test.py", ["EV4"]),
    ("EM06", "warrant/envelope.py",
     '    window_hours = solo.get("window_hours")',
     '    window_hours = None',
     "tests/envelope_test.py", ["EV5"]),
    ("EM07", "warrant_agent/api.py",
     '        data = EV.envelope_of(rep, i, view.recs, profile, ws.repo, view.basis)',
     '        data = {}',
     "tests/envelope_test.py", ["EV7"]),
]


def table():
    return {m[0]: [m[1], m[4], m[5]] for m in MUTANTS}


def jobs():
    """How many mutants run at once: MUTANT_JOBS, or the processors up to 4 (each run is one test file, a few hundred
    MB at most; more at once only competes for the same cores)."""
    try:
        n = int(os.environ.get("MUTANT_JOBS", "0"))
    except ValueError:
        n = 0
    return max(1, n or min(os.cpu_count() or 1, 4))


# Git's automatic maintenance runs detached after a commit and writes .git/objects/maintenance.lock in a temporary
# repository a test is already removing: the test then fails on "No such file or directory" and its mutant reads as
# SURVIVED (WM14 on #605, UM10 on #607, 2026-11-26). The runs a mutant makes start no maintenance.
NO_GIT_MAINTENANCE = {"GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "maintenance.auto", "GIT_CONFIG_VALUE_0": "false",
                      "GIT_CONFIG_KEY_1": "gc.auto", "GIT_CONFIG_VALUE_1": "0"}
_NODE_DIR = str(Path(shutil.which("node")).parent) if shutil.which("node") else None
_BASE_PATH = ":".join(dict.fromkeys([p for p in (_NODE_DIR,) if p] + ["/usr/bin", "/bin", "/opt/homebrew/bin"]))


def run(test, cwd, tmp=TMP, extra=None):
    """(exit status, output); a run past the timeout is status None with what it printed (TIMEOUT, never a kill).
    `extra`: the WARRANT_SECTION / WARRANT_STOP / WARRANT_CASE_MAP / WARRANT_LIST_SECTIONS of tests/world.py."""
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run([sys.executable, "-B", test], cwd=cwd, capture_output=True, text=True, timeout=900,
                           env={"PATH": _BASE_PATH, "PYTHONDONTWRITEBYTECODE": "1",
                                "HOME": str(Path.home()), "TMPDIR": str(tmp), **NO_GIT_MAINTENANCE, **(extra or {})})
    except subprocess.TimeoutExpired as e:
        return None, (e.stdout or "") if isinstance(e.stdout, str) else (e.stdout or b"").decode(errors="replace")
    return r.returncode, r.stdout + r.stderr


def failed(out, cases):
    return sorted({c for line in out.splitlines() for c in cases if line.startswith(f"FAIL {c} ") or line == f"FAIL {c}"})


def copy_tree(dest=COPY):
    """The whole tree into `dest`: every tracked file and every untracked one Git does not ignore (the hermetic
    identity: a folder list leaves out what a test reads)."""
    if dest.exists():
        shutil.rmtree(dest)
    files = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                           capture_output=True, check=True).stdout.decode().split("\0")
    for f in filter(None, files):
        src = ROOT / f
        if src.is_file() or src.is_symlink():
            (dest / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / f, follow_symlinks=False)


def sections_of(test, cwd, tmp=TMP):
    """The sections of a test file, in order, or [] for one without (it runs whole)."""
    rc, out = run(test, cwd, tmp, {"WARRANT_LIST_SECTIONS": "1"})
    line = next((x for x in out.splitlines() if x.startswith("SECTIONS ")), None)
    return line.split()[1:] if rc == 0 and line else []


def case_map(tests, places):
    """({test: {case: {section, ...}}}, [refusal]): every section of each test file run alone and unmutated (the
    whole file when it has none), each check it prints mapped to the section that printed it. A run that is not green
    is a refusal: the section does not pass alone."""
    runs = [(t, sec) for t in sorted(tests) for sec in (sections_of(t, places[0][0], places[0][1]) or [None])]
    free, out, refused, lock = queue.Queue(), {t: {} for t in tests}, [], threading.Lock()
    for p in places:
        free.put(p)

    def one(job):
        t, sec = job
        copy, tmp = free.get()
        try:
            m = tmp / f"case-map-{os.getpid()}-{threading.get_ident()}.tsv"
            m.unlink(missing_ok=True)
            rc, text = run(t, copy, tmp, {"WARRANT_CASE_MAP": str(m), **({"WARRANT_SECTION": sec} if sec else {})})
            rows = [x.split("\t") for x in m.read_text().splitlines()] if m.exists() and sec else []
            if not sec:          # a file without sections, with a check of its own: the cases it printed (ok/FAIL lines)
                rows = [(x[5:].split()[0], "main") for x in text.splitlines() if x[:5] in ("ok   ", "FAIL ") and x[5:].split()]
            m.unlink(missing_ok=True)
        finally:
            free.put((copy, tmp))
        with lock:
            if rc != 0:                      # red, or past the timeout (None): no case it printed may be credited
                refused.append(f"{t} {sec or '(whole)'}{' TIMEOUT' if rc is None else ''}\n{text[-1500:]}")
            for case, where in rows:
                out[t].setdefault(case, set()).add("main" if not sec or where == "main" else where)
    with ThreadPoolExecutor(len(places)) as pool:
        list(pool.map(one, runs))
    return out, refused


def home_sections(cases_of, cases):
    """The sections to run for `cases` ({case: {section}} of one test file), sorted; ["main"] means the whole file;
    None when a case is in no section (NO_SECTION: never a full run that might find it)."""
    homes = [cases_of.get(c) for c in cases]
    if not cases or not all(homes):
        return None
    secs = set().union(*homes)
    return ["main"] if "main" in secs else sorted(secs)


def combinations(rows, ids, where, places):
    """[refusal]: each set of two or more sections some mutant of `ids` runs together, run so, unmutated. Each section
    passing alone does not make them pass together: one may leave the state another reads (Codex on #391 at 52e05290:
    a and c, with b between them clearing it, failed together and credited a kill to a mutant of an unused file)."""
    combos = sorted({(rows[i][4], tuple(s)) for i in ids
                     for s in [home_sections(where.get(rows[i][4], {}), rows[i][5])] if s and len(s) > 1})
    copy, tmp = places[0]
    out = []
    for test, secs in combos:
        rc, text = run(test, copy, tmp, {"WARRANT_SECTION": ",".join(secs)})
        if rc != 0:
            out.append(f"{test} {','.join(secs)}{' TIMEOUT' if rc is None else ''}\n{text[-1500:]}")
    return out


# --whole: every mutant runs its whole test file, as before sections (no map, no stop). The default runs sections only,
# so a mutant killed alone is not also run against the whole file; a later section's state hiding the kill in a whole
# run is the residual (docs/REPOSITORY.md). --whole is for when time does not press.
WHOLE = False


def shard(ids, k, n):
    return [i for j, i in enumerate(ids) if j % n == k - 1]


def run_mutants(ids):
    """Each mutant in its own copy of the tree, `jobs()` at once: a worker owns a copy and a TMPDIR while it mutates,
    runs and restores, so no run sees another's mutation. Rows come back in the order of `ids`."""
    workers = max(1, min(jobs(), len(ids)))
    places = [(COPY, TMP)] + [(COPY.with_name(f"mutants-{w}"), TMP.with_name(f"mutants-tmp-{w}")) for w in range(1, workers)]
    for d, t in places:
        copy_tree(d)
        shutil.rmtree(t, ignore_errors=True)     # a killed run ends at os._exit: its temporary directories stay behind
        t.mkdir(parents=True, exist_ok=True)
    rows = {m[0]: m for m in MUTANTS}
    if WHOLE:
        where, refused = {}, []
        for test in sorted({rows[i][4] for i in ids}):
            rc, out = run(test, COPY)
            if rc != 0:
                refused.append(f"{test} (whole)\n{out[-1500:]}")
    else:
        where, refused = case_map({rows[i][4] for i in ids}, places)
        refused += combinations(rows, ids, where, places)
    if refused:
        print("BASELINE_RED (a section, a set of sections a mutant runs, or a file does not pass unmutated)\n"
              + "\n".join(refused))
        return None
    free, lock = queue.Queue(), threading.Lock()
    for p in places:
        free.put(p)

    def one(i):
        _, path, old, new, test, cases = rows[i]
        pairs = old if isinstance(old, list) else [(old, new)]
        copy, tmp = free.get()
        try:
            f = copy / path
            src = f.read_text()
            stale = [o for o, _ in pairs if src.count(o) != 1]
            secs = ["main"] if WHOLE else home_sections(where.get(test, {}), cases)
            if stale:
                r = {"id": i, "outcome": "STALE", "detail": f"a find text does not occur once in {path}: {stale[0][:60]!r}"}
            elif secs is None:
                r = {"id": i, "outcome": "NO_SECTION", "detail": f"no clean run of {test} printed the case(s) "
                     f"{[c for c in cases if c not in where.get(test, {})]}"}
            else:
                mutated = src
                for o, n in pairs:
                    mutated = mutated.replace(o, n)
                f.write_text(mutated)
                env = ({} if WHOLE else {"WARRANT_STOP": ",".join(cases)}) | ({} if secs == ["main"] else {"WARRANT_SECTION": ",".join(secs)})
                try:
                    rc, out = run(test, copy, tmp, env)
                finally:
                    f.write_text(src)
                hit = failed(out, cases) if rc is not None else []
                r = {"id": i, "outcome": "KILLED" if hit else "SURVIVED" if rc is not None else "TIMEOUT", "failed": hit,
                     "rc": rc, "sections": secs, "detail": "" if hit else out[-600:]}
        finally:
            free.put((copy, tmp))
        with lock:
            print(f"{i} {r['outcome']} {path} by {test} {cases}" + (f": {r['detail'][-300:]}" if r["outcome"] != "KILLED" else ""), flush=True)
        return r

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one, ids))


def definition():
    return hashlib.sha256(json.dumps(MUTANTS, sort_keys=True).encode()).hexdigest()


def duplicates():
    """Ids that name more than one row: a merge that kept both sides of a row (tests/mutants.py merges as union,
    .gitattributes) is refused here, never run twice under one id."""
    ids = [m[0] for m in MUTANTS]
    return sorted({i for i in ids if ids.count(i) > 1})


def main(argv):
    twice = duplicates()
    if twice:
        print(f"DUPLICATE mutant ids {twice}: one row each", file=sys.stderr)
        return 2
    if argv[:1] == ["--list"]:
        print(json.dumps(table(), indent=1, sort_keys=True))
        return 0
    if argv[:1] == ["--merge"]:
        out, parts = argv[1], argv[2:]
        seen, rows = {}, []
        for p in parts:
            doc = json.loads(Path(p).read_text())
            if doc["definition"] != definition():
                print(f"MERGE_REFUSED {p} is a matrix of another mutant list")
                return 2
            for r in doc["rows"]:
                seen[r["id"]] = seen.get(r["id"], 0) + 1
                rows.append(r)
        want = [m[0] for m in MUTANTS]
        bad = sorted(set(want) - set(seen)) + sorted(i for i, n in seen.items() if n != 1 or i not in want)
        notkilled = sorted(r["id"] for r in rows if r["outcome"] != "KILLED" or not r.get("failed"))
        Path(out).write_text(json.dumps({"definition": definition(), "rows": sorted(rows, key=lambda r: r["id"])}, indent=1))
        print(f"merged {len(rows)} rows of {len(want)} mutants; missing or repeated: {bad or 'none'}; not killed: {notkilled or 'none'}")
        return 1 if bad or notkilled else 0
    global WHOLE
    matrix, k, n, ids = None, 1, 1, []
    it = iter(argv)
    for a in it:
        if a == "--whole":
            WHOLE = True
        elif a == "--matrix":
            matrix = next(it)
        elif a == "--shard":
            k, n = map(int, next(it).split("/"))
        else:
            ids.append(a)
    known = [m[0] for m in MUTANTS]
    unknown = [i for i in ids if i not in known]
    if unknown:
        print(f"UNKNOWN_MUTANT {unknown}")
        return 2
    ids = shard(ids or known, k, n)
    rows = run_mutants(ids)
    if rows is None:
        return 2
    if matrix:
        Path(matrix).write_text(json.dumps({"definition": definition(), "rows": rows}, indent=1))
    survived = [r["id"] for r in rows if r["outcome"] != "KILLED"]
    print(f"{len(rows) - len(survived)} of {len(rows)} killed" + (f"; not killed: {survived}" if survived else ""))
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
