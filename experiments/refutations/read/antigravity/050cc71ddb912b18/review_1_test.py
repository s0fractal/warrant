"""Review test F1: moving a standing challenge from .warrant/records.jsonl to a declared source must not
hide it from warrant.differential --release."""
import contextlib
import cryptography
import io
import json
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from tests.world import Repo, git  # noqa: E402
from warrant import differential as DF  # noqa: E402
from warrant import repo as RP  # noqa: E402


def make_n_python(home, version="0.2"):
    v = home / "venv-n"
    venv.create(v, with_pip=False, symlinks=True)
    py = v / "bin" / "python"
    site = Path(subprocess.check_output(
        [str(py), "-I", "-c", 'import sysconfig; print(sysconfig.get_path("purelib"))'],
        text=True,
    ).strip())
    (site / "deps.pth").write_text(str(Path(cryptography.__file__).resolve().parents[1]) + "\n")
    (site / "warrant").symlink_to(ROOT / "warrant")
    di = site / f"warrant_graph-{version}.dist-info"
    di.mkdir()
    (di / "METADATA").write_text(f"Metadata-Version: 2.1\nName: warrant-graph\nVersion: {version}\n")
    return py


def make_source_branch(root, home, ref, files):
    idx = home / ("idx-" + ref.replace("/", "_"))
    if idx.exists():
        idx.unlink()
    env = dict(os.environ, GIT_INDEX_FILE=str(idx))
    for relpath, content in files.items():
        blob = subprocess.run(
            ["git", "-C", str(root), "hash-object", "-w", "--stdin"],
            input=content, capture_output=True, check=True,
        ).stdout.decode().strip()
        subprocess.run(
            ["git", "-C", str(root), "update-index", "--add", "--cacheinfo", f"100644,{blob},{relpath}"],
            env=env, check=True,
        )
    tree = subprocess.run(
        ["git", "-C", str(root), "write-tree"], env=env, capture_output=True, check=True,
    ).stdout.decode().strip()
    commit = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", "commit-tree", tree, "-m", "src"],
        capture_output=True, check=True,
    ).stdout.decode().strip()
    git(root, "update-ref", ref, commit)


def run_diff(py, root, ver="1.0"):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = DF.main(["--python", str(py), "--root", str(root), "--release", ver])
    return code, json.loads(out.getvalue())


def main():
    r = Repo(git_init=True)
    try:
        py = make_n_python(r.home, "0.2")
        o = r.entity("alice", "obligation@1", {"state": "open", "statement": "release 1.0", "serves": []})
        closed = r.entity(
            "alice", "obligation@1",
            {"state": "done", "statement": "release 1.0", "serves": [], "refs": ["warrant-graph==1.0"]},
            lineage=o,
        )
        r.attest("bob", closed, verdict="accept")
        records = r.dot / "records.jsonl"
        before = set(records.read_bytes().splitlines())
        r.put("alice", "challenge", {"target": closed, "statement": "hold release"}, refs=[closed])
        chal_line, = set(records.read_bytes().splitlines()) - before
        r.commit("n 0.2")
        git(r.root, "tag", "v0.2")

        c_before, v_before = run_diff(py, r.root, "1.0")
        make_source_branch(r.root, r.home, "refs/heads/stores/alice", {".warrant/records.jsonl": chal_line + b"\n"})
        (r.dot / "sources.json").write_text(json.dumps({
            "warrant": "sources/1",
            "sources": [{"name": "alice", "ref": "refs/heads/stores/alice", "actors": ["alice"]}],
        }))
        kept = records.read_bytes()
        records.write_bytes(b"".join(x + b"\n" for x in kept.splitlines() if x != chal_line))

        reliance = RP.Repo(r.root).report()["lineages"][o]["reliance"]
        c_after, v_after = run_diff(py, r.root, "1.0")
        ok = (
            c_before == 1 and v_before.get("verdict") == "REFUSED"
            and reliance == "CHALLENGED"
            and c_after == 1 and v_after.get("verdict") == "REFUSED"
        )
        if ok:
            print("ok F1 moving a standing challenge to a declared source still refuses --release")
            return 0
        print(
            f"FAIL F1 moving a standing challenge to a declared source bypassed --release: "
            f"before={(c_before, v_before.get('verdict'))} reliance={reliance} "
            f"after={(c_after, v_after.get('verdict'), v_after.get('release'))}"
        )
        return 1
    finally:
        r.tmp.cleanup()


if __name__ == "__main__":
    sys.exit(main())
