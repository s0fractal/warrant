"""Regression test for frontier declined: a later answer (non-decline attest or challenge) clears declined."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from warrant import graph as G
from warrant import repo as RP
from world import Repo


def main():
    r = Repo()
    ask = lambda k: r.entity("alice", "goal@1", {"state": "open", "key": k, "text": "replay it?",
                                                 "opened": {"for": "bob"}})
    q_ans, q_chal, q_dec = ask("Q1"), ask("Q2"), ask("Q3")
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "replayed", "serves": []})
    done = r.entity("alice", "obligation@1",
                    {"state": "done", "statement": "replayed", "serves": [], "opened": {"for": "bob"}},
                    lineage=o)

    for v in (q_ans, q_chal, done):
        r.attest("bob", v, verdict="decline", reason="no tools here")
    r.attest("bob", q_dec, verdict="decline", reason="still cannot")

    rep_before = RP.Repo(r.root).report()
    before_dec = {x["version"] for x in G.frontier(rep_before, r.profile, "bob")["declined"]}

    # Later, bob actually answers three of the four: accepts the closure, answers Q1, challenges Q2.
    r.attest("bob", done, verdict="accept")
    r.attest("bob", q_ans, verdict="answered")
    r.put("bob", "challenge", {"target": q_chal, "statement": "question rests on a false premise"}, refs=[q_chal])

    rep = RP.Repo(r.root).report()
    f = G.frontier(rep, r.profile, "bob")
    dec = {x["version"]: x["reason"] for x in f["declined"]}

    ok = (
        before_dec == {q_ans, q_chal, done, q_dec}
        and rep["versions"][done]["guard"] == "MET"
        and "bob" in rep["versions"][done]["accepted_by"]
        and f["asked"] == []
        and done not in dec
        and q_ans not in dec
        and q_chal not in dec
        and dec.get(q_dec) == "still cannot"
    )
    if ok:
        print("ok F1 answering (accept, non-decline attest, or challenge) clears a previously declined ask")
        return 0
    print(f"FAIL F1 answered/accepted/challenged versions remained in declined: {sorted(dec.items())}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
