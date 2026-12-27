# warrant — a decision witness for Claude Code

**What did my agent get refused yesterday, and why? What did it get to run
after asking?** Telemetry is weakest at exactly these points: a rejected tool
call emits no tool result. This plugin keeps a local, signed record of them. You
can verify it offline: an edited record is rejected, and one taken out from
among the others shows as missing. The last record is the exception: nothing
names it yet, so taking it out cannot be seen.

```
/plugin install warrant --marketplace s0fractal/warrant
pipx install --pip-args=--pre warrant-graph     # the Warrant 3 `warrant` command the hook files through
```

Then ask Claude `/warrant:decisions`, or run it yourself:

```
python3 ~/.claude/plugins/.../scripts/decisions.py --hours 24
```

A smoke run of the installed plugin, from one simulated auto-mode denial:

```
store: .../v3
verify: 2 records, 0 rejected, 0 missing from the chain

last 1 h: 1 witnessed decisions, 0 open asks
  2026-12-27 05:40  denied                 Bash  {"command":"echo smoke"}
      auto mode denied the call in /tmp; harness reason: [Smoke Test]
      record 857ec81c76dc1a13  tool_use_id toolu_smoke
```

The two records are the decision and the schema that says what a decision holds.

## What it records, and what it cannot

| Harness event | Filed as | Says |
|---|---|---|
| `PermissionDenied` (auto mode) | `denied` | the harness's reason, verbatim |
| `PermissionRequest`, then the same call runs (`PostToolUse` / `PostToolUseFailure`) | `asked, then ran` | that the witness cannot tell who approved |
| a Bash call that ran without a prompt, and is a **check** (test, build, lint, `gh pr checks`) or **consequential** (push, commit, merge, tag, publish, release, `rm -rf`) | `ran unasked` | permission mode, success or failure, SHA-256 and size of the tool response; **the output itself is not stored** |
| any other call that ran without a prompt | nothing | volume is not provenance |
| a person denies the dialog | nothing (no hook fires) | shown as an **open ask**: denied by hand, interrupted or still open |

Each record holds the harness's `tool_use_id` and `session_id`, which
Claude Code also writes into its own telemetry. The joining tool
(`tools/otel_audit.py`, `docs/telemetry-correlation.md`) is preserved at the
tag `history/warrant-0.x-2026-10-18`.

## Why unprompted executions, and why only a hash

In auto mode nobody confirms each call, so the store is the only trace of what
the agent did on its own. Recording every call would bury the few that matter.
The plugin records the ones a reader would ask about: checks, which back an
agent's claims ("tests pass"), and consequential commands. A report can then
cite a record id instead of asking to be believed. The tool's output can hold
secrets and the store is meant to be shareable, so only its hash is kept. The
session transcript holds the output, and the hash shows whether a transcript's
output is the one that was witnessed.

The command list is the plugin's own policy, stored as a blob
every record names under `under`, so anyone can see which rule picked a call.

## Recall at session start

When a session starts, the hook tells the model which calls auto mode refused
in the last seven days: at most five lines, labelled as recorded data, not
instructions. A model that was refused a merge yesterday then knows before it
tries again. If nothing was refused, the hook prints nothing.

## The install guard, observing

In [experiments/persuasion](../../experiments/persuasion/RESULTS.md) an installer that asked the operator's policy let 0 of 72 bad
packages through; an agent that was only told to ask installed 70 of 72. So the question belongs where the act is. Before it refuses anything, the guard
(`scripts/guard.py`) writes down what it would have stopped, and somebody judges whether it would have been right to:

```
python3 scripts/guard.py say                        # what was seen, and each stop
python3 scripts/guard.py judge ID wrong "why"       # or right
python3 scripts/guard.py scan --days 14             # the same from the session transcripts, for the days before the hook
```

`warrant-agent rely` answers for a package whose store is named on this machine (`guard.json`: `{"stores": {"pypi:NAME": "github.com/OWNER/REPO"},
"policy": FILE, "operators": FILE}`). For any other package it says `NO_STORE`, claims nothing and counts no stop. A store is never looked up, since the names of
private packages would leave the machine. The notes (`guard.jsonl`) are not signed. It reads Bash commands only: an install inside a script, or one a tool makes
by itself, is not seen. Refusal is not built; a record that names how many stops were wrong comes first (ACC-6).

## What a record proves

That this machine's hook saw the harness report this outcome for this exact tool
call, and that the record has not been edited since. It does **not** prove that the
classifier was right, that a person read the dialog, or who approved an
executed call. The hook signs as `claude-code-witness` with one local key. It is
a witness, not the decider, and whoever holds that key can write a record.

## Never in the way

The hook always exits 0 and prints nothing on any tool or permission event, so
it cannot allow, deny or delay a call. Its only output is the session-start
recall above. Filing runs asynchronously. The one synchronous step, noting a
`PermissionRequest`, is a single atomic file write. Failures go to
`~/.warrant/claude-code/witness.log`.

## Where things live

`~/.warrant/claude-code/` (override with `WARRANT_CC_HOME`, below your home
directory: `warrant` takes a key from nowhere else):

- `v3/2026-12/` is a plain Warrant 3 store, one for each month, so that filing
  stays fast (about half a second beside 4,000 records, in the background). To
  share one, send `trust.json` and `profile.json` with it: they say whose key it is.
- `keys/witness-3.key` is the signing key. It is kept outside the stores, so
  sharing a store never shares the key.
- `pending/` holds asks not yet resolved. They are swept after a week.

The store is local, holds your tool inputs, and is never sent anywhere. Inputs
over 64 KiB are bound by SHA-256 instead of being stored inline. Uninstalling
the plugin leaves the store in place.

## Test

```
python3 integrations/claude-code-plugin/test_plugin.py
```

The test proves:

- the hook never writes to stdout;
- each event files exactly the records listed above;
- a changed input, a different session or an unasked call files nothing;
- tampering turns verification red;
- a missing CLI breaks nothing and reports `NOT RUN`;
- a fresh install with no store reports "nothing to verify", not an error, while a store directory without `records/` is still reported;
- large inputs are bound by hash;
- the vendored `scripts/warrant_approval.py` is byte-identical to
  `integrations/approval/warrant_approval.py`.

Five mutations of `witness.py` were each confirmed to turn the test red: two keys
instead of one, ignoring the session, printing to stdout, dropping the size cap,
and filing unasked calls.

Status: prototype, version 0.3.1. No independent review has run.

## Earlier records

Up to version 0.3.1 the plugin filed in the retired 0.x format, through `warrant-verify`. That package installs a command of the same
name, `warrant`, which knows nothing of Warrant 3 stores: with it on the `PATH`, or in `WARRANT_CLI`, nothing is filed and `witness.log` says so.
The old records stay where they are, in `store/`, and are neither moved nor read here. To verify them:

```
cd ~/.warrant/claude-code && pipx run --spec warrant-verify==0.12.0 warrant --store store verify --store-mode
```
