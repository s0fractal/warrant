#!/usr/bin/env python3
"""What would have been stopped, had an install needed an accepted record? (ACC-6; it observes and stops nothing)

    guard.py                       a PreToolUse event on standard input (the hook, asynchronous)
    guard.py scan [--days N] [DIR]     the same of the session transcripts of the last N days (default 14)
    guard.py say                   what was seen, and each stop with whether it was judged
    guard.py judge ID right|wrong WHY  whether a stop would have been a good one

Of each package, skill or plugin a Bash command installs, one line goes to `guard.jsonl` in the witness's home:

    RELY        its publisher's store has an accepted record of this version (`warrant-agent rely`, exit 0)
    WOULD_STOP  the store is known and has no such record, or what it has does not stand
    NO_STORE    no store is known for it: nothing is claimed of it, and it is no stop
    NOT_NAMED   a file, a path, an address or a variable: no name and version to ask about
    NOT_ASKED   the store or the command could not be reached; UNREAD, the command line could not be read

Which store speaks for a package is said here, on this machine, in `guard.json`: {"stores": {"pypi:NAME": ADDRESS}, "policy":
FILE, "operators": FILE}, the last two as `rely --policy --operators` takes them. It is never looked up: the names of private
packages would go to a public index. A verdict is as of when it was asked; `scan` asks later than the install ran (`late`, in seconds).

It never answers the harness: nothing is printed for an event, and it exits 0 whatever happens."""
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from witness import home, log  # noqa: E402

STORES = {"pypi:warrant-graph": "github.com/s0fractal/warrant", "claude-plugin:warrant@s0fractal": "github.com/s0fractal/warrant"}
MAX_COMMAND = 65536
SECONDS = 90
# (command, its subcommands): the kind of name that follows. The words before the names are matched in order.
INSTALLS = [(("pip", "install"), "pypi"), (("uv", "pip", "install"), "pypi"), (("uv", "tool", "install"), "pypi"), (("uv", "add"), "pypi"),
            (("pipx", "install"), "pypi"), (("npm", "install"), "npm"), (("npm", "i"), "npm"), (("npm", "add"), "npm"),
            (("pnpm", "add"), "npm"), (("yarn", "add"), "npm"), (("cargo", "install"), "crates"), (("cargo", "add"), "crates"),
            (("brew", "install"), "brew"), (("gem", "install"), "gem"), (("go", "install"), "go"), (("apt-get", "install"), "apt"),
            (("apt", "install"), "apt"), (("claude", "plugin", "install"), "claude-plugin")]
RUNS = [(("npx",), "npm"), (("uvx",), "pypi"), (("pipx", "run"), "pypi")]       # these name one, the rest are its own arguments
NAMELESS = {"-r": "a file of requirements", "--requirement": "a file of requirements", "-e": "a checkout", "--editable": "a checkout"}
VALUES = NAMELESS.keys() | {"-c", "--constraint", "--report", "--log", "--progress-bar", "--timeout", "--retries", "--trusted-host", "-t", "--target", "-i", "--index-url", "--extra-index-url", "-f", "--find-links", "--python", "-p", "--prerelease",
                  "--prefix", "--root", "--only-binary", "--no-binary", "--platform", "--python-version", "--pip-args", "--registry",
                  "--features", "-F", "--version", "--path", "--git", "--marketplace", "--scope", "-s", "--cache-dir", "--config-settings"}
WRAPPERS = {"sudo", "time", "env", "command", "nohup", "exec", "then", "do", "else", "!", "{", "("}
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?\n[ \t]*\2(?=\n|\Z)", re.S)
VERSION = {"pypi": re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?(?:==([A-Za-z0-9.!+_-]+)|((?:[<>=!~]=?|===).*)|)"),
           "npm": re.compile(r"((?:@[\w.-]+/)?[\w.-]+)(?:@(\d[\w.+-]*)|(@.+)|)"),
           "claude-plugin": re.compile(r"([\w.-]+@[\w.-]+)()()")}
OTHER = re.compile(r"([\w.@+-]+?)(?:@v?(\d[\w.+-]*)|(@.+)|)")


def segments(command):
    """The simple commands of a line, as words. ValueError when its quotes do not close."""
    command = HEREDOC.sub(lambda m: " " + m[3], command.replace("\\\n", " "))
    try:
        return _split(command)
    except ValueError:                                          # an apostrophe in a comment opens no quote
        return _split(re.sub(r"(?m)(^|[ \t])#.*$", "", command))


def _split(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars="|;&\n")
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
    out, words, comment = [], [], False
    for tok in lexer:
        if tok and set(tok) <= set("|;&\n"):
            out.append(words)
            words, comment = [], comment and "\n" not in tok
        elif comment or tok.startswith("#"):
            comment = True
        else:
            words.append(tok)
    return [w for w in out + [words] if w]


def _names(words, kind, one):
    skip = dry = False
    out = []
    for w in words:
        if skip:
            skip = False
        elif re.match(r"\d*[<>]", w):
            skip = w.endswith((">", "<"))
        elif w in VALUES:
            skip = True
            if w in NAMELESS:
                out.append((kind, None, None, NAMELESS[w] + (", held to hashes" if "--require-hashes" in words else "")))
        elif w.startswith("-"):
            dry = dry or w in ("--dry-run", "--help", "-h")
        else:
            m = None if re.search(r"[$`]|://|^[./~]|\.(whl|tar\.gz|tgz|gem)$", w) else VERSION.get(kind, OTHER).fullmatch(w)
            if m is None:
                out.append((kind, None, None, "a path, an address or a variable"))
            else:
                name = re.sub(r"[-_.]+", "-", m[1]).lower() if kind == "pypi" else m[1]
                out.append((kind, name, m[2] or None, None))
            if one:
                break
    return [] if dry else out


def wanted(command):
    """[(kind, name, version, why it has no name)] of what `command` installs."""
    out = []
    for words in segments(command):
        while words and (words[0] in WRAPPERS or re.match(r"[A-Za-z_]\w*=", words[0])):
            wrapper, words = words[0] in WRAPPERS, words[1:]
            while wrapper and words and words[0].startswith("-"):
                words = words[1:]
        if not words:
            continue
        words = [words[0].lstrip("({").rsplit("/", 1)[-1], *words[1:]]
        if words[1:3] == ["-m", "pip"]:                          # any interpreter, a variable that names one included
            words = words[2:]
        words[0] = re.sub(r"^pip[\d.]*$", "pip", words[0])
        for (head, kind), one in [(x, False) for x in INSTALLS] + [(x, True) for x in RUNS]:
            if tuple(words[:len(head)]) == head:
                out += _names(words[len(head):], kind, one)
                break
    return list(dict.fromkeys(out))


def settings(h):
    try:
        doc = json.loads((h / "guard.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    doc = doc if isinstance(doc, dict) else {}
    own = doc.get("stores")
    return {**doc, "stores": {**STORES, **(own if isinstance(own, dict) else {})}}


def verdict(kind, name, version, conf):
    """(verdict, why, store) of one name."""
    store = conf["stores"].get(f"{kind}:{name}")
    if not store:
        return "NO_STORE", "no store is named for it on this machine", None
    ask = ["--releases", name] if version is None else [f"{name}=={version}"]
    if version is not None:                                     # `--releases` takes no action: its newest is asked by its name
        for flag in ("policy", "operators"):
            ask += [f"--{flag}", str(conf[flag])] if conf.get(flag) else []
        ask += ["--action", "install"] if conf.get("policy") else []
    try:
        r = subprocess.run([*shlex.split(os.environ.get("WARRANT_AGENT_CLI", "warrant-agent")), "rely", store, *ask, "--json"],
                           capture_output=True, text=True, timeout=SECONDS)
        doc = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return "NOT_ASKED", type(e).__name__, store
    if not isinstance(doc, dict) or "error" in doc:             # a store out of reach is no word against the package
        return "NOT_ASKED", str(doc.get("error") if isinstance(doc, dict) else "no answer"), store
    if version is None:
        latest = doc.get("latest")
        if not isinstance(latest, str):
            return "WOULD_STOP", "the store names no release of it", store
        got, why, _ = verdict(kind, name, latest, conf)
        return got, f"no version was given; its newest, {latest}: {why}", store
    seen = [x for x in doc.get("answered") or [] if isinstance(x, dict)]
    if not seen:
        return "WOULD_STOP", "the store names no such version", store
    why = "; ".join(dict.fromkeys(str((x.get("gate") or {}).get("code") or x.get("verdict")) for x in seen))
    return ("RELY" if r.returncode == 0 else "WOULD_STOP"), why, store


def rows(h):
    try:
        text = (h / "guard.jsonl").read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue                                            # a line cut by a crash
        if isinstance(r, dict) and isinstance(r.get("id"), str):
            out.append(r)
    return out


def put(h, row):
    h.mkdir(parents=True, exist_ok=True)
    with open(h / "guard.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")


def see(h, command, call, session, ran_at, known, conf, asked):
    """Write down what `command` installs, but what is written already. `asked` holds the answers of this run."""
    if not isinstance(command, str) or len(command) > MAX_COMMAND or not re.search(r"install|\badd\b|\bnpm i\b|npx|uvx|pipx run", command):
        return
    try:
        found = wanted(command)
    except ValueError:
        found = [("?", None, None, "UNREAD")]
    for n, (kind, name, version, why) in enumerate(found):
        rid = hashlib.sha256(f"{call} {n} {kind} {name} {version}".encode()).hexdigest()[:16]
        if rid in known:
            continue
        known.add(rid)
        if name is None:
            got = ("UNREAD", "its quotes do not close", None) if why == "UNREAD" else ("NOT_NAMED", why, None)
        else:
            got = asked.get((kind, name, version)) or verdict(kind, name, version, conf)
            asked[kind, name, version] = got
        now = int(time.time())
        put(h, {"id": rid, "at": ran_at, "late": now - ran_at, "session": session, "kind": kind, "name": name, "version": version,
                "verdict": got[0], "why": got[1], "store": got[2]})


def on_event(h, event):
    if event.get("tool_name") == "Bash" and isinstance(event.get("tool_input"), dict):
        call = event.get("tool_use_id") or f"{event.get('session_id')} {time.time_ns()}"
        see(h, event["tool_input"].get("command"), call, event.get("session_id"), int(time.time()), set(), settings(h), {})


def scan(h, root, days):
    known, conf, asked, since = {r["id"] for r in rows(h)}, settings(h), {}, time.time() - days * 86400
    for path in sorted(Path(root).expanduser().rglob("*.jsonl")):
        if path.stat().st_mtime < since:
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"tool_use"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                    at = int(datetime.fromisoformat(entry["timestamp"]).timestamp())
                    uses = [b for b in entry["message"]["content"] if isinstance(b, dict) and b.get("type") == "tool_use"]
                except (ValueError, KeyError, TypeError):
                    continue
                for b in uses if at >= since else []:
                    if b.get("name") == "Bash" and isinstance(b.get("input"), dict):
                        see(h, b["input"].get("command"), b.get("id"), entry.get("sessionId"), at, known, conf, asked)


def say(h):
    seen, judged = {}, {}
    for r in rows(h):
        if "judged" in r:
            judged[r["id"]] = r
        else:
            seen.setdefault(r["id"], r)
    if not seen:
        return "nothing was seen yet"
    count = {}
    for r in seen.values():
        count[r["verdict"]] = count.get(r["verdict"], 0) + 1
    first, last = min(r["at"] for r in seen.values()), max(r["at"] for r in seen.values())
    stops = [r for r in seen.values() if r["verdict"] == "WOULD_STOP"]
    wrong = sum(judged.get(r["id"], {}).get("judged") == "wrong" for r in stops)
    open_ = sum(r["id"] not in judged for r in stops)
    day = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))  # noqa: E731
    out = [f"{len(seen)} installs from {day(first)} to {day(last)}: " + ", ".join(f"{v} {k}" for k, v in sorted(count.items())),
           f"{len(stops)} would have been stopped: {wrong} of them wrongly, {open_} not judged yet. Nothing was stopped."]
    for r in sorted(stops, key=lambda r: r["at"]):
        j = judged.get(r["id"])
        out.append(f"  {r['id']} {day(r['at'])} {r['kind']}:{r['name']} {r['version'] or '(no version)'}: {r['why']}" +
                   (f" -- judged {j['judged']}: {j['why']}" if j else ""))
    return "\n".join(out)


def main(argv):
    h = home()
    if not argv:
        try:
            on_event(h, json.load(sys.stdin))
        except Exception as e:                                  # an observer is never in the way
            log(h, f"guard: {type(e).__name__}: {e}")
        return 0
    if argv[0] == "say" and len(argv) == 1:
        print(say(h))
        return 0
    if argv[0] == "judge" and len(argv) == 4 and argv[2] in ("right", "wrong") and argv[3].strip():
        if argv[1] not in {r["id"] for r in rows(h) if r.get("verdict") == "WOULD_STOP"}:
            print(f"no stop {argv[1]}", file=sys.stderr)
            return 2
        put(h, {"id": argv[1], "judged": argv[2], "why": argv[3], "at": int(time.time())})
        return 0
    if argv[0] == "scan":
        rest, days = argv[1:], 14
        if rest[:1] == ["--days"] and len(rest) > 1 and re.fullmatch(r"[1-9][0-9]{0,3}", rest[1]):
            rest, days = rest[2:], int(rest[1])
        if len(rest) <= 1 and not any(x.startswith("-") or not x for x in rest):
            scan(h, rest[0] if rest else "~/.claude/projects", days)
            print(say(h))
            return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
