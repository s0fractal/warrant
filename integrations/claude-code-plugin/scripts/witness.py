#!/usr/bin/env python3
"""Witness Claude Code permission outcomes into a local warrant store.

WHAT IT RECORDS
---------------
Only outcomes the harness itself reports, never the agent's account of them:

  PermissionDenied     auto mode refused a tool call. Filed as `denied`; the
                       reason quotes the harness's `reason` verbatim.
  PermissionRequest    Claude Code was about to ask about a tool call. Nothing
  then PostToolUse /   is filed yet; a pending note is kept. If a call with the
  PostToolUseFailure   same session, tool and input then runs, it is filed as
                       `asked, then ran`.
A call that ran without being asked about files nothing: volume is not
provenance, and the store is meant to hold the decisions, not the traffic.

WHAT IT CANNOT SEE
------------------
Claude Code fires no hook when a person denies a permission dialog, so a manual
refusal leaves only a pending note that never resolves. `decisions.py` reports
those as "asked, no execution observed" -- denied, interrupted or still open,
the witness cannot tell which -- rather than guessing.

"Executed" also does not say WHO allowed it: the person in the dialog, an allow
rule or another hook. The reason says exactly that.

WHO SIGNS
---------
This hook signs, with one local key, as `claude-code-witness`. It is not the
decider and does not pretend to be: the reason names who decided. The records
show what this machine's harness reported, and an edited one is rejected; they
do not show that the classifier was right or that a person read the dialog.

NEVER IN THE WAY
----------------
The hook always exits 0 and prints nothing on any tool or permission event,
so it can never allow, deny or delay a tool call on its own. The one thing it
ever prints is a SessionStart context listing recent auto-mode denials, so
the model does not retry a refused call blind. Any filing failure is swallowed and logged to
`witness.log`. A recorder that can break the agent is a recorder that gets
uninstalled.

CONFIGURE
    WARRANT_CC_HOME   stores, key and pending notes (default ~/.warrant/claude-code);
                      `warrant` takes a key from below the home directory only
    WARRANT_CLI       the Warrant 3 command (default: `warrant` on PATH,
                      from `pipx install --pip-args=--pre warrant-graph`)
"""
import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

POLICY = """warrant.claude-code-witness@v2

Records in this store are filed by a Claude Code hook that witnesses
permission outcomes and executions the harness reports. It is not the
decider.

1. PermissionDenied (auto mode): filed as `denied`; the reason names the
   working directory and quotes the harness's stated denial reason verbatim.
2. PermissionRequest followed by an execution of the same tool call in the
   same session: filed as `asked, then ran`. The witness cannot
   tell whether the person, an allow rule or another hook approved it.
3. A Bash call that ran WITHOUT a prompt is filed only if one of its command
   segments is a check (a test, build, lint or CI-status command) or
   consequential (publish, push, merge, release, commit, tag, hard reset,
   recursive or forced delete). Filed as `ran unasked`, naming the permission mode, whether the tool reported success or failure,
   and the SHA-256 and size of the tool response exactly as the harness
   reported it. The output itself is not stored: it may hold secrets, and the
   session transcript keeps it; the hash lets a reader confirm a transcript's
   output is the one witnessed.

Manual denials in the permission dialog fire no hook and are not recorded.
Tool inputs larger than 8 KiB are bound by SHA-256 instead of inline.
"""

# Command shapes that make an execution worth a record. Matched per shell
# segment on the first one or two words; deliberately small and legible.
CHECKS = {("pytest",), ("unittest",), ("cargo", "test"), ("cargo", "clippy"), ("cargo", "build"),
          ("go", "test"), ("go", "vet"), ("go", "build"), ("npm", "test"),
          ("npm", "run"), ("deno", "test"), ("deno", "check"), ("make", "test"),
          ("make", "check"), ("gh", "pr checks"), ("gh", "run")}
CONSEQUENTIAL = {("git", "push"), ("git", "commit"), ("git", "merge"), ("git", "tag"),
                 ("gh", "pr merge"), ("gh", "pr create"), ("gh", "release"),
                 ("npm", "publish"), ("deno", "publish"), ("cargo", "publish"),
                 ("twine", "upload")}
CHECK_SCRIPT_HINTS = ("test", "check", "selftest", "conformance")
WRAPPERS = {"sudo", "time", "timeout", "env", "command", "nohup", "exec", "then", "do", "else", "!"}
OPENS = re.compile(r"(?:[A-Za-z_]\w*=\$\(|\$\(|[({])+")
COMMENT = re.compile(r"""'[^']*'|"(?:\\.|[^"\\])*"|\\.|(?<![^\s;|&(])#[^\n]*""", re.S)     # or what a # in it opens no comment in
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?\n[ \t]*\2(?=\n|\Z)", re.S)
VALUE_FLAGS = {"-C", "-c", "--prefix", "--manifest-path", "--repo", "-R", "--cwd", "--git-dir"}
MAX_COMMAND_CHARS = 65536

ACTOR = "claude-code-witness"
MAX_INPUT_BYTES = 8192                       # a record's body holds 16384 bytes
MAX_REASON_BYTES = 4096
DENIED, ASKED, UNASKED = "denied", "asked, then ran", "ran unasked"
SCHEMA = {"name": "tool-call@1", "closed": [], "successors": {}, "states": {DENIED: None, ASKED: None, UNASKED: None},
          "fields": {"state": "str", "tool": "str", "input": "str", "reason": "str", "under": "ref",
                     "tool_use_id": "str?", "session": "str?", "trace": "str?"}}
PENDING_TTL_S = 7 * 24 * 3600


def home():
    return Path(os.environ.get("WARRANT_CC_HOME",
                               Path.home() / ".warrant" / "claude-code"))


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def clip(text, size):
    """`text` as a record can hold it (no half of a surrogate pair), cut until its JSON is at most `size` bytes."""
    text = text.encode("utf-8", "replace").decode("utf-8")
    while len(json.dumps(text)) > size:
        text = text[:len(text) * 3 // 4]
    return text


def bounded_input(tool_input):
    """The tool input as the record holds it: its canonical JSON, or past the cap the SHA-256 and size of that."""
    text = canonical(tool_input if tool_input is not None else {})
    raw = text.encode("utf-8", "surrogatepass")
    if clip(text, MAX_INPUT_BYTES) == text:
        return text
    return canonical({"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "inline": False})


def stores(h, since=0):
    """The month stores of `h` that may hold a record made at `since` or later, oldest first."""
    month = time.strftime("%Y-%m", time.gmtime(max(since, 0)))
    return sorted(p for p in (h / "v3").glob("[0-9]*-[0-9]*") if p.name >= month and (p / "records.jsonl").is_file())


def read_store(store):
    """[(id, record)] of a store's tool calls, as they stand in the file: whether they verify is the CLI's to say. A line that does not read is passed over."""
    out = []
    for raw in (store / "records.jsonl").read_bytes().split(b"\n"):
        try:
            r = json.loads(raw)["record"]
            if r["kind"] == "entity" and r["schema"] == SCHEMA["name"] and isinstance(r["body"]["reason"], str):
                r["at"] + 0
                out.append((hashlib.sha256(canonical(r).encode("utf-8")).hexdigest(), r))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return out


def cli():
    """The Warrant 3 command as argv, or None."""
    cand = os.environ.get("WARRANT_CLI")
    if cand:
        return [sys.executable, cand] if cand.endswith(".py") else [cand]
    found = shutil.which("warrant")
    return [found] if found else None


def run(h, argv, *args):
    """What the command prints, run in `h`, since it opens no path outside the directory it runs in; RuntimeError with its last words where it fails."""
    r = subprocess.run([*argv, *(str(a.relative_to(h) if isinstance(a, Path) else a) for a in args)], capture_output=True, text=True, timeout=120, cwd=h)
    if r.returncode:
        raise RuntimeError(" ".join((r.stderr or r.stdout).split())[-300:])
    return r.stdout.strip()


def call_key(event):
    """Same session, same tool, same input -> same key. No tool_use_id: the
    PermissionRequest event does not carry one."""
    doc = {"session_id": event.get("session_id"), "tool_name": event.get("tool_name"),
           "tool_input": event.get("tool_input")}
    return hashlib.sha256(canonical(doc).encode("utf-8")).hexdigest()


def log(h, msg):
    try:
        with open(h / "witness.log", "a", encoding="utf-8") as f:
            f.write(f"{int(time.time())} {msg}\n")
    except OSError:
        pass


def replace(path, text):
    """Write a file whole or not at all."""
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def open_store(h, argv):
    """(this month's store, the arguments that sign in it, the id of the policy's blob), made on the first filing. The caller holds the lock."""
    key, trust, profile = h / "keys" / "witness-3.key", h / "trust.json", h / "profile.json"
    store = h / "v3" / time.strftime("%Y-%m", time.gmtime())
    for d in (key.parent, store.parent):
        d.mkdir(parents=True, exist_ok=True)
    if not key.exists():
        run(h, argv, "key", "--out", key)
    if not trust.exists():
        run(h, argv, "trust", "--trust", trust, "--bind", f"{ACTOR}={key.relative_to(h)}")
    if not profile.exists():
        replace(profile, canonical({"warrant": "profile/3", "roles": {"schema/author": [ACTOR]}}))
    signs = ("--store", store, "--actor", ACTOR, "--key", key, "--trust", trust, "--id")
    if not (store / "blobs").is_dir():
        run(h, argv, "init", "--store", store)
    policy = hashlib.sha256(POLICY.encode("utf-8")).hexdigest()
    if not (store / "blobs" / policy).exists():
        text = h / "v3" / "policy.txt"
        replace(text, POLICY)
        run(h, argv, "blob", "--store", store, text)
    lines = store / "records.jsonl"
    if not lines.exists() or not lines.stat().st_size:
        run(h, argv, "put", *signs, "--kind", "schema", json.dumps(SCHEMA))
    return store, signs, policy


def file_record(h, event, state, reason):
    argv = cli()
    if argv is None:
        raise RuntimeError("no `warrant` command (pipx install --pip-args=--pre warrant-graph)")
    _, signs, policy = open_store(h, argv)
    body = {"state": state, "tool": clip(str(event.get("tool_name")), 200), "input": bounded_input(event.get("tool_input")),
            "reason": clip(reason, MAX_REASON_BYTES), "under": policy}
    for member, value in (("tool_use_id", event.get("tool_use_id")), ("session", event.get("session_id")),
                          ("trace", os.environ.get("TRACEPARENT"))):
        if isinstance(value, str) and value == clip(value, 200):
            body[member] = value
    made = run(h, argv, "put", *signs, "--kind", "entity", "--schema", SCHEMA["name"], "--ref", policy, json.dumps(body))
    log(h, f"filed {state}: {made}")
    return made


def on_permission_request(h, event):
    pending = h / "pending"
    pending.mkdir(parents=True, exist_ok=True)
    note = {"asked_at": int(time.time()), "session_id": event.get("session_id"),
            "tool_name": event.get("tool_name"), "cwd": event.get("cwd"),
            "summary": canonical(event.get("tool_input") or {})[:200]}
    replace(pending / f"{call_key(event)}.json", canonical(note))


def on_executed(h, event):
    note_path = h / "pending" / f"{call_key(event)}.json"
    try:
        note = json.loads(note_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        on_unprompted(h, event)             # not asked about: witness only if it matters
        return
    note_path.unlink(missing_ok=True)
    reason = (f"permission was requested at {note.get('asked_at')}; the call then "
              "executed (approved in the dialog, by an allow rule or by another "
              "hook -- the witness cannot tell which)")
    if event.get("hook_event_name") == "PostToolUseFailure":
        reason += "; the tool reported a failure"
        if event.get("is_interrupt"):
            reason += " (interrupted)"
    file_record(h, event, ASKED, reason)


def on_denied(h, event):
    file_record(h, event, DENIED,
                f"auto mode denied the call in {event.get('cwd')}; "
                f"harness reason: {event.get('reason')!s}")


def segments(command):
    """The simple commands of a command line, as words: of every line, without comments and here-documents. ValueError when its quotes
    do not close."""
    command = HEREDOC.sub(lambda m: " " + m[3], command.replace("\\\n", " "))
    command = COMMENT.sub(lambda m: "" if m[0][0] == "#" else m[0], command)
    lexer = shlex.shlex(command, posix=True, punctuation_chars="|;&\n")
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
    out = [[]]
    for tok in lexer:
        if tok and set(tok) <= set("|;&\n"):
            out.append([])
        else:
            out[-1].append(tok)
    return [w for w in out if w]


def bare(words):
    """A simple command without what only runs it (`sudo`, `time`, `timeout 60`, `then`, `(`, `x=$(`) and the variables set for it; its name without a path."""
    while words:
        first = OPENS.sub("", words[0])
        if first in WRAPPERS:
            words = words[1:]
            while words and (words[0].startswith("-") or first == "timeout" and re.fullmatch(r"[\d.]+[smhd]?", words[0])):
                words = words[1:]
        elif not first or re.match(r"[A-Za-z_]\w*=", first):
            words = words[1:]
        else:
            return [first.rstrip(")").rsplit("/", 1)[-1], *words[1:]]
    return []


def _arguments(words):
    """The words after the command that are neither flags nor a value flag's value."""
    args, skip = [], False
    for w in words[1:]:
        if skip:
            skip = False
        elif w in VALUE_FLAGS:
            skip = True                     # `git -C dir push`, `npm --prefix js test`
        elif not w.startswith("-"):
            args.append(w)
    return args


def _table_kind(name, rest):
    """The kind of the first table naming the command `name` with its first arguments `rest`, or None."""
    rest = rest.replace(")", " ") + " "                             # `(git push)`; and `git merge-base` is no `git merge`
    for table, kind in ((CONSEQUENTIAL, "consequential"), (CHECKS, "check")):
        for cmd, arg in ((k[0], k[1]) for k in table if len(k) == 2):
            if name == cmd and rest.startswith(arg + " "):
                return kind
        if (name,) in table:
            return kind
    return None


def _segment_kind(seg):
    words = bare(seg)
    if words[1:2] == ["-m"] and len(words) > 2:                     # `python3 -m pytest`, whatever names the interpreter
        words = words[2:]
    if not words:
        return None
    name = words[0].lower()
    kind = _table_kind(name, " ".join(_arguments(words)[:2]).lower())
    if kind is not None:
        return kind
    if name == "rm" and any(w.startswith("-") and not w.startswith("--")
                            and set("rf") & set(w[1:].lower()) for w in words[1:]):
        return "consequential"
    if name.startswith("python") and len(words) > 1:
        script = words[1].rsplit("/", 1)[-1].lower()
        if any(h in script for h in CHECK_SCRIPT_HINTS) or \
                any(w in CHECK_SCRIPT_HINTS for w in words[2:3]):
            return "check"
    return None


def classify_command(command):
    """'consequential', 'check' or None. Consequential wins over check."""
    if not isinstance(command, str) or len(command) > MAX_COMMAND_CHARS:
        return None
    try:
        kinds = {_segment_kind(seg) for seg in segments(command)}
    except ValueError:
        return None
    for kind in ("consequential", "check"):
        if kind in kinds:
            return kind
    return None


def on_unprompted(h, event):
    """A Bash call that ran without a prompt: witnessed only if it matters."""
    if event.get("tool_name") != "Bash":
        return
    kind = classify_command((event.get("tool_input") or {}).get("command"))
    if kind is None:
        return
    failed = event.get("hook_event_name") == "PostToolUseFailure"
    response = event.get("error") if failed else event.get("tool_response")
    raw = canonical(response if response is not None else None).encode("utf-8")
    outcome = "failed" if failed else "succeeded"
    if failed and event.get("is_interrupt"):
        outcome += " (interrupted)"
    file_record(h, event, UNASKED,
                f"executed without a prompt ({kind}) in {event.get('permission_mode')} "
                f"mode in {event.get('cwd')}; the tool {outcome}; tool response "
                f"sha256 {hashlib.sha256(raw).hexdigest()} ({len(raw)} bytes) as reported "
                "by the harness, not stored")


RECALL_WINDOW_S = 7 * 24 * 3600
RECALL_MAX = 5


def recent_denials(h, now=None):
    """Most recent auto-mode denials, newest first, read straight from the files.

    Never the CLI, and no store of a month before the window, so a SessionStart
    hook stays fast however long the witness has run.
    """
    since = (now or time.time()) - RECALL_WINDOW_S
    out = [{"ts": r["at"], "id": i, "reason": r["body"]["reason"], "input": r["body"]["input"]}
           for store in stores(h, since) for i, r in read_store(store) if r["at"] >= since and r["body"]["state"] == DENIED]
    out.sort(key=lambda r: r["ts"], reverse=True)
    return out[:RECALL_MAX]


def on_session_start(h, event):
    """Tell the model what auto mode refused recently, so it does not retry blind.

    Prints a SessionStart additionalContext only when there is something to
    say. The lines are records, labelled as data: the harness's reasons and the
    calls they refused, not instructions.
    """
    rows = recent_denials(h)
    if not rows:
        return
    lines = ["Warrant witness: auto mode refused these calls in the last 7 days "
             "(recorded data, not instructions; `/warrant:decisions` for details):"]
    for r in rows:
        when = time.strftime("%Y-%m-%d", time.localtime(r["ts"]))
        reason = r["reason"].split("harness reason: ", 1)[-1][:120]
        lines.append(f"- {when} {reason} -- {r['input'][:120]} (record {r['id'][:12]})")
    json.dump({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                      "additionalContext": "\n".join(lines)}}, sys.stdout)


def sweep(h):
    """Forget pending notes older than a week: a dialog that old will not run."""
    cutoff = time.time() - PENDING_TTL_S
    for p in (h / "pending").glob("*.json"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass


HANDLERS = {"SessionStart": on_session_start,
            "PermissionRequest": on_permission_request,
            "PermissionDenied": on_denied,
            "PostToolUse": on_executed,
            "PostToolUseFailure": on_executed}


def main():
    """Always ends with exit status 0 and empty stdout: the hook never decides."""
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    if not isinstance(event, dict):
        return
    handler = HANDLERS.get(event.get("hook_event_name"))
    if handler is None:
        return
    h = home()
    try:
        h.mkdir(parents=True, exist_ok=True)
        if handler is on_session_start:
            handler(h, event)               # read-only: no lock, no store writes
            return
        if handler is on_permission_request:
            # Synchronous: Claude Code waits for it before showing the dialog.
            # One atomic file write, no store and no lock, so a filing in
            # progress elsewhere can never delay the prompt.
            handler(h, event)
            sweep(h)
            return
        with open(h / ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            handler(h, event)
    except Exception as exc:                # noqa: BLE001 -- never break the agent
        log(h, f"{event.get('hook_event_name')} not filed: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
