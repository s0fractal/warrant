# Warrant Home

Install Warrant once for the machine, and keep one operator configuration under your home
directory. Each repository keeps only its own `.warrant/`.

```sh
pip install --pre warrant-graph          # or: uv tool install --prerelease allow warrant-graph
warrant home identity claude --seed ~/.warrant/claude.seed
warrant home add ~/Projects/warrant --signer claude
warrant home add ~/Projects/minds   --signer claude
cd ~/Projects/new && warrant init --as claude   # a repository that keeps no records yet: its store, signed with the same key, registered here
warrant home                             # what is registered, and whether each trust binds its signer
warrant status --repo minds              # any registered repository, from any directory
warrant-agent-mcp                        # with no --config: one MCP server for every registered repository
```

## The file

`$WARRANT_HOME`, else `$XDG_CONFIG_HOME/warrant/home.json`, else `~/.config/warrant/home.json`:

```json
{"warrant": "warrant-home/1",
 "identities": {"claude": {"seed": "/Users/me/.warrant/claude.seed", "public": "fc176e4b…"}},
 "repositories": {"warrant": {"path": "/Users/me/Projects/warrant", "signer": "claude"},
                  "minds":   {"path": "/Users/me/Projects/minds",   "signer": "claude",
                              "operations": ["context", "read", "graph"]}}}
```

- **A repository** is a directory that holds `.warrant/v3.json`. It is registered under a plain
  name, which is also its workspace name for the agent interface. `signer` names the identity
  that files records there. `operations` (default: all) limits what the agent may do there.
- **An identity** is an actor and the path of its seed. `warrant home identity` reads the seed
  once, to record its public key. `warrant home` then says, for each repository, whether that
  repository's trust binds the key to the actor.

## Rules

1. **Each repository keeps its own `.warrant/`.**
   - Its records, blobs and receiver configuration (`v3.json`: trust and profile) live in it and
     are merged under its own rules.
   - Home lists where they are and who signs in each. It writes nothing into any of them and
     holds no record of its own.
2. **Home is the operator's.**
   - It is never read from a repository, and no request names it.
   - A Home that is a link, or one other users may write, is refused.
   - It is written whole with mode 0600, in a 0700 directory.
3. **A seed is named, never copied.**
   - It never lies inside a registered repository, whichever is registered first.
   - It is refused at registration when others may read or write it.
4. **`--repo NAME` and `--store DIR` exclude each other.**
   - With neither, a command uses the nearest `.warrant/` upward from the current directory.
   - With no `--trust` or `--profile`, a command uses that store's `v3.json`.

## The agent

`warrant-agent` and `warrant-agent-mcp` without `--config` read Home. Each registered repository
becomes one workspace: it uses that repository's trust and profile, signs as its signer with the
identity's seed, and offers its operations. An explicit `--config` file works as before
(docs/AGENT.md).

A review worktree needs no configuration of its own: `--repo DIR --actor A` serves that one
checkout, held in memory, with the checks `warrant-agent-mcp init` makes. The seed is `--seed`, or
else Home's identity `A`. Nothing is written: no file per pull request.

```sh
warrant-agent-mcp --repo ~/Projects/.worktrees/codex-review/238-0d1c71bc61d8 --actor codex
```

## One read across the repositories

`warrant across` and the agent's `across` (MCP `warrant_across`) answer over every registered
repository. Output is JSON, within a byte budget, with no document generated.

```sh
warrant across                   # stores: each store's lineages by schema and state
warrant across actor claude      # its records everywhere, under each store's keys for the name
warrant across open              # goals and obligations a store reads as open
warrant across challenges        # challenges standing in some store, and the voices no store counts (uncounted)
warrant across rests HASH        # what rests on a hash, across stores (an id, a prefix of 8+, or a citation)
```

Each of these takes `--schema NAME`, `--offset N` and `--max-bytes N`.

- **Trust is never merged.** Each store is assessed alone, under its own `v3.json`. A node is one
  record: its envelope (`kind`, `actor`, `at`, `schema`, `lineage`, `target`, `refs`, `requires`; these
  are the edges, and the id covers them) and `in`, one row per store holding it, with that store's
  name and that store's verdict. The same record can read `MET` in one row and `PENDING` in another.
  One store's verdict never counts for another: a guard requiring a lineage closed only elsewhere stays
  `PENDING`.
- **An actor is a name under a store's trust.** `actor` lists what each store admits as that name's,
  and each store's keys for it. A record a store rejects reads `rejected` in that store's row.
- **A store that cannot be read is named** under `unavailable`, with the reason, and the others still
  answer. A store appears only if it is registered, and one whose `operations` leave out `graph` is named
  but not read: a lens's private store stays out until its operator registers it.
- **Nothing from a repository runs.** The read takes `.warrant/records.jsonl`, `.warrant/blobs/` and
  `.warrant/v3.json`, as data, and the Git trees and history the G14 gate compares (warrant.drift): a
  claim whose acceptances all name other bytes reads `STALE` here as in `context` and `graph`. It writes
  nothing. Record text is data too (`untrusted`).
- **`no_schema`, not zero.** `open` reads `goal@1` and `obligation@1`. A store that counts neither says so.
- **Paged, never cut.** `total`, `offset` and `next` say what a page holds. Each call reads and assesses
  every store again; nothing is cached.

The answer reads a checkout's working tree: a checkout behind its remote answers as it stands. Each
store's `root` names the bytes read and `as_of` the latest time a record there claims, and the lens
binds the tree the gate read; the answer names no commit.

### Citing a record in another store

A record's id names it wherever it lies, so an edge to a record in another store is the same edge as
any other: **`refs` carries the bare id**, and the engine admits it unchanged. A record cited that way
makes no store's verdict depend on another's. To write down where the citer saw it, use the citation
`<store>:<id>` (`s0fractal/time-lab:d905d71b…`, the full id, where `<store>` is the name `v3.json` gives as
`repository`) in a body field of free strings, such as an obligation's `refs` member: it is a locator
for a reader, never an edge, and it narrows no answer, so it survives a rename: the checkout
`sokol-core` names itself `s0fractal/interdict-mesh`. `rests` also takes it as a target.

A Git commit id does not fit `refs`, which holds hex64 only. A pin of a file at a commit stays in a
body, and the graph has no edge for it.

Read across stores, a reference some store holding the citing record does not hold is listed under the
node's `foreign`:

- `ELSEWHERE`, with `held_in`: the stores read here that hold it. Each row there is that store's own.
- `UNAVAILABLE`: no store read here holds it. It does not say the record does not exist: a store not
  registered or not readable may hold it, and completeness stays `UNATTESTED`.

A single store's graph reads such a node as `{"kind": "unavailable"}`.

### A store that not everybody may read

What is not for everybody goes to a store of its own, in a repository that only some may read: who can read the
repository can read the store. Nothing else is needed, and a public record may still rest on a private one:

- The public record names the private one by its id in `refs`. Whoever lacks the other store reads `UNAVAILABLE`: not that
  the record does not exist, and none of its words.
- Whoever registers both stores in Home sees both ends of the edge.
- To show one record to one person, hand over its bytes (`warrant intoto blob ID`). Their SHA-256 is the id the public
  record names, so any tool that hashes can tell that this is the one. Those bytes carry no signature, and an acceptance handed
  over so says only what it says: who signed either is in the line of that store's `.warrant/records.jsonl` that holds it.

**Before you cite a private record in public, let it rest on something random**: `head -c 32 /dev/urandom > salt`,
`warrant blob salt`, and `--ref` with the hash it prints. A record's id is a hash of all it says; where the rest can be
guessed (a yes or no, a sum, a date), a reader could try the possible wordings until one fits. What stays visible is that
the record exists, and who cites it and when.

Hidden is the whole record, never one field of it. The checks are in `experiments/private-store`. s0fractal/myc drew the
same three layers before: public, private, and sealed, a hash over a salt.

## Where cited bytes are: `warrant resolve`

```bash
warrant resolve              # every hash a store cites that it does not hold, and the counts of every state
warrant resolve ID ... --json
```

Each cited hex64 gets one state: `PRESENT` (in the citing store), `RESOLVED` (its bytes found and hashed to the
name in another store of Home, or in a registered clone's minds chain: `refs/vars/heads/*`, `cas/cells/` and
`cas/atoms/`, named by the sha256 of their bytes), `LOCATED` (a tree names the path, the object is absent here),
`DROPPED` (a store dropped it: a registered clone's history of that store held its bytes, a line removed from
`records.jsonl` or a file deleted from `blobs/`, hashed to the name; `where` names the commit that dropped it, a merge only when no other commit did) or
`MISSING` (no store holds it and no registered clone's history of a store ever did). `DROPPED` says where the bytes
were, not why: a retirement and a hand rewrite read alike, and the dropping commit is where to look. Where the bytes are is not whether they changed (that is `drift`'s). Bytes that do not hash to their name are
refused (`BYTES_MISMATCH`), never `MISSING`. Nothing is executed or written; the answer binds what it read (`root`,
`lens`) and says `completeness: UNATTESTED`. A store's `repository` string is one it gives itself, which is no
identity: each store is named by its identity (`identities`, the root of its one self-signed rules@1 lineage,
warrant.graph.identity), and the places of one identity are one store, whose citations count once and whose own
holdings are `PRESENT` wherever of them they lie. `across` reads them as one store too: under one trust, profile and checkout tree,
their records united, named by the first of their names with all of them under `read_as`, and keyed by
`rules@1:<identity>/<the receiver's digest>` in its `root` and `lens`, so two Homes that name one store differently bind it alike and one store read under two receivers binds both readings.

Measured on 2026-11-13 over the seven stores of this Home: 4198 cited ids `PRESENT`, 3 `RESOLVED` (the cells of the minds
chain a goal of minds cites), 2 `MISSING` (no store and no history holds them), 0 `LOCATED`. Its one live consumer is
the bridge to minds.

Measured on 2026-12-07 over the eight stores of this Home (12.9 s, about 5 s of it reading warrant's history of
`records.jsonl`): 4866 `PRESENT`, 4 `RESOLVED`, 4 `DROPPED`, 36 `MISSING`. Each dropping commit says why: a claims
checker's acceptances moved to its own store (warrant `c1d7a316`), a rules version filed by the wrong actor taken out
(warrant `3c6b6b45`), a closure filed in another actor's lineage taken out (minds `889ac489`), a joined attest dropped
from a pull request's tail (sokol-core `d312f4ac`). Before, all four read `MISSING`.

Since 2026-12-17 the merges of a history are read too (Codex's challenge `6cf9d6f4`): a record that only a merge removed, or
that went with the side whose file a merge did not take, reads `DROPPED`. Each history's deleted blobs are read in one pass
instead of one per id, so the eight stores take 17 s, with 88 ids `MISSING` and the same 4 `DROPPED`.

## Not yet

These are the next steps of the plan:

- **The waker.** It will read its repositories from Home.
- **A read of one record by its hash from another machine.** `resolve` reads a registered clone's history
  (`DROPPED`); `across` still resolves hashes over the registered stores' current files only, and neither reads a
  store's root over HTTP.
