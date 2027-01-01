# Warrant over in-toto and Sigstore

Warrant does not sign artifacts in a way of its own for the rest of the world to learn. An acceptance, the record that
says "actor A accepted version V", goes out as an **in-toto attestation**: a Statement v1 in a DSSE envelope, the
format Sigstore's tools, in-toto's libraries and witness already read. What Warrant adds sits above it: guards, roles,
lineages, challenges, and a reader's own judgement of a store. `warrant/intoto.py`; the commands are `warrant intoto`.

```sh
warrant intoto export ID... --key SEED [--out FILE]     # or --all: every signed acceptance of the store
warrant intoto verify FILE --receiver .warrant/v3.json  # or --signer HEX: exit 0 verified, 1 refused
warrant intoto blob ID > target.json                    # the target record's canonical bytes (the subject's blob)
warrant intoto records ID... [--out FILE]               # or --all: the lines that are attestations already (record-v1), with no key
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

A second version is a [draft](intoto/acceptance-v2.md): it says in the predicate itself what an acceptance does not establish, writes the time as RFC 3339 does and ignores a
member it does not know. `verify` reads both; `export` writes version 1 unless `--draft-v2` is given.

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
  the key is the one that receiver binds to that actor (`actor_key_bound`, refusal `UNBOUND`), and has not ended without naming this
  acceptance (refusal `ENDED`, docs/V3.md §10).

A migrated record has no signature (`sig: null`); it is not exported (`ACTOR_SIG`): nothing would vouch for it but the
exporter.

## The record itself: `record-v1`

<a id="record-v1"></a>

`predicateType`: **`https://github.com/s0fractal/warrant/blob/master/docs/INTOTO.md#record-v1`** (this section).

`acceptance-v1` wraps a record that was signed in another way, so somebody has to sign the wrapping. A line whose signature is of
the form `dsse` (docs/V3.md §2) needs no wrapping: its actor signed the in-toto statement of the record. That statement is

```json
{"_type": "https://in-toto.io/Statement/v1", "predicate": R, "predicateType": "…#record-v1", "subject": [S…]}
```

in RFC 8785 bytes, where R is the record, whole, and nothing else. The subjects follow from R:

- `{"name": "warrant:<id>", "digest": {"sha256": "<id>"}}`, where `<id>` is `body.target` of an `attest` or a `challenge`, and the record's own id otherwise:
  an acceptance is about what it accepts.
- before it, for an `entity` whose `body.commit` is 40 lowercase hex digits, `{"name": "git:<commit>", "digest": {"gitCommit": "<commit>"}}`, with `gitTree` too when
  `body.tree` is such a string.

The envelope is `payloadType` `application/vnd.in-toto+json`, that payload, and one signature, the actor's own: `keyid` is the line's `key`, `sig` its
`dsse`. Whoever holds the line builds the same envelope, byte for byte, so the store keeps the line and not the envelope: the
same 2752 signed records take 6.7 MB as envelopes, in BASE64 a person cannot read or search, and 4.5 MB as lines (this store, 2026-12-25).

Lines and the envelopes they are: [`docs/intoto/vectors/record-v1.json`](intoto/vectors/record-v1.json).

A verifier (`warrant intoto verify` knows such an envelope by its `predicateType`) checks that R is a record, that the payload is the statement R makes, byte
for byte, and that a signature is by a key it was given or, with `--receiver`, by one the receiver binds to R's actor (for an actor
`key:<public key>`, that key).

No release writes the form yet. Readers come first: an older release rejects such a line, so a store turns to it when those who read it have the new one.
Nothing is migrated: DSSE signs other bytes than the old form does, nobody can sign them for another actor, and an old line stays as good as it was.

## What verifies with what

Each line was run on this repository's vectors (`python3 tests/intoto_interop.py`; versions and output of a run over both formats: [runs/2027-01-01.txt](intoto/runs/2027-01-01.txt)). `warrant intoto verify`,
securesystemslib, in-toto-attestation and cosign were also run on all 192 signed acceptances of this repository's
store as of 2026-12-24 (`warrant intoto export --all`, an exporter key of no actor): all 192 verified. On 2026-12-25 in-toto-golang's
verifier, go-witness and cosign 3.1.7 were run on all 214 there were then: all verified.

| Tool | What it checks | Result |
| --- | --- | --- |
| `warrant intoto verify` | envelope, statement, predicate derived from its records, the actor's signature, subjects; with `--receiver`, the actor's key binding | verified; each of the 155 refusals in the vectors refused with its code |
| [securesystemslib](https://github.com/secure-systems-lab/securesystemslib) `dsse.Envelope.verify` with an `ed25519` `SSlibKey` | the DSSE signature | verified; refuses another key and a changed payload |
| [in-toto](https://github.com/in-toto/in-toto) `models.metadata.Envelope` | reads the payload as a Statement v1 | read |
| [in-toto-attestation](https://github.com/in-toto/attestation) `v1.Statement.validate()` | the Statement v1 and its resource descriptors | valid |
| [cosign](https://github.com/sigstore/cosign) v2.6 `verify-blob-attestation --key KEY.pem --type <predicateType> --insecure-ignore-tlog=true BLOB` | the DSSE signature under an Ed25519 PEM key, and that the blob's SHA-256 is a subject | verified with `BLOB` = `warrant intoto blob <target>`; refuses another blob and a changed payload |
| cosign v3.1 `verify-attestation --key KEY.pem --type <predicateType> --insecure-ignore-tlog=true IMAGE@sha256:<target>` | the DSSE signature, and that the image's digest is a subject | verified; refuses another key, another type, a changed payload and another image |
| [in-toto-golang](https://github.com/in-toto/in-toto-golang) v0.11: the DSSE verifier it uses (go-securesystemslib), with `Statement.Validate()` of in-toto's Go bindings | the DSSE signature, the Statement v1, the subject's digest | verified; refuses another key, a changed payload and another subject |
| [go-witness](https://github.com/in-toto/go-witness) v0.12, the library of witness: `dsse.Envelope.Verify` | the same | the same |

**An image that is a record.** `cosign verify-attestation` reads what is attached to an image in a registry. A record is not an image, but its id
is the SHA-256 of its canonical bytes, and a registry names a manifest by the SHA-256 of its bytes: put the bytes of `warrant intoto blob
<target>` into a registry as a manifest, `cosign attach attestation --attestation ENVELOPE.json IMAGE@sha256:<target>`, and the two digests are
one. The test does so in a registry that lives in memory on the machine that runs it.

**Three bounds, each held by a case of the test**, so a version that lifts one is noticed:

- The command `witness verify` weighs a policy over collections of witness's own predicate type and refuses every other statement, whoever wrote
  it (`predicate type is not a collection predicate type`). What verifies an acceptance is its library.
- in-toto-golang's `LoadMetadata` takes a link or a layout and no other statement.
- securesystemslib, in Python and in Go, passes over a signature whose `keyid` is not the id its key was given under, and the Go one makes an id of its own for a key
  given under none. Give it the key under Warrant's id (the SHA-256 of the 32 bytes of the public key). cosign and go-witness try the key whatever
  its id.

**A stored line as it stands** (`record-v1`): the same cases over [`docs/intoto/vectors/record-v1.json`](intoto/vectors/record-v1.json), where the signer is the
actor and nobody exported anything, have the same results in every tool above (`python3 tests/intoto_interop.py docs/intoto/vectors/record-v1.json`, 2026-12-25).

`--insecure-ignore-tlog=true` because nothing here is uploaded to a transparency log: cosign then warns and verifies
against the key alone. An Ed25519 public key in PEM is the 12 bytes `302a300506032b6570032100` and the 32-byte key,
base64 (RFC 8410).

Not tried: the in-toto JavaScript library.

## What stays Warrant's

in-toto has no guard, role, lineage, quorum or challenge, and an envelope carries one record and its target, not a
store. So an envelope says **that** an actor accepted a version, never **that the acceptance counts**: whether the actor
holds a role the receiver's guard names, whether a counted challenge stands, whether the version is the effective one,
is an assessment of the whole store under a receiver (`warrant status`, docs/V3.md). `verify` names this in its output
(`NOT ESTABLISHED`, once under its lines; `not_established` of each answer with `--json`).

Not done here, each a decision of its own:

- **A certificate in place of an actor's key.** No acceptance counts by a Fulcio certificate: a receiver's trust names keys. A person's keyless
  signature would also put that person's address in a public log for good. What this repository signs so, releases and the daily file of records, names
  the workflow and nobody ([TLOG.md](TLOG.md)).
- **A predicate for challenges.** A counted challenge (`finding@1`) maps as naturally (subject: the record it objects
  to); it is the next predicate, `challenge-v1`, when a consumer of it exists.
- **Reading an in-toto attestation into a store.** The other direction: an envelope from elsewhere becoming a Warrant
  record a guard may count.
