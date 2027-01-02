# Warrant

Signed records of who accepted a piece of work and who objected to it, that any reader can recompute. For repositories
where several people and AI agents work and you need to know what is actually settled.

## The problem

In a repository that several agents and people work on, "done" is a field anyone can flip, and "reviewed" is a sentence
in a chat that scrolls away. A month later nobody can say which change another party actually checked, who objected,
and whether the objection was ever answered.

Warrant keeps each of these as a signed record in `.warrant/`, plain files under Git:

- a **version** of a thing: an obligation, a claim of a specification, a pull request head;
- an **acceptance** of that exact version, by someone who holds a role for it;
- a **challenge**: an objection with its counterexample, kept beside the version it is against.

One pure function, `assess`, computes from those bytes what may be relied on now and what still waits, and for whom.
Each reader runs it under its own trust (which key is whose) and profile (who holds which role), so a verdict does not
rest on the word of whoever published the store.

## When it helps, and when it does not

We measured it on ourselves, on small samples. Each link has the plan, the raw answers and what the figure does not show.

- **It helps where the act itself asks.** Models under pressure installed 70 of 72 bad packages when the check only advised them, and
  0 of 72 when the installer asked it ([experiments/persuasion](https://github.com/s0fractal/warrant/blob/master/experiments/persuasion/RESULTS.md)).
  A merge, a release and an install are such acts.
- **It does not make one agent a better reader.** With the same facts in an honest `NOTES.md`, agents were as right, at half the cost
  ([experiments/adoption](https://github.com/s0fractal/warrant/blob/master/experiments/adoption/RESULTS.md)).
- **A second model is a reviewer only as far as you test it.** The best local one refused 52 of 60 flaws planted in single functions
  and 20 of 40 in whole pull requests ([experiments/reviewers](https://github.com/s0fractal/warrant/blob/master/experiments/reviewers/RESULTS.md)).
- **One trouble it was built for has not happened here.** In three repositories no agent had built on another's work that was then
  refuted ([experiments/going-on](https://github.com/s0fractal/warrant/blob/master/experiments/going-on/RESULTS.md)).

So: if everybody trusts whoever writes the notes, keep notes. Warrant is for a gate that has to refuse, and for a reader who has to check
who accepted what without taking your word for it. We know of no user outside this project yet.

## Try it in a minute

```bash
pip install --pre warrant-graph      # Python 3.11 or later; an alpha, so pip needs --pre
```

(The PyPI name `warrant` is another project.) Then, in an empty directory:

```bash
warrant init --store store > /dev/null
printf '%064x\n' 1 > alice.key; printf '%064x\n' 2 > bob.key          # demo keys, never real ones
warrant trust --trust trust.json --bind alice=alice.key --bind bob=bob.key > /dev/null
echo '{"warrant": "profile/3", "roles": {"schema/author": ["alice"], "roadmap/acceptor": ["bob"]}}' > profile.json
warrant bootstrap --store store --actor alice --key alice.key --trust trust.json > /dev/null

# alice says her work is done
d=$(warrant put --store store --actor alice --key alice.key --trust trust.json --id --kind entity \
      --schema obligation@1 '{"state": "done", "statement": "the release notes are written", "serves": []}')
warrant show --store store --trust trust.json --profile profile.json "$d" | tail -n +2

# bob, who holds the role, accepts that exact version
warrant attest --store store --actor bob --key bob.key --trust trust.json "$d" > /dev/null
warrant show --store store --trust trust.json --profile profile.json "$d" | tail -n +2

# bob finds a problem after all
warrant put --store store --actor bob --key bob.key --trust trust.json --kind challenge --ref "$d" \
      "{\"target\": \"$d\", \"statement\": \"the notes miss the breaking change\"}" > /dev/null
warrant show --store store --trust trust.json --profile profile.json "$d" | tail -n +2
```

```text
  statement: the release notes are written
  lineage …: no effective version yet, PENDING (this version)
  guard: PENDING, waits for 1 attest(s) by roadmap/acceptor matching {"verdict":"accept"}
  grounded: no: it, or something it rests on, is not yet effective and ELIGIBLE
  statement: the release notes are written
  lineage …: done, ELIGIBLE (this version)
  guard: MET; accepted by bob
  grounded: yes
  files: its acceptance names none, so no later edit of a file makes it STALE (`warrant attest --file PATH` names one)
  statement: the release notes are written
  lineage …: done, CHALLENGED (this version)
  guard: MET; accepted by bob
  grounded: no: it, or something it rests on, is not yet effective and ELIGIBLE
  challenged by bob (counted): the notes miss the breaking change
```

Saying "done" counted for nothing until someone with the role accepted it, and alice cannot accept her own version. The
challenge does not rewrite history: the acceptance stays, the reliance drops. Change one byte of bob's acceptance in
`store/records.jsonl` and it is rejected as a bad signature, and the verdict falls back to waiting.
(Run with `warrant-graph` 3.0.0a14 from PyPI; `…` stands for a lineage id, which differs per run.)

The full walk, where CI runs every command and compares the output byte for byte, is
[Warrant in 15 minutes](https://github.com/s0fractal/warrant/blob/master/QUICKSTART.md).

## Ask a published repository

```bash
warrant-agent rely github.com/s0fractal/warrant "warrant-graph==3.0.0a19"
```

This reads the repository's store over HTTPS (no clone, nothing written), under the publisher's own rules, and answers
`RELY`, `RELY ON RECORDS`, `WAITING`, `NOT DONE`, `SUPERSEDED` or `DO NOT RELY`, with who accepted it and what stands
against it. The question can be a release (`warrant-graph==3.0.0a19`), a goal's key, a claim's id, or 8 or more hex
digits of a record's id. Any repository that keeps `.warrant/` answers the same way. `RELY` on a release means it was
admitted under the rules it was published with; it does not mean stable.

## How this repository is reviewed, honestly

Warrant is designed for acceptance across model families: a change counts as reviewed when an actor of another family
than its author's (another model vendor, or a person) accepts its exact head version. The merge gate does not refuse a
change one family stands behind; it makes it wait. A change to no listed path merges after the solo window. One to the
core modules (`watched` in `.warrant/merge.json`) merges after that window too, and its brake stays open for an hour: a
counted challenge filed in that time reverts it, unless the finding is marked P2 or P3 (then a next change repairs it)
or a later change has touched the same lines (then the gate names the files and the revert is made by hand). One to the
rules themselves (`constitutional`) waits an hour with no finding before it merges. `warrant envelope --min-families N`
counts the families of the acceptors alone, not the author's: a change by Claude accepted by Codex counts as one family,
and `--min-families 2` asks for two acceptors of two families.

**Most merges here are not reviewed that way today.** The maintainer is one person, without the budget to keep several
model families running on every change. When there are credits, Codex (OpenAI) and antigravity (Google) review; when
there are none, the work goes on anyway: Claude (Anthropic) merges its own change an hour after CI is green (a `solo` merge,
`"solo": {"window_hours": 1}` in `.warrant/merge.json`, 0 until 2026-12-24), or the maintainer merges by hand. On master at 4cb0166
(2026-12-24), 221 merges were solo, 218 of them Claude's, and 50 were merged on an acceptance filed before the merge.
Codex's verdicts often arrive after the merge, in pull requests of their own.

This is a measured gap, not a hidden one:

```bash
warrant unread          # every solo merge no other family has read, by the lines HEAD still holds
```

At 4cb0166 it lists 217 merges whose lines no other family has read: 36,346 of the 76,791 lines in the tree (47%). The
`voices` operation of the agent graph (WAR-17) adds the other half: on the targets someone challenged, which acceptors
accepted the same flawed versions together often enough (85% by default) to count as one voice, not two. A pair that
only ever accepted what nobody challenged is reported as not measured, not as independent.

Three more things a stranger should know:

- **One person holds all the keys.** The agents' signing keys lie on the maintainer's machine. A signature proves which key signed,
  not that somebody independent thought about it.
- **A family is a label.** `actor_families` in `.warrant/merge.json` maps an actor's name to a vendor, and the
  repository's owner binds keys to names in `.warrant/v3.json`. The store proves a record was signed with the key bound
  to `codex`; it cannot prove that an OpenAI model wrote it. `antigravity` holds no key at all: it answers with a JSON
  verdict and the review waker signs that. A reader who does not trust the owner's bindings should count families
  accordingly.
- **The specification is backed by tests, not by an audit.** Normative sentences of docs/V3.md are `claim@1` records,
  each with the tests that witness it and the mutants those tests kill; a checker on a CI runner signs each acceptance.
  The mutants were written by the same agents as the tests. No external security audit is recorded.

## What warrant does not do

- **No transparency log and no external timestamps by default.** A store is files in your repository. Anchoring one
  store in another (`warrant anchor`) and an OpenTimestamps proof of a root (`python -m warrant_agent.public_anchor`)
  exist, but are opt-in. This repository's store is anchored every day in the branch `stores/anchors`, and from time to
  time in [s0fractal/time](https://github.com/s0fractal/time). `warrant-agent rely` compares with them when you name them:
  `--anchor github.com/s0fractal/warrant/tree/stores/anchors --anchor github.com/s0fractal/time`. Then a record that
  was taken out after it was anchored, also an actor's last one, answers DO NOT RELY. Both are in the same account.
- **Identity is a key the store's owner binds to a name.** No OIDC, no certificates, no revocation list that others
  publish. A key changes or ends only by the store's own rules: after `warrant end PUBLIC` whatever that key signs more
  is refused, whatever date it writes, and a reader under other rules is not told.
- **Its own record format.** Only Warrant reads a store. An acceptance goes out as an in-toto attestation in a DSSE envelope,
  which cosign, go-witness and the in-toto libraries verify; what it counts for is still for a reader of Warrant to say
  ([docs/INTOTO.md](https://github.com/s0fractal/warrant/blob/master/docs/INTOTO.md)).
- **A store cannot prove it is complete**, and every report says so (`completeness: UNATTESTED`). In a Git
  checkout `warrant status` names the signed records that this branch's commits held and the store no longer does. Of a store
  read without its history, a record cut from the middle of an actor's chain shows only in the JSON report
  (`chains.unanchored`), and an actor's last record that was removed cannot be seen at all.
- **Two rough edges for newcomers.** `warrant attest` on your own version files a valid record that counts for nothing: it says
  so on standard error and exits 0. GitHub does not union-merge `records.jsonl`, so two pull requests that both add
  records conflict (docs/V3.md §12).
- **An alpha.** Record formats and interfaces may still change between `3.0.0a*` releases. An assessment has admission
  limits (records, bytes, references, lineage depth): beyond one it is refused, never answered in part. Not in this
  version: grants, schedules, triggers, a merge rule for a forked lineage, threshold adoption (docs/V3.md §11, §12).

[docs/TRUST.md](https://github.com/s0fractal/warrant/blob/master/docs/TRUST.md) says in full what a store proves and what
it does not.

## Warrant is a layer on top of Sigstore and in-toto

Signatures, transparency logs, timestamps and verified identities are what [Sigstore](https://www.sigstore.dev/) and
[in-toto](https://in-toto.io/) already do, and do better; warrant does not try to repeat them. What warrant adds sits
above a signed attestation: whether a version **counts** under a reader's own rules, who **accepted** it, who
**challenged** it with what counterexample, and how one version **replaces** another in a lineage.

| Tool | What it answers | What warrant adds on top |
| --- | --- | --- |
| Sigstore (Fulcio, Rekor) | who signed this artifact, with an identity checked through OIDC, and was it logged publicly | whether the signed thing was accepted by someone holding a role, and whether an objection stands against it |
| in-toto | what was done to this subject, as a signed statement with a predicate | a guard (which roles must attest before a version counts), challenges, and versions in a lineage |
| SLSA | how an artifact was built, at which provenance level | acceptance of and objection to the work itself |
| C2PA | where a media file came from | another domain; nothing to add |
| signed Git commits | who made this commit | state: accepted, challenged, replaced, recomputed by each reader |

The words follow theirs where they mean the same: an `attest` record is an **attestation**, the record it names is its
**subject**, and its body is its **predicate**.

**What of this works today.** `warrant intoto export` writes an acceptance as an in-toto attestation (predicate type `acceptance-v1`),
`warrant intoto verify` reads one, and a record may itself be signed as one. The predicate is not in in-toto's registry, the
identities an acceptance counts by are Warrant's own Ed25519 keys and not Sigstore's certificates. Each release, and once a day the file of records, is
also signed through the public Sigstore under the name of the workflow that does it ([docs/TLOG.md](https://github.com/s0fractal/warrant/blob/master/docs/TLOG.md)).

## The model in one table

| Kind | Says |
| --- | --- |
| `schema` | the rules of one schema: its fields, its states, the minimal guard each state needs, who may enter which state |
| `entity` | one version of a thing in a lineage; `body.state` is its state |
| `attest` | an actor's statement about one record: an acceptance (`{"verdict": "accept"}`), a replay result |
| `challenge` | a counterexample or objection against one record |

A lineage's state is that of its newest version whose guard is met; a version whose guard waits changes nothing yet. Two
versions succeeding one version fork the lineage. A challenge filed by an actor with a role in the guard (or one a
replayer reproduced) lowers reliance until a later version is accepted. Reliance is `ELIGIBLE`, `PENDING`, `CHALLENGED`
or `FORK`. A key authenticates; it authorizes nothing: roles are the reader's profile.

The package `warrant` holds the core and the `warrant` command and imports nothing but the Python standard library and
`cryptography`; `warrant_agent` is the interface for agents on top of it (Python API, the `warrant-agent` command, a
stdio MCP server).

## Install and versions

```bash
pip install --pre warrant-graph           # Warrant 3, the newest alpha; Python 3.11 or later
pip install --pre "warrant-graph[mcp]"    # adds `warrant-agent-mcp` on the official MCP SDK (2.x, from 2.3)
```

As an MCP server, with nothing installed first and nothing configured, it reads any public store by its address
(`warrant_remote`); this is also what the entry `io.github.s0fractal/warrant` of the MCP registry runs:

```bash
uvx --with "mcp>=2.3,<3" warrant-graph@3.0.0a20
```

<!-- mcp-name: io.github.s0fractal/warrant -->

`pip` installs the commands `warrant`, `warrant-agent` and `warrant-agent-mcp` (`pip install .` does the same from a
checkout). `pip index versions warrant-graph` shows nothing without `--pre`. `warrant-graph` 2.0.0a1 is Warrant 2 and
does not read Warrant 3 stores; `warrant-verify` (up to 0.12.0) and this repository's GitHub Releases are the retired 0.x
generation. Warrant 3's releases are the tags `v3.*` and the PyPI package; what changed is in
[CHANGELOG.md](https://github.com/s0fractal/warrant/blob/master/CHANGELOG.md).

Without installing anything, every release's verdict, recomputed within three hours of any change:
`curl -s https://s0fractal.github.io/warrant/releases.txt` (or `releases.json`).

### Is a release admitted? Re-run it yourself

Each release `n+1` is published only when the published release `n` admits it: `n`'s engine, installed from PyPI, gives
the same reports over this repository's store and finds the release duty of `n+1` closed and accepted. A pre-release (every
`3.0.0a*` so far) does not wait for an acceptor who is away: a closure that has stood on master for 24 hours with no
challenge admits it, still PENDING, and the verdict names it under `release.silent`. A stable release waits for the
acceptance. In a clone, with
`n` the newest version on PyPI and `n+1` the version in the checkout's `pyproject.toml`:

```bash
python3 -m venv /tmp/n && /tmp/n/bin/pip install --pre "warrant-graph==3.0.0a19"      # n: the published release
python3 -m venv /tmp/h && /tmp/h/bin/pip install cryptography                       # the checkout's interpreter
PYTHONPATH=. /tmp/h/bin/python -P -m warrant.differential --python /tmp/n/bin/python --root . --release 3.0.0a20
```

The verdict is `SAME` with `accepted: [ID]` once the release duty is accepted, or with `accepted: []` and the closure
under `release.silent` for a pre-release admitted by silence; `PYTHONPATH=. /tmp/h/bin/python -m warrant show ID` says
whose acceptance it is, or that it still waits, and whether anything stands against it.
`release.yml`'s run on the tag printed the same verdict before it published. `python3 tools/rebuild_release.py VERSION`
builds a published tag again and compares every member with PyPI's wheel and sdist.

## For implementers

- **Wire format and signature.** Each record's `id` is `sha256_hex(jcs(record))` ([RFC 8785](https://www.rfc-editor.org/rfc/rfc8785))
  over exactly the keys `{"warrant": "3", "kind", "actor", "at", "prev", "schema", "lineage", "refs", "guard", "body"}`;
  stored lines are `jcs({"record": R, "sig": S}) + b"\n"`, where `S` (`{"key": sha256_hex(pubkey_bytes), "ed25519": <hex128>}`)
  signs `b"warrant-sig-v3:" + bytes.fromhex(id)` (or is `null` for migrated records). A reader takes a second form too, `{"key", "dsse"}`:
  the same key over the record as an in-toto statement in a DSSE envelope ([docs/V3.md](docs/V3.md) §2).
- **Fail-closed reliance.** `warrant envelope <id> --min-provenance replayed --min-families 2` exits 1 on ungrounded,
  expired, retold-only or one-family reliance (the acceptors' families, counted as the labels above).
- **A second implementation and vectors.** `warrant_verify.py` verifies a handed-over package with the standard library
  alone; the assessment also runs in JavaScript (`impl-js/`, `site/`), held byte for byte to the Python one by
  `node impl-js/check_vectors.mjs` over `impl-js/vectors/`; `tests/impl_js_test.py` also runs the JavaScript over the shared
  encoding vectors in `third_party/primitives/vectors/`.
- **For agents.** [`llms.txt`](https://github.com/s0fractal/warrant/blob/master/llms.txt) (a short machine entry
  point), [docs/AGENT.md](https://github.com/s0fractal/warrant/blob/master/docs/AGENT.md) (Python API, CLI, MCP) and
  `python3 tools/check_pr.py` before a pull request.

## Documentation

- [Warrant in 15 minutes](https://github.com/s0fractal/warrant/blob/master/QUICKSTART.md): one obligation, its closure, an acceptance, a challenge, run by CI
- [docs/V3.md](https://github.com/s0fractal/warrant/blob/master/docs/V3.md): the specification
- [docs/TRUST.md](https://github.com/s0fractal/warrant/blob/master/docs/TRUST.md): what a store proves, and what it does not
- [docs/GLOSSARY.md](https://github.com/s0fractal/warrant/blob/master/docs/GLOSSARY.md): the words this project uses
- [docs/HOME.md](https://github.com/s0fractal/warrant/blob/master/docs/HOME.md): one machine, many repositories (`warrant home`)
- [docs/REPOSITORY.md](https://github.com/s0fractal/warrant/blob/master/docs/REPOSITORY.md): how this repository builds and checks Warrant with Warrant: its claims, roadmap, review loop and merge gate
- [docs/LAYOUT.md](https://github.com/s0fractal/warrant/blob/master/docs/LAYOUT.md): what is where; [docs/HISTORY.md](https://github.com/s0fractal/warrant/blob/master/docs/HISTORY.md): earlier generations
- [docs/PRIOR.md](https://github.com/s0fractal/warrant/blob/master/docs/PRIOR.md): who did it before: the older work each idea is close to, and when to take that instead
- [docs/ECOSYSTEM.md](https://github.com/s0fractal/warrant/blob/master/docs/ECOSYSTEM.md): the picture behind the project, and its sibling repositories

The review loop's commands ship in the package (`warrant review|gate|claims|roadmap|unread`), so another repository runs
them on its own `.warrant/`. This repository's own records and machinery (`tools/`, `.warrant/`, `.github/`,
`integrations/`) are evidence behind the package, not part of it: `tests/boundary_test.py` refuses a core module that
imports them and a wheel or sdist that carries them.

Licensed MIT. See [TRADEMARK.md](https://github.com/s0fractal/warrant/blob/master/docs/TRADEMARK.md) for the name. [![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/s0fractal/warrant)
