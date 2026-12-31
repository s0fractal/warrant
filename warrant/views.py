"""What binds a generated view (ROADMAP.md, CLAIMS.md, REVIEWS.md, WITNESSES.md) to what decided it: one line under its
title naming `root`, the store's full snapshot, and `lens`, warrant.graph.answer's content address of the code, the
trust, the profile, the view's name and the checkout read (the working tree outside the store, .warrant/claims.json,
the tool that rendered it when it is not the package, and the code tree of each commit CLAIMS.md compares with HEAD).

One definition for `tools/graph.py render` and the public `warrant roadmap view`, `warrant claims view` and `warrant
review view`, which once printed only a 12-character snapshot prefix and no lens (Codex e283140f on G11)."""
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

from . import graph as G
from .drift import checked
from .repo import code_tree


def code_id(root, tool=None):
    """What decides a view besides the records, trust and profile: the working tree outside the store as one git tree id
    (a temporary index over every file Git tracks or would add, so two different uncommitted edits are two ids, not one
    `dirty` flag; None for a store with no checkout), the bytes of .warrant/claims.json (which shapes CLAIMS.md; the store's directory is not in that tree) and
    the bytes of `tool`, the file that rendered it when it is not this package (whose digest the report's `code`
    names), which may come from another checkout (Codex 21eb439d on G11). To ask writes nothing in the repository: the
    objects of that tree go to a temporary directory beside the index."""
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ)
        (Path(d) / "objects").mkdir()       # Git takes a repository whose object directory is absent for none

        def git(*a, data=None):
            return subprocess.run(["git", "--no-replace-objects", "-C", str(root), *a], env=env, input=data, capture_output=True, check=True).stdout
        try:
            store = os.path.join(os.path.abspath(root), os.fsdecode(git("rev-parse", "--git-path", "objects").removesuffix(b"\n")))
            hidden = git("ls-files", "-z", "--cached", "--ignored", "--exclude-standard", "--", ".", ":!.warrant")     # tracked, though .gitignore names them: `add` into an empty index passes them over
            env |= {"GIT_INDEX_FILE": str(Path(d) / "index"), "GIT_OBJECT_DIRECTORY": str(Path(d) / "objects"),
                    "GIT_ALTERNATE_OBJECT_DIRECTORIES": os.pathsep.join(['"' + store.replace("\\", "\\\\").replace('"', '\\"') + '"', *filter(None, [env.get("GIT_ALTERNATE_OBJECT_DIRECTORIES")])])}
            git("add", "-A", "--", ".", ":!.warrant")
            at = lambda f: os.path.join(os.fsencode(root), f)  # noqa: E731
            linked = lambda f: any(os.path.islink(at(f[:i])) for i, c in enumerate(f) if c == 47)      # noqa: E731  # it lies behind a link: Git takes none of it
            there = [f for f in hidden.split(b"\0") if f and not linked(f) and (os.path.islink(at(f)) or os.path.exists(at(f)) and not os.path.isdir(at(f)))]
            git("update-index", "-z", "--add", "--stdin", data=b"".join(f + b"\0" for f in there))
            tree = git("write-tree").decode().strip()
        except subprocess.CalledProcessError:
            tree = None               # a store with no checkout of its own: no working tree decides the view
    claims = Path(root) / ".warrant" / "claims.json"
    digest = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest() if p is not None and Path(p).is_file() else None  # noqa: E731
    return {"tree": tree, "claims": digest(claims), "tool": digest(tool)}


def trees_read(rep, root):
    """{commit: digest of its code tree, or None when this clone cannot read it} of every commit a checker's signed
    acceptance names: what `view` compares with HEAD, so a lens over it binds which of them the clone holds (Codex
    7f4a36c5 on G11: a depth-1 clone rendered "not this tree" under the full clone's root and lens)."""
    out = {}
    for c in sorted({x for xs in checked(rep).values() for x in xs if isinstance(x, str)}):
        try:
            t = code_tree(root, c)
        except (subprocess.CalledProcessError, TypeError):
            t = None
        out[c] = None if t is None else hashlib.sha256(json.dumps(t, sort_keys=True).encode()).hexdigest()
    return out


def bound(rep, root, views, tool=None):
    """{name: text} with each view's root and lens under its title; `rep` the report the views were rendered from."""
    code = json.dumps(dict(code_id(root, tool), trees=trees_read(rep, root)), sort_keys=True)
    out = {}
    for n, text in views.items():
        a = G.answer(rep, {"op": "view", "name": n}, None, code)
        head, _, rest = text.partition("\n")
        out[n] = f"{head}\n\nroot `{a['root']}` · lens `{a['lens']}`\n{rest}"
    return out
