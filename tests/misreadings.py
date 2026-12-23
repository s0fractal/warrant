"""What readers of docs/V3.md took a rule to say and it does not (experiments/strangers-read), each as the change that makes
impl-js/warrant.mjs read it so: name -> (text of the engine, the text in its place). The number is the experiment's.
tests/impl_js_test.py J42 runs the vectors against each: one that agrees with every vector is a mistake another
implementation can make unnoticed. Add the mistake here when a reader makes a new one, and a world to tests/core_test.py when no
vector sees it."""
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ATT = "if (x.actor !== r.actor && this.holds(x.actor, g.roles)"
BACK = "    return sorted([...out].filter((a) => this.holds(a, [SCHEMA_AUTHOR])));"
MISREADINGS = {
    "01 a role in the guard does not count a challenge": ('else if (t !== undefined && t.guard && this.holds(r.actor, t.guard.roles))', 'else if (false)'),
    "01 a target's own actor does not count": ('if (t !== undefined && r.actor === t.actor) why', 'if (false) why'),
    "01 reproduced by anyone": ('if (this.holds(y.actor, ["replayer"]) && REPLAY', 'if (REPLAY'),
    "01 reproduced on another version": ('pyEq(on, x) && v === "reproduces"', 'v === "reproduces"'),
    "02 a challenge ends when its target is effective": ('lin.path.indexOf(eff) <= lin.path.indexOf(x)', 'lin.path.indexOf(eff) < lin.path.indexOf(x)'),
    "02 stands only once effective (until turned round)": ('lin.path.indexOf(eff) <= lin.path.indexOf(x)', 'lin.path.indexOf(eff) > lin.path.indexOf(x)'),
    "02 nothing stands while nothing is effective": ('stands = eff === null || (', 'stands = eff !== null && ('),
    "03 own attest counts": (ATT, "if (this.holds(x.actor, g.roles)"),
    "03 own attest spoils the others": ("        acc = sorted(s);", "        acc = (this.attests.get(v) || []).some((a) => this.recs.get(a).actor === r.actor) ? [] : sorted(s);"),
    "03 attests counted, not actors": ("s.add(x.actor);\n", "s.add(x.actor + (s.has(x.actor) ? a : \"\"));\n"),
    "04 earlier versions' requires forgotten": ("for (let cur = v; cur !== null; cur = this.recs.get(cur).lineage) for", "for (const cur of [v]) for"),
    "04 requires hold a version that closes nothing": ('if ((this.schemaOf(v).closed || []).includes(getOr(r.body, "state", null))) closing', 'closing'),
    "04 a guardless closure needs nothing": ('includes(getOr(r.body, "state", null))) closing', 'includes(getOr(r.body, "state", null)) && g !== null) closing'),
    "05 a role left out is weaker": ("!g.roles.every((x) => req.roles.includes(x)))", "(!g.roles.every((x) => req.roles.includes(x)) || !req.roles.every((x) => g.roles.includes(x))))"),
    "05 a new role is not weaker": ("(req.quorum > 0 && !g.roles.every((x) => req.roles.includes(x)))", "false"),
    "05 only a role left out is weaker": ("!g.roles.every((x) => req.roles.includes(x)))", "!req.roles.every((x) => g.roles.includes(x)))"),
    "05 roles compared at quorum 0": ("(req.quorum > 0 && !g", "(!g"),
    "06 the filer counted twice when it attests": (BACK, BACK.replace("return sorted(", "const f = this.recs.get(i).actor, again = (this.attests.get(i) || []).some((a) => this.recs.get(a).actor === f && getOr(this.recs.get(a).body, \"verdict\", null) === \"accept\");\n    return sorted(").replace("[...out]", "[...out, ...(again ? [f] : [])]")),
    "06 the filer counts without the role": (BACK, BACK.replace("(a) => this", "(a) => a === this.recs.get(i).actor || this")),
    "06 the filer does not count unless it attests": ("    out.add(this.recs.get(i).actor);\n", ""),
    "06 an absent quorum is none": ("q[role] : 1; }", "q[role] : 0; }"),
    "06 anyone who attests counts": (BACK, "    return sorted([...out]);"),
    "07 an equal date refused": ("p.at <= r.at", "p.at < r.at"),
    "07 the date the other way round": ("p.at <= r.at", "p.at >= r.at"),
    "07 another actor's record as prev": ("p && p.actor === r.actor && p", "p && p"),
    "08 a challenge of any version lowers it": ("(standing.get(eff) || []).length ?", "lin.path.some((v) => (standing.get(v) || []).length) ?"),
    "08 CHALLENGED before PENDING": ('eff === null ? "PENDING" : (standing.get(eff) || []).length ?', 'lin.path.some((v) => (standing.get(v) || []).length) && eff === null ? "CHALLENGED" : eff === null ? "PENDING" : (standing.get(eff) || []).length ?'),
}


def seen(src, js, node):
    """What is wrong with the vectors in js/vectors: the misreadings of `src` they agree with, or the engine they do not."""
    def agrees(text):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(js / "check_vectors.mjs", d)
            Path(d, "warrant.mjs").write_text(text)
            p = subprocess.run([node, str(Path(d, "check_vectors.mjs")), str(js / "vectors")], capture_output=True, text=True,
                               check=False, timeout=600)
            if p.returncode and not p.stdout.startswith("FAIL"):
                raise RuntimeError(p.stderr[-400:])          # it did not run: no disagreement was seen
            return not p.returncode

    gone = [n for n, (a, _) in MISREADINGS.items() if src.count(a) != 1]
    if gone:
        return [f"no one place in the engine for: {n}" for n in gone]
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        right = pool.submit(agrees, src)
        got = list(pool.map(lambda x: agrees(src.replace(*x)), MISREADINGS.values()))
    return [n for n, same in zip(MISREADINGS, got) if same] + ([] if right.result() else ["the engine as it is"])
