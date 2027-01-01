# A record shown to a transparency log

A store cannot say what was taken out of it, and Git says it only while the history is whole. A log run by somebody else can: it only
grows, and it signs what it holds. If a record was shown to such a log and the log's answer was kept, the record cannot be made never to
have been there.

The log is [Rekor 2](https://github.com/sigstore/rekor-tiles). Nothing here depends on one: with no proofs every answer of every command is what
it was, and a proof never makes a record count.

## What is shown

Rekor 2 takes neither a DSSE envelope nor a plain Ed25519 signature (it takes Ed25519ph, ECDSA and RSA), only a digest and a signature of it:
`hashedrekord` 0.0.2. The digest is the SHA-256 of the DSSE pre-authentication encoding of the record's `record-v1` statement
([INTOTO.md](INTOTO.md)), which is how Rekor's client guide says an attestation is logged. Anyone who holds the record computes it,
in whichever form the record is signed. The signature is by a P-256 key made for the one entry and thrown away: the log requires one, and
no reader here looks at it.

So a log learns a digest and a key nobody has seen before. It learns no text, no actor and none of our keys. It learns the time and the address it was asked
from, as any server does, and whoever holds a record can find that it was shown.

## The file of proofs

One JSON object to a line:

```
{"entry": what the log answered, "line": the stored line, {record, sig}}
```

`entry` is a `TransparencyLogEntry` as Rekor gives it. Of it, `canonicalizedBody`, `logIndex`, `inclusionProof.hashes` and
`inclusionProof.checkpoint.envelope` are read; the size and the root are taken from the signed checkpoint, never from the members beside it. The whole line is kept so that a
lost record is still at hand. Keep the file where whoever can cut the store cannot cut the file too: in the repository it is one more thing to rewrite.

Whose logs are believed is the reader's own file:

```json
{"warrant": "logs/1", "logs": {"log.example": "<the log's Ed25519 public key, 64 hex digits>"}}
```

A name is the one the log signs its checkpoints with. The key of the public log is in Sigstore's trusted root.

## Reading

```
warrant verify PACKAGE --config V3JSON --shown PROOFS --logs LOGS
warrant status --shown PROOFS --logs LOGS
```

Each proof is checked offline (`warrant/tlog.py`): the entry's digest is this record's; the checkpoint is signed by a log of LOGS under its key;
the entry's bytes lie at the index it names in the tree of that checkpoint. Otherwise the answer says which line and why, by one of `LINE`,
`ENTRY`, `DIGEST`, `LOG`, `CHECKPOINT`, `INCLUSION`.

`verify` then says which records of the package a log was shown, and names a verdict, a challenge or a later version that a log was shown, that a key of
your trust signed, that speaks of a record of the package, and that the package leaves out. One the package brings with its signature
changed, or without the schema it is read under, weighs nothing, so it is named too, with the reason. Such a package is not relied on. `status` names every such record that the
store, its sources and their archives lack.

## Showing

```
python -m warrant_agent.tlog show ID... --log URL --logs LOGS --out PROOFS
python -m warrant_agent.tlog show --accepts --log URL --logs LOGS --out PROOFS
```

No log has a default and nothing calls this by itself. A log that is not on this machine is asked only over https and with `--irrevocable`: what a public log
has taken nobody can take back. This repository has shown no single record to one; its owner decides whether it will.

To try it on your own machine, with [rekor-tiles](https://github.com/sigstore/rekor-tiles) and a key of your own:

```
go build -o rekor ./cmd/rekor-server/posix
./rekor serve --http-port 3900 --hostname log.local --storage-dir DIR --signer-filepath KEY.pem --checkpoint-interval 200ms
python -m warrant_agent.tlog show --accepts --log http://127.0.0.1:3900 --name log.local --logs logs.json --out shown.jsonl
```

Done once on 2026-12-25 with rekor-tiles at a529afe: all 218 signed acceptances of this repository's store were shown and every answer held. In a throwaway clone one of
them, at the head of its writer's chain, was cut and the history written anew without it. `warrant status` said that nothing was missing, by Git; with
the proofs it named the record. The answers in `tests/vectors/tlog.json` come from that server.

## The whole file, signed in public once a day

`.github/workflows/anchor.yml` signs the bytes of `.warrant/records.jsonl` on master, and of the store that anchors it, with no kept key: Sigstore's
public Fulcio certifies the workflow for ten minutes, and its log keeps the certificate and the digest. Each release's files are signed so too, by PyPI's
publishing. The certificate names the repository, the workflow and the commit, and no person.

```
git checkout COMMIT          # one a run was of: gh run list -R s0fractal/warrant --workflow anchor.yml --json headSha,createdAt
gh attestation verify .warrant/records.jsonl --repo s0fractal/warrant --signer-workflow s0fractal/warrant/.github/workflows/anchor.yml
```

An answer says that this workflow signed exactly these bytes, and when. A copy made for one reader alone has no such answer, unless it was signed in
public like the others. It says nothing of a file between two runs, and whoever can change master can change what the workflow signs, though not what it signed.

## What a proof does not say

- **When.** Rekor 2 gives no time. An index orders entries of one log, and no more. A time is an anchor's (V3.md §16).
- **That everybody is shown the same tree.** A log could keep two. Its witnesses' cosignatures exist for that, and are passed over here.
- **That a checkpoint seen later grew from this one.** Consistency between two checkpoints is not checked.
- **That nothing else is missing.** Only what was shown can be missed.
- **That the record counts, or is true.** That is an assessment of the store under your own trust.
- **Anything about a shard of Rekor 1**, or a log whose key is not Ed25519.
