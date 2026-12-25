# The in-toto predicate `acceptance-v1`

One statement: **actor A accepted the record T**, with A's own signature inside. This document is all an implementation needs: it
defines the type, every field, the checks of a verifier and their order. Vectors: [`vectors/acceptance-v1.json`](vectors/acceptance-v1.json);
JSON Schema: [`acceptance-v1.schema.json`](acceptance-v1.schema.json) (it states the shape alone; the rules below decide).
MUST, MUST NOT and MAY are RFC 2119's.

- `predicateType`: `https://github.com/s0fractal/warrant/blob/master/docs/INTOTO.md#acceptance-v1`, compared byte for byte.
- The meaning of `acceptance-v1` never changes. A change that alters which envelopes verify, or which code one is refused with, is a
  new type (`acceptance-v2`).

## 1. Terms

- **hexN**: a string of exactly N characters, each `0`-`9` or `a`-`f` (lower case; a trailing newline makes it another string).
- **canon(v)**: the RFC 8785 (JCS) bytes of a JSON value. It exists only for values made of objects, arrays, strings, `true`, `false`,
  `null` and **integers** from -(2^53-1) to 2^53-1, nested at most 256 deep, with no lone surrogate in a string or a member name. Members are ordered by the UTF-16 code units of their names, and a
  character outside ASCII is written as itself, in UTF-8, not as a `\u` escape. A number
  written with a fraction or an exponent (`1.0`, `1e3`) is no integer here. A value outside this domain **has no canonical bytes**.
- **Same**: two values are the same when both have canonical bytes and these are equal. `1` and `true` are not the same.
- **id(record)**: the lower-case hex SHA-256 of canon(record).
- **key id**: the lower-case hex SHA-256 of the 32 raw bytes of an Ed25519 public key.
- **A signature verifies** under a public key when the key is a hex64 that is no weak key, and RFC 8032 Ed25519 verification succeeds. A
  **weak key** is one of the small-order points or one whose y coordinate (the 255 low bits, little-endian) is 2^255-19 or more:
  `0000000000000000000000000000000000000000000000000000000000000000`,
  `0000000000000000000000000000000000000000000000000000000000000080`,
  `0100000000000000000000000000000000000000000000000000000000000000`,
  `0100000000000000000000000000000000000000000000000000000000000080`,
  `26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05`,
  `26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc85`,
  `c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a`,
  `c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa`,
  `ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f`,
  `ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff`.

## 2. The envelope

A DSSE v1 envelope: `{"payloadType": "application/vnd.in-toto+json", "payload": BASE64, "signatures": [{"keyid": ..., "sig": BASE64}, ...]}`.
BASE64 is RFC 4648 section 4, the standard alphabet with padding, and no other character. What a signature signs is
`"DSSEv1 " + len(payloadType) + " " + payloadType + " " + len(payload) + " " + payload`, over the decoded payload; the lengths are in bytes, in
decimal. The payload is an in-toto Statement v1 as JSON in UTF-8. Whoever exports the acceptance signs the envelope; this need not be A.

## 3. The statement

`_type` is `https://in-toto.io/Statement/v1`. `predicate` has exactly these twelve members, each derived from `record` and `targetRecord`:

| member | value |
| --- | --- |
| `record` | `{"record": R, "sig": S}`, exactly these two: the acceptance R as stored, and its actor's signature S |
| `targetRecord` | T, the accepted record as stored |
| `actorKey` | the Ed25519 public key S verifies under, hex64 |
| `repository` | a string with canonical bytes (no lone surrogate): the name the exporter's store gives itself. Data, not an identity |
| `warrant` | `"3"` |
| `verdict` | `"accept"` |
| `acceptance` | id(R) |
| `actor` | `R.actor` |
| `at` | `R.at` |
| `target` | `R.body.target` |
| `schema` | `T.schema` |
| `lineage` | `target` where `T.kind` is `"entity"` and `T.lineage` is `null` (a first version is the root of its own lineage); in every other case `T.lineage`, whatever it is: an id for a later version, `null` for a record that is no entity |

`subject` is an array, sorted by `name`, of exactly:

1. `{"name": "warrant:record:" + target, "digest": {"sha256": target}}`;
2. only where `T.kind` is `"entity"` and `T.body.commit` is a hex40: `{"name": "git:" + repository + "@" + commit, "digest": {"gitCommit": commit}}`,
   and `"gitTree": T.body.tree` in that digest where `T.body.tree` is a hex40.

## 4. A record

A record is well formed when it has canonical bytes and every line holds:

- it is an object of exactly ten members: `warrant`, `kind`, `actor`, `at`, `prev`, `schema`, `lineage`, `refs`, `guard`, `body`;
- `warrant` is `"3"`; `kind` is `"schema"`, `"entity"`, `"attest"` or `"challenge"`;
- `actor` is a string of 1 to 200 code points in Unicode NFC, each assigned in Unicode 14.0.0, with no control character (category Cc) and no
  space (Zs, Zl, Zp) as its first or last;
- `at` is an integer, 0 or more (`true` is none);
- `prev` and `lineage` are each `null` or a hex64;
- `refs` is an array of hex64, strictly ascending (sorted, none twice);
- `body` is an object, and canon(body) is at most 16384 bytes;
- `guard` is `null` or an object of exactly `quorum` (an integer, 0 or more), `roles` (an array of strings, each as `actor`, strictly ascending by
  code point), `match` (an object) and `requires` (an array of hex64, strictly ascending);
- `schema` is `null` or a string of 1 to 100 code points; it is `null` where `kind` is `"schema"`, and not `null` where `kind` is `"entity"`;
- where `kind` is `"attest"` or `"challenge"`: `body.target` is a hex64 that is one of `refs`, and `lineage` and `guard` are `null`.

## 5. What a verifier does

Input: an envelope; the public keys the caller accepts as its signer (`signers`); and, where the caller has one, a receiver's trust, an
object `{"warrant": "trust/3", "keys": {ACTOR: [KEY, ...]}}` that binds to each actor's name its public keys (hex64). With no `signers`, every key
under `keys` is one. The checks run in this order, and the first that fails
refuses with its code. A verifier MUST answer with a code for every input: no input may stop it.

0. `RECEIVER`, only with a trust: it is an object of exactly `warrant`, which is `"trust/3"`, and `keys`, an object each of whose names is as `actor` in
   section 4 and each of whose values is an array of hex64, strictly ascending. A trust that is anything else is no trust: it MUST NOT be read as an
   absent one.
1. `ENVELOPE`: the envelope is an object, and, read from bytes, JSON in which no object names a member twice (two readers would verify two payloads); `payloadType` is the string of section 2; `payload` is BASE64; `signatures` is an array that is not empty.
2. `SIGNATURE`: there is at least one signer, and one of `signatures` verifies under one of the signers. The signatures are tried in order until one
   does; one tried whose `sig` is absent or no BASE64 is refused as `ENVELOPE`. `keyid` is a hint: it MUST NOT decide anything. Members of
   the envelope or of a signature that this document does not name are ignored.
3. `STATEMENT`: the payload is JSON in UTF-8 with no byte order mark (`NaN` and `Infinity` are no JSON); no object in it, at any depth, names a member
   twice; it is an object; `_type` is as in section 3; `predicateType` is this type. Other members of the statement beside `subject` and
   `predicate` are ignored. The payload need not be in canonical form.
4. `PREDICATE`: `predicate` is an object of exactly the twelve members.
5. `RECORD`: `record` is an object of exactly `record` and `sig`; R is well formed (section 4), of kind `attest`, and `R.body.verdict` is `"accept"`.
   (The depth check of R is in step 7, after its signature.)
6. `ACTOR_SIG`: S is an object of exactly `key` and `ed25519`; `ed25519` is a hex128 that verifies under `actorKey` over the 15 ASCII bytes
   `warrant-sig-v3:` followed by the 32 raw bytes of id(R); `key` is the key id of `actorKey`.
7. `TARGET`: T is well formed, and id(T) is `R.body.target`. Then `RECORD` again: R, three levels down as the statement holds it
   (`{"predicate": {"record": {"record": R}}}`), has canonical bytes; and `TARGET`: T, two levels down (`{"predicate": {"targetRecord": T}}`),
   has. A record near the depth limit of section 1 has canonical bytes of its own and none once a statement carries it, so no statement can be
   exported for it, and none verifies.
8. `PREDICATE`: `repository` is a string with canonical bytes (a lone surrogate refuses here, whatever the target), and each of the other members is the same as the value section 3 derives.
9. `SUBJECT`: `subject` is the same as the array section 3 derives.
10. `UNBOUND`, only with a trust: `actorKey` is one of the keys the trust binds to `actor`.

Then the envelope is verified.

## 6. What it does not say

That the acceptance **counts**. Whether A holds a role the receiver asks for, whether enough others accepted, whether an objection stands against T,
or whether a later version replaced it, is judged over a whole store under the receiver's own rules. `at` is what A wrote, not a proven time.
Without a trust, that `actorKey` belongs to the one named `actor` is the exporter's word alone.
