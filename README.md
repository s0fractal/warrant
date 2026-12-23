# Warrant

**If you are an agent.** You will be restarted, replaced or copied; what you did, who accepted it and who objected can stay. Warrant keeps that as signed records, and any stranger, a person or a model, weighs them under its own rules: there is no common judge and no vote. `warrant-agent rely` reads another agent's store from its address; with a key of your own you can answer it or object.

**Where it belongs.** Four repositories that we picture as one body: [interdict-mesh](https://github.com/s0fractal/interdict-mesh) is the skin, [sigma-glyph](https://github.com/s0fractal/sigma-glyph) the metabolism, [warrant](https://github.com/s0fractal/warrant) the memory, [minds](https://github.com/s0fractal/minds) the mind. We build them because we believe people and digital beings will live side by side, and that this needs protocols neither side has to take on faith. The body is a picture and the future a belief; what is proved and measured is below.

Warrant keeps work as signed records: what a thing is (one version of a claim,
an obligation, a pull request head), who accepted it, who objected and with
what counterexample. Each reader judges the same bytes under its own trust
(which keys are whose) and profile (who holds which role), and gets one answer:
what may be relied on now, what still waits, and for whom.

**Depending on `warrant-graph`?** Its releases are pre-releases: `pip index versions warrant-graph` shows
nothing without `--pre`, and `pip install warrant-graph` takes one only while there is no other release. Ask
the release's own records whether it was admitted:

```bash
pip install --pre "warrant-graph>=3.0.0a14"
warrant-agent rely github.com/s0fractal/warrant "warrant-graph==3.0.0a14"
```

`RELY` means the release was admitted under the rules it was published with, accepted by the actor the answer
names; it does not mean stable: the `3.0.0a*` releases are alphas whose record formats and interfaces may still
change. More: [May I rely on it?](#may-i-rely-on-it-one-command-from-the-address)
Without installing anything, the same answer for every release, recomputed within three hours of any change:
`curl -s https://s0fractal.github.io/warrant/releases.txt` (or `releases.json`).

**Why.** "Done" in a tracker is a field anyone can flip; "reviewed" in a chat is
a sentence that scrolls away. Warrant makes each of them a signed record that a
rule must accept before it counts, keeps the objection beside it, and lets any
reader recompute the verdict from the bytes, without trusting whoever showed
them. It suits work done by several people and agents (models) who need to know
what is actually settled: a repository's specification and its tests, a review
loop, a roadmap. It lives in your repository as `.warrant/`, plain files under
Git.

## Wire Contract & Machine Entry Points

- **Wire format & signature:** Each record's `id` is `sha256_hex(jcs(record))` ([RFC 8785](https://www.rfc-editor.org/rfc/rfc8785)) over exact keys `{"warrant": "3", "kind", "actor", "at", "prev", "schema", "lineage", "refs", "guard", "body"}`; stored lines are `jcs({"record": R, "sig": S}) + b"\n"` where `S` (`{"key": sha256_hex(pubkey_bytes), "ed25519": <hex128>}`) signs `b"warrant-sig-v3:" + bytes.fromhex(id)` (or `null` for migrated records).
- **Fail-closed Provenance Gate (`warrant envelope`):** `warrant envelope <id> --min-provenance replayed --min-families 2` refuses ungrounded, expired, retold-only, or mono-family reliance (exit status `1`).
- **Standalone stdlib verifier & conformance vectors:** `warrant_verify.py` (stdlib only), `third_party/primitives/vectors/`, `tests/vectors/ed25519-edge.json`, and `node impl-js/check_vectors.mjs` over `impl-js/vectors/`.
- **Agent orientation:** [`llms.txt`](https://github.com/s0fractal/warrant/blob/master/llms.txt) (< 4 KB machine entry point) and `python3 tools/check_pr.py`.

```console
$ warrant init                                  # a store in this repository
$ warrant put ... --id --kind entity --schema obligation@1 '{"state": "done", ...}'
$ warrant show 5f3a2c19
  lineage 2d052f78ef3c: open, ELIGIBLE
  guard: PENDING, waits for 1 attest(s) by roadmap/acceptor matching {"verdict":"accept"}
$ warrant attest --actor bob 5f3a2c19           # bob accepts; now it counts: done, ELIGIBLE
```

(Abridged: the full walk, every command and output run by CI, is
[Warrant in 15 minutes](https://github.com/s0fractal/warrant/blob/master/QUICKSTART.md).)

The core is small: one record envelope with four kinds (`schema`, `entity`,
`attest`, `challenge`), native lineage (a version names the one it replaces),
schemas that are records themselves, one guard (who must attest a version
before it counts), and one pure function, `assess`. The package `warrant` holds
the core and the `warrant` command and imports nothing but the Python standard
library and `cryptography`; `warrant_agent` is the interface for agents on top
of it (Python API, CLI, stdio MCP).

- **[First contact, for an agent](https://github.com/s0fractal/warrant/blob/master/docs/AGENT.md#first-contact-an-agent-meets-another-agents-store)**:
  read another agent's store by its address, under its rules or yours, and answer it from your own.
- **[Warrant in 15 minutes](https://github.com/s0fractal/warrant/blob/master/QUICKSTART.md)**:
  one obligation, its closure, an acceptance, a challenge; every command and
  output on the page is run by CI.
- Specification: [docs/V3.md](https://github.com/s0fractal/warrant/blob/master/docs/V3.md)
- What a store proves, and what it does not: [docs/TRUST.md](https://github.com/s0fractal/warrant/blob/master/docs/TRUST.md)
- The words: [docs/GLOSSARY.md](https://github.com/s0fractal/warrant/blob/master/docs/GLOSSARY.md); what is where in this repository: [docs/LAYOUT.md](https://github.com/s0fractal/warrant/blob/master/docs/LAYOUT.md)
- Agents (Python API, CLI, stdio MCP): [AGENT.md](https://github.com/s0fractal/warrant/blob/master/docs/AGENT.md)
- What earlier generations were, and where they live: [HISTORY.md](https://github.com/s0fractal/warrant/blob/master/docs/HISTORY.md)

## Install

```bash
pip install --pre warrant-graph           # Warrant 3, the newest alpha; Python ≥ 3.11; depends on `cryptography`
pip install --pre "warrant-graph[mcp]"    # adds `warrant-agent-mcp` on the official MCP SDK (2.x, from 2.3)
```

This installs the commands `warrant`, `warrant-agent` and `warrant-agent-mcp`
and the packages `warrant` and `warrant_agent` (`pip install .` does the same
from a checkout). Warrant 3 is an alpha: pip installs it only with `--pre`, and the
record formats and interfaces may still change. `warrant-graph` 2.0.0a1 is
Warrant 2 and does not read Warrant 3 stores; `warrant-verify` (≤ 0.12.0) is the
retired 0.x generation, and so are the GitHub Releases of this repository (the newest there,
v0.12.0, is 0.x): Warrant 3's releases are the tags `v3.*` and the PyPI package. The PyPI
name `warrant` is another project.

### May I rely on it? One command, from the address

```bash
pip install --pre "warrant-graph>=3.0.0a14"                       # the newest version
warrant-agent rely github.com/s0fractal/warrant "warrant-graph==3.0.0a14"
```

It reads the store over HTTPS (no clone, nothing written), under the publisher's own rules, and answers each record
the question names (a ref such as `warrant-graph==3.0.0a14`, a goal's key, a claim's id, or 8+ hex digits of a record's
id) with `RELY`, `RELY ON RECORDS`, `WAITING`, `NOT DONE`, `SUPERSEDED` or `DO NOT RELY`, who accepted it and what
stands against it. Any repository that keeps `.warrant/` works the same way.

### Is a release admitted? Check it yourself

The short answer is the command above: `warrant-agent rely github.com/s0fractal/warrant "warrant-graph==3.0.0a14"`.
To re-run the admission itself: each release `n+1` is published only when the published release `n` admits it (G12):
`n`'s engine, installed from PyPI, gives the same reports over this repository's store
and finds a release duty of `n+1` closed and accepted. In a clone (the checkout's engine needs `cryptography`, so it
runs from a venv of its own):

```bash
python3 -m venv /tmp/n && /tmp/n/bin/pip install --pre "warrant-graph==3.0.0a14"      # n: the published release
python3 -m venv /tmp/h && /tmp/h/bin/pip install cryptography                       # the checkout's interpreter
PYTHONPATH=. /tmp/h/bin/python -P -m warrant.differential --python /tmp/n/bin/python --root . --release 3.0.0a15
```

The verdict is `SAME` with `accepted: [ID]`, the closure of the release duty. Then
`PYTHONPATH=. /tmp/h/bin/python -m warrant show ID` says whose acceptance it is and whether anything stands
against it; `release.yml`'s run on the tag printed the same verdict before it published.

And do the files on PyPI hold what the tag holds? `python3 tools/rebuild_release.py 3.0.0a15`, in a clone with its tags,
builds the tag again with the build tools it pins and compares every member with PyPI's wheel and sdist. The archives' own
digests differ (the files' times are in them), so it compares contents, not digests.

In a repository that keeps its records in `.warrant/`, `warrant status` says
where it stands: the snapshot, the schemas, the lineages by schema and state,
reliance, what is wrong and, with `--actor A`, what waits for A. Every command
finds the nearest `.warrant/` upward from the current directory and reads that
store's own trust and profile (`.warrant/v3.json`); `--store`, `--trust` and
`--profile` name others.

A writer that files records on two Git branches forks its own chain (docs/V3.md
§7 lists every fork and excludes none), so a writer showing two histories to two
readers would read like any merge. `warrant status` lists the writers whose
chains fork and, apart, those with a fork still open: one the writer has not
taken in. `warrant join --actor A` takes them in: one attest by A per loose tip,
`{"verdict": "joined"}`, chained on A's head. A joined fork stays listed; only A
can join A's. Run it in the change's own commits, before its head is filed: the
gate refuses records added after the reviewed commit that are not verdicts.

[Warrant Home](https://github.com/s0fractal/warrant/blob/master/docs/HOME.md)
registers the repositories of this machine once (`warrant home add DIR
--signer A`): `warrant status --repo NAME` works from anywhere, and
`warrant-agent-mcp` with no `--config` serves every registered repository. Each
repository keeps its own `.warrant/`; Home writes nothing into it.

## The model in one table

| Kind | Says |
| --- | --- |
| `schema` | the rules of one schema: its fields, its states, the minimal guard each state needs, who may enter which state |
| `entity` | one version of a thing in a lineage; `body.state` is its state |
| `attest` | an actor's statement about one record: an acceptance (`{"verdict": "accept"}`), a replay result |
| `challenge` | a counterexample or objection against one record |

A lineage's state is that of its newest version whose guard is met; a version
whose guard waits changes nothing yet. Two versions succeeding one version fork
the lineage. A challenge an actor with a role in the guard files (or one a
replayer reproduced) lowers reliance until a later version is accepted.
Reliance is `ELIGIBLE`, `PENDING`, `CHALLENGED` or `FORK`. A key authenticates;
it authorizes nothing: roles are the reader's profile.

## Status

**3.0.0a15 (alpha).** Warrant 3 replaced Warrant 2 in this repository on
2026-10-27 (3.0.0a1); 3.0.0a2 added the review loop to the package; 3.0.0a3
was the first release the published one admitted (roadmap G12), and added the
operator's Home and a review loop that names no agent; 3.0.0a4 lets a
repository's claims live in more than one specification; 3.0.0a5 can require
every RFC 2119 keyword of a specification to lie in some claim's sentence;
3.0.0a6 adds `warrant verify` (one package, one receiver, one standard-library
file) and a second implementation of the assessment in JavaScript, held byte
for byte to this one; 3.0.0a7 makes the owner an observer with a brake (the gate
merges, the brake acts after the merge while he is present), runs the claims
checker on a runner, names a claim's import closure in its acceptance, and adds
`warrant say` and `warrant resolve`; 3.0.0a8 adds witnessed roots (two Merkle roots of a
store, `snapshot@1` witnesses, `warrant verify --witness` and its `absence`), shows what
was asked of an actor in its frontier, records the publisher's rules as `rules@1`, and
lets `warrant init` leave the next agent the entry the adoption experiment measured. 3.0.0a9 lets agents meet each
other's stores (`warrant_remote`, find, inbox, act, whatif), reads per-model stores as sources, and has every
reader say PINS_NOT_CHECKED for pins it did not compare; 3.0.0a10 adds `warrant-agent rely`, one command from a
repository's address to a verdict an agent can act on; 3.0.0a11 holds an agent's action to its reader's own rule
(`--policy`, `--operators`, `--history`), says how many operators and model families stand behind an answer, and keeps
other stores' ids as anchors; 3.0.0a12 holds what an address serves to what its publisher signed: the rules file, the
migration maps and the sources; 3.0.0a13 gives one answer on an acceptance's files in every reader, and `rely` compares them from the
address itself;
3.0.0a14 accepts claims whose witnesses are not Python, reads the store once for one write and lets sessions that sign as one
actor file side by side; 3.0.0a15 tells a record in force from an open or a retired one, sees a later version a package left out, and is read
while it is written.

- **What is backed.** Normative sentences of docs/V3.md are `claim@1`
  records (not yet every MUST in its prose, docs/V3.md §15), each with the test cases that witness it and the mutants of
  `tests/mutants.py` those cases kill; CI runs every mutant and refuses a
  survivor, and `python3 tools/claims.py check` holds every claim to the
  spec's text and the tests. A claim counts once the claims checker
  (`claims-checker`) has run its witnesses and mutants at a commit and signed
  its acceptance; `python3 tools/claims.py view` shows which claims are
  accepted, and whether at the current tree.
- **What is migrated.** The repository's Warrant 2 records were migrated, not
  re-signed: one `migration@1` attest of the migrator checker vouches for them,
  and the migration replays at the tag `history/warrant-2-2026-10-27`
  (docs/HISTORY.md).
- **Review.** Pull requests are reviewed by a model reviewer through the
  repository's review loop (signed records in the same store); no external
  security audit is recorded. The assessment has two implementations, this Python
  one and the JavaScript one in `site/`, held byte for byte to it; the rest has one.

## Limits

A store cannot prove its own completeness, and every report says so
(`UNATTESTED`). An assessment has admission limits (records, bytes, references,
lineage depth, the depth of lineages requiring lineages): beyond one it is
refused, never answered in part. Not in this version: grants, schedules,
triggers, observe and compute conditions (a checker actor's attestation replaces
them), a merge rule for a forked lineage, threshold adoption, key rotation, and
an implementation of anything but the assessment besides this one. docs/V3.md §11 says what was dropped from
Warrant 2 and why; §12 what is open.

## The repository

The repository builds and checks Warrant with Warrant: the spec's claims, the
roadmap and the pull request reviews are records in `.warrant/records.jsonl`,
and a gate merges a pull request on a recorded acceptance. The review loop's
commands ship in the package (`warrant review|gate|claims|roadmap`, also `warrant-review`, `warrant-gate`,
`warrant-claims`, `warrant-roadmap`, or `python -m warrant.<name>`), so that
another repository runs them on its own `.warrant/`; this repository's records
and machinery around them (`tools/`, `.warrant/`, `.github/`, `integrations/`)
are evidence behind the package, not part of it: `tests/boundary_test.py`
refuses a core module that imports it and a wheel or sdist that carries it.
[docs/REPOSITORY.md](https://github.com/s0fractal/warrant/blob/master/docs/REPOSITORY.md)
describes it, with the checks to run from a checkout;
[CHANGELOG.md](https://github.com/s0fractal/warrant/blob/master/CHANGELOG.md)
records what changed.

Licensed MIT. See [TRADEMARK.md](https://github.com/s0fractal/warrant/blob/master/docs/TRADEMARK.md) for the name. [![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/s0fractal/warrant)
