#!/usr/bin/env python3
"""Review test F1: impact retains scope, text and goal for a removed question even when a surviving duty still
answers it (making the question a `missing` node in the head graph)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_impl = os.environ.get("WARRANT_IMPL")
sys.path.insert(0, _impl or str(ROOT))
sys.path.insert(1, str(ROOT / "tests"))
TOOLS = Path(_impl) / "tools" if _impl and (Path(_impl) / "tools" / "graph.py").is_file() else ROOT / "tools"
sys.path.insert(2, str(TOOLS))

from agent_world import C, R, views, world  # noqa: E402
import claims as CL                       # noqa: E402
import graph as GT                        # noqa: E402
from warrant_agent import graph as G      # noqa: E402


def _make_git_repo(src, v1, o1):
    d = Path(tempfile.mkdtemp(prefix="warrant-review-f1-"))
    (d / ".warrant" / "store" / "records").mkdir(parents=True)
    (d / ".warrant" / "store" / "blobs").mkdir(parents=True)
    keys_doc = {"bindings": "warrant-claims/bindings@1", "keys": [
        {"actor": a, "public": k.public, "proof": CL.binding_proof(k, a)}
        for a, k in sorted(src.keys.items())
    ]}
    (d / ".warrant" / "trust.json").write_bytes(C.canon(keys_doc))
    (d / ".warrant" / "roles.json").write_text(json.dumps({
        "roles": "warrant-claims/roles@1",
        "actors": {a: k.public for a, k in src.keys.items()},
    }))
    (d / ".warrant" / "roadmap.json").write_text(json.dumps({
        "roadmap": "warrant-roadmap/config@1",
        "owed_to": ["reviewer"], "accept_by": ["reviewer"], "results_accept_by": ["reviewer"],
    }))
    for p in (src.store.root / "records").iterdir():
        shutil.copy2(p, d / ".warrant" / "store" / "records" / p.name)
    for top in ("warrant", "warrant_agent", "tools"):
        (d / top).mkdir()
        (d / top / "__init__.py").write_text("")
    git = ["git", "-c", "user.name=review", "-c", "user.email=review@invalid",
           "-c", "commit.gpgsign=false", "-c", "gc.auto=0", "-C", str(d)]
    subprocess.run(git + ["init", "-q"], check=True, stderr=subprocess.DEVNULL)
    subprocess.run(git + ["add", "-A"], check=True, stderr=subprocess.DEVNULL)
    subprocess.run(git + ["commit", "-q", "-m", "base"], check=True, stderr=subprocess.DEVNULL)
    base_sha = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(git + ["rm", "-q", f".warrant/store/records/{v1}.json", f".warrant/store/records/{o1}.json"],
                   check=True, stderr=subprocess.DEVNULL)
    subprocess.run(git + ["commit", "-q", "-m", "head"], check=True, stderr=subprocess.DEVNULL)
    head_sha = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    return d, base_sha, head_sha


def main():
    src, _ = world()
    repo_dir = None
    try:
        v1 = src.file("transition", "producer", 90,
                      R.transition("ATTESTED", opened=[{"text": "Goal 1.", "scope": "roadmap:G1"}],
                                   established=["vision"]))
        q1 = f"{v1}:0"
        o1 = src.file("duty", "producer", 100,
                      R.duty("producer", "First obligation.", ["reviewer"], {"attest": {}},
                             accept_by=["reviewer"], answers=q1))
        src.file("duty", "producer", 101,
                 R.duty("producer", "Second obligation.", ["reviewer"], {"attest": {}},
                        accept_by=["reviewer"], requires=[o1], answers=q1))
        repo_dir, base_sha, head_sha = _make_git_repo(src, v1, o1)

        tok0 = views.capture(src.ws)["token"]
        _, rep0, view0 = views.load(src.ws, tok0)
        g0 = G.build(view0.snapshot(), rep0)

        (src.store.root / "records" / f"{v1}.json").unlink()
        (src.store.root / "records" / f"{o1}.json").unlink()
        tok1 = views.capture(src.ws)["token"]
        _, rep1, view1 = views.load(src.ws, tok1)
        g1 = G.build(view1.snapshot(), rep1)

        im_core = G.impact(g0, g1)
        q_core = {q["question"]: q for q in im_core["questions"]}.get(q1)

        api_res = src.call("graph", {"workspace": src.name, "op": "impact",
                                     "base_view_token": tok0, "view_token": tok1})
        q_api = next((x for x in api_res.get("ok", {}).get("data", {}).get("items", [])
                      if x.get("section") == "question" and x.get("question") == q1), None)

        im_cli = GT.impact(repo_dir, base_sha, head_sha)
        q_cli = {q["question"]: q for q in im_cli["questions"]}.get(q1)

        ok = (
            q_core is not None and q_core.get("scope") == "roadmap:G1" and q_core.get("text") == "Goal 1."
            and q_api is not None and q_api.get("scope") == "roadmap:G1" and q_api.get("text") == "Goal 1."
            and q_cli is not None and q_cli.get("scope") == "roadmap:G1" and q_cli.get("text") == "Goal 1."
            and "G1" in im_cli.get("goals", [])
        )
        if ok:
            print("ok F1 impact keeps scope, text and goal for a removed question still referenced in head")
            return 0
        print(f"FAIL F1 impact dropped scope/text/goal for removed question {q1}: "
              f"core={q_core} api={q_api} cli_goals={im_cli.get('goals')}")
        return 1
    finally:
        if repo_dir is not None:
            shutil.rmtree(repo_dir, ignore_errors=True)
        shutil.rmtree(src.base.parent, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
