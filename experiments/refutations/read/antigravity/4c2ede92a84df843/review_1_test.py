"""Review test F1: tools/graph.py code_id must not mutate .git/objects or fail on a read-only checkout."""
import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_graph_tool():
    spec = importlib.util.spec_from_file_location("graph_tool_review", ROOT / "tools" / "graph.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _object_files(repo):
    objs = repo / ".git" / "objects"
    return {str(p.relative_to(objs)) for p in objs.rglob("*") if p.is_file()}


def _chmod_tree(root, dir_mode, file_mode):
    paths = list(root.rglob("*"))
    if dir_mode & 0o200:
        os.chmod(root, dir_mode)
        for p in paths:
            os.chmod(p, dir_mode if p.is_dir() else file_mode)
    else:
        for p in reversed(paths):
            os.chmod(p, dir_mode if p.is_dir() else file_mode)
        os.chmod(root, dir_mode)


def main():
    tg = _load_graph_tool()
    with tempfile.TemporaryDirectory() as d:
        repo = Path(d)
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@invalid"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
        (repo / "lib").mkdir()
        (repo / "lib" / "code.py").write_text("X = 1\n")
        (repo / ".warrant").mkdir()
        (repo / ".warrant" / "v3.json").write_text("{}\n")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init"], check=True)

        # Clean checkout first, then dirty working tree: neither may write to .git/objects
        before_clean = _object_files(repo)
        clean_id = tg.code_id(repo)
        added_clean = _object_files(repo) - before_clean

        (repo / "lib" / "code.py").write_text("X = 2\n")
        before_dirty = _object_files(repo)
        dirty_id = tg.code_id(repo)
        added_dirty = _object_files(repo) - before_dirty

        # Read-only .git/objects: code_id must still succeed and return the same identity
        objs = repo / ".git" / "objects"
        ro_err = None
        ro_id = None
        _chmod_tree(objs, 0o555, 0o444)
        try:
            ro_id = tg.code_id(repo)
        except Exception as e:
            ro_err = f"{type(e).__name__}: {e}"
        finally:
            _chmod_tree(objs, 0o755, 0o644)

    ok = not added_clean and not added_dirty and ro_err is None and ro_id == dirty_id and clean_id != dirty_id
    if ok:
        print("ok F1 tools/graph.py code_id writes nothing to .git/objects and succeeds on a read-only checkout")
        return 0
    print(f"FAIL F1 tools/graph.py code_id mutated .git/objects or failed read-only: "
          f"added_clean={sorted(added_clean)} added_dirty={sorted(added_dirty)} ro_err={ro_err}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
