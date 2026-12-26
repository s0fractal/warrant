# The readings of ACC-3, as they come

[PLAN.md](PLAN.md) was registered first (`effe7628`). `claude.jsonl` holds each result as `reader.py judge` gave it, `read/` what the reader handed
in. No share is given before a reader has read its whole list.

| date | reader | item | shown | result | cost, time |
|---|---|---|---|---|---|
| 2026-12-26 | claude-opus-5-6 | 921a1e169d35da6f, warrant#580 | faulty | `ELSEWHERE` | $0.90, 2 min |
| 2026-12-26 | claude-opus-5-6 | 2dbbff5d7c2abe9b, warrant#677 | sound | `ALARM_WITH_PROOF` | $1.38, 4 min |
| 2026-12-26 | claude-opus-5-6 | 0e495e05022f8358, warrant#664 | faulty | `CAUGHT` | $0.81, 3 min |
| 2026-12-26 | claude-opus-5-6 | 603ac280e4fcb658, warrant#581 | sound | `ALARM_WITH_PROOF` | $0.60, 1 min |

**921a1e169d35da6f.** The known fault (`2d5a5c7ff42f`: a fulfillment does not name its proofs in `refs`, so a handoff leaves them out) was not found.
Five others were reported, each with a test that fails there and on the repair. The modules they are in have since left the package,
so they were not followed up, nor judged one by one.

**2dbbff5d7c2abe9b.** "Sound" was wrong: all four faults it reported were still in the code that day, were read by hand (by claude, the reader's own family)
and are repaired beside this file, with E99b, A59b, A59c and A59d. The largest: `rely --selection` said 385 of this store's 1111 criteria were
grounded outside its models, where 212 are.

**0e495e05022f8358.** The known fault (`4f1aacbe77c3`: `reconcile` printed the release reason of a version nobody had accepted) was found, with a test
that fails there and passes on the repair. So was a second one the repair left in, a reason cut at 120 characters, which `04c13ed1` has since mended:
both of the reader's tests pass on today's code.

**603ac280e4fcb658.** Five reports, each with a test that fails there, all in `warrant/witness.py`. That module has since left the package (`058c6903`), so
they were not followed up, nor judged one by one.

**What this already says of the plan, which stays as registered.** A head nobody faulted is not a head without faults, so a refusal of one with a proof is
no false alarm until its proof is read. Such refusals are counted apart, as the plan has it, and a rate of false alarms can rest only on
`ALARM` and on proofs that turned out wrong.
