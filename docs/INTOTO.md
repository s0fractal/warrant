# Warrant over in-toto and Sigstore

Warrant does not sign artifacts in a way of its own for the rest of the world to learn. An acceptance, the record that
says "actor A accepted version V", goes out as an **in-toto attestation**: a Statement v1 in a DSSE envelope, the
format Sigstore's tools, in-toto's libraries and witness already read. What Warrant adds sits above it: guards, roles,
lineages, challenges, and a reader's own judgement of a store. `warrant/intoto.py`; the commands are `warrant intoto`.

```sh
warrant intoto export ID... --key SEED [--out FILE]     # or --all: every signed acceptance of the store
warrant intoto verify FILE --receiver .warrant/v3.json  # or --signer HEX: exit 0 verified, 1 refused
warrant intoto blob ID > target.json                    # the target record's canonical bytes (the subject's blob)
```

The files named on the command line (an envelope file, `--receiver`, `--store`, `--out`) lie inside the current
directory, as every `warrant` command's do; the seed lies outside the repository.

## The predicate: `acceptance-v1`

<a id="acceptance-v1"></a>

The specification, all an implementation needs: **[`docs/intoto/acceptance-v1.md`](intoto/acceptance-v1.md)**. What follows here is an introduction.

`predicateType`: **`https://github.com/s0fractal/warrant/blob/master/docs/INTOTO.md#acceptance-v1`** (this section).
JSON Schema: [`docs/intoto/acceptance-v1.schema.json`](intoto/acceptance-v1.schema.json). Conformance vectors:
[`docs/intoto/vectors/acceptance-v1.json`](intoto/vectors/acceptance-v1.json).

```json
{
  "_type": "https://in-toto.io/Statement/v1",
  "subject": [
    {"name": "git:s0fractal/warrant@4c316d7a…", "digest": {"gitCommit": "4c316d7a…", "gitTree": "67e43e45…"}},
    {"name": "warrant:record:5f79db00…", "digest": {"sha256": "5f79db00…"}}
  ],
  "predicateType": "https://github.com/s0fractal/warrant/blob/master/docs/INTOTO.md#acceptance-v1",
  "predicate": {
    "warrant": "3", "verdict": "accept",
    "acceptance": "<the attest record's id>", "actor": "codex", "actorKey": "<Ed25519 public key, hex>", "at": 1794616654,
    "target": "<the accepted record's id>", "schema": "pr-head@1", "lineage": "<its lineage root>",
    "repository": "s0fractal/warrant",
    "record": {"record": {"…": "the acceptance as stored"}, "sig": {"key": "<sha256 of actorKey>", "ed25519": "…"}},
    "targetRecord": {"…": "the accepted record as stored"}
  }
}
```

Every member but `record`, `targetRecord` and `repository` is derived from the two records. A verifier recomputes them
and refuses a predicate that says anything else, so the summary members are there for a reader's convenience and a
policy engine's matching, never as a second source.

### How the terms map

| Warrant | in-toto |
| --- | --- |
| the accepted record (a version: `pr-head@1`, `claim@1`, …) | `subject` `warrant:record:<id>`, digest `sha256` = the record's id. A Warrant id **is** the SHA-256 of the record's RFC 8785 bytes, so this is a true content digest: the blob is `warrant intoto blob ID` |
| the commit a `pr-head@1` version names (`body.commit`, `body.tree`) | a second `subject` `git:<repository>@<commit>`, digest `gitCommit` (and `gitTree`) |
| the acceptance (an `attest` of verdict `accept`) | the `predicate`, with the stored line whole |
| the actor's signature (Ed25519 over `warrant-sig-v3:` and the record id) | carried inside the predicate, checked by a Warrant-aware verifier |
| whoever exports the store | the DSSE signer (`keyid` = SHA-256 of the Ed25519 public key, Warrant's key id) |
| the payload | the statement's RFC 8785 bytes, `payloadType` `application/vnd.in-toto+json`: the same acceptance always gives the same envelope |

### Two signatures

DSSE signs a pre-authentication encoding of the payload; a Warrant record's signature is over its id. They are
different messages, so one signature cannot be both. The envelope is signed by the **exporter**, and the actor's own
signature travels inside it:

- **First person.** When the exporter's key is the actor's (an actor exporting its own acceptance), any in-toto tool
  that holds the actor's public key has the whole claim. `warrant intoto verify` says `first_person: true`.
- **A store's export.** Otherwise the envelope says "this acceptance is in the exporter's store". A reader who does not
  trust the exporter still checks the actor's signature offline (`verify` does, always), and with `--receiver` that
  the key is the one that receiver binds to that actor (`actor_key_bound`, refusal `UNBOUND`).

A migrated record has no signature (`sig: null`); it is not exported (`ACTOR_SIG`): nothing would vouch for it but the
exporter.

## What verifies with what

Each line was run on this repository's vectors (`python3 tests/intoto_interop.py`). `warrant intoto verify`,
securesystemslib, in-toto-attestation and cosign were also run on all 192 signed acceptances of this repository's
store as of 2026-12-24 (`warrant intoto export --all`, an exporter key of no actor): all 192 verified.

| Tool | What it checks | Result |
| --- | --- | --- |
| `warrant intoto verify` | envelope, statement, predicate derived from its records, the actor's signature, subjects; with `--receiver`, the actor's key binding | verified; each of the 148 refusals in the vectors refused with its code |
| [securesystemslib](https://github.com/secure-systems-lab/securesystemslib) `dsse.Envelope.verify` with an `ed25519` `SSlibKey` | the DSSE signature | verified; refuses another key and a changed payload |
| [in-toto](https://github.com/in-toto/in-toto) `models.metadata.Envelope` | reads the payload as a Statement v1 | read |
| [in-toto-attestation](https://github.com/in-toto/attestation) `v1.Statement.validate()` | the Statement v1 and its resource descriptors | valid |
| [cosign](https://github.com/sigstore/cosign) v2.6 `verify-blob-attestation --key KEY.pem --type <predicateType> --insecure-ignore-tlog=true BLOB` | the DSSE signature under an Ed25519 PEM key, and that the blob's SHA-256 is a subject | verified with `BLOB` = `warrant intoto blob <target>`; refuses another blob and a changed payload |

`--insecure-ignore-tlog=true` because nothing here is uploaded to a transparency log: cosign then warns and verifies
against the key alone. An Ed25519 public key in PEM is the 12 bytes `302a300506032b6570032100` and the 32-byte key,
base64 (RFC 8410).

Not tried: in-toto-golang and witness (no Go policy run here), the in-toto JavaScript library.

## What stays Warrant's

in-toto has no guard, role, lineage, quorum or challenge, and an envelope carries one record and its target, not a
store. So an envelope says **that** an actor accepted a version, never **that the acceptance counts**: whether the actor
holds a role the receiver's guard names, whether a counted challenge stands, whether the version is the effective one,
is an assessment of the whole store under a receiver (`warrant status`, docs/V3.md). `verify` names this in its output
(`not_established`).

Not done here, each a decision of its own:

- **Keyless signing and Rekor.** Signing with a Fulcio certificate and uploading to Rekor would publish an account's
  identity and the attestation in a public log: an act in the owner's name, not taken by an agent.
- **A predicate for challenges.** A counted challenge (`finding@1`) maps as naturally (subject: the record it objects
  to); it is the next predicate, `challenge-v1`, when a consumer of it exists.
- **Reading an in-toto attestation into a store.** The other direction: an envelope from elsewhere becoming a Warrant
  record a guard may count.
