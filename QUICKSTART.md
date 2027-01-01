# Warrant in 15 minutes

Warrant keeps work as signed records in one store. One pure function, `assess`,
reads the store under the reader's own trust (which keys are whose) and profile
(who holds which role) and answers what may be relied on now and what still
waits, and for whom. This page walks one example with the `warrant` command: an
obligation, the version that closes it, the acceptance it waits for, a
challenge, and the verdict changing. The contract behind each step is
[docs/V3.md](docs/V3.md).

The page is executable. CI runs every command block below, in order, in a fresh
directory, under `bash -eu -o pipefail` (`tests/quickstart_test.py`), and
compares what each block prints with the output shown after it, byte for byte.
One substitution is made first: the value of `assessment` reads `…` here. It
names the exact assessment, which includes the identity of the installed
engine's code, so it differs between installs.

Install it with `pip install --pre warrant-graph` (an alpha; Python 3.11 or
later; the only dependency is `cryptography`), or `pip install .` from a checkout.

## The four kinds of record

| Kind | Says |
| --- | --- |
| `schema` | the rules of one record schema: its fields, its states and the guard each state needs |
| `entity` | one version of a thing (an obligation, a claim, a pull request head) in a lineage |
| `attest` | an actor's statement about one record: an acceptance, a replay result |
| `challenge` | a counterexample or objection against one record |

Every record names its kind, actor, time, schema, the version it succeeds
(`lineage`), the records and blobs it rests on (`refs`) and its `guard`: who
must attest it before it counts.

## 1. A store, two signers, a trust and a profile

```sh setup
warrant init --store store
printf '%064x\n' 1 > alice.key
printf '%064x\n' 2 > bob.key
warrant trust --trust trust.json --bind alice=alice.key --bind bob=bob.key > /dev/null
cat > profile.json <<'EOF'
{"warrant": "profile/3", "roles": {"schema/author": ["alice"], "roadmap/acceptor": ["bob"]}}
EOF
```

```output
{
 "store": "store"
}
```

The trust binds each key to its actor and authorizes nothing. The profile is
this reader's own: alice may write schemas, bob accepts roadmap work. Another
reader with another profile gets other verdicts from the same bytes.

## 2. The schemas

`bootstrap` files the five schemas this repository uses (claims, goals,
obligations, pull request heads, findings) as alice. A schema counts only when
enough `schema/author` actors stand behind it (here one).

```sh bootstrap
warrant bootstrap --store store --actor alice --key alice.key --trust trust.json --at 1000 | python3 -c 'import json, sys; print(len(json.load(sys.stdin)["schemas"]), "schemas")'
```

```output
5 schemas
```

## 3. An obligation, and the version that closes it

alice owes something. Its first version is `open`; the closing version, `done`,
carries the guard `obligation@1` gives that state, which `put` takes from the
schema when none is named: one attest by a `roadmap/acceptor` with
`{"verdict": "accept"}`. `--id` prints the new record's id alone; `show` says
where a record stands, in plain words.

```sh obligation
o=$(warrant put --store store --actor alice --key alice.key --trust trust.json --at 1010 --id --kind entity --schema obligation@1 '{"state": "open", "statement": "the quickstart runs", "serves": []}')
d=$(warrant put --store store --actor alice --key alice.key --trust trust.json --at 1020 --id --kind entity --schema obligation@1 --lineage "$o" '{"state": "done", "statement": "the quickstart runs", "serves": []}')
warrant show --store store --trust trust.json --profile profile.json "$d" | tail -n +2
```

```output
  statement: the quickstart runs
  lineage 2d052f78ef3c: open, ELIGIBLE (of version 2d052f78ef3c, the one in force; this version is not)
  guard: PENDING, waits for 1 attest(s) by roadmap/acceptor matching {"verdict":"accept"}
  grounded: no: it, or something it rests on, is not yet effective and ELIGIBLE
```

The lineage is still `open`: the closing version is its leaf, but it is not
effective until its guard is met.

## 4. The acceptance

```sh accept
warrant attest --store store --actor bob --key bob.key --trust trust.json --at 1030 "$d" > /dev/null
warrant show --store store --trust trust.json --profile profile.json "$d" | tail -n +2
```

```output
  statement: the quickstart runs
  lineage 2d052f78ef3c: done, ELIGIBLE (this version)
  guard: MET; accepted by bob
  grounded: yes
  files: its acceptance names none, so no later edit of a file makes it STALE (`warrant attest --file PATH` names one)
```

alice could not have done this herself: the version's own actor never meets its
guard.

## 5. A challenge

bob finds the work wrong after all. A challenge by an actor holding a role of
the version's guard counts, and while it stands the lineage cannot be relied on.
It does not rewrite the guard's verdict: the closure stays `done`, its reliance
drops.

```sh challenge
warrant put --store store --actor bob --key bob.key --trust trust.json --at 1040 --kind challenge --ref "$d" "{\"target\": \"$d\", \"statement\": \"the quickstart fails on Python 3.10\"}" > /dev/null
warrant show --store store --trust trust.json --profile profile.json "$d" | tail -n +2
```

```output
  statement: the quickstart runs
  lineage 2d052f78ef3c: done, CHALLENGED (this version)
  guard: MET; accepted by bob
  grounded: no: it, or something it rests on, is not yet effective and ELIGIBLE
  challenged by bob (counted): the quickstart fails on Python 3.10
```

alice answers with a new version; once bob accepts it, the challenge no longer
stands (docs/V3.md §5).

## 6. The whole report

`assess` without `--lineage` prints the whole report: the snapshot digest, every
lineage, every version's guard, every challenge, the rejected lines, the actor
chains and the graph. `completeness` is always `UNATTESTED`: nothing shows that
the store holds every record that exists.

```sh report
warrant assess --store store --trust trust.json --profile profile.json | python3 -c 'import json, sys; r = json.load(sys.stdin); print(json.dumps({k: r[k] for k in ("assessment", "basis", "canonical", "completeness")}))'
```

```output
{"assessment": "…", "basis": {"MIGRATED": 0, "SIGNED": 9}, "canonical": true, "completeness": "UNATTESTED"}
```

## Next

- The rules, normatively: [docs/V3.md](docs/V3.md).
- In a repository of your own, from `warrant init` to the first accepted work: [docs/AGENT.md](docs/AGENT.md#in-your-own-repository-to-the-first-accepted-work).
- Agents: `warrant-agent-mcp` serves the same operations over MCP ([docs/AGENT.md](docs/AGENT.md)).
- How this repository runs on its own records: [docs/REPOSITORY.md](docs/REPOSITORY.md).
