"""Review test F3: tools/graph.py code_id must bind tracked files even when they match .gitignore."""
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_graph_tool():
    spec = importlib.util.spec_from_file_location("graph_tool_review3", ROOT / "tools" / "graph.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    tg = _load_graph_tool()
    with tempfile.TemporaryDirectory() as d:
        repo = Path(d)
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@invalid"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "test"], check=True)
        (repo / ".gitignore").write_text("tracked.py\n")
        (repo / "tracked.py").write_text("X = 1\n")
        subprocess.run(["git", "-C", str(repo), "add", ".gitignore"], check=True)
        subprocess.run(["git", "-C", str(repo), "add", "-f", "tracked.py"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init"], check=True)

        c1 = tg.code_id(repo)
        (repo / "tracked.py").write_text("X = 2\n")
        c2 = tg.code_id(repo)
        subprocess.run(["git", "-C", str(repo), "commit", "-qam", "edit tracked"], check=True)
        c3 = tg.code_id(repo)

    ok = c1 != c2 and c1 != c3
    if ok:
        print("ok F3 tools/graph.py code_id binds tracked files matching .gitignore")
        return 0
    print(f"FAIL F3 tools/graph.py code_id ignored edits to a tracked gitignored file: c1={c1} c2={c2} c3={c3}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
