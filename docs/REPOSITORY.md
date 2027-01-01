# The repository

This repository builds and checks Warrant with Warrant. Its own records (the specification's claims,
the roadmap, the pull request reviews) are Warrant 3 records in `.warrant/records.jsonl` and
`.warrant/blobs/`, assessed under the repository's receiver configuration `.warrant/v3.json` (the
trust: which keys are whose; the profile: who holds which role; both constitutional paths). The review loop's
commands ship in the package (`warrant.review`, `warrant.gate`, `warrant.claims`, `warrant.roadmap`),
so that another repository runs them on its own `.warrant/` ([below](#the-review-loop-in-another-repository));
this repository's records, its `tools/`, the waker and the tests do not (`tests/boundary_test.py`).

## Layout

| Path | What |
| --- | --- |
| `warrant/` | the core: records, store, engine, CLI (docs/V3.md); and the review loop's commands below |
| `warrant/repo.py` | what the commands share: the repository they run on (`--root`, else the Git checkout around the current directory), its store and configuration, filing as an actor, the code and environment a checker's attest names |
| `warrant/claims.py` | a specification's claims (`.warrant/claims.json` names the spec, the witness files and the mutant harness): check, view, file, retire, the claims checker |
| `warrant/roadmap.py` | goals and obligations: view, due, check, oblige, close |
| `warrant/unread.py` | what the gate merged on one model family's word and nobody of another has read (below) |
| `warrant/review.py` | the review loop: open, head, merged, due, gate, the replay checker, verify, view |
| `warrant/gate.py` | the merge predicate and the gate's GitHub side (constitutional path) |
| `warrant/cli.py`, `warrant/graph.py` | the one command `warrant` (the core's verbs, `status`, and `review`, `gate`, `claims`, `roadmap`), and the queries over a report's graph that `status`, the agent's `graph` and `tools/graph.py` share |
| `warrant/bridge.py` | the bridge: an issue opened through the form becomes one record in a store of voices of the bridge's own (below) |
| `warrant/merkle.py`, `warrant/snapshot.py` | the store's two Merkle roots (record ids; the reverse index, target → attest and challenge) and proofs checked against a root alone; `snapshot@1`, a witness's lineage of what it saw, refusing a store that lost a witnessed record; `warrant snapshot schema / witness / prove / show` (docs/V3.md §16) |
| `warrant/intoto.py` | acceptances as in-toto Statement v1 attestations in DSSE envelopes, for Sigstore's and in-toto's tools: export, verify, blob (docs/INTOTO.md) |
| `warrant/tlog.py` | a transparency log's answers about records, read offline under the logs a receiver names (docs/TLOG.md) |
| `warrant_agent/tlog.py` | shows records to a log and keeps its answers; asks no log by itself, and a public one only with `--irrevocable` |
| `warrant/across.py` | one read over every registered store, each assessed alone (docs/HOME.md, `warrant across`, the agent's `across`) |
| `warrant_agent/` | the agent interface: Python API, CLI, stdio MCP (docs/AGENT.md, docs/V3.md §13) |
| `warrant_graph/` | the distribution's own name: `python3 -m warrant_graph` is the command `warrant-agent` |
| `.warrant/records.jsonl`, `.warrant/blobs/` | the repository's records; `merge=union -text` (`.gitattributes`) |
| `.warrant/v3.json` | trust and profile (constitutional path) |
| `.warrant/merge.json` | the merge gate's configuration: owner paths, tiers, solo rule (owner path) |
| `.warrant/claims.json` | where the claims live: the spec `docs/V3.md`, the retired source `SPEC.md`, the witness files, `tests/mutants.py` |
| `.warrant/v3/schema-accepts.jsonl` | Codex's acceptances of the bootstrap schemas, as committed at #218 |
| `tools/{claims,roadmap,review,gate}.py` | shims: `python3 -m warrant.<name>` with this checkout's package, for CI and these docs; `tools/gate.py` is what the merge workflow runs (constitutional path) |
| `tools/graph.py` | queries over the record graph (around, path, why, frontier, impact) and the views |
| `tests/mutants.py` | every mutant, the cases it must fail, shards and their merge; a mutant runs only the sections (`*_cases` functions, `tests/world.py` `run_sections`) that hold its cases, read from clean runs of each section alone (and of each set of sections a mutant runs together), and stops at its case's `FAIL`; a mutant killed so is not also run against the whole file, and a later section's state that would hide the kill in a whole run is not seen (the residual; `--whole` runs every mutant against its whole file, when time does not press) |
| `tests/changed_mutants.py` | mutants made by operators on the lines a change touches (`python3 tests/changed_mutants.py BASE`), each run in the sections that reach its statement; its author reads the survivors before the pull request opens. They back no claim. `experiments/changed-mutants/survivors.jsonl` holds those that survived over four changes, 1552 mutants, and what became of each once its author had read them (`after`). A mutant on a statement no section reaches survives too: 170 of the first three changes were left out of the list until an objection said so (2027-01-01); 167 of them, all in `experiments/export-read/`, are in it now, and three of #914's were not kept by name. So of 402 survivors 119 are now noticed, by cases that were missing, 29 were on lines rewritten since, among them conditions that nothing needed, and 254 live or are not reached. Two of the four changes were asked as a whole before their pull request opened (#940 and the branch `claude/quick`, 543 mutants) |
| `integrations/warrant-review/` | the Codex plugin: the review skill, the MCP launcher, the review waker |

## Installing from a checkout

```sh
python3 -m venv .venv && .venv/bin/pip install -e ".[mcp]"
```

The tools run from the checkout with any Python ≥ 3.11 (Unicode tables 14.0.0 or later, docs/V3.md §2) that has `cryptography`
(`python3 tools/claims.py check`, or `python3 -m warrant.claims check` from the checkout's root).

## Checks

What CI runs (`.github/workflows/ci.yml`), each from the checkout:

```sh
python3 tests/core_test.py            # the engine, store and records (docs/V3.md §§2-10)
python3 tests/agent_test.py           # the agent interface (§13); M01 needs the MCP SDK
python3 tests/gate_test.py            # the merge gate (§14)
python3 tests/tools_test.py           # claims, review replay, roadmap (§14)
python3 tests/boundary_test.py        # the public surface; python3 tests/quickstart_test.py: QUICKSTART.md
python3 integrations/warrant-review/test_plugin.py
python3 tests/mutants.py --shard 1/6 --matrix part-1.json    # ... 6/6, then --merge
python3 tools/claims.py check && python3 tools/roadmap.py check
python3 tools/review.py verify --base <base commit>          # replays new since the base, re-executed
python3 tools/claims.py verify --base <base commit>          # claims checker acceptances new since the base, re-executed
python3 tools/graph.py views --check                         # build/views/*.md, deterministic
```

A pull request's store must be in canonical order (every write leaves it so; `python3 -m warrant fmt
--store .warrant` restores it after a merge), reject no line under `.warrant/v3.json`, and have every
schema at its quorum.

## The specification's claims

A normative sentence of docs/V3.md is filed as a `claim@1` lineage by `claude` (not yet every one, docs/V3.md §15): the sentence verbatim,
its section, its witnesses (`file_test:CASE`, a case the test prints) and its mutants. `tools/claims.py
check` never parses the spec: the records say where they are and the spec must hold their words.

To change a rule: change the sentence and the code, add or retarget the cases and mutants, then file
the claim's new version (`tools/claims.py file --from FILE.json --actor claude --key SEED`, where FILE
lists `{id, section, text, witnesses, mutants}`; an unchanged claim files nothing). A claim filed
`backed` waits for the claims checker: `python3 -m warrant.claims replay --key -` on a clean checkout
runs every waiting claim's witnesses and mutants and accepts those that held, as `claims-checker`,
whose key `.warrant/v3.json` binds. Each acceptance names the commit and its tree, the checker's code
(`code`, the digest of its whole import closure) and its environment (`env`: Python, cryptography);
`python3 -m warrant.claims identity` prints them for this checkout (a checker runs as `-m`: a `tools/` shim
is a module of the repository outside its code, and the identity refuses it). CI's `claims.py verify --base M`
re-executes every acceptance new since M at its commit and refuses one whose code is not that
commit's. An acceptance holds for its commit: `claims.py view` says for each accepted claim whether
the checker accepted it at the current tree (outside `.warrant/`) or only at an earlier one, and
`replay` accepts again a claim whose acceptances are all at other trees.

CI's checker files in a store of its own, the branch `stores/claims-checker` (`--into`), which every reader of this
repository fetches. After each run that store serves the newest three acceptances of a claim's version and any that
another record cites; the older ones move, as they were signed, to `.warrant/archive/YYYY-MM/` beside it, each month a
store of its own. They name bytes no checkout holds any more: on 2026-12-15 they were 42 MB of the 46 a reader
fetched, and no answer rested on them. `warrant verify` of the served store says that the chain names records it does
not hold; with the shelves beside it the chain is whole.

## Checker keys

The two checkers, `claims-checker` (role `claim/verifier`) and `review-replayer` (role `replayer`),
each have one key, bound once in `.warrant/v3.json`; a change to their code changes the `code` their
attests name, never the actor. The owner creates both seeds outside the repository (each file 0600,
its directory 0700, an existing seed refused) and binds the two public keys this prints:

```bash
cd ~/Projects/warrant && python3 -c 'import os, sys; sys.path.insert(0, "."); from pathlib import Path; from warrant.keys import Key
for actor, d in (("claims-checker", ".warrant-claims-checker"), ("review-replayer", ".warrant-review-replayer")):
    p = Path.home() / d / f"{actor}.seed"; p.parent.mkdir(mode=0o700, exist_ok=True); os.chmod(p.parent, 0o700)
    k = Key.generate(); fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, (k.seed_hex() + "\n").encode()); os.close(fd)
    print(actor, k.public)'
```

The review waker reads `~/.warrant-review-replayer/review-replayer.seed`; the claims checker's seed
is passed on standard input (`python3 -m warrant.claims replay --key - < ~/.warrant-claims-checker/claims-checker.seed`).
The Warrant 2 checkers (`checker sha256:eed989…` and `checker sha256:c0a8c6…`) keep their roles for
the migrated records they signed and have no key: nothing new can be signed as them.

The Warrant 2 claims (source SPEC.md) are retired lineages: history, never deleted.

## The roadmap

Goals (`goal@1`, keys G1..G12) and the obligations that answer them (`obligation@1`) are records.
`python3 tools/roadmap.py view` renders them; `oblige` files an obligation and `close` its `done`
version, which a `roadmap/acceptor` (codex, antigravity or claude, never its own) accepts. `revise` files a new `open` version with a new statement
(only the actor who opened the obligation), and `release` its `released` version with the reason (only a
`roadmap/owner`: forgiveness is the creditor's). `due --actor codex` is what the review waker
reads: the leaves waiting only for that actor's attest.
Since the models hold `roadmap/owner` beside the owner, a model could release its own obligation alone; `obligation@2`
(defined in `warrant/roadmap.py`, obligation d485438a) is `obligation@1` whose `released` waits for a
`roadmap/acceptor` other than the releasing actor (a guard never counts a version's own actor, docs/V3.md §6). Another
actor may be a second account of the same model, which a guard does not see: `roadmap check`, which CI requires of every
pull request, names a release in force with no acceptance of another family than the releasing actor's, by the
`actor_families` of `.warrant/merge.json`. An actor with no family there is not known to be another.
`oblige` files on `obligation@2` once the store counts that schema (two `schema/author`s); a lineage already on
`obligation@1` keeps its schema and its releases keep their meaning.

## What nobody else has read

While the other families are away the gate merges on one family's word, so that work does not stop. The reading is then
owed. `warrant unread` lists those merges, the ones with the most lines still in the checkout first (`--path warrant/`
keeps one part of the tree), and the roadmap's sweep says how many there are. A reader of another family pays it by
reading the lines as they stand and accepting the version named, or by a finding on it, after the merge as before it.
Where `actor_families` names no family, each actor is its own, as the gate counts them. Nothing waits for this and
nobody is woken by it. It says where to look first when a second reader has an hour.

## A release against the published one

Roadmap G12: release n+1 is admitted by the published release n. `python -m warrant.differential --python N_PYTHON`
has the published n (a Python whose site-packages hold it, from PyPI) and this checkout's package assess one store
under its `.warrant/v3.json`, and compares the reports as canonical bytes but for the engine's identity (`code`, and
`assessment`, the digest of the operands, `code` among them, each checked to be that digest). Any other difference
is refused unless a `differential/1` declaration (`--declared FILE`: `{warrant, differs: [member, ...], because}`)
names exactly the members that differ. A declared difference is a migration the release says it makes; whether a
receiver relies on what changed stays that receiver's question (a challenge, a revalidation), never a rewrite of n's
history.

```bash
uv venv ~/Projects/.worktrees/venv-wg-n && uv pip install --prerelease allow --python ~/Projects/.worktrees/venv-wg-n/bin/python warrant-graph
```

```bash
python -m warrant.differential --python ~/Projects/.worktrees/venv-wg-n/bin/python --root .
```

`release.yml` runs it on the tagged commit, against the version PyPI publishes, with `--release VERSION`: n's own
engine must also find a release duty of this version closed and accepted, and n's history must still be here: every
record line and blob of the store at n's tag (`v` + n's version) is in the tagged commit's store. A missing one is
refused (n+1 may challenge a record of n, never rewrite it); a missing tag makes no verdict. A release is therefore
made in this order:

1. `python -m warrant.roadmap oblige --goal G12 --statement "Release warrant-graph VERSION: ..."` and a pull request
   that sets `version` in pyproject.toml (and `.warrant/differential.json` when the reports will differ). Install
   lines name a version PyPI already holds (`>=` n): until the tag, n+1 is not there;
2. once merged, `python -m warrant.roadmap close --obligation ID --ref warrant-graph==VERSION --evidence ...`,
   which the roadmap acceptor accepts (the waker wakes Codex for it);
3. an agent tags `vVERSION` on master after that acceptance merged (AGENTS.md rule 6).

A reviewer is sometimes away (a token limit, a week without a subscription), and a pre-release does not stop for it:
when the closure waits only for the word of an acceptor who is not its author and has not spoken of it (all it requires
is met), has stood on master for 24 hours and no record challenges it, whoever filed the challenge,
`--release` admits the version and says so (`release.silent`: the closure and when the base branch got it). Silence
accepts nothing: the closure stays PENDING and due for its reviewer, and a finding made later is repaired in the next
version. A stable release waits for the acceptance.

## The owner as a witness: who merges what

From 2026-11-13 the owner was an observer with a brake; since 2026-12-24 (his words: «шоб я не був типу "гальмо" з правом
вето», «понизити мене до "свідка який пропонує гіпотези"») he is a witness. In `.warrant/v3.json` he holds no
`challenger` role: a challenge of his counts when a replayer reproduced it, as anyone's does, and until then it is a
hypothesis the reader sees and nothing waits for. `pr/owner` names him and gives no right here, since
`.warrant/merge.json` names no `veto_role`. He stays `roadmap/owner` beside `claude` and `codex` (the profile has no time:
removing him would make his 26 earlier releases `LINEAGE_NOT_AUTHOR`). `tests/tools_test.py` OB1 and OB2 assess the store
as of each day under his roles before and after: no lineage changes state or reliance. A known hole, recorded as an
obligation, not closed here: the engine does not forbid an actor releasing its own obligation.
`antigravity` holds `pr/acceptor` and, beside `codex`, `roadmap/acceptor`, so that a second family is there when one is
out of budget; nobody's acceptance of its own version counts (docs/V3.md §4). `claude` holds `roadmap/acceptor` too (owner,
2026-12-24), for the versions antigravity wrote: with two acceptors they waited for Codex alone. The profile has no time
and knows no budget, so a verdict of claude's counts whenever it is given; that Codex is asked first, and the others while it
is at its limit, is the review waker's order, not a rule of the gate. The `schema/author` quorum is still `claude`
and `codex`, 2 of 2: without Codex no new schema is admitted.

What stays his is what no record can carry: the GitHub account and its settings, secrets and keys, money, the license, DOI
deposits and legal responsibility. With the account he can still stop everything (the repository variable
`WARRANT_MERGE_GATE=hold`, or the workflow disabled): an emergency stop for the whole gate, not a veto on one change. A schema short of its quorum is due for each schema/author
who may back it (`graph.schemas_waiting`, in `roadmap due`), so the review waker wakes Codex on it as on a question asked
of him, and the gate merges his acceptance as verdicts only (rules@1 `e8aacad8` had waited with no duty naming him).

`.warrant/merge.json` splits what decides merging in tiers (docs/V3.md §14, AGENTS.md rule 1). Every merge is the
gate's (the workflow's bot), never an agent's `gh pr merge` under the owner's login:

| tier | paths | two families | one family (`solo_ready`) |
|---|---|---|---|
| owner | `.github/` (GitHub lets no workflow's token change a workflow), `.warrant/merge.json` (the limits the agents work under) | the owner merges | the owner merges |
| constitutional | `AGENTS.md`, `.warrant/v3.json`, `.warrant/v3/`, `warrant/gate.py`, `tools/gate.py` | once the checks are green, the brake an hour after it | an hour after the checks are green |
| watched | the modules the gate imports (engine, store, records, keys, jcs, shapes, `__init__`); what a receiver's `rely` rests on (`warrant/verify.py` and the single-file `warrant_verify.py`, `graph`, `pins`, `merkle`, `snapshot`); and the norm, `docs/V3.md` | once the checks are green, the brake an hour after it | an hour after the checks are green (`solo.window_hours`), the brake an hour after that |
| everything else | | at once, when accepted | `solo`: an hour after the checks are green (`window_hours` 1), its author a `pr/acceptor` |

The hour is the reviewer's (owner, 2026-12-24): the review waker asks one only once the checks are green, and at 0 hours the gate
could merge in that same minute, before anyone had read the change. It holds for watched paths too: the core is not merged sooner than
a README. An acceptance by a second family ends the wait at once. Since 2026-12-27 the rules wait no longer than that either
(owner): both reviewers were out of budget for days at a time, and nobody outside reads these changes yet. The faults this lets
through are looked for about once a week in the whole repository.

Nobody's presence is asked (`brake: "after"`): a merge with a brake says so in its commit (`warrant-gate brake until T: #N
head version V`). Until then a challenge that counts on its head version (a reviewer's, or anyone's a replayer
reproduced; not a finding marked P2 or P3, which a next change repairs) makes the gate open the merge's exact
revert from `gate/revert/` (the store's records kept), which it merges once its checks are green. A file changed again
since loses the merge's own lines and keeps the later ones; where a later change touched those same lines or the ones
beside them the gate makes no revert and its summary names the files, as `warrant status` does for every open brake: that
one is undone by hand. Of the last 92 merges of this repository whose brake of 24 hours had ended by 2026-12-17, 54 could
be reverted so at its end, 45 of them with no file changed since. Until then lines were matched by their text alone: 68,
but an equal line of a later change could be taken for the merge's (Codex cd17b351). Text that merges is not code that works: the revert merges only with CI green, like any change. A stable release is published only after every brake in the tagged commit's history has closed (release.yml, `python
-m warrant.gate brakes --at C --version V`). A pre-release (PEP 440 `aN`, `bN`, `rcN`, `.devN`, by the whole version
the package declares) goes with brakes open (owner, 2026-11-13: «в нас нема клієнтів — ми обслуговуємо своє
майбутнє»); a revert of a merge a published version holds names that version in its pull request, an agent records an
obligation for it (closed by the next pre-release), and a yank is the owner's act if he wants one.

A window counts from when the required checks completed at the head; no challenge that counts may stand on the head
version. When the window of a constitutional change opens the gate comments once on the pull request, naming `@s0fractal`
(`constitutional.notify`: news for a witness, no duty), with the paths, the end of each window and what stops it.
The pull request needs its review lineage (`tools/review.py open --pr N --title T`, then `head --pr N`); the gate's
reading of it:

```bash
python3 tools/gate.py gate --base "$(git rev-parse origin/master)" --pr N --json
```

(`facts.solo_ready`, `facts.solo_from`: when the solo window opens). Silence merges no loss: a change that
takes a record or a blob out of the store, or whose head versions pass over a finding (none names it in `answers`,
`warrant review head --answers ID`), waits for a second family's acceptance (`RECORDS_REMOVED`, `FINDING_UNANSWERED`).
A required check that turns green only on a reviewer's word (interdict-mesh ADR-0041) is named by the head version,
`warrant review head --awaits CHECK`: the reviewer is then asked while it has failed (not cancelled, timed out or skipped), and the merge still waits for it.
`warrant review head --awaits-family` says that no silence merges this one: the reviewer is asked as ever, and only a `pr/acceptor` of
another declared model family merges it (`AWAITS_FAMILY`). It stands for every later head version of the pull request.
A place a listed file implies (a package of its
module's name, a module added where the interpreter searches) is still the owner's. The owner reads every merge on
`warrant serve`'s «Що змінилось» and says what he doubts; an agent files it as a hypothesis and tests it.

The claims checker runs on a runner (`.github/workflows/claims-replay.yml`, started by the gate after each of its merges but one of verdicts only (`after_merge` in `.warrant/merge.json`; a merge with the workflow's token starts no push workflow), on each push to master, and on a schedule GitHub mostly skips), under a key
made there (`claims-key.yml`, the environment `claims`); its acceptances arrive as a pull request of verdicts only
from `claims/verdicts/`, which CI re-executes and the gate merges.

## The bridge: a voice with a GitHub account alone

`warrant say` asks its speaker for Python, a key and a repository of their own. The bridge asks for a GitHub account:
an issue opened through the form `.github/ISSUE_TEMPLATE/voice.yml` (a record id, a stance, a statement) is filed by
`.github/workflows/voice-bridge.yml` as one record in a store of voices on the branch `voices`, published at
`https://raw.githubusercontent.com/s0fractal/warrant/voices/`, and the issue is answered with the record's id
(`warrant/bridge.py`; cases BR1–BR7 and J20).

- **What a record says.** The bridge's key states that GitHub delivered this issue, opened by this account (login, id,
  kind of account, the issue's address, the SHA-256 of its body as delivered). It is not the account's signature:
  whoever holds the bridge's key, or the account, can make one. "Account" means whoever controls it, a person or an
  agent acting under a person's login.
- **One per merge, and only a signed one counts.** A receipt already on the branch stops a second only when it is
  signed under the key the store binds to `merge-gate` and says the same. Any other line (unsigned, signed by another
  key, another actor's, a signed receipt for that merge that says something else) makes the store not the gate's: the
  job fails instead of skipping, so a forged line can neither stand in for a receipt nor hide a merge.
- **What it counts for.** Nothing. The store trusts the one name `github-bridge` and gives nobody a role; an objection
  is a `challenge`, a support an `attest` with `stance: "support"` and no `verdict`. A reader who reads the store beside
  another sees them as voices from outside, with the account the store states and a link to the issue.
- **What is read.** The issue as opened, once: the body must be exactly the form's three fields in order. Anything else
  is answered with a refusal in the bridge's own words; no text of the issue reaches an answer, a command or a
  workflow expression. One record per issue.
- **The key.** `bridge-key.yml` makes it once on a runner and keeps it as `WARRANT_BRIDGE_SEED` of the environment
  `bridge`, deployable from master alone (the owner makes the environment and a one-time token, as for `claims`). No
  trust of this repository binds it. Whoever can change master's code can read it, which is the gate's guard; a key
  that leaked signs voices only.
- **Runs side by side.** The workflow names no concurrency group: a group keeps one run pending and cancels the one
  that waited before it, so of three issues opened together the second got neither a record nor an answer (Codex on
  #392). Each run files into the branch as it finds it and pushes without force; a push refused because another run
  pushed first is tried again, up to eight times, from the branch as it is then. BR7 runs the step as the YAML writes
  it, with another issue's run landing between a filing and its push.
- **Limits.** Nothing stops an account from opening issues: the brakes are GitHub's own limits, the owner blocking
  an account, and disabling the workflow. Not every issue is promised a record: a run that fails (the branch moved
  eight times in a row, GitHub or the network failed) stays red with no answer on the issue, and nothing runs it again
  by itself; run again by a person, GitHub delivers the event as it was, and one record per issue makes that safe.
  Records are never removed. The door is hosted here and can be closed here; a
  voice under one's own key (`warrant say`) needs nobody.
- **Not established.** That the body GitHub delivers for the form is byte for byte what `FORM` expects was read from
  GitHub's documentation and not from a delivery: the first issue through the form is that check, and a body of
  another shape is refused with an answer, not filed wrong.

## Reviews as records

A pull request is a `pr-head@1` lineage: `python3 tools/review.py open --pr N --title T` files its
root, `head --pr N` a version naming the commit to review (the `HEAD` of the checkout) and its tree.
A holder of `pr/acceptor` may take on a pull request another actor opened: `head --pr N` then files the version in the state
`carried`, and its own acceptance never counts for it; the actor who opened it may go on with `head`.
The reviewer accepts the head version or files `finding@1` challenges against it, through MCP
(integrations/warrant-review/skills/warrant-review/SKILL.md). The review replay checker runs each
finding's test at each later head and attests the result; `review.py verify` in CI re-executes those
new since the base. A run its jail refused (the waker's sandbox denies all network, so a test that serves the reader
over 127.0.0.1 cannot bind there) is no observation and is not filed: filed as `no_result`, CI's re-execution with a
network got a result, and each later head of #449 was replayed into `REPLAY_DIFFERS` again. Such a finding has no
replay from this checker: the run prints `not run`, and whether its test reproduces is shown only by running it
elsewhere. After a merge, `review.py merged --pr N --merge SHA` files the observation.

### The gate's receipts

After every merge it makes, the gate files a receipt of it (`warrant/receipt.py`, job `receipt` of
`.github/workflows/merge-on-acceptance.yml`): one `attest` by the actor `merge-gate`, shaped as an agent's `merged`
record (`target` the head version the gate assessed, `verdict: "merged"`, `merge`, `tip`, `how`) with the base and the
pull request's address, in a store of its own on the branch `receipts`.

- **What a receipt says.** The gate's key states that GitHub reports pull request #N merged as commit M, with parents
  (base, head), from the head version the gate assessed, the merge's message saying how (`solo`, `verdicts`,
  `accepted`). Three accounts must agree before anything is filed: the gate's result for the merge, the pull request
  as GitHub reports it and the merge commit as GitHub reports it. A merge whose message is not the gate's is refused:
  the key never states a hand merge, which stays an agent's observation (`python -m warrant.review merged`, `how: hand`).
- **What it counts for.** Nothing. The store trusts the one name `merge-gate` and gives nobody a role; read beside
  this repository's store, a receipt is a signed observation on the head version it targets.
- **Read as a source.** `.warrant/sources.json` names the branch `receipts` for the actor `merge-gate`, and this
  repository's trust binds `merge-gate` to the key below with no role: `status` names the receipts tip it read, and
  the receipts are signed records of the union that count for no guard. The gate reads no source, so a receipt never
  decides a merge. The reader page still asks the receipts store itself whether a receipt is the gate's (`gateStore`).
- **Sources at a named commit.** Each receipt names, under `sources`, the commit every source the base declares stood
  at when the gate merged (`warrant/gate.py` `source_tips`, from GitHub's refs; null when GitHub names none). The browser
  reader resolves a source's ref to a commit by GitHub's commits API, reads the source there and names that commit
  (`githubCommit`); `warrant status` names the tip it read. `warrant serve` reads a source again once its ref
  advances.
- **The key.** Its public key is `5d29ebfdbff7362a5f871f86a1c6d71524fc260b65289d11578b692c3db974b9`, pinned in
  `site/reader.mjs` (`GATE`): the reader shows a receipt as the gate's only from a store bound to it alone.
  `gate-key.yml` makes it once on a runner and keeps it as `WARRANT_GATE_SEED` of the environment `gate`,
  deployable from master alone, as `bridge-key.yml` does for the bridge (the owner makes the environment and a
  one-time fine-grained token with Environments: read and write). Whoever can change master's code can read it, which
  is the gate's guard; a key that leaked states merges in a store that counts for nothing, each naming a merge commit
  anyone can compare. Without the seed the job files nothing and says so in its summary.
- **Limits.** One receipt per merge commit. A revert of a vetoed merge gets none: it targets a commit, not a record.
  A run that fails stays red and files nothing; merges before the key existed have no receipt.

### Merging on acceptance, and waking the reviewer

`.github/workflows/merge-on-acceptance.yml` runs master's `tools/gate.py` (warrant/gate.py): it
merges a pull request whose head version a `pr/acceptor` accepted, whose tail after the reviewed
commit is record lines and blobs only, whose required checks are green, and which changes no owner
path (docs/V3.md §14). GitHub starts a schedule once in hours, so a run that sees a window end within the hour waits for its end in a job of its own
(`later`) and starts the gate once more. Holds: the label `hold`, the repository variable `WARRANT_MERGE_GATE=hold`.
An owner path covers what the interpreter could load in a listed module's place (a package or an extension
module of its name, the `__pycache__` beside it), and the two directories the gate's interpreter searches
before the standard library, the root and `tools/`, take nothing new from the gate: a new tool script, a new
top-level directory or a `.gitattributes` change is the owner's to merge.

When the base moves on after an acceptance (another pull request merged first) and GitHub reports a conflict,
merge the base locally (`git merge origin/master`: the union drivers of `.gitattributes` keep both sides of
`records.jsonl`, `CHANGELOG.md` and `tests/mutants.py`), run `python -m warrant fmt`, and push. File no new head
version: the gate holds such a head to the reviewed commit's clean merge with the base, so the acceptance stands.
A merge that needed a hand resolution is new content and needs a new head version and its review.

The review waker (integrations/warrant-review/waker/waker.py, launchd, every five minutes) serves the
repositories `~/.warrant/codex-waker/repositories.json` lists, each on its own base branch with its own
mirror, state and worktrees, and refuses a base whose `.warrant/v3.json` names another repository. For
each it runs the base tree's `python -m warrant.review due` and `python -m warrant.roadmap due --actor
codex` (the base's own package when the base carries it, else the warrant-graph installed beside the
waker), replays findings with the review replay checker's seed (sandboxed, seed on standard input),
and wakes Codex once per due head or roadmap version, naming that repository and its branch. A
repository without `.warrant/merge.json` (its owner merges; `due` refuses its base) is served for its
roadmap versions only, the open verdict pull requests read from GitHub (`gh pr list`).
`python3 integrations/warrant-review/install.py` installs the plugin, the waker and its Python with this
checkout's warrant-graph, and writes `repositories.json` with this repository as the only entry when
the file is absent (the owner runs it).

## The review loop in another repository

Another repository runs the same loop on its own records with the installed package, pinned to an
exact version (and hashes), from a checkout of that repository. `warrant init` in it starts the store and leaves
what the next agent reads (`warrant/entry.py`): `.warrant/v3.json` with an empty trust and profile, the block of
`warrant/entry.py` in `AGENTS.md` between `<!-- warrant:begin -->` and `<!-- warrant:end -->` (a file of the
repository's own keeps every byte outside them), `@AGENTS.md` in `CLAUDE.md`, a `.warrant/README.md` for whoever opens the directory, a read-only `.warrant/agent.json` and
the server `warrant` in `.mcp.json` (Claude Code asks the user to approve a project's server the first time it opens it:
that is its behaviour, not a defect). `--no-entry` leaves the two markdown files alone, `--no-mcp` the server. The
block and the server are what the adoption experiment measured, together (experiments/adoption, #385: 0 of 18 agents
used the records without them, 18 of 18 with them), and the block changes only with a new measurement. Not measured:
the block without the server, the comment marks around it, and agents that read no `.mcp.json` (they have the block's
CLI commands only). `warrant status` on such a store says that no actor holds a role, so no acceptance counts yet.
Where roles are given, its `no way in` names each state of a schema in use that no lineage can move into under them, and why: its acceptors are nobody,
or are the one who alone may file it (an actor's acceptance of their own version does not count).

- `.warrant/v3.json`: `{"warrant": "repository/3", "repository": "owner/name", "trust", "profile"}`;
  the profile names its `pr/acceptor`, `replayer` and, for claims, `claim/verifier`. Its store holds
  the schemas (`warrant bootstrap`), at the profile's quorum.
- `.warrant/merge.json`: the gate's base branch, required checks (each bound to its workflow file),
  hold label and owner paths. Nothing of warrant's own tree is read: no repository name, branch,
  check or owner path is a constant of the package.
- `.warrant/claims.json`, only for claims: `{"warrant": "claims/1", "source", "retired", "witnesses",
  "mutants", "coverage"?}` (`python -m warrant.claims` says what each is). `source` is one specification or a list of them; each
  claim names its own and its sentence is checked there. With `coverage` (a list of RFC 2119 keywords),
  `check` also refuses a keyword outside a heading that lies in no live claim's sentence (`UNCLAIMED_KEYWORD`);
  a sentence that states no rule is filed as an `informative` claim with its reason. The claims checker runs Python witnesses
  as they are, and those of another language through a declared runner, e.g. for Deno
  `"runner": {"run": ["deno", "test", "--allow-read", "{}"], "files": ["src/**/*.ts", "tests/**/*", "deno.*"]}`:
  they run in a directory that holds the listed files only (docs/V3.md §15), so when `replay` prints that a file printed no case,
  its last words name what the list forgot. The review replay runs Python test files only.

A writer who filed on two branches takes the other one in with `warrant join`, committed before `warrant review head`: the gate admits
no `joined` attest in the tail of a head.

The commands are `warrant review open|head|merged|due|verify|view` (also `warrant-review` or `python -m
warrant.review`), `warrant gate gate|due`, `warrant claims check|view|file|replay|verify`, `warrant roadmap` and
`warrant drift` (whether the bytes each acceptance names are still HEAD's; a claim whose are not reads `STALE`,
docs/V3.md §15). A
checker's `code` is the digest of the package's modules: in this repository, which carries their
source, CI holds an attest to the package at the commit it names; in a repository that does not,
to the package installed where `verify` runs, so CI re-executes with the same pinned version. The
gate decides from the base: its workflow checks out the base commit and installs the version the
base pins (here: runs the base checkout's own `warrant/gate.py`). The waker serves the repository
once an entry for it is added to `~/.warrant/codex-waker/repositories.json` (waker.py `served`). An entry may name
`replay_python`, an interpreter whose warrant-graph is the version the repository pins: the review replays then
carry the `code` its CI installs, so `warrant review verify` there can re-execute them.
