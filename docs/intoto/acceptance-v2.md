# The in-toto predicate `acceptance`, version 2: a draft

**Draft.** Nothing is exported in it unless `warrant intoto export --draft-v2` asks; `warrant intoto verify` reads it beside version 1. Until it is offered to
in-toto's registry (SIG-8, which waits for the owner's word) it may change, and then its type's address changes with it.

It is [`acceptance-v1`](acceptance-v1.md), read whole with these four differences and no other. Terms, envelope, records, codes and the order of the checks are that document's.

1. **The type.** `predicateType` is `https://s0fractal.github.io/warrant/acceptance/v2-draft`. The address is a name; nobody has to fetch it. The final one names no branch and no file.
2. **The time.** In place of `at` the predicate has `acceptedAt`: `R.at` as RFC 3339 writes it, `YYYY-MM-DDThh:mm:ssZ`, in UTC, with no fraction. It is what A wrote, not a proven
   time. Where `R.at` is more than 253402300799 (9999-12-31T23:59:59Z) no such string exists, and the envelope is refused with `PREDICATE`. Inside the record the time stays
   the integer A signed.
3. **What it does not say, said in it.** The predicate has a thirteenth member, `notEstablished`, exactly this string:

   > What this document does not say: whether the acceptance counts. Whether the actor holds a role the reader asks for, whether enough others accepted, whether an objection stands, and whether a later version replaced this one are judged over the whole store, not from this document.

   Like the other derived members it is compared, and another string is refused with `PREDICATE`. The words do not reliably
   reach a reader: in three runs of [`experiments/export-read`](../../experiments/export-read/RESULTS.md) small local models took version 1 for more than it says in 132 of 252 answers, and this one
   still in 79 of 252. Who relies on an acceptance asks the store (`warrant verify`), whatever the document says of itself.
   One thing the string leaves out, because its words are kept as they were tried: two actors are not shown to be two hands. Whoever holds the keys of both can sign as both
   ([TRUST.md](../TRUST.md)), so two acceptances are two independent words only where the reader knows it from elsewhere.
4. **Members it does not name.** Checks 4 and 8 ask that the thirteen members are there and are right. Another member of the predicate is ignored, as in-toto's parsing rules
   ask, so a later minor version may add one. Version 1 refuses it. What A signed stays closed: another member in `record`, in its signature or in `targetRecord` is refused as before.
   A member added later must follow in-toto's monotonic principle: a reader that ignores it never allows what a reader that knows it would deny.

Vectors: [`vectors/acceptance-v2-draft.json`](vectors/acceptance-v2-draft.json): version 1's, wherever the predicate can be said in this version, and those the four differences
decide. JSON Schema: [`acceptance-v2.schema.json`](acceptance-v2.schema.json) (the shape alone).

## Beside the types in the registry

Read on 2026-12-28 at in-toto/attestation `main`:

- **Simple Verification Result** says that a verifier checked an artifact against policies and which properties held. The word is the verifier's, who signs the envelope, and
  nothing in it lets a reader check the evaluation again. An acceptance carries the word of the one who accepted, under that one's own signature, whoever made the envelope.
- **SLSA Verification Summary** is the same for SLSA levels.
- **Test Result** says what a test run gave. An acceptance says that somebody named took a version, which no run gives.

Where an evaluation of a policy is all a reader needs, those are the right types and this one adds nothing.

## Not decided

- the final address, and whether it is in in-toto's namespace: theirs to give;
- whether the subject `warrant:record:…` is of use to a reader who knows no Warrant, or the commit alone should be the subject where there is one;
- a reader outside this project: there is none yet.
