"""What four checks say of a record that was seen in a store and then: deleted, its signature spoiled or taken off, laid in
the store's own archive, moved to a source.

    python experiments/one-rule/seen.py        (from the repository's root)

An anchor (warrant.anchor.check), a public anchor's history (public_anchor.against_history, no proof needed), `warrant
status` on the checkout's history (removed), and whether a snapshot@1 witness that saw it would sign the store as it
is (snapshot.holds): it signs the store's own records alone, so it refuses one whose record moved."""
import json
import os
import subprocess
import sys

sys.path.insert(0, "tests")
from verify_test import AN, KEYS, M, R, RP, SN, anchored_store  # noqa: E402
from world import moved_to_source  # noqa: E402

from warrant import jcs as C  # noqa: E402
from warrant import public_anchor as PA  # noqa: E402
from warrant import removed as RV  # noqa: E402


def spoiled(sig):
    k = max(sig, key=lambda q: len(str(sig[q])))
    return dict(sig, **{k: ("1" if sig[k][0] != "1" else "2") + sig[k][1:]})


def ask(what):
    a, b = anchored_store("s0fractal/a", carol=False), anchored_store("s0fractal/b")
    b.put("alice", "schema", AN.SCHEMA)
    base = a.store.lines()
    x = a.entity("bob", "obligation@1", {"state": "open", "statement": "x", "serves": []})
    seen = a.commit("x is seen")
    AN.witness(RP.Repo(b.root), a.root, "carol", KEYS["carol"])
    roots = M.roots(SN.at_commit(a.root, seen))
    file, lines = a.dot / "records.jsonl", a.store.lines()
    mine = [ln for ln in lines if R.rid(json.loads(ln)["record"]) == x]
    rest = [ln for ln in lines if ln not in mine]
    if what in ("signature spoiled", "signature taken off"):
        env = json.loads(mine[0])
        env["sig"] = spoiled(env["sig"]) if what == "signature spoiled" else None
        file.write_bytes(b"".join(C.canon(env) + b"\n" if ln in mine else ln for ln in lines))
    elif what == "moved to a source":
        moved_to_source(a, base, "bob")
    elif what != "nothing":
        file.write_bytes(b"".join(rest))
        if what == "laid in its archive":
            (a.dot / "archive" / "2026-12").mkdir(parents=True)
            (a.dot / "archive" / "2026-12" / "records.jsonl").write_bytes(mine[0])
    now = a.commit(what)
    repo = RP.Repo(a.root)
    public = PA.against_history(repo, {roots["records"]: roots["size"]["records"]})[roots["records"]]
    run = subprocess.run([sys.executable, "-m", "warrant", "status", "--json"], cwd=a.root, capture_output=True, text=True,
                         env=dict(os.environ, PYTHONPATH=os.getcwd()))
    doc = json.loads((a.dot / "v3.json").read_text())
    status = json.loads(run.stdout)["removed"]
    say = lambda gone: "GONE" if gone else "held"      # noqa: E731
    return (say(x in AN.check(RP.Repo(b.root), a.root)["anchors"][0]["missing"]), say(x in public["missing"]),
            say(x in [g["id"] for g in status["records"]]), "refuses" if SN.holds(SN.at_commit(a.root, seen), RV.at(a.root, now, SN.at_commit(a.root, now), doc)) else "signs")


if __name__ == "__main__":
    print(f"{'':22}{'anchor':10}{'public':10}{'status':10}snapshot@1's witness")
    for w in ("nothing", "deleted", "signature spoiled", "signature taken off", "laid in its archive", "moved to a source"):
        print(f"{w:22}" + "".join(f"{x:10}" for x in ask(w)).rstrip())
