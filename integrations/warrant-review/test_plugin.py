#!/usr/bin/env python3
"""The Codex plugin and its waker, without Codex and without GitHub (C1-C20, W1-W41).

    python3 integrations/warrant-review/test_plugin.py      (C8 needs the optional dependency `mcp`)
"""
import datetime
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from world import ACTORS, KEYS, Repo, git as wgit                # noqa: E402

from warrant import records as R                         # noqa: E402

results = {}


def own_sockets(waker):
    """(whether, what, detail): antigravity's process reaches a Unix socket of its own and no other. The profile says so, and
    where the sandbox is (macOS) a process under it is asked."""
    ask = ("import socket, sys\nfor p in sys.argv[1:]:\n s = socket.socket(socket.AF_UNIX)\n try:\n  s.connect(p)\n  print('open')\n"
           " except OSError:\n  print('shut')")
    with tempfile.TemporaryDirectory(dir="/tmp") as d, socket.socket(socket.AF_UNIX) as own, socket.socket(socket.AF_UNIX) as other:
        base = Path(d).resolve()
        desk, tmp = base / "d", base / "t"
        desk.mkdir()
        tmp.mkdir()
        for s, path in ((own, tmp / "s"), (other, base / "s")):
            s.bind(str(path))
            s.listen()
        prof = waker.agy_profile(desk, tmp, base / "home")
        lines = prof.splitlines()
        shut = "(deny network-outbound (remote unix-socket))"
        opened = [x for x in lines if x.startswith("(allow network-outbound")]
        ok = (shut in lines and len(opened) == 1 and lines.index(shut) < lines.index(opened[0])
              and re.findall('"([^"]*)"', opened[0]) == [str(desk), str(tmp), "/private/var/run/mDNSResponder"])
        said = None
        if ok and Path(waker.SANDBOX).exists():
            r = subprocess.run([waker.SANDBOX, "-p", prof, sys.executable, "-c", ask, str(tmp / "s"), str(base / "s")],
                               capture_output=True, text=True, check=False, cwd=str(desk), timeout=60)
            said = r.stdout.split() or r.stderr[-300:]
            ok = said == ["open", "shut"]
    return ok, ("antigravity's process reaches no Unix socket of this machine but its own and the one that looks names up: an "
                "ssh-agent would sign for it as the user"), (said, opened)


def check(cid, ok, what, detail=""):
    results[cid] = ok
    print(("ok   " if ok else "FAIL ") + f"{cid} {what}" + ("" if ok else f" | {str(detail)[:400]}"), flush=True)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WAKER = load("waker", HERE / "waker" / "waker.py")
INSTALL = load("install", HERE / "install.py")


def inside(root, rel):
    p = (root / rel).resolve()
    return rel.startswith("./") and (p == root.resolve() or root.resolve() in p.parents)


def manifests():
    market = json.loads((ROOT / ".agents" / "plugins" / "marketplace.json").read_text())
    [entry] = market["plugins"]
    src = entry["source"]
    plugin = (ROOT / src["path"]).resolve()
    check("C1", src["source"] == "local" and inside(ROOT, src["path"]) and plugin == HERE,
          "the marketplace's one plugin is this directory, by a ./ path inside the marketplace root", entry)
    man = json.loads((HERE / ".codex-plugin" / "plugin.json").read_text())
    mcp_path, skills = HERE / man["mcpServers"], HERE / man["skills"]
    mcp = json.loads(mcp_path.read_text())
    server = mcp["mcpServers"]["warrant"]
    check("C2", man["name"] == entry["name"] == "warrant-review" and inside(HERE, man["mcpServers"])
          and mcp_path.is_file() and not mcp_path.is_symlink() and inside(HERE, man["skills"]) and skills.is_dir()
          and server["command"] == "/bin/sh" and (HERE / server["args"][0]).is_file()
          and set(server["env_vars"]) == {"HOME", "PATH", "WARRANT_AGENT_MCP", "WARRANT_AGENT_CONFIG"},
          "the manifest's MCP file (a regular file) and skills are inside the plugin; the server `warrant` is its launcher",
          (man, server))
    skill = (skills / "warrant-review" / "SKILL.md").read_text()
    front = re.match(r"---\nname: (\S+)\ndescription: (.+)\n---\n", skill)
    check("C3", front is not None and front.group(1) == "warrant-review" and "AGENT.md" in skill
          and "Sign only as A," in skill and "/tmp" in skill and "`codex`" not in skill.replace("e.g. `codex`", ""),
          "the skill names itself, points to the review recipe, and states who signs (the actor the waker names, no agent "
          "fixed) and where files go")
    lookup = next(x for x in skill.splitlines() if x.startswith("MCP="))       # the skill's own line, run as written
    def found(**env):
        return subprocess.run(["/bin/sh", "-c", lookup + '; printf %s "$MCP"'], capture_output=True, text=True,
                              env={"PATH": "/usr/bin:/bin", "HOME": "/h", **env}).stdout
    got = {"none": found(), "named": found(WARRANT_AGENT_MCP="/x/bin/warrant-agent-mcp")}
    check("C17", got == {"none": "/h/.warrant/codex-mcp/bin/warrant-agent-mcp", "named": "/x/bin/warrant-agent-mcp"},
          "the skill finds the MCP server where no PATH holds it (the waker's launchd PATH): $WARRANT_AGENT_MCP, else "
          "PATH, else install.py's venv", got)
    portable(man)


PLUGIN_FIELDS = {"$schema", "name", "version", "description", "author", "homepage", "repository", "license", "keywords",
                 "extensions"}
STDIO_FIELDS = {"type", "command", "args", "env", "cwd"}
NAME = re.compile(r"(?!.*(--|\.\.))[a-z0-9]([a-z0-9.-]{0,62}[a-z0-9])?\Z")


def portable(codex_man):
    """Agent Plugins 1.0.0 (agent-plugins.org): the package any conforming client loads, and the client manifests
    agreeing with it."""
    man = json.loads((HERE / "plugin.json").read_text())
    mcp = json.loads((HERE / "mcp.json").read_text())
    claude = json.loads((HERE / ".claude-plugin" / "plugin.json").read_text())
    servers = mcp.get("mcpServers", {})
    skill_dirs = sorted(d.name for d in (HERE / "skills").iterdir() if (d / "SKILL.md").is_file())
    fronts = {d: re.match(r"---\nname: (\S+)\ndescription: .+\n---\n", (HERE / "skills" / d / "SKILL.md").read_text())
              for d in skill_dirs}
    escapes = [str(q) for q in HERE.rglob("*") if q.is_symlink() or not inside(HERE, "./" + q.relative_to(HERE).as_posix())]
    problems = {
        "manifest": set(man) <= PLUGIN_FIELDS and man.get("$schema") == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
                    and isinstance(man.get("name"), str) and NAME.match(man["name"]) is not None
                    and set(man.get("author", {})) <= {"name", "email", "url"},
        "mcp": set(mcp) == {"$schema", "mcpServers"} and mcp["$schema"] == "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
               and all(set(v) <= STDIO_FIELDS and v.get("type") == "stdio" and isinstance(v.get("command"), str)
                       and "${" not in v["command"] and "/" not in v["command"].removeprefix("./")
                       and not set(v.get("env", {})) & {"PLUGIN_ROOT", "PLUGIN_DATA"} for v in servers.values()),
        "server": servers.get("warrant") == {"type": "stdio", "command": "warrant-agent-mcp"},
        "skills": skill_dirs == ["warrant-review"] and all(f is not None and f.group(1) == d for d, f in fronts.items()),
        "contained": escapes == [],
        "clients": man["name"] == codex_man["name"] == claude["name"] and man["version"] == codex_man["version"] == claude["version"]
                   and claude.get("mcpServers") == "./mcp.json",
    }
    check("C16", all(problems.values()),
          "the plugin is an Agent Plugins 1.0.0 package (closed manifest and mcp.json, a bare server command with no "
          "placeholder, one skill per directory named as its SKILL.md, nothing linked or outside the root), and the Codex "
          "and Claude Code manifests name the same plugin and version; Claude Code's reads the portable mcp.json",
          {k: v for k, v in problems.items() if not v})


def launcher():
    d = Path(tempfile.mkdtemp(prefix="codex-plugin-"))
    fake = d / "fake-mcp"
    fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    fake.chmod(0o755)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(d), "WARRANT_AGENT_MCP": str(fake)}
    out = subprocess.run(["/bin/sh", str(HERE / "scripts" / "warrant-mcp")], env=env, capture_output=True, text=True)
    own = subprocess.run(["/bin/sh", str(HERE / "scripts" / "warrant-mcp")], capture_output=True, text=True,
                         env=dict(env, WARRANT_AGENT_CONFIG=str(d / "other.json")))
    none = subprocess.run(["/bin/sh", str(HERE / "scripts" / "warrant-mcp")], capture_output=True, text=True,
                          env={"PATH": "/nonexistent", "HOME": str(d)})
    check("C4", out.stdout.split() == ["--config", str(d / ".warrant" / "codex-warrant.json")]
          and own.stdout.split() == ["--config", str(d / "other.json")] and none.returncode == 127,
          "the launcher runs the server with the operator's configuration, another one when named, and says when "
          "there is no server", (out.stdout, own.stdout, none.returncode))


def config_edit():
    text = ('model = "x"\n\n[mcp_servers.warrant]\ncommand = "/a/warrant-agent-mcp"\nargs = ["--config", "/a.json"]\n\n'
            '[mcp_servers.warrant-181]\ncommand = "/b"\n\n[desktop]\nk = 1\n')
    got = INSTALL.TABLE.sub("", text, count=1)
    check("C5", "[mcp_servers.warrant]" not in got and "/a/warrant-agent-mcp" not in got
          and "[mcp_servers.warrant-181]\ncommand = \"/b\"" in got and "[desktop]\nk = 1" in got,
          "install removes exactly the [mcp_servers.warrant] table from config.toml", got)


def dry_install():
    """install(dry=True) with the commit, the marketplace and the configuration edit stubbed (they read the
    checkout and the operator's files): every command it would run is printed, none that changes anything
    runs, and nothing is written under its home or LaunchAgents."""
    from unittest.mock import patch
    calls = []

    def fake(cmd, **kw):
        calls.append([str(c) for c in cmd])
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    home = Path(tempfile.mkdtemp(prefix="codex-install-dry-"))
    plist = home / "LaunchAgents" / "x.plist"
    with patch.object(INSTALL, "HOME", home / "waker"), patch.object(INSTALL, "PLIST", plist), \
            patch.object(INSTALL, "head", return_value="a" * 40), patch.object(INSTALL, "marketplace"), \
            patch.object(INSTALL, "config_without_server"), patch.object(INSTALL.subprocess, "run", side_effect=fake):
        INSTALL.install(True)
    check("C13", calls == [["codex", "plugin", "marketplace", "list"]] and not (home / "waker").exists() and not plist.exists(),
          "install --dry-run runs only a read (the marketplace list): no launchctl, codex or pip command, no file "
          "(Codex finding 41141d15bbaf on f2a95e5)", calls)
    import tomllib
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    needs = {*project["tool"]["setuptools"]["packages"], project["project"]["readme"], "pyproject.toml"}
    check("C20", needs <= set(INSTALL.PACKAGE), "the installer archives every package pyproject.toml builds: without "
          "warrant_graph, added on 2026-12-20, the wheel failed and the install stopped half way (b560323f, 2026-12-24)",
          needs - set(INSTALL.PACKAGE))


def waits_for_the_old_waker():
    """install() over a launchd that still holds the old waker for three looks, and over one that never lets it go."""
    from unittest.mock import patch
    got = {}
    for name, looks in (("goes", 3), ("stays", 10 ** 6)):
        calls, left = [], [looks]

        def fake(cmd, **kw):
            cmd = [str(c) for c in cmd]
            calls.append(" ".join(cmd[:2]) if cmd[0] == "launchctl" else cmd[0])
            if cmd[:2] == ["launchctl", "print"]:
                left[0] -= 1
                return subprocess.CompletedProcess(cmd, 0 if left[0] >= 0 else 113, stdout="", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        home = Path(tempfile.mkdtemp(prefix="codex-install-wait-"))
        with patch.object(INSTALL, "HOME", home / "waker"), patch.object(INSTALL, "PLIST", home / "LaunchAgents" / "x.plist"), \
                patch.object(INSTALL, "head", return_value="a" * 40), patch.object(INSTALL, "marketplace"), \
                patch.object(INSTALL, "config_without_server"), patch.object(INSTALL, "package"), \
                patch.object(INSTALL, "repositories"), patch.object(INSTALL.time, "sleep"), \
                patch.object(INSTALL.subprocess, "run", side_effect=fake):
            try:
                INSTALL.install(False)
                end = "installed"
            except SystemExit as e:
                end = str(e)
        got[name] = ([c for c in calls if c.startswith("launchctl")], end)
    looks = ["launchctl print"]
    check("C16", got["goes"] == (["launchctl bootout", *looks * 4, "launchctl bootstrap"], "installed")
          and "launchctl bootstrap" not in got["stays"][0] and "launchctl bootstrap gui/" in got["stays"][1],
          "install starts the new waker only once launchd has let the old one go, and says the command when it does not", got)


def fixture_mirror():
    """A Waker over a scratch home whose mirror is a bare repository with two commits (heads to wake for)."""
    base = Path(tempfile.mkdtemp(prefix="codex-waker-"))
    g = ["git", "-c", "user.name=t", "-c", "user.email=t@invalid", "-c", "commit.gpgsign=false"]
    work = base / "work"
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    heads = []
    for i in range(2):
        (work / "f").write_text(str(i))
        subprocess.run([*g, "-C", str(work), "add", "-A"], check=True)
        subprocess.run([*g, "-C", str(work), "commit", "-q", "-m", str(i)], check=True)
        heads.append(subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"], capture_output=True, text=True,
                                    check=True).stdout.strip())
    home = base / "home"
    home.mkdir()
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(home / "warrant.git")], check=True)
    return base, home, heads


def entry(home, trees, repository="s0fractal/warrant", branch="master", mirror=None):
    """An entry of the waker's repositories.json: the repository it serves, with its own home and worktrees."""
    return {"repository": repository, "branch": branch, "home": str(home), "mirror": str(mirror or Path(home) / "warrant.git"),
            "trees": str(trees), "checkout": str(Path(home).parent / "operator-checkout")}


def due_json(head, pr=7):
    return {"pr": pr, "head": head, "base": "b" * 40, "branch": "topic",
            "facts": {"duty": "d" * 64, "closure": "c" * 64, "head_n": 2, "x": "e" * 40}}


class Codex:
    """A fake `codex exec`: records each command, exits `code`, and may leave a file in its worktree."""

    def __init__(self, code=0, dirty=False, says=b""):
        self.calls, self.code, self.dirty, self.says = [], code, dirty, says

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if self.says:
            kw["stdout"].write(self.says)
        if self.dirty:
            (Path(cmd[cmd.index("-C") + 1]) / "left.txt").write_text("x")
        return subprocess.CompletedProcess(cmd, self.code)


def wakes():
    base, home, heads = fixture_mirror()
    now = [1_000_000.0]
    codex = Codex()
    w = WAKER.Waker(entry(home, base / "trees"), replayers=base / "no-seeds", codex="/bin/codex", run=codex, clock=lambda: now[0])
    a = due_json(heads[0])
    first, second = w.wake(a)[1], w.wake(a)[1]
    memo = json.loads((home / "wakes" / f"7-{heads[0]}.json").read_text())
    cmd = codex.calls[0] if codex.calls else []
    text = cmd[-1] if cmd else ""
    check("C6", first.startswith("woken") and second.startswith("woken") is False and len(codex.calls) == 1
          and [t.get("exit") for t in memo["attempts"]] == [0] and memo["head"] == heads[0],
          "one wake per pull request head: a second run after a clean exit starts nothing", (first, second, memo))
    check("C7", cmd[:2] == ["/bin/codex", "exec"] and "-s" in cmd and cmd[cmd.index("-s") + 1] == "workspace-write"
          and not any("dangerously" in c for c in cmd) and all(x in text for x in ("$warrant-review", "c" * 64, "e" * 40,
                                                                                   heads[0], "warrant-mcp-call")),
          "codex exec runs sandboxed with the review skill and the facts of the head it was woken for", cmd)
    wt = Path(cmd[cmd.index("-C") + 1]) if cmd else None
    check("C10", wt is not None and wt.parent == base / "trees" and wt.name == f"7-{heads[0][:12]}"
          and wt.resolve() != w.checkout.resolve() and not wt.exists()
          and memo["attempts"][0]["worktree"] == str(wt),
          "each wake runs in its own worktree of the mirror, never the operator's checkout, removed after a clean run",
          (wt, memo))
    refused = None
    try:
        w.command(a, w.checkout)
    except ValueError as e:
        refused = str(e)
    dirty = WAKER.Waker(entry(home, base / "trees"), replayers=base / "no-seeds", codex="/bin/codex", run=Codex(dirty=True),
                        clock=lambda: now[0])
    out = dirty.wake(due_json(heads[1], pr=8))[1]
    kept = base / "trees" / f"8-{heads[1][:12]}"
    head_there = subprocess.run(["git", "-C", str(kept), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    check("C11", refused is not None and "kept" in out and (kept / "left.txt").is_file() and head_there == heads[1],
          "the operator's checkout is refused as a wake's directory; a worktree Codex left changes in is kept, "
          "detached at the head", (refused, out, head_there))

    failing = Codex(code=1)
    f = WAKER.Waker(entry(home, base / "trees"), replayers=base / "no-seeds", codex="/bin/codex", run=failing, clock=lambda: now[0])
    b = due_json(heads[1], pr=9)
    states = [f.wake(b)[1], f.wake(b)[1]]
    now[0] += WAKER.BACKOFF + 1
    states.append(f.wake(b)[1])
    now[0] += 2 * WAKER.BACKOFF + 1
    states.append(f.wake(b)[1])
    now[0] += 100 * WAKER.BACKOFF
    states.append(f.wake(b)[1])
    tries = json.loads((home / "wakes" / f"9-{heads[1]}.json").read_text())["attempts"]
    check("C12", len(failing.calls) == WAKER.MAX_TRIES == 3 and [t["exit"] for t in tries] == [1, 1, 1]
          and "retry after" in states[1] and states[2].startswith("woken") and "gave up" in states[4]
          and "gave up" in f.report(b, held=False),
          "a wake that exited non-zero is retried after a doubling backoff, three attempts in all, then given up; the "
          "listing says so", states)

    again, trees = Codex(code=1, dirty=True), []
    for _ in range(2):
        WAKER.Waker(entry(home, base / "trees"), replayers=base / "no-seeds", codex="/bin/codex", run=again, clock=lambda: now[0]).wake(
            due_json(heads[1], pr=14))
        trees.append(Path(again.calls[-1][again.calls[-1].index("-C") + 1]))
        (trees[-1] / "left.txt").rename(trees[-1] / f"of-{len(trees)}.txt")
        now[0] += 2 * WAKER.BACKOFF + 1
    check("C22", len(set(trees)) == 2 and (trees[0] / "of-1.txt").is_file() and [x.name for x in trees[1].glob("of-*")] == ["of-2.txt"],
          "a pull request's retried wake starts in a clean worktree: what the failed attempt left stays where it was", trees)

    at = "ERROR: You\u2019ve hit your usage limit. Upgrade to Pro, or try again at 4:00 AM.\n".encode()
    agent = Codex(code=1, says=b"hook: UserPromptSubmit Completed\n" + at * 2)
    r = WAKER.Waker(entry(home, base / "trees"), replayers=base / "no-seeds", codex="/bin/codex", run=agent, clock=lambda: now[0])
    c, d = due_json(heads[0], pr=10), due_json(heads[1], pr=11)

    def memo(x):
        p = home / "wakes" / f"{x['pr']}-{x['head']}.json"
        return json.loads(p.read_text()) if p.is_file() else {"attempts": []}      # none: the head was not asked for
    lines = [r.wake(c)[1], r.wake(c)[1], r.wake(d)[1]]
    once = len(agent.calls)
    for _ in range(2 * WAKER.MAX_TRIES):
        now[0] += WAKER.LIMIT_WAIT + 1
        lines.append(r.wake(c)[1])
    asked, limited = len(agent.calls), memo(c)
    now[0] += WAKER.LIMIT_WAIT + 1
    agent.code, agent.says = 0, b"done\n"
    lines += [r.wake(c)[1], r.wake(d)[1]]
    check("C18", once == 1 and asked == 1 + 2 * WAKER.MAX_TRIES and limited["attempts"] == [] and len(limited["limited"]) == asked
          and all("usage limit" in x and "asked again after" in x for x in lines[:-2])
          and all(x.startswith("woken, codex exited 0") for x in lines[-2:]) and len(memo(c)["attempts"]) == 1,
          "a run that ended at the reviewer's usage limit is no attempt: it is never given up over, the reviewer is asked "
          "once an hour in the whole repository, not once per head, and the head is reviewed when the limit is over", lines)
    # the line counts only as the last one of this run's own output, and only when the run failed
    others = [Codex(code=1, says=at + b"ERROR: stream disconnected\n"), Codex(code=1, says=b"quoted: " + at),
              Codex(code=0, says=at)]
    got = []
    for n, agent in enumerate(others, 12):
        x = due_json(heads[0], pr=n)
        WAKER.Waker(entry(home, base / "trees"), replayers=base / "no-seeds", codex="/bin/codex", run=agent, clock=lambda: now[0]).wake(x)
        got.append([t["exit"] for t in memo(x)["attempts"]])
    x = due_json(heads[1], pr=12)
    (home / "logs" / f"12-{x['head']}.log").write_bytes(at)
    WAKER.Waker(entry(home, base / "trees"), replayers=base / "no-seeds", codex="/bin/codex", run=Codex(code=1), clock=lambda: now[0]).wake(x)
    got.append([t["exit"] for t in memo(x)["attempts"]])
    check("C19", got == [[1], [1], [0], [1]], "any other failure is an attempt still: another last line, the line quoted, a run "
          "that exited 0, and an earlier run's line in the same log", got)
    now[0] += WAKER.LIMIT_WAIT + 1
    x, seen = due_json(heads[1], pr=13), []

    class Cut(Codex):
        def __call__(self, cmd, **kw):
            seen.append((Path(cmd[cmd.index("-C") + 1]) / "left.txt").exists())
            return super().__call__(cmd, **kw)
    lines = []
    for _ in range(WAKER.MAX_TRIES + 1):
        w = WAKER.Waker(entry(home, base / "trees"), replayers=base / "no-seeds", codex="/bin/codex", run=Cut(code=1, says=at, dirty=True),
                        clock=lambda: now[0])
        lines.append(w.wake(x)[1])
        rested = w.resting("codex") > now[0]
        now[0] += WAKER.LIMIT_WAIT + 1
    kept = [Path(t["worktree"]) for t in memo(x).get("limited", [])]
    check("C21", memo(x)["attempts"] == [] and rested and seen == [False] * len(lines) == [False] * 4 and len(set(kept)) == 4
          and all((k / "left.txt").is_file() and str(k) in line for k, line in zip(kept, lines)),
          "a run the usage limit cut short after it had left a file is no attempt either: the reviewer rests, each run's work is kept "
          "in a worktree of its own, and the next one starts clean", (lines, memo(x), seen))


def mcp_call():
    if importlib.util.find_spec("mcp") is None:
        print("skip C8 (no mcp)")
        return
    r = Repo()
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    cfg = r.home / "config.json"
    cfg.write_text(json.dumps({"agent_api": "warrant-agent/3", "workspaces": {"src": {
        "repo": str(r.root), "signer": {"actor": "bob", "key": str(r.seed("bob"))}}}}))
    server = r.home / "server"
    server.write_text(f'#!/bin/sh\nPYTHONPATH="{ROOT}" exec "{sys.executable}" -m warrant_agent.mcp_server "$@"\n')
    server.chmod(0o755)
    env = dict(os.environ, WARRANT_AGENT_MCP=str(server))

    def call(tool, args):
        out = subprocess.run([sys.executable, str(HERE / WAKER.CLIENT), "--config", str(cfg), tool,
                              json.dumps(args)], env=env, capture_output=True, text=True)
        return out.returncode, json.loads(out.stdout) if out.stdout.strip() else out.stderr
    rc1, ws = call("workspace", {})
    rc2, prep = call("prepare", {"workspace": "src", "kind": "attest", "target": o, "body": {"verdict": "seen"}})
    rc3, done = call("commit", {"workspace": "src", "record": prep.get("record") if isinstance(prep, dict) else None})
    filed = r.report()["graph"]["nodes"]
    check("C8", (rc1, rc2, rc3) == (0, 0, 0) and isinstance(done, dict) and done.get("id") in [n[0] for n in filed],
          "warrant-mcp-call drives the warrant MCP server for a given configuration, one tool per process: a prepare "
          "and its commit (the record passed back) in two calls file one signed record", (rc1, ws, rc2, prep, rc3, done))
    rc4, err = call("read", {"workspace": "src", "target": "0" * 12})
    check("C9", rc4 == 2, "a refusal of the server exits 2", (rc4, err))

    def by_repo(tool, args, *flags):
        out = subprocess.run([sys.executable, str(HERE / WAKER.CLIENT), *flags, tool, json.dumps(args)],
                             env=dict(env, HOME=str(r.home)), capture_output=True, text=True)   # init's confinement: $HOME
        return out.returncode, json.loads(out.stdout) if out.stdout.strip() else out.stderr
    flags = ("--repo", str(r.root), "--actor", "bob", "--seed", str(r.seed("bob")))
    name = r.root.name.lower()
    before = sorted(str(q) for q in r.home.rglob("*") if ".warrant" not in q.parts)
    rc5, prep = by_repo("prepare", {"workspace": name, "kind": "attest", "target": o, "body": {"verdict": "accept"}}, *flags)
    rc6, done = by_repo("commit", {"workspace": name, "record": prep.get("record") if isinstance(prep, dict) else None}, *flags)
    rc7, _ = by_repo("workspace", {}, "--config", str(cfg), *flags)
    after = sorted(str(q) for q in r.home.rglob("*") if ".warrant" not in q.parts)
    check("C15", (rc5, rc6) == (0, 0) and isinstance(done, dict) and done.get("filed", {}).get("actor") == "bob"
          and before == after and rc7 == 2,
          "warrant-mcp-call --repo --actor --seed serves a review worktree with no configuration file: the server holds "
          "it in memory and signs as that actor; --config with --repo is refused, and exits 2, not a traceback",
          (rc5, prep, rc6, done, rc7, sorted(set(after) - set(before))))


def store_rules():
    """The waker's own reading of the store (W1-W6): replay commits, verdicts it publishes, branches it resumes."""
    WAKER.ACCEPTOR = "bob"
    r = Repo()
    o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
    d = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
    wgit(r.root, "init", "-q", "-b", "master")
    base = r.commit("base")
    lines = r.store.lines()
    check("W1", all(WAKER.rid_of(x) == R.rid(json.loads(x)["record"]) for x in lines),
          "the waker names a stored line's record by the line's own bytes, as the engine does")
    f = r.put("bob", "challenge", {"target": d, "statement": "P2 x", "severity": "P2", "what": "w", "where": [],
                                   "commit": "a" * 40, "tree": "b" * 40}, "finding@1", refs=[d])
    head = r.commit("a finding")
    replay = r.put("carol", "attest", {"target": f, "verdict": "reproduces", "on": d}, refs=[f, d])
    ok = WAKER.changes(r.root, [replay], "carol")

    def refused(filed, actor):
        try:
            WAKER.changes(r.root, filed, actor)
            return False
        except RuntimeError:
            return True
    unprinted = r.put("carol", "attest", {"target": f, "verdict": "no_result", "on": d}, refs=[f, d])
    check("W2", ok == [WAKER.RECORDS] and refused([replay], "carol"),
          "a replay commit holds exactly the replay attests the checker printed, as new lines; one it did not print refuses it")
    wgit(r.root, "checkout", "-q", "--", ".")
    r.put("eve", "attest", {"target": f, "verdict": "reproduces", "on": d}, refs=[f, d])
    eve = [WAKER.rid_of(x) for x in WAKER.added_lines(r.root)[0]]
    check("W7", refused(eve, "carol") and unprinted not in eve,
          "... and every one of them is a replay result by the replayer: a printed line by another actor refuses it")
    code = r.root
    wgit(r.root, "checkout", "-q", "--", ".")
    accept = R.line(R.record("attest", "bob", r.t + 10, {"verdict": "accept", "target": d}, refs=[d]), KEYS["bob"])[1]
    other = R.line(R.record("attest", "bob", r.t + 11, {"verdict": "accept", "target": o}, refs=[o]), KEYS["bob"])[1]
    forged = R.line(R.record("attest", "bob", r.t + 12, {"verdict": "accept", "target": d}, refs=[d]), KEYS["eve"])[1]

    def verify(ls, blobs=None):
        import base64
        return WAKER.verify_verdicts({"code": str(code), "actor": "bob", "closure": d,
                                      "lines": [base64.b64encode(x).decode() for x in ls],
                                      "blobs": {k: base64.b64encode(v).decode() for k, v in (blobs or {}).items()}})
    got = [verify([accept]), verify([other]), verify([forged]), verify([accept], {"ab" * 32: b"x"})]
    check("W3", got[0] is None and all(got[1:]),
          "a verdict is published only when it is the acceptor's own acceptance of exactly the version due, signed with "
          "a key the base binds to it, every blob cited and named by its hash", got)
    wgit(r.root, "checkout", "-q", "-b", "verdict")
    with open(r.root / WAKER.RECORDS, "ab") as fh:
        fh.write(accept)
    tip = r.commit("bob's verdict")
    same = WAKER.pushed_before(r.root, tip, head, {accept}, {})
    diff = WAKER.pushed_before(r.root, tip, head, {other}, {})
    check("W4", same is None and diff is not None, "a resumed push is this verdict only if the branch adds exactly its lines",
          (same, diff))
    wgit(r.root, "checkout", "-q", "-b", "linked", base)
    (r.root / WAKER.BLOBS).mkdir(exist_ok=True)
    name = __import__("hashlib").sha256(b"evidence").hexdigest()
    os.symlink("evidence", r.root / WAKER.BLOBS / name)
    linked = r.commit("a link where a blob goes")
    check("W5", WAKER.tail_of(r.root, base, linked) == ([], {}),
          "a branch whose blob is a link (a mode other than a regular file) carries no verdict")
    wgit(r.root, "checkout", "-q", "-b", "inherited", base)
    (r.root / WAKER.BLOBS).mkdir(exist_ok=True)
    kept = r.root / WAKER.BLOBS / __import__("hashlib").sha256(b"inherited").hexdigest()
    kept.write_bytes(b"inherited")
    held = r.commit("evidence the base already holds")
    kept.write_bytes(b"changed")
    changed = r.commit("the inherited evidence changed")
    wgit(r.root, "checkout", "-q", "-b", "removed", held)
    kept.unlink()
    removed = r.commit("the inherited evidence removed")
    check("W5b", WAKER.tail_of(r.root, held, changed) == ([], {}) and WAKER.tail_of(r.root, held, removed) == ([], {}),
          "a branch that changes or removes evidence the base holds carries no verdict: only blobs it adds as regular files "
          "count, never the base's copy in their place (Codex 799fcd93 on #211)")
    home = Path(tempfile.mkdtemp(prefix="codex-waker-delivery-"))
    subprocess.run(["git", "clone", "-q", "--bare", str(r.root), str(home / "warrant.git")], check=True)
    w = WAKER.Waker(entry(home, home / "trees"), replayers=home / "no-seeds", codex="/bin/codex", claude="/bin/claude")
    w.verify = lambda _code, _c, ls, blobs, actor=None: verify(ls, blobs)
    wgit(r.root, "checkout", "-q", "-b", "extra", "verdict")
    (r.root / WAKER.BLOBS).mkdir(exist_ok=True)
    (r.root / WAKER.BLOBS / __import__("hashlib").sha256(b"uncited").hexdigest()).write_bytes(b"uncited")
    r.commit("the verdict and a blob it does not cite")
    wgit(r.root, "checkout", "-q", "-b", "two", "verdict")
    with open(r.root / WAKER.RECORDS, "ab") as fh:
        fh.write(other)
    r.commit("the verdict and a line that is not it")
    got = {b: w.delivered({"closure": d}, code, b, head) for b in ("verdict", "extra", "two")}
    check("W21", got == {"verdict": WAKER.rid_of(accept), "extra": None, "two": None},
          "a branch delivers a verdict only if its tail is that verdict alone: an uncited blob or another line is no delivery "
          "(Codex finding 1bcebc7c7014 on #211)", got)
    w.forge = type("F", (), {"pulls": staticmethod(lambda _b: [])})
    was = WAKER.held_verdict(w.tree(base), {"closure": d})
    wgit(r.root, "checkout", "-q", "master")
    wgit(r.root, "merge", "-q", "--ff-only", "verdict")
    now = w.published({"closure": d, "item": 0}, w.tree(base), "gone", base)
    check("W22", was is None and now is not None and now["record"] in (WAKER.rid_of(accept), f),
          "a verdict merged during the wake, its branch deleted, is read from the branch as it is now and not published "
          "again from the stale base (Codex finding e4706db009eb on #211)", (was, now))
    wgit(r.root, "checkout", "-q", "verdict")
    check("W6", WAKER.held_verdict(r.root, {"closure": d}) in (WAKER.rid_of(accept), f) and WAKER.held_verdict(r.root, {"closure": o}) is None,
          "the waker finds a verdict the base holds already on the version, and only on it")


def seeds():
    """The replayer's seed is REPLAYERS/<actor>.seed for the actor the base's `review.py identity` names (W8)."""
    base = Path(tempfile.mkdtemp(prefix="codex-waker-seed-"))
    keys = base / "keys"                 # REPLAYERS is keys/replayers; keys/evil.seed lies outside it
    (keys / "replayers").mkdir(mode=0o700, parents=True)
    for p in (keys / "replayers" / "review-replayer.seed", keys / "evil.seed"):
        p.write_text("01" * 32 + "\n")
        p.chmod(0o600)
    w = WAKER.Waker(entry(base / "home", base / "trees"), replayers=keys / "replayers", replay_python=sys.executable,
                    codex="/bin/codex", run=Codex(), clock=lambda: 0.0)

    def base_tree(actor):
        code = Path(tempfile.mkdtemp(dir=base))
        (code / "warrant").mkdir()
        (code / ".warrant").mkdir()
        (code / "warrant" / "__init__.py").write_text("")
        (code / "warrant" / "review.py").write_text(f"import json\nprint(json.dumps({{'actor': {actor!r}, 'code': '0' * 64}}))\n")
        (code / ".warrant" / "v3.json").write_text(json.dumps({"profile": {"roles": {"replayer": [actor]}}}))
        return code
    good, evil = w.seed(base_tree("review-replayer")), w.seed(base_tree("../evil"))
    check("W8", good == ("review-replayer", ("01" * 32 + "\n").encode()) and evil[1] is None,
          "the replay seed is REPLAYERS/<actor>.seed for the replayer the base names; an actor that is not a plain name reads none",
          (good, evil))


def served_repo(base, name, branch, named=None):
    """A repository the waker serves: a work repository on `branch` whose .warrant/v3.json names `named` (default its
    own name), and the entry's home with a bare mirror of it (origin: the work repository, so `fetch` runs locally)."""
    g = ["git", "-c", "user.name=t", "-c", "user.email=t@invalid", "-c", "commit.gpgsign=false"]
    slug = name.replace("/", "__")
    work = base / "origin" / slug
    subprocess.run(["git", "init", "-q", "-b", branch, str(work)], check=True)
    (work / ".warrant").mkdir()
    (work / ".warrant" / "v3.json").write_text(json.dumps({"repository": named or name}))
    subprocess.run([*g, "-C", str(work), "add", "-A"], check=True)
    subprocess.run([*g, "-C", str(work), "commit", "-q", "-m", "base"], check=True)
    head = subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    home = base / "homes" / slug
    home.mkdir(parents=True)
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(home / "mirror.git")], check=True)
    return entry(home, base / "trees" / slug, name, branch, mirror=home / "mirror.git"), head


def serving():
    """Several repositories in one run (W9-W11): GitHub's side (`due`, `acceptances`) and the replay are stubbed, the
    rest is the waker's own: each repository's mirror fetched, its base checked, its due head woken in its worktree."""
    import contextlib
    import io
    base = Path(tempfile.mkdtemp(prefix="codex-waker-served-"))
    first, h1 = served_repo(base, "s0fractal/warrant", "master")
    second, h2 = served_repo(base, "s0fractal/sokol-core", "main")
    stray, _ = served_repo(base, "s0fractal/stray", "main", named="s0fractal/other")
    broken = dict(first, repository="s0fractal/broken", home=str(base / "homes" / "broken"), mirror=str(base / "nowhere.git"),
                  trees=str(base / "trees" / "broken"))
    waker = base / "waker"
    waker.mkdir()
    (waker / WAKER.CONFIG).write_text(json.dumps({"warrant": WAKER.CONFIG_DOC, "repositories": [first, broken, second, stray]}))
    codex = Codex()
    due = {"s0fractal/sokol-core": [dict(due_json(h2, pr=5), base=h2, branch="topic")]}

    class Served(WAKER.Waker):
        def fetch(self):
            if self.repository == "s0fractal/broken":
                raise RuntimeError("the mirror cannot be fetched")
            return super().fetch()

        def due(self, b):
            return {"due": due.get(self.repository, []), "not_due": []}

        def acceptances(self, b, actor="codex"):
            return {"due": []}

        def replay(self, a, b):
            return False, "replay stubbed"

    def make(e):
        return Served(e, replayers=base / "no-seeds", codex="/bin/codex", run=codex, clock=lambda: 1_000_000.0)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = WAKER.serve(waker, False, make)
    lines = out.getvalue().splitlines()
    text = codex.calls[0][-1] if codex.calls else ""
    wt = Path(codex.calls[0][codex.calls[0].index("-C") + 1]) if codex.calls else None
    check("W9", len(codex.calls) == 1 and "s0fractal/sokol-core#5" in text and f"base main M {h2}" in text
          and "s0fractal/warrant" not in text and wt is not None and wt.parent == Path(second["trees"])
          and (Path(second["home"]) / "wakes" / f"5-{h2}.json").is_file() and not (Path(first["home"]) / "wakes" / f"5-{h2}.json").exists()
          and any(x.startswith(f"{WAKER.iso(1_000_000.0)} s0fractal/warrant master {h1[:12]}: 0 due") for x in lines),
          "the waker serves each repository of its configuration: a head due in the second wakes Codex with that "
          "repository's name and base branch, in its own worktree root, its memo in its own home", (lines, text))
    check("W10", any("s0fractal/stray main" in x and "nobody woken" in x and "s0fractal/other" in x for x in lines),
          "a base whose .warrant/v3.json names another repository than the entry's is refused: nothing assessed, nobody woken",
          lines)
    check("W11", code == 1 and any(x.endswith("s0fractal/broken master: failed: the mirror cannot be fetched") for x in lines)
          and lines.index(next(x for x in lines if "broken" in x)) < lines.index(next(x for x in lines if "sokol-core" in x)),
          "a repository whose run fails is reported and the next one still served; the run exits 1", lines)


def ungated():
    """A repository without a merge gate (W14): `due` refuses its base, so the open verdict pull requests that hold a
    roadmap wake are GitHub's list, this repository's branches under VERDICT_BRANCH only (s0fractal/minds, 2026-10-29)."""
    import types

    def forge(prs):
        def run(cmd, **kw):
            return types.SimpleNamespace(returncode=0, stdout=json.dumps(prs).encode(), stderr=b"")
        return WAKER.Forge("s0fractal/minds", "main", run=run, gh="gh")
    other = [{"number": 3, "headRefName": "topic", "isCrossRepository": False},
             {"number": 4, "headRefName": WAKER.VERDICT_BRANCH + "abc-0", "isCrossRepository": True}]
    mine = other + [{"number": 9, "headRefName": WAKER.VERDICT_BRANCH + "def-0", "isCrossRepository": False}]
    refused = {"due": [], "not_due": [], "refused": "REFUSED BASE_CONFIG .warrant/merge.json at the base"}
    got = [WAKER.hold(types.SimpleNamespace(repository="s0fractal/minds", forge=forge(p)), refused, False, False) for p in (other, mine)]
    check("W14", got == [None, "held: verdict pull request #9 is open"], "a repository whose base `due` refuses (no merge "
          "gate) has its roadmap versions woken unless GitHub lists an open verdict pull request from its own branch", got)


def carried():
    """W50: the gate's carry of a verdict pull request, a branch it may open no pull request from, is opened by the waker."""
    import types
    from unittest.mock import patch
    top = Path(tempfile.mkdtemp(prefix="codex-waker-carried-"))
    e, _ = served_repo(top, "s0fractal/myc", "main")
    work = top / "origin" / "s0fractal__myc"
    g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@invalid", "-C", str(work), *a], check=True,   # noqa: E731
                                  capture_output=True, text=True).stdout.strip()
    tree = g("rev-parse", "HEAD^{tree}")
    make = lambda text, *parents: g("commit-tree", tree, *(y for p in parents for y in ("-p", p)), "-m", text)   # noqa: E731
    first = g("rev-parse", "HEAD")
    base, head = make("the base moved on", first), make("a verdict", first)
    name = f"{WAKER.VERDICT_BRANCH}{base[:12]}-from-9"
    merged, alien = make("carry", head, base), make("not the carry", first, base)
    found = {"due": [], "not_due": [
        {"pr": 9, "head": head, "branch": WAKER.VERDICT_BRANCH + "x-0", "head_repo": "s0fractal/myc", "title": "T"},
        {"pr": 8, "head": head, "branch": WAKER.VERDICT_BRANCH + "y-0", "head_repo": "stranger/myc", "title": "a fork"},
        {"pr": 7, "head": head, "branch": "topic", "head_repo": "s0fractal/myc", "title": "work"}]}
    for n in (7, 8):
        g("update-ref", f"refs/heads/{WAKER.VERDICT_BRANCH}{base[:12]}-from-{n}", merged)

    def run(tip, before=(), fails=False):
        opened = []
        g(*(("update-ref", f"refs/heads/{name}", tip) if tip else ("update-ref", "-d", f"refs/heads/{name}")))

        def open_(*a):
            opened.append(a[:2])
            if fails:
                raise RuntimeError("gh said no")
            return 10
        w = types.SimpleNamespace(repository="s0fractal/myc", mirror=e["mirror"], forge=types.SimpleNamespace(pulls=lambda _b: list(before), open=open_))
        return WAKER.carries(w, base, found), opened
    none, one, other, was, no = run(None), run(merged), run(alien), run(merged, [(10, "CLOSED")]), run(merged, fails=True)
    check("W50", none == ([], []) and one[1] == [(name, "T")] and "opened as #10" in one[0][0] and len(one[0]) == 1
          and other[1] == [] and "not opened" in other[0][0] and was == ([], []) and "gh said no" in no[0][0],
          "a branch the gate carried an open verdict pull request on, with no pull request ever opened from it, is opened by the waker: only "
          "one that merges exactly that head and this base, of this repository's verdict branches; a failure is a line, not the run's end (myc#79)",
          (none, one, other, was, no))
    quiet = {"due": [], "not_due": []}

    def once(dry, held, hold):
        asked, home = [], Path(tempfile.mkdtemp(prefix="codex-waker-tick-"))
        if hold:
            (home / "HOLD").touch()
        w = types.SimpleNamespace(repository="s0fractal/myc", branch="main", home=home, clock=lambda: 0, fetch=lambda: base, foreign=lambda _b: None, due=lambda _b: quiet)
        with patch.multiple(WAKER, carries=lambda *x: asked.append(x[1:]) or ["  carried"], retry_lines=lambda *_x: [], acceptance_lines=lambda *_x: []):
            said = WAKER.tick(w, dry, held)
        return len(asked), all(x == (base, quiet) for x in asked), "  carried" in said
    got = [once(*x) for x in ((False, False, False), (True, False, False), (False, True, False), (False, False, True))]
    check("W53", got == [(1, True, True), (0, True, False), (0, True, False), (0, True, False)], "each round opens what the gate carried and says so; a round that only looks, or one "
          "that is held by its caller or by the file HOLD, opens nothing", got)


def configuration():
    """repositories.json (W12) and install's default (C14)."""
    from unittest.mock import patch
    base = Path(tempfile.mkdtemp(prefix="codex-waker-config-"))
    one = entry(base / "a", base / "ta", "s0fractal/warrant", "master")
    two = entry(base / "b", base / "tb", "s0fractal/sokol-core", "main")

    def refused(doc):
        (base / WAKER.CONFIG).write_text(json.dumps(doc))
        try:
            WAKER.served(base)
            return False
        except ValueError:
            return True
    doc = {"warrant": WAKER.CONFIG_DOC, "repositories": [one, two]}
    (base / WAKER.CONFIG).write_text(json.dumps(doc))
    ok = [e["repository"] for e in WAKER.served(base)] == ["s0fractal/warrant", "s0fractal/sokol-core"]
    bad = {"empty": {"warrant": WAKER.CONFIG_DOC, "repositories": []},
           "same home": dict(doc, repositories=[one, dict(two, home=one["home"])]),
           "same trees": dict(doc, repositories=[one, dict(two, trees=one["trees"])]),
           "same repository": dict(doc, repositories=[one, dict(two, repository=one["repository"])]),
           "relative path": dict(doc, repositories=[dict(one, mirror="warrant.git")]),
           "not owner/name": dict(doc, repositories=[dict(one, repository="warrant")]),
           "branch": dict(doc, repositories=[dict(one, branch="a..b")]),
           "extra member": dict(doc, repositories=[dict(one, token="x")])}
    (base / "alias").symlink_to(base / "a", target_is_directory=True)     # Codex finding 4df591987fb7 on #226 (a2f6fab9)
    bad.update({"home by a link": dict(doc, repositories=[one, dict(two, home=str(base / "alias"))]),
                "home by ..": dict(doc, repositories=[one, dict(two, home=str(base / "a" / ".." / "a"))])})
    got = {k: refused(v) for k, v in bad.items()}
    check("W12", ok and all(v for k, v in got.items() if "home by" not in k), "repositories.json is a list of distinct "
          "repositories, each with its own home, mirror and worktree root, a branch name and absolute paths; anything else "
          "serves nothing", got)
    check("W13", got["home by a link"] and got["home by .."], "two entries whose homes are one place by real path (a link, "
          "x/../x) are refused: one repository's done wake would hold the other's", got)
    home = base / "install"
    with patch.object(INSTALL, "HOME", home):
        INSTALL.repositories(False)
        written = WAKER.served(home)
        kept = json.loads((home / WAKER.CONFIG).read_text())
        kept["repositories"].append(two)
        (home / WAKER.CONFIG).write_text(json.dumps(kept))
        INSTALL.repositories(False)
        after = [e["repository"] for e in WAKER.served(home)]
    v3 = json.loads((ROOT / ".warrant" / "v3.json").read_text())["repository"]
    check("C14", [(e["repository"], e["branch"], e["home"], e["checkout"]) for e in written] == [(v3, "master", str(home), str(ROOT))]
          and written[0]["mirror"] == str(home / "warrant.git") and after == [v3, "s0fractal/sokol-core"],
          "install writes the waker's repositories with this checkout's repository as the only entry, its state where the "
          "single-repository waker kept it; an existing configuration is kept", (written, after))


class Agent:
    """A fake reviewer agent: records each command and how it ran (its directory, where its stdout went)."""

    def __init__(self, code=0):
        self.calls, self.code = [], code

    def __call__(self, cmd, **kw):
        out = kw.get("stdout")
        self.calls.append({"cmd": cmd, "cwd": kw.get("cwd"), "stdout": getattr(out, "name", out)})
        return subprocess.CompletedProcess(cmd, self.code)


def reviewers():
    """The reviewer roster (W15-W18): who is woken for a head, how each agent runs, what the configuration admits."""
    base, home, heads = fixture_mirror()
    now = [1_000_000.0]
    roster = [{"actor": "codex", "agent": "codex"}, {"actor": "claude", "agent": "claude", "seed": "/k/claude.seed"}]
    run = Agent()
    w = WAKER.Waker(dict(entry(home, base / "trees"), reviewers=roster), replayers=base / "no-seeds", codex="/bin/codex",
                    claude="/bin/claude", run=run, clock=lambda: now[0])
    by_codex = dict(due_json(heads[0], pr=11), facts=dict(due_json(heads[0])["facts"], author="codex"))
    by_claude = dict(due_json(heads[1], pr=12), facts=dict(due_json(heads[1])["facts"], author="claude"))
    w.wake(by_codex)
    w.wake(by_claude)
    first, second = run.calls
    wt = base / "trees" / f"11-{heads[0][:12]}"
    check("W15", first["cmd"][:2] == ["/bin/claude", "-p"] and "--plugin-dir" in first["cmd"] and " ".join(first["cmd"][:-1]).endswith(f"--add-dir {Path.home() / WAKER.WARRANT} --output-format text")
          and first["cmd"][first["cmd"].index("--plugin-dir") + 1] == str(w.plugin) and first["cwd"] == str(wt)
          and first["stdout"] == str(home / "results" / f"11-{heads[0]}.md")
          and "you are the actor claude, your seed is /k/claude.seed" in first["cmd"][-1]
          and second["cmd"][:2] == ["/bin/codex", "exec"] and "you are the actor codex." in second["cmd"][-1],
          "the waker wakes the first reviewer of the roster that is not the pull request's author: a head codex wrote is "
          "Claude's (claude -p with the plugin, in the wake's worktree, its last message the result, its seed named), "
          "a head claude wrote is Codex's", [c["cmd"][:2] + [c["cmd"][-1][:90]] for c in run.calls])
    named, credit = Agent(), "Fable 5.2 requires usage credits. Switch to another model, or manage usage credits at https://claude.ai/settings/usage, to continue.\n"
    WAKER.Waker(dict(entry(home, base / "trees"), reviewers=[dict(roster[1], model="opus")]), replayers=base / "no-seeds",
                claude="/bin/claude", run=named, clock=lambda: now[0]).wake(dict(by_codex, pr=15))
    cmd = named.calls[0]["cmd"]
    check("W51", cmd[-3:-1] == ["--model", "opus"] and "--model" not in first["cmd"],
          "a Claude reviewer whose entry names a model runs with it, and with the user's default otherwise", cmd[:-1])

    class Says(Agent):
        def __init__(self, code, words):
            super().__init__(code)
            self.words = words

        def __call__(self, cmd, **kw):
            kw["stdout"].write(self.words.encode())
            return super().__call__(cmd, **kw)
    ends = {}
    for n, (code, words) in enumerate(((1, credit), (1, "You've hit your weekly limit\n"), (0, credit), (1, "The review quotes it:\n" + credit), (1, "no such plugin\n"), (1, credit.strip() + " and so on" * 30)), 20):
        there = Path(tempfile.mkdtemp(prefix="codex-waker-spent-"))
        x = WAKER.Waker(dict(entry(home, base / "trees"), home=str(there), reviewers=roster), replayers=base / "no-seeds", codex="/bin/codex",
                        claude="/bin/claude", run=Says(code, words), clock=lambda: now[0])
        line = x.wake(dict(by_codex, pr=n))[1]
        ends[n] = ("at its usage limit" in line, x.resting("claude") > now[0], len(x.memo(dict(by_codex, pr=n))[1]["attempts"]))
    check("W52", list(ends.values()) == [(True, True, 0)] * 2 + [(False, False, 1)] * 4,
          "a Claude run that printed nothing but its limit, or that its model needs credits, is no attempt and lets it rest, so the next of the "
          "roster is asked; one that exited 0, that quotes the words, or that failed otherwise is an attempt (seen 2026-12-30: three attempts "
          "for each of six heads and closures, all given up)", ends)
    alone = Agent()
    solo = WAKER.Waker(dict(entry(home, base / "trees"), reviewers=[roster[1]]), replayers=base / "no-seeds",
                       codex="/bin/codex", claude="/bin/claude", run=alone, clock=lambda: now[0])
    _, line = solo.wake(dict(by_claude, pr=13))
    check("W16", alone.calls == [] and line.startswith("not woken: no reviewer"),
          "nobody reviews their own pull request: with only its author in the roster, nobody is woken", line)
    failing = Agent(code=1)
    f = WAKER.Waker(dict(entry(home, base / "trees"), reviewers=roster), replayers=base / "no-seeds", codex="/bin/codex",
                    claude="/bin/claude", run=failing, clock=lambda: now[0])
    head = dict(by_codex, pr=14)
    f.wake(head)
    now[0] += WAKER.BACKOFF + 1
    f.reviewers = [roster[1], roster[0]]
    f.wake(dict(head, facts=dict(head["facts"], author="claude")))
    check("W17", [c["cmd"][0] for c in failing.calls] == ["/bin/claude", "/bin/claude"],
          "a head keeps the reviewer its memo names across retries, whatever the roster or the facts say later",
          [c["cmd"][0] for c in failing.calls])
    cfg = Path(tempfile.mkdtemp(prefix="codex-waker-roster-"))
    one = entry(cfg / "a", cfg / "ta")

    def admitted(rs):
        (cfg / WAKER.CONFIG).write_text(json.dumps({"warrant": WAKER.CONFIG_DOC, "repositories": [dict(one, reviewers=rs)]}))
        try:
            return [r["actor"] for r in WAKER.Waker(WAKER.served(cfg)[0], run=Agent()).reviewers]
        except ValueError:
            return None
    got = {"roster": admitted(roster), "empty": admitted([]), "agent": admitted([{"actor": "x", "agent": "gpt"}]),
           "twice": admitted([roster[0], dict(roster[1], actor="codex")]), "relative seed": admitted([dict(roster[1], seed="k")]),
           "extra": admitted([dict(roster[0], token="t")]), "keyless": admitted([{"actor": "x", "agent": "antigravity"}]), "actor": admitted([{"actor": "Bad Actor", "agent": "codex"}]),
           "codex's model": admitted([dict(roster[0], model="opus")]), "an option": admitted([dict(roster[1], model="--add-dir")]),
           "no word": admitted([dict(roster[1], model=None)])}
    named_too = admitted([dict(roster[1], model="claude-opus-5-6[1m]")])
    (cfg / WAKER.CONFIG).write_text(json.dumps({"warrant": WAKER.CONFIG_DOC, "repositories": [one]}))
    default = [r["actor"] for r in WAKER.Waker(WAKER.served(cfg)[0], run=Agent()).reviewers]
    check("W18", got["roster"] == ["codex", "claude"] and default == ["codex"] and named_too == ["claude"]
          and all(v is None for k, v in got.items() if k != "roster"),
          "an entry's reviewers are a non-empty list of distinct actors, each running a known agent, a seed only by an "
          "absolute path, a model only for claude; an entry without them is reviewed by codex, as before", dict(got, default=default))

    entries = {}
    for name, value in (("absolute", "/opt/pin/bin/python"), ("relative", "pin/bin/python"), ("not a path", 3)):
        (cfg / WAKER.CONFIG).write_text(json.dumps({"warrant": WAKER.CONFIG_DOC,
                                                    "repositories": [dict(one, replay_python=value)]}))
        try:
            entries[name] = WAKER.Waker(WAKER.served(cfg)[0], run=Agent()).replay_python
        except ValueError:
            entries[name] = None
    pinned = dict(one, replay_python="/opt/pin/bin/python")
    (cfg / WAKER.CONFIG).write_text(json.dumps({"warrant": WAKER.CONFIG_DOC, "repositories": [pinned]}))
    chosen = WAKER.Waker(WAKER.served(cfg)[0], run=Agent(), replay_python="/given/python").replay_python
    check("W19", entries == {"absolute": "/opt/pin/bin/python", "relative": None, "not a path": None}
          and chosen == "/given/python",
          "an entry may name the interpreter its review replays run under (an absolute path: the venv of the "
          "warrant-graph that repository pins), which the waker uses for that repository; an explicit argument "
          "still wins", dict(entries, chosen=chosen))


def carrying():
    """A reviewer's verdict signed in its kept worktree and not committed (Codex's sandbox denied Git's lock files on
    sigma-glyph#80, twice) is carried to the pull request's branch by the waker, only as that reviewer's verdict on the
    head version woken, under the base's keys, while the branch is at the head reviewed (W20)."""
    g = ["-c", "user.name=t", "-c", "user.email=t@invalid", "-c", "commit.gpgsign=false"]
    got = {}
    for case in ("good", "forged", "other version", "branch moved", "base branch", "committed", "staged stray", "scratch"):
        r = Repo()
        o = r.entity("alice", "obligation@1", {"state": "open", "statement": "s", "serves": []})
        v = r.entity("alice", "obligation@1", {"state": "done", "statement": "s", "serves": []}, lineage=o)
        wgit(r.root, "init", "-q", "-b", "master")
        base = r.commit("base").strip()
        wgit(r.root, "checkout", "-q", "-b", "topic")
        head = r.commit("the head reviewed").strip()
        wgit(r.root, "checkout", "-q", "master")
        home = r.home / "waker-home"
        home.mkdir()
        subprocess.run(["git", "clone", "-q", "--bare", str(r.root), str(home / "mirror.git")], check=True)
        e = entry(home, r.home / "trees", branch="master", mirror=home / "mirror.git")
        wt = r.home / "trees" / f"7-{head[:12]}"
        wt.parent.mkdir()
        wgit(home / "mirror.git", "worktree", "add", "--detach", "--quiet", str(wt), head)
        signer, target = ("eve" if case == "forged" else "bob"), (o if case == "other version" else v)
        line = R.line(R.record("attest", "bob", r.t + 10, {"verdict": "accept", "target": target}, refs=[target]),
                      KEYS[signer])[1]
        if case == "committed":           # a commit of its own (anything), its verdict left uncommitted on top
            (wt / "stray.txt").write_text("not a verdict")
            subprocess.run(["git", *g, "-C", str(wt), "add", "stray.txt"], check=True)
            subprocess.run(["git", *g, "-C", str(wt), "commit", "-qm", "the reviewer's own commit"], check=True)
        if case == "staged stray":        # Codex finding on #262: staged by the reviewer, never checked as a verdict
            (wt / "unreviewed.py").write_text("print('x')\n")
            subprocess.run(["git", *g, "-C", str(wt), "add", "unreviewed.py"], check=True)
        if case == "scratch":             # ... and other work left in the worktree is the reviewer's, not removed
            (wt / "scratch.txt").write_text("notes")
        with open(wt / WAKER.RECORDS, "ab") as fh:
            fh.write(line)
        if case == "branch moved":        # rewound behind the head: a push of head + verdict would fast-forward it
            wgit(r.root, "branch", "-f", "topic", base)

        class Carrier(WAKER.Waker):
            def verify(self, code, c, lines, blobs, actor=None):
                import base64
                return WAKER.verify_verdicts({"code": str(code), "actor": actor, "closure": c["closure"],
                                              "lines": [base64.b64encode(x).decode() for x in lines], "blobs": {}})
        w = Carrier(e, replayers=r.home / "none", codex="/bin/codex", run=Codex(), clock=lambda: 0.0)
        a = {"pr": 7, "head": head, "base": base, "branch": "master" if case == "base branch" else "topic",
             "facts": {"closure": v}}
        memo = home / "memo.json"
        doc = {"attempts": [{"worktree": str(wt), "exit": 0, "kept": [" M " + WAKER.RECORDS]}]}
        said = w.carry(a, memo, doc, "bob")
        landed = line in subprocess.run(["git", "-C", str(r.root), "show", f"topic:{WAKER.RECORDS}"],
                                        capture_output=True).stdout
        stray = subprocess.run(["git", "-C", str(r.root), "cat-file", "-e", "topic:unreviewed.py"]).returncode == 0
        got[case] = (said.split(":")[0], landed, json.loads(memo.read_text())["attempts"][-1].get("carried", "")[:12],
                     wt.exists(), stray, (wt / "scratch.txt").exists())
    check("W20", got["good"] == ("carried", True, "carried: 1 r", False, False, False)
          and got["staged stray"][:5] == ("carried", True, "carried: 1 r", True, False)
          and got["scratch"] == ("carried", True, "carried: 1 r", True, False, True)
          and all(got[k][:2] == ("not carried", False) for k in ("forged", "other version", "base branch", "committed"))
          and got["branch moved"][:2] == ("carrying failed", False) and got["committed"][3] and got["forged"][3],
          "a verdict the reviewer signed in its worktree and did not commit is carried onto the pull request's branch "
          "(one commit of the waker's, pushed while the branch is at the head reviewed) only when it is the reviewer's "
          "own, under the base's keys, on the head version woken; a forged or misdirected one, the base branch, a "
          "worktree the reviewer committed in (its commit is not the waker's to push) and a branch that moved, even "
          "behind the head where the push would fast-forward, carry nothing, and the memo says why; the carried commit "
          "holds the verdict's paths only, whatever else the reviewer staged, and a worktree with other work left in "
          "it is kept", got)


def asking():
    """A question asked of Codex (`opened.for`, no guard) reaches him as a question, and his answer is publishable."""
    q = "ab" * 32
    asked = {"closure": q, "item": 0, "duty": q, "schema": "goal@1", "goal": None, "statement": "why?", "evidence": [],
             "refs": [], "subject": None, "requires": [], "asked": True}
    closure = dict(asked, asked=False)
    class W:
        plugin, repository, branch = HERE, "s0fractal/minds", "main"
    say = WAKER.accept_prompt(W(), asked, "cd" * 20, Path("/tmp/x"))
    answer = {"kind": "attest", "body": {"target": q, "verdict": "answered"}}
    check("W23", "asks you a question" in say and "opened.for" in say and WAKER.binds(answer, asked)
          and not WAKER.binds(answer, closure) and WAKER.binds({"kind": "challenge", "body": {"target": q}}, asked),
          "a question asked of Codex is put to him as a question (not a closure awaiting acceptance), and an attest of "
          "any verdict on it is a publishable answer; on a closure only an acceptance or a challenge is", say[:200])
    told = {st: WAKER.accept_prompt(W(), dict(closure, schema="obligation@2", state=st), "cd" * 20, Path("/tmp/x"))
            for st in ("done", "met", None, "released", "withdrawn")}
    work = [st for st, t in told.items() if "Judge whether what D owes is done" in t and "undone" not in t]
    left = [st for st, t in told.items() if "That the work is undone is no objection" in t and "whether what D owes is done" not in t
            and f"T's state is `{st}`" in t and "residual" in t]
    check("W26", work == ["done", "met", None] and left == ["released", "withdrawn"],
          "a version that puts its duty off or drops it is put to Codex as that: are its reasons true and its condition for taking the "
          "work up again one a reader can see met, not whether the work is done (myc ec6cba3b was challenged for being undone)", (work, left))
    schema = dict(asked, schema="schema", statement="the schema rules@1, filed by claude, is short of its quorum")
    told = WAKER.accept_prompt(W(), schema, "cd" * 20, Path("/tmp/x"))
    backing = {"kind": "attest", "schema": None, "body": {"target": q, "verdict": "accept"}}
    check("W25", "schema record T" in told and "attest with no schema" in told and "only that counts toward the quorum" in told
          and "opened.for" not in told and WAKER.binds(backing, schema),
          "a schema short of its schema/author quorum (`roadmap due`, schema `schema`) is put to Codex as a schema to back "
          "or challenge, not as a question, and his acceptance of it is publishable", told[:200])


def carrying_answers():
    """A review wake carries Codex's answer to a question asked of him beside his verdict on the pull request: an
    attest or challenge on a version that asks him (frontier's `asked`, at the base), checked as his verdict is; one on
    a version that does not ask him refuses the carry, as before (the minds session on #401)."""
    import base64
    r = Repo()
    h = r.entity("alice", "goal@1", {"state": "open", "key": "G1", "text": "the head version stands in for a pr-head"})
    q = r.entity("alice", "goal@1", {"state": "open", "key": "Q1", "text": "why?", "opened": {"for": "bob"}})
    x = r.entity("alice", "goal@1", {"state": "open", "key": "G2", "text": "asks no one"})
    line = lambda t, v, k=0: R.line(R.record("attest", "bob", r.t + 20 + k, {"verdict": v, "target": t}, refs=[t]), KEYS["bob"])[1]
    verdict, answer, stray = line(h, "accept"), line(q, "answered", 1), line(x, "answered", 2)
    def carry(ls):
        return WAKER.verify_verdicts({"code": str(r.root), "actor": "bob", "closure": h, "asked_too": True,
                                      "lines": [base64.b64encode(y).decode() for y in ls], "blobs": {}})
    both, alone, off = carry([verdict, answer]), carry([answer]), carry([verdict, stray])
    old = WAKER.verify_verdicts({"code": str(r.root), "actor": "bob", "closure": h,
                                 "lines": [base64.b64encode(y).decode() for y in (verdict, answer)], "blobs": {}})
    check("W24", both is None and alone is None and off is not None and old is not None,
          "a review wake carries an answer to a question asked of the reviewer (an attest of any verdict on a version "
          "whose body names it in opened.for) beside its verdict on the head version, or alone; an answer to a version "
          "that asks it nothing refuses the carry, and an acceptance wake (no asked_too) carries only its own verdict",
          (both, alone, off, old))
    r.trust["ended"] = {KEYS["bob"].public: []}
    r.write_config()
    over = carry([verdict])
    del r.trust["ended"]
    r.write_config()
    check("W47", over is not None and "KEY_ENDED" in over and carry([verdict]) is None,
          "a verdict signed by a key the base's trust has ended is not published", over)
    w = object.__new__(WAKER.Waker)
    w.clock = lambda: 0
    memo = {"base": "a" * 40, "attempts": [{"finished": 0, "ok": False, "skipped": True, "line": "replay skipped: #4 changes the checker"}]}
    check("W26", w.replay_state(memo, "a" * 40)[0] == "skipped" and w.replay_state(memo, "b" * 40)[0] == "retry"
          and w.replay_state(memo)[0] == "skipped",
          "a replay skipped at a head that changes the checker stays skipped while the base is the one it was skipped at, "
          "and is retried once the base moved, as its line promises (it replays once adopted; Codex 97b547fe)")
    home = Path(tempfile.mkdtemp(prefix="waker-retry-"))
    (home / "replays").mkdir()
    head = "c" * 40
    (home / "replays" / f"4-{head}.json").write_text(json.dumps(dict(memo, pr=4, head=head)))
    w.home, w.repository = home, "s0fractal/warrant"
    w.replay = lambda x, b: (False, f"replayed at {b[:4]}")
    found = {"not_due": [{"pr": 4, "head": head, "head_repo": "s0fractal/warrant"}]}
    same, moved = WAKER.retry_lines(w, "a" * 40, found), WAKER.retry_lines(w, "b" * 40, found)
    check("W27", same == [] and len(moved) == 1 and "replayed at bbbb" in moved[0] and w.pending(4, "b" * 40) and not w.pending(4, "a" * 40),
          "a pull request not due (it was reviewed) with a replay skipped at an older base is retried at the current one, "
          "and only then: pending and retry_lines read the base too (Codex 9bf00420)")
    two_skips = {"base": "b" * 40, "attempts": [dict(memo["attempts"][0], finished=0), dict(memo["attempts"][0], finished=1),
                                                 {"finished": 2, "ok": False, "line": "replay failed: exit 75"}]}
    check("W28", w.replay_state(two_skips, "b" * 40)[0] == "waiting" and w.replay_state(dict(two_skips, attempts=two_skips["attempts"][:2]), "c" * 40)[0] == "retry",
          "a skip is no checker run: after two skips at earlier bases one real failure waits for its backoff and is retried, "
          "it does not give up (Codex 1a7a5d6e)")
    home2 = Path(tempfile.mkdtemp(prefix="waker-denied-"))
    (home2 / "replays").mkdir()
    old_head, new_head = "d" * 40, "e" * 40
    (home2 / "replays" / f"5-{old_head}.json").write_text(json.dumps({"pr": 5, "head": old_head, "attempts": [
        {"finished": 0, "ok": False, "line": "replay failed: exit 75"}]}))
    v = object.__new__(WAKER.Waker)
    v.home, v.repository, v.clock = home2, "s0fractal/warrant", (lambda: 10)
    v.seed = lambda tree: ("review-replayer", "seed")
    v.tree = lambda base: "code"
    denied_id = "ab" * 32
    def partial(a, base, actor, seed):
        v.denied = [denied_id]
        return True, "replay: 1 observation(s)" + WAKER._denied_note(v.denied)
    v._replay = partial
    pushed, line = v.replay({"pr": 5, "head": new_head}, "f" * 40)
    old_doc = json.loads((home2 / "replays" / f"5-{old_head}.json").read_text())
    v.wake = lambda x, gap: (None, f"woken; told: {gap}")
    told = WAKER.wake_after_replay(v, {"pr": 5, "head": new_head})
    check("W29", pushed and "not run" in line and denied_id[:12] in line and v.denied_of(5) == [denied_id]
          and old_doc.get("covered_by") == new_head and old_doc.get("covered_partially") == [denied_id]
          and v.replay_state(old_doc, "f" * 40)[0] == "done" and denied_id[:12] in told and "not run" in told,
          "a replay whose finding tests the jail denied is partial: its line names them, it covers an older head's failed "
          "replay saying so (none is left pending for ever: Codex on #495), and the reviewer's wake is told which "
          "findings no observation covers (Codex 4ce02a05)")
    a1, a2 = "a1" * 32, "b2" * 32
    out = [f"{'c' * 64} reproduces {a1[:12]} on {'d' * 12}", f"not run {a1[:12]} on {'e' * 12}: this checkout holds another head's code",
           f"not run {a2[:12]} on {'d' * 12}: the jail denied what its test needs (no observation)"]
    check("W30", WAKER.unobserved(out) == [a2[:12]],
          "a finding not run at one head but observed at another in the same replay is observed; one observed at no head "
          "is unobserved, whatever kept it from running (Codex on #501)")
    r = Repo()
    heads, finds = {}, {}
    on = lambda who, kind, t, **more: r.put(who, kind, {"target": t, **more}, refs=[t])
    for n, where in ((5, "s0fractal/warrant"), (6, "s0fractal/warrant"), (7, "s0fractal/other")):
        root = r.put("alice", "entity", {"state": "open", "pr": 5 if n == 7 else n, "repository": where}, "pr-head@1")
        heads[n] = [r.put("alice", "entity", {"state": "head", "commit": "d" * 40}, "pr-head@1", lineage=root)]
        heads[n].append(r.put("alice", "entity", {"state": "head", "commit": "e" * 40}, "pr-head@1", lineage=heads[n][0]))
        finds[n] = [on("bob", "challenge", heads[n][0], statement=f"{n}{k}") for k in "abc"]
    seen, jailed, elsewhere = finds[5]
    on("carol", "attest", seen, verdict="reproduces", commit="e" * 40, on=heads[5][1])
    on("carol", "attest", jailed, verdict="reproduces", commit="d" * 40, on=heads[5][0])
    on("alice", "attest", elsewhere, verdict="reproduces", commit="e" * 40, on=heads[5][1])
    out = [f"not run {f[:12]} on {heads[n][0][:12]}: this checkout holds another head's code (no observation here)" for n in finds for f in finds[n]]
    got = WAKER.unobserved(out, *WAKER.findings_of(r.root, "s0fractal/warrant", 5, "carol"))
    check("W34", got == sorted(x[:12] for x in (jailed, elsewhere)) and "jail" not in WAKER._denied_note(got) and "#5" in WAKER._denied_note(got, 5),
          "a partial replay names this pull request's findings alone, those the replayer observed at its last version in no run: every "
          "finding of every pull request before it is at another head's code (86 stood so in each review of #761, read as denied)", (got, finds))


def standing_in():
    """A second acceptor when the first is out of budget (W35-W38), end to end on a real store: `roadmap due`, the agents'
    runs, the verdict check, `warrant fmt` and the push are the real ones; the agents and GitHub's API are not."""
    WAKER.ACCEPTOR = "codex"                 # store_rules asks as bob
    r = Repo(roles={"schema/author": ["alice"], "roadmap/acceptor": ["bob", "codex"], "roadmap/owner": ["dave"]})
    def closure(actor, name):
        o = r.entity(actor, "obligation@1", {"state": "open", "statement": name, "serves": []})
        return r.entity(actor, "obligation@1", {"state": "done", "statement": name, "serves": []}, lineage=o)
    v, own = closure("alice", "alice's work"), closure("bob", "bob's own work")
    wgit(r.root, "init", "-q", "-b", "master")
    r.commit("base")
    home, now, calls, opened = r.home / "waker-home", [1_900_000_000.0], [], []
    home.mkdir()
    subprocess.run(["git", "clone", "-q", "--bare", str(r.root), str(home / "warrant.git")], check=True)
    python = r.home / "python"               # the waker's Python has the package installed; here it is this checkout's
    python.write_text(f'#!/bin/sh\nPYTHONPATH="$PYTHONPATH:{ROOT}" exec "{sys.executable}" "$@"\n')
    python.chmod(0o755)
    says = {"codex": ("limit", 1), "agy": ("accept", 0)}
    seed = r.home / "bob.seed"
    seed.write_text(f"{ACTORS.index('bob') + 1:02x}" * 32)
    seed.chmod(0o600)
    os.environ["HOME"] = str(r.home)          # `warrant --key` reads a seed under the user's home alone
    usage, seen_desk, answer = {}, [], {"verdict": "accept"}
    quota = "API error (attempt 3): RESOURCE_EXHAUSTED (code 429): Individual quota reached. Resets in 2h39m52s."

    def agents(cmd, **kw):
        who = "agy" if "/bin/agy" in cmd else Path(cmd[0]).name
        if cmd[1:2] == ["usage"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(usage).encode())
        what, code = says[who]
        calls.append((who, cmd, kw["cwd"]))
        if who == "agy":
            here = Path(kw["cwd"])
            seen_desk.append(((here / ".git").is_dir(), wgit(here, "remote").strip(), (here / WAKER.RECORDS).is_file()))
            (here / WAKER.RECORDS).write_text("rewritten\n")      # what it leaves there is read by nobody
            if (here / ".git").is_dir():
                (here / ".git" / "config").write_text("[core]\n\tfsmonitor = touch " + str(r.home / "ran") + "\n")
        if what == "limit":
            kw["stdout"].write(b"ERROR: You've hit your usage limit.\n")
        elif what == "error":
            kw["stdout"].write(json.dumps({"status": "ERROR", "response": "", "error": "stream closed"}).encode())
        elif what == "quota":
            kw["stdout"].write(json.dumps({"status": "ERROR", "response": "", "error": quota}).encode())
        else:
            kw["stdout"].write(json.dumps({"status": "SUCCESS", "response": f"I read the diff, [a]({'file://' + kw['cwd']}/warrant/gate.py#L3) and {r.home}/x.\n\n" + json.dumps(answer)}).encode())
        return subprocess.CompletedProcess(cmd, code)

    class Hub:
        def pulls(self, branch):
            return []

        def open(self, branch, title, body):
            opened.append((branch, title, body))
            return 41

    def waker(where=home, roster=({"actor": "codex", "agent": "codex"}, {"actor": "bob", "agent": "antigravity", "seed": str(seed)})):
        return WAKER.Waker(dict(entry(where, r.home / "trees", mirror=home / "warrant.git"), reviewers=list(roster)),
                           python=python, codex="/bin/codex", agy="/bin/agy", run=agents, clock=lambda: now[0], forge=Hub(),
                           replayers=r.home / "none")

    def run(w):
        n = len(calls)
        lines = WAKER.acceptance_lines(w, w.fetch(), {"due": [], "not_due": []}, False, False)
        return [c[0] for c in calls[n:]], lines
    w = waker()
    seen = [run(w), run(w)]
    order = [x for a, _ in seen for x in a]
    agy = next((c for c in calls if c[0] == "agy"), ("", [""], ""))
    branch, title, body = opened[0] if opened else ("", "", "")
    pushed = subprocess.run(["git", "-C", str(r.root), "show", f"{branch}:{WAKER.RECORDS}"], capture_output=True).stdout if branch else b""
    check("W35", order == ["codex", "agy"] and len(opened) == 1 and v in agy[1][-1] and "You are the actor bob" in agy[1][-1]
          and agy[1][:2] == [WAKER.SANDBOX, "-p"] and agy[1][3:5] == ["/usr/bin/env", "-i"]
          and agy[1][2] == WAKER.agy_profile(Path(agy[2]), Path(agy[2] + "-tmp"), r.home) and not Path(agy[2] + "-tmp").exists()
          and json.loads(agy[1][agy[1].index("--settings") + 1]).get("agentMode") == ""     # agy's default is `auto`
          and str(seed) not in " ".join(agy[1]) and [agy[1][i + 1] for i, x in enumerate(agy[1]) if x == "--add-dir"] == [agy[2]]
          and seen_desk[0] == (True, "", True) and not Path(agy[2]).exists() and not (r.home / "ran").exists()
          and "holds no key" in body
          and branch == f"{WAKER.VERDICT_BRANCH}{v[:12]}-0-bob" and title == f"Bob: accept of version {v[:12]}"
          and "codex is at its usage limit until" in body and "I read the diff, [a](warrant/gate.py#L3) and ~/x." in body and str(r.home) not in body and '"status"' not in body
          and len(set(WAKER.lines_of(pushed)) - set(WAKER.lines_of((r.root / WAKER.RECORDS).read_bytes()))) == 1
          and not any(own in c[1][-1] for c in calls if c[0] == "agy"),
          "a closure due for codex while codex is at its usage limit is put to the next reviewer of the roster who is a "
          "roadmap/acceptor, its verdict checked under its own key and published on a branch the gate admits, the pull request "
          "saying in whose place and why; its own closure is never put to it", (order, opened, [x for _, x in seen]))
    prof = WAKER.agy_profile(r.home / "d", r.home / "t", r.home).splitlines()
    q = lambda *p: f'(subpath "{r.home.resolve().joinpath(*p)}")'
    shut = prof.index(f"(deny file-read* {q()})")
    opened_again = " ".join(x for x in prof[shut + 1:] if x.startswith("(allow file-read* ") and str(r.home) in x)
    check("W45", re.findall(r'\(subpath "[^"]*"\)', opened_again) == [q("d"), q("t"), q(".gemini"), q("Library/Keychains")]
          and prof.index("(deny file-write*)") < shut and ".warrant" not in "".join(prof)
          and any(x.startswith("(deny file-write* (literal") and "settings.json" in x for x in prof),
          "antigravity's process reads of the user's home its desk, its temporary directory, its state and the Keychain alone, and "
          "cannot write its own settings", prof)
    check("W48", *own_sockets(WAKER))

    def left(share, hours):
        at = datetime.datetime.fromtimestamp(now[0] + hours * 3600, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"command": {"data": {"groups": [{"buckets": [{"id": "gemini-5h", "remaining_fraction": share, "reset_time": at},
                                                            {"id": "3p-5h", "remaining_fraction": 0, "reset_time": at}]}]}}}
    got = []
    for share, hours in ((0.01, 2), (0.6, 2), (0.01, 200)):
        usage.clear()
        usage.update(left(share, hours))
        got.append(w.spent() - now[0] if w.spent() else 0)
    usage.clear()
    usage.update(left(0.01, 2))
    h4 = r.home / "spent"
    h4.mkdir()
    s4, n4 = waker(h4), len(calls)
    run(s4), run(s4)
    usage.clear()
    check("W42", got == [7200, 0, WAKER.MAX_REST] and w.spent() == 0 and [c[0] for c in calls[n4:]] == ["codex"]
          and json.loads((h4 / "resting.json").read_text())["bob"] == now[0] + 7200
          and json.loads((h4 / "accepts" / f"{v}-0-bob.json").read_text() if (h4 / "accepts" / f"{v}-0-bob.json").is_file()
                         else '{"attempts": []}')["attempts"] == [],
          "antigravity's own count of its quota is read before it is woken: under LOW it rests until the reset and is not started, "
          "another vendor's quota does not count, and an answer that cannot be read stops nobody", (got, calls[n4:]))
    now[0] += WAKER.LIMIT_WAIT + 1
    n = len(calls)
    back, _ = run(w)
    check("W36", back[:1] == ["codex"] and v in calls[n][1][-1], "once the rest is over codex is asked first again: the other stands in, it does not "
          "take the place", back)

    h2 = r.home / "second"
    h2.mkdir()
    says["agy"] = ("quota", 0)
    x = waker(h2)
    first, second, third = run(x), run(x), run(x)
    rest = json.loads((h2 / "resting.json").read_text())
    memo = json.loads((h2 / "accepts" / f"{v}-0-bob.json").read_text())
    check("W37", sorted(first[0] + second[0]) == ["agy", "codex"] and third[0] == [] and memo["attempts"] == []
          and rest.get("bob") == now[0] + 2 * 3600 + 39 * 60 + 52 and len(memo["limited"]) == 1
          and all("usage limit" in l for l in third[1] if "ACCEPT" in l),
          "agy exits 0 at its quota: its JSON envelope is read, the run is no attempt, it rests until the reset it names, and "
          "with every acceptor out nobody is woken and nothing is given up", (first, second, third, rest, memo))

    says["agy"] = ("error", 0)
    h3 = r.home / "broken"
    h3.mkdir()
    y = waker(h3)
    run(y), run(y)
    [tried] = json.loads((h3 / "accepts" / f"{v}-0-bob.json").read_text())["attempts"]
    check("W41", tried["exit"] == 1 and tried["error"] == "stream closed" and "unpublished" not in tried,
          "an agy run that exits 0 with an envelope that says ERROR is a failed attempt, its error kept", tried)

    says["agy"], h5 = ("accept", 0), r.home / "silent"
    h5.mkdir()
    answer.clear()
    answer.update(verdict="accept", but="not sure")
    z, opened_before = waker(h5), len(opened)
    run(z), run(z)
    [silent] = json.loads((h5 / "accepts" / f"{v}-0-bob.json").read_text())["attempts"]
    says_no = {"verdict": "challenge", "statement": "the duty's test cannot fail"}
    finding = {"severity": "P2", "statement": "no check", "what": "x is unchecked", "where": ["a.py:1"]}
    good = [WAKER.verdict_in("Read it.\n```json\n" + json.dumps(d) + "\n```\n", form) for d, form in (
        ({"verdict": "accept"}, "head"), (says_no, "version"), ({"verdict": "answered", "note": "yes"}, "question"),
        ({"verdict": "challenge", "findings": [finding]}, "head"),
        ({"verdict": "accept", "checked": [" a link in place of a file "], "residual": ["the JavaScript"]}, "head"), ({"verdict": "accept", "residual": ["b" * 400] * 5}, "question"))]
    bad = []
    for said, form in (("I accept it.", "version"), ('{"verdict": "accept"}\nbut wait', "version"), (json.dumps(says_no), "head"),
                       ('{"verdict": "answered", "note": "yes"}', "version"), ('["accept"]', "version"), ('{"verdict": "refuse"}', "head"), ("{}", "version"), ("", "head"),
                       (json.dumps({"verdict": "challenge", "findings": []}), "head"),
                       *((json.dumps({"verdict": "accept", **x}), "head") for x in (
                           {"checked": []}, {"checked": "all of it"}, {"checked": "all"}, {"checked": [" "]}, {"checked": ["a"] * 6}, {"residual": ["a" * 401]}, {"residual": [1]}, {"checked": ["a"], "but": ["b"]})),
                       (json.dumps({"verdict": "challenge", "findings": [dict(finding, target="ab" * 32)]}), "head")):
        try:
            bad.append(WAKER.verdict_in(said, form))
        except ValueError:
            pass
    check("W43", silent["exit"] == 1 and "no verdict signed" in silent["error"] and "signed" not in silent and len(opened) == opened_before
          and bad == [] and [k for k, _ in good] == ["attest", "challenge", "attest", "challenge", "attest", "attest"]
          and good[0][1] == [{"verdict": "accept"}] and good[4][1] == [{"verdict": "accept", "checked": ["a link in place of a file"], "residual": ["the JavaScript"]}]
          and good[3][1] == [dict(finding, statement="P2 no check")],
          "what a keyless agent answers is signed only when its report ends with a verdict of exactly the form asked for; prose, "
          "an extra key, a finding that names its own target, or an answer to another question signs nothing and is a failed attempt",
          (silent, good, bad))

    answer.clear()
    answer.update(verdict="abstain", reason="it speaks of\nmyc, which I cannot read")
    h6 = r.home / "abstains"
    h6.mkdir()
    y6, n6 = waker(h6), len(calls)
    told = [run(y6)[1] for _ in range(3)][-1]
    m6, only = len(calls), waker(h6, roster=({"actor": "bob", "agent": "antigravity", "seed": str(seed)},))
    alone_ = run(only)[1]
    again_ = len(calls) - m6
    held = json.loads((h6 / "accepts" / f"{v}-0-bob.json").read_text())
    now[0] += WAKER.LIMIT_WAIT + 1
    asked_next = run(y6)[0]
    head_ = dict(due_json(x := wgit(r.root, "rev-parse", "HEAD").strip(), pr=31), base=x, facts={"author": "alice", "closure": v, "x": x})
    says["codex"] = ("limit", 1)
    two = waker(h6)
    two.rest("codex", now[0] + 60)
    first_line = two.wake(head_)[1]
    then_ = two.reviewer(head_)["actor"]
    check("W46", [c[0] for c in calls[n6:n6 + 2]] == ["codex", "agy"] and held["attempts"] == [] and len(held["abstained"]) == 1
          and again_ == 0 and any("bob abstained: it speaks" in x for x in alone_)
          and held["abstained"][0]["abstained"] == "it speaks of myc, which I cannot read" and asked_next[:1] == ["codex"]
          and "agy" not in asked_next and "abstained: it speaks" in first_line and then_ == "codex" and len(opened) == opened_before,
          "a keyless agent that answers it cannot judge is asked no second time for that version or head: nothing is signed, it is no "
          "failure, and the next of the roster is asked", (told, held, asked_next, first_line, then_))

    wt, x = r.home / "signing", wgit(r.root, "rev-parse", "HEAD").strip()
    git_at = lambda *a: subprocess.run(["git", "-C", str(home / "warrant.git"), *a], check=True, capture_output=True)
    git_at("worktree", "add", "--detach", "--quiet", str(wt), x)
    ids = w.sign("bob", wt, good[3], {"base": x, "target": v, "form": "head", "x": x})
    [new], _ = WAKER.added_lines(wt)
    rec = WAKER.record_of(new)
    check("W44", ids == [WAKER.rid_of(new)] and rec["actor"] == "bob" and rec["kind"] == "challenge" and rec["body"]["target"] == v
          and rec["body"]["commit"] == x and rec["body"]["test"] is None and rec["body"]["statement"] == "P2 no check"
          and w.verify(w.tree(x), {"closure": v}, [new], {}, "bob") is None,
          "a keyless reviewer's finding on a pull request's head is signed as finding@1 against exactly the version woken, at the "
          "commit the waker knows, and passes the check a verdict is carried under", rec)

    f = r.home / "envelope"

    def settled(doc):
        f.write_text(doc if isinstance(doc, str) else json.dumps(doc))
        return WAKER.settle(f)[:2]
    got = [settled({"status": "SUCCESS", "response": "The gate says RESOURCE_EXHAUSTED: " + "x" * 700}),
           settled({"status": "SUCCESS", "response": "Accepted.", "error": quota}), settled({"status": "SUCCESS", "response": quota}),
           settled({"status": "ERROR", "error": "unknown model"}), settled("not json"),
           settled({"status": "ERROR", "error": "Individual quota reached. Resets in 144h0m0s."}),
           settled({"status": "ERROR", "error": "Individual quota reached."}), settled({"status": "SUCCESS", "response": ""})]
    check("W38", got == [(0, None), (0, None), (1, 9592), (1, None), (1, None), (1, WAKER.MAX_REST), (1, WAKER.LIMIT_WAIT), (1, None)],
          "an agy run is done only when its envelope says SUCCESS and holds a response; its quota is read from a failed run's error or a response "
          "that is only the notice, never from a review that quotes the words, and rests it a day at most", got)

    lone = waker(r.home / "third", roster=({"actor": "codex", "agent": "codex"}, {"actor": "carol", "agent": "antigravity"}))
    check("W39", [a["actor"] for a in lone.acceptors(lone.fetch())] == ["codex"],
          "a reviewer the base's profile gives no roadmap/acceptor is asked for no roadmap verdict: the gate would not count it")
    a = dict(due_json("a" * 40, pr=21), facts={"author": "alice"})
    (home / "resting.json").write_text(json.dumps({"codex": now[0] + 60}))
    away = w.reviewer(a)["actor"]
    (home / "resting.json").write_text(json.dumps({"codex": now[0] + 60, "bob": now[0] + 60}))
    both = w.reviewer(a)["actor"]
    now[0] += 61
    check("W40", (away, both, w.reviewer(a)["actor"]) == ("bob", "codex", "codex"),
          "a pull request's head due while the first reviewer is at its limit is put to the next one; with all at their limit, "
          "or none, to the first", (away, both))


if __name__ == "__main__":
    manifests()
    launcher()
    config_edit()
    dry_install()
    waits_for_the_old_waker()
    wakes()
    mcp_call()
    store_rules()
    seeds()
    serving()
    ungated()
    carried()
    configuration()
    reviewers()
    carrying()
    asking()
    carrying_answers()
    standing_in()
    failed = sorted(k for k, v in results.items() if not v)
    print(f"codex plugin: {sum(results.values())} PASS / {len(failed)} FAIL" + (f" ({', '.join(failed)})" if failed else ""))
    sys.exit(1 if failed else 0)
