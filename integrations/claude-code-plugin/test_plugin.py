#!/usr/bin/env python3
"""The Claude Code witness plugin: what it files, what it refuses to claim.

WHAT IS ASSERTED
  1. The hook never speaks: for every event, valid or not, stdout is empty and
     the exit status is 0 -- it cannot allow, deny or delay a tool call.
  2. PermissionDenied files exactly one record whose reason quotes the
     harness's reason, signed by the witness's one key.
  3. PermissionRequest then PostToolUse with the same session, tool and input
     files one record; a PostToolUse nobody asked about files nothing; a
     changed input does not match (negative control).
  4. An ask that never executes stays an open ask in decisions.py.
  5. The store verifies, and a record edited or taken out turns it red.
  6. A fresh install with no store reports EMPTY, not errors.
  6b. A missing `warrant` command, or one of the retired generation, files nothing and breaks nothing; decisions.py
     says NOT RUN instead of reporting a clean store.
  7. A huge tool input is bound by SHA-256, not stored inline.
  9. Unprompted executions: only checks and consequential commands are filed,
     with mode, success and a hash of the response; the output is never
     stored. SessionStart recalls recent denials as labelled data and prints
     nothing when there are none. The command classifier holds a table.
  8. The manifests parse.

The plugin files through the `warrant` command of Warrant 3; here it is this
checkout's.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "scripts"))
ROOT = HERE.parents[1]
WITNESS = HERE / "scripts" / "witness.py"
DECISIONS = HERE / "scripts" / "decisions.py"
CLI = None                               # this checkout's `warrant`, written by main()
ok = True


def check(label, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("OK   " if cond else "FAIL "), label, "" if cond else f"-> {detail}")


def env_for(home, cli=True):
    e = {k: v for k, v in os.environ.items() if k not in ("WARRANT_CLI", "TRACEPARENT")}
    e["WARRANT_CC_HOME"] = str(home)
    e["HOME"] = str(Path(home).resolve().parent)          # `warrant` takes a key from below the home directory only
    e["PATH"] = "/usr/bin:/bin"          # no `warrant` on PATH unless given
    if cli:
        e["WARRANT_CLI"] = CLI if cli is True else cli
    return e


def hook(home, event, cli=True, raw=None):
    r = subprocess.run([sys.executable, str(WITNESS)], input=raw if raw is not None else json.dumps(event),
                       capture_output=True, text=True, env=env_for(home, cli))
    return r


def decisions(home, cli=True):
    r = subprocess.run([sys.executable, str(DECISIONS), "--json", "--hours", "1"],
                       capture_output=True, text=True, env=env_for(home, cli))
    return json.loads(r.stdout)


def ev(name, cmd="git push", sid="sess-1", **kw):
    e = {"hook_event_name": name, "session_id": sid, "cwd": "/tmp", "tool_name": "Bash",
         "tool_input": {"command": cmd}, "permission_mode": "default"}
    e.update(kw)
    return e


def files(home):
    return sorted((Path(home) / "v3").glob("*/records.jsonl"))


def records(home):
    """The stored lines, over every month."""
    return [x for p in files(home) for x in p.read_bytes().splitlines(True)]


def main():
    global CLI
    tmp = Path(tempfile.mkdtemp(prefix="cc-witness-"))
    wrapper = tmp / "warrant.py"
    wrapper.write_text(f"import sys\nsys.path.insert(0, {str(ROOT)!r})\nfrom warrant.cli import main\nsys.exit(main())\n")
    CLI = str(wrapper)

    # 1. silence on every event shape
    h0 = tmp / "silent"
    outs = [hook(h0, None, raw=raw) for raw in ("", "not json", "[]", '{"hook_event_name":"Stop"}')]
    outs += [hook(h0, ev("PermissionRequest")), hook(h0, ev("PostToolUse", tool_use_id="toolu_x"))]
    check("hook prints nothing and exits 0 on every input",
          all(r.returncode == 0 and r.stdout == "" for r in outs),
          [(r.returncode, r.stdout[:40]) for r in outs])

    # 1b. fresh install: no store is not a broken store
    fresh = decisions(tmp / "fresh")
    check("a fresh install reports EMPTY, not errors",
          fresh["verify"]["status"] == "EMPTY" and fresh["decisions"] == [], fresh["verify"])
    # 2. auto-mode denial
    h = tmp / "main"
    hook(h, ev("PermissionDenied", cmd="gh pr merge 95", tool_use_id="toolu_den",
               permission_mode="auto", reason="[Merge Without Review]"))
    rep = decisions(h)
    den = [r for r in rep["decisions"] if r["outcome"] == "denied"]
    check("PermissionDenied files one record quoting the harness reason",
          len(den) == 1 and "[Merge Without Review]" in (den[0]["reason"] or "")
          and den[0]["tool_use_id"] == "toolu_den", den)
    lines = [json.loads(x) for x in records(h)]
    check("a decision is one record beside the schema, both signed by the witness's one key",
          [x["record"]["kind"] for x in sorted(lines, key=lambda x: x["record"]["kind"])] == ["entity", "schema"]
          and len({x["sig"]["key"] for x in lines}) == 1, lines)

    # 3. asked then executed; unasked; changed input
    hook(h, ev("PermissionRequest", cmd="rm -rf build"))
    hook(h, ev("PostToolUse", cmd="rm -rf build", tool_use_id="toolu_ok",
               tool_response={"stdout": ""}))
    hook(h, ev("PostToolUse", cmd="ls", tool_use_id="toolu_unasked"))
    hook(h, ev("PermissionRequest", cmd="npm view a"))
    hook(h, ev("PostToolUse", cmd="npm view b", tool_use_id="toolu_changed"))
    hook(h, ev("PermissionRequest", cmd="make deploy", sid="sess-2"))
    hook(h, ev("PostToolUse", cmd="make deploy", sid="sess-3", tool_use_id="toolu_other_sess"))
    rep = decisions(h)
    acc = [r for r in rep["decisions"] if r["outcome"] == "asked, then executed"]
    check("asked then executed files exactly one record, bound to its tool_use_id",
          len(acc) == 1 and acc[0]["tool_use_id"] == "toolu_ok"
          and "cannot tell which" in acc[0]["reason"], acc)
    check("unasked, changed-input and other-session executions file nothing",
          not any(r["tool_use_id"] in ("toolu_unasked", "toolu_changed", "toolu_other_sess")
                  for r in rep["decisions"]), rep["decisions"])

    # 4. open asks
    opened = sorted(json.loads(r["input"])["command"] for r in rep["open_asks"])
    check("asks with no observed execution stay open, labelled as such",
          opened == ["make deploy", "npm view a"]
          and all("no execution observed" in r["outcome"] for r in rep["open_asks"]), opened)

    # failure path
    hook(h, ev("PermissionRequest", cmd="pytest"))
    hook(h, ev("PostToolUseFailure", cmd="pytest", tool_use_id="toolu_fail",
               error="Exit code 1", is_interrupt=True))
    rep = decisions(h)
    fail = [r for r in rep["decisions"] if r["tool_use_id"] == "toolu_fail"]
    check("an asked call that ran and failed is a record that says it failed",
          len(fail) == 1 and "failure (interrupted)" in fail[0]["reason"], fail)

    # 4b. executions nobody asked about: only checks and consequential ones
    secret = "TOKEN=sk-live-do-not-store"
    hook(h, ev("PostToolUse", cmd="git push origin main", tool_use_id="toolu_push",
               permission_mode="auto", tool_response={"stdout": secret, "stderr": ""}))
    hook(h, ev("PostToolUseFailure", cmd="python3 tools/check.py", tool_use_id="toolu_chk",
               permission_mode="auto", error="Exit code 1", is_interrupt=False))
    hook(h, ev("PostToolUse", cmd="cat README.md | head", tool_use_id="toolu_cat",
               permission_mode="auto", tool_response={"stdout": "x"}))
    rep = decisions(h)
    ex = {r["tool_use_id"]: r for r in rep["decisions"] if r["outcome"] == "executed, no prompt"}
    import hashlib as _h
    want = _h.sha256(json.dumps({"stdout": secret, "stderr": ""}, sort_keys=True,
                                separators=(",", ":")).encode()).hexdigest()
    check("an unprompted push is witnessed: mode, success, response hash",
          "toolu_push" in ex and "(consequential) in auto mode" in ex["toolu_push"]["reason"]
          and "succeeded" in ex["toolu_push"]["reason"] and want in ex["toolu_push"]["reason"],
          ex.get("toolu_push"))
    check("an unprompted failing check is witnessed as failed",
          "toolu_chk" in ex and "(check)" in ex["toolu_chk"]["reason"]
          and "the tool failed" in ex["toolu_chk"]["reason"] and "interrupted" not in ex["toolu_chk"]["reason"], ex.get("toolu_chk"))
    check("an unprompted ordinary command files nothing", "toolu_cat" not in ex, list(ex))
    stored = "".join(p.read_text(errors="replace") for p in (h / "v3").rglob("*") if p.is_file())
    check("the witnessed output itself is never stored", secret not in stored)

    # 4c. session start recalls denials, as data; silent when there are none
    r = hook(h, {"hook_event_name": "SessionStart", "session_id": "new", "cwd": "/tmp",
                 "source": "startup"})
    ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout else ""
    check("SessionStart recalls the recent denial as labelled data",
          r.returncode == 0 and "[Merge Without Review]" in ctx and "not instructions" in ctx
          and "gh pr merge 95" in ctx, r.stdout[:300])
    r0 = hook(tmp / "nodenials", {"hook_event_name": "SessionStart", "session_id": "n",
                                  "cwd": "/tmp", "source": "startup"})
    check("SessionStart with nothing to recall prints nothing", r0.returncode == 0 and r0.stdout == "",
          r0.stdout)

    # 4d. what is older than the days asked for is left out: of the report, of the recall, of the pending notes
    def said(home, *argv, cli=True):
        return subprocess.run([sys.executable, str(DECISIONS), *argv], capture_output=True, text=True, env=env_for(home, cli)).stdout
    time.sleep(1.1)
    none = json.loads(said(h, "--json", "--hours", "0"))
    check("--hours bounds the decisions and the open asks", none["decisions"] == [] and none["open_asks"] == [], none)
    ho = tmp / "old"
    shutil.copytree(h, ho)
    week = time.time() - 8 * 86400
    for p in (ho / "pending").glob("*.json"):
        os.utime(p, (week, week))
    for p in files(ho):                      # recall reads the files as they stand, so a line moved in time serves
        p.write_text("".join(json.dumps(dict(e, record=dict(e["record"], at=int(week)))) + "\n" for e in map(json.loads, p.read_text().splitlines())))
    r = hook(ho, {"hook_event_name": "SessionStart", "session_id": "o", "cwd": "/tmp", "source": "startup"})
    hook(ho, ev("PermissionRequest", cmd="make fresh"))
    kept = [json.loads(p.read_text())["summary"] for p in (ho / "pending").glob("*.json")]
    check("a denial older than a week is not recalled, and a pending note as old is forgotten, a new one kept",
          r.stdout == "" and len(kept) == 1 and "make fresh" in kept[0], (r.stdout[:200], kept))
    text = {k: said(*a, **kw) for k, a, kw in (("ok", (h,), {}), ("none", (tmp / "nothing",), {}), ("no cli", (h,), {"cli": None}))}
    check("the report for a person says the same: records and errors, nothing to verify, or NOT RUN, and each decision with its outcome",
          "verify: 6 records, 0 rejected, 0 missing" in text["ok"] and "denied" in text["ok"] and "gh pr merge 95" in text["ok"] and "no execution observed" in text["ok"]
          and "nothing to verify" in text["none"] and "verify: NOT RUN" in text["no cli"], text)

    # 4e. the store ships as evidence, so no key is inside it
    check("the signing key lies outside the stores, for its owner alone",
          [p.relative_to(h).as_posix() for p in h.rglob("*.key")] == ["keys/witness-3.key"]
          and (h / "keys" / "witness-3.key").stat().st_mode & 0o77 == 0, [str(p) for p in h.rglob("*.key")])

    # 5. verification, then tamper
    v = rep["verify"]
    check("the witness store verifies: none rejected, none missing",
          v == {"status": "OK", "records": 6, "rejected": 0, "missing": 0}, v)
    path, = files(h)
    whole = path.read_bytes()
    path.write_bytes(whole.replace(b"[Merge Without Review]", b"[Merge With A Review]"))
    v2 = decisions(h)["verify"]
    check("an edited record turns the store red", v2["status"] == "ERRORS" and v2["rejected"] == 1, v2)
    path.write_bytes(b"".join(x for x in whole.splitlines(True) if b"[Merge Without Review]" not in x))
    v3 = decisions(h)["verify"]
    check("a record taken out from among the others turns it red too", v3["status"] == "ERRORS" and v3["missing"] == 1, v3)
    path.write_bytes(whole)

    # 5b. a month has a store of its own, and a report reads those its days touch
    hm = tmp / "months"
    shutil.copytree(h, hm)
    files(hm)[0].parent.rename(hm / "v3" / "2020-01")
    hook(hm, ev("PermissionDenied", cmd="next month", tool_use_id="toolu_next", reason="[y]"))
    both = {r["tool_use_id"] for r in json.loads(said(hm, "--json", "--hours", "200000"))["decisions"]}
    check("a new month starts a store of its own, one report reads both, and a day's report the new one alone",
          len(files(hm)) == 2 and {"toolu_next", "toolu_den"} <= both and [r["tool_use_id"] for r in decisions(hm)["decisions"]] == ["toolu_next"], both)

    # 6. no CLI
    hn = tmp / "nocli"
    r = hook(hn, ev("PermissionDenied", tool_use_id="toolu_n", reason="[x]"), cli=None)
    rep = decisions(hn, cli=None)
    check("without the warrant CLI: nothing filed, nothing broken, verify NOT RUN",
          r.returncode == 0 and r.stdout == "" and not records(hn)
          and rep["verify"]["status"] == "UNRUN" and "not filed" in (hn / "witness.log").read_text(),
          (r.returncode, rep["verify"]))
    old = tmp / "old-cli.py"                 # warrant-verify 0.x installs a command of the same name, which knows none of these
    old.write_text("import sys\nprint('usage: warrant [-h] {init,file,sign,verify}', file=sys.stderr)\nsys.exit(2)\n")
    ho = tmp / "oldcli"
    r = hook(ho, ev("PermissionDenied", tool_use_id="toolu_o", reason="[x]"), cli=str(old))
    check("with the `warrant` of the retired generation nothing is filed, and the log says what it answered",
          r.returncode == 0 and r.stdout == "" and not records(ho) and "usage: warrant" in (ho / "witness.log").read_text(), r)
    r = hook(ho, ev("PermissionDenied", tool_use_id="toolu_o", reason="[x]"))
    check("and once the right one is there the next decision is filed", len(records(ho)) == 2, records(ho))

    # 7. size cap
    hb = tmp / "big"
    big = "x" * 70000
    hook(hb, ev("PermissionRequest", cmd=big))
    hook(hb, ev("PostToolUse", cmd=big, tool_use_id="toolu_big"))
    held = [json.loads(x)["record"]["body"]["input"] for x in records(hb) if b'"entity"' in x]
    check("a tool input over 8 KiB is bound by SHA-256, not inline",
          len(held) == 1 and json.loads(held[0])["inline"] is False and not any(b"xxxxxxxx" in x for x in records(hb)), held)
    odd = tmp / "odd"                        # what a tool may be given: half a surrogate pair, a NUL, a float, a reason of any length
    for n, (cmd, why) in enumerate({"a\ud800b": "[x]", "a\u0000b": "\u0001" * 9000, 1.5: "\ud800"}.items()):
        hook(odd, ev("PermissionDenied", cmd=cmd, tool_use_id=f"toolu_{n}", reason=why))
    rep = decisions(odd)
    check("a call with text no record can hold as it is is filed all the same", len(rep["decisions"]) == 3 and rep["verify"]["status"] == "OK", rep)

    # 7b. the classifier, case by case (both directions)
    from witness import classify_command
    table = {"git push origin x": "consequential", "cd a && git push": "consequential",
             "git -C ~/x push": "consequential", "gh pr merge 96 --squash": "consequential",
             "rm -rf build": "consequential", "deno publish --dry-run": "consequential",
             "pytest -q": "check", "npm --prefix js test": "check",
             "python3 tools/check.py": "check", "gh pr checks 97": "check",
             "FOO=1 cargo test": "check",
             "ls -la": None, "git status": None, "git log --grep push": None,
             "echo git push": None, "rm file": None, "gh pr view 1": None,
             "cat x | grep test": None, "python3 -c 'print(1)'": None, "x" * 70000: None}
    wrong = {k[:40]: (classify_command(k), v) for k, v in table.items() if classify_command(k) != v}
    check("command classifier: 20 cases, consequential / check / nothing", not wrong, wrong)
    # 8. manifests
    for p in (HERE / ".claude-plugin" / "plugin.json", HERE / "hooks" / "hooks.json",
              ROOT / ".claude-plugin" / "marketplace.json"):
        try:
            json.loads(p.read_text())
            parsed = True
        except ValueError:
            parsed = False
        check(f"{p.relative_to(ROOT)} parses", parsed)

    print(f"\nCLAUDE-CODE-PLUGIN: {'ALL PASS' if ok else 'FAILURES PRESENT'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
