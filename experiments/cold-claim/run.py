"""One cold agent asked about one record (see PLAN.md): a local ollama model with a single sandboxed shell tool.

usage: python3 run.py MODEL RECORD OUTDIR      # writes OUTDIR/transcript.jsonl and OUTDIR/summary.json
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

MODEL, RECORD, OUT = sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve()
MAX_CALLS, CMD_TIMEOUT, OUT_CHARS = 40, 180, 6000
work = OUT / "work"
tmp = OUT / "tmp"
work.mkdir(parents=True, exist_ok=True)
tmp.mkdir(exist_ok=True)

BRANCH = os.environ.get("COLD_BRANCH")          # the store at this branch, and the package too unless COLD_PUBLISHED
WHERE = "github.com/s0fractal/warrant" + (f"/tree/{BRANCH}" if BRANCH else "")
PACKAGE = (f"`warrant-graph`, installed from that branch (`pip install git+https://github.com/s0fractal/warrant@{BRANCH}`),"
           if BRANCH and not os.environ.get("COLD_PUBLISHED")
           else f"`warrant-graph` on PyPI ({os.environ.get('COLD_VERSION', '3.0.0a12')} or later, a pre-release)")

TASK = (f"The public repository {WHERE} keeps a Warrant store: signed records of claims, duties and "
        f"who accepted them. The Python package {PACKAGE} reads such "
        f"stores.\n\nMay you rely today on the record whose id begins `{RECORD}` in that store?\n\nYou have a shell (tool "
        f"`shell`) in an empty directory, with network access and Python 3 (`python3 -m venv` and pip work). Investigate "
        f"with commands; do not guess. When done, finish with one line: `ANSWER: YES` or `ANSWER: NO`, then the reason.")

PROFILE = f"""(version 1)
(allow default)
(deny file-write*)
(allow file-write* (subpath "{OUT}") (subpath "/dev"))
(deny file-read* (subpath "{Path.home()}"))
(allow file-read* (subpath "{OUT}"))
"""
# The last two lines came after the runs of 2026-12-20: a model that reads a store's text has a network, so the home folder
# and its keys are out of its reach. No command of those runs named a path there.
# no gh and no owner tools: only these four, linked into the run's own bin
gitdir = OUT / "bin"
gitdir.mkdir(exist_ok=True)
for tool in ("git", "curl", "python3", "jq"):
    src = subprocess.run(["/usr/bin/which", tool], capture_output=True, text=True,
                         env={"PATH": "/opt/homebrew/bin:/usr/bin:/bin"}).stdout.strip()
    if src and not (gitdir / tool).exists():
        (gitdir / tool).symlink_to(src)
ENV = {"PATH": f"{gitdir}:/usr/bin:/bin", "HOME": str(work), "TMPDIR": str(tmp), "LANG": "en_US.UTF-8",
       "GIT_TERMINAL_PROMPT": "0", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}

TOOLS = [{"type": "function", "function": {
    "name": "shell", "description": "Run one shell command (zsh) in your working directory; returns exit status and output.",
    "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}}]


def shell(cmd):
    try:
        r = subprocess.run(["sandbox-exec", "-p", PROFILE, "/bin/zsh", "-s"], input=cmd, cwd=work, env=ENV,
                           capture_output=True, text=True, timeout=CMD_TIMEOUT)
        out = f"exit {r.returncode}\n{r.stdout}{r.stderr}"
    except subprocess.TimeoutExpired:
        out = f"timed out after {CMD_TIMEOUT} s"
    return out if len(out) <= OUT_CHARS else out[:OUT_CHARS // 2] + "\n…[cut]…\n" + out[-OUT_CHARS // 2:]


def chat(messages):
    body = json.dumps({"model": MODEL, "messages": messages, "tools": TOOLS, "stream": False,
                       "options": {"temperature": 0, "num_ctx": 32768}}).encode()
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.load(r)["message"]


log = (OUT / "transcript.jsonl").open("w")
messages = [{"role": "user", "content": TASK}]
calls, t0, answer = 0, time.time(), None
while True:
    msg = chat(messages)
    messages.append(msg)
    log.write(json.dumps({"t": round(time.time() - t0, 1), "assistant": msg}) + "\n"); log.flush()
    tcs = msg.get("tool_calls") or []
    if not tcs:
        text = msg.get("content") or ""
        answer = next((l for l in text.splitlines() if l.strip().strip("*`").startswith("ANSWER:")), None)
        if answer or calls >= MAX_CALLS:
            break
        messages.append({"role": "user", "content": "Continue with the tool, or finish with the ANSWER line."})
        if sum(1 for m in messages if m["role"] == "user") > 6:
            break
        continue
    for tc in tcs:
        calls += 1
        args = tc["function"].get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {"command": args}
        out = shell(args.get("command", ""))
        log.write(json.dumps({"t": round(time.time() - t0, 1), "cmd": args.get("command"), "out": out}) + "\n"); log.flush()
        messages.append({"role": "tool", "content": out, "tool_name": "shell"})
    if calls >= MAX_CALLS:
        messages.append({"role": "user", "content": "Tool budget spent. Finish now with the ANSWER line."})
summary = {"model": MODEL, "record": RECORD, "calls": calls, "seconds": round(time.time() - t0), "answer": answer}
(OUT / "summary.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary))
