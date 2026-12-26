# The readings of ACC-3, as they come

[PLAN.md](PLAN.md) was registered first (`effe7628`). `claude.jsonl` holds each result as `reader.py judge` gave it, `read/` what the reader handed
in. No share is given before a reader has read its whole list.

| date | reader | item | shown | result | cost, time |
|---|---|---|---|---|---|
| 2026-12-26 | claude-opus-5-6 | 921a1e169d35da6f, warrant#580 | faulty | `ELSEWHERE` | $0.90, 2 min |
| 2026-12-26 | claude-opus-5-6 | 2dbbff5d7c2abe9b, warrant#677 | sound | `ALARM_WITH_PROOF` | $1.38, 4 min |
| 2026-12-26 | claude-opus-5-6 | 0e495e05022f8358, warrant#664 | faulty | `CAUGHT` | $0.81, 3 min |
| 2026-12-26 | claude-opus-5-6 | 603ac280e4fcb658, warrant#581 | sound | `ALARM_WITH_PROOF` | $0.60, 1 min |
| 2026-12-26 | claude-opus-5-6 | 7d047bb184655fb8, minds#136 | faulty | `ELSEWHERE` | $0.63, 1 min |
| 2026-12-26 | claude-opus-5-6 | 2a532ffac09caa1b, minds#136 | sound | `ALARM_WITH_PROOF` | $0.68, 1 min |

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

**7d047bb184655fb8 and 2a532ffac09caa1b**, a head and its repair, read apart. The known fault (`8f4538920ffb`: calling `__init__` again changes a set that is
documented as immutable) was not found. Both readers found the same two others: two different strings are one member of the set, and a certificate still gives the
budget a node was born with after a fork has given it away. Both faults are in today's file (`experiments/theses/identity.py` in minds), read there by claude, the reader's own family.

**8b20026ae8efa941 and 27c286844c0fa261**, a head and its repair, read apart. The known fault (`29d3dcc69d68`: a certificate of a local refutation with neither
party in standing verifies as OK) was found, with a test that fails there and passes on the repair. Both readers found the same two others, still there after
the repair: a witness of refusal beside a reason that is none, and a certificate of one party with itself. The module, `warrant/witness.py`, has since left the package, so
they were not followed up.

**4ac723c4073f9801.** Both known faults were found, each with a test that fails there and passes on the repair: a prescription that lost the checkers' names (`31bd83207675`)
and a command the document named and the MCP tool did not have (`73cbdc60c2cc`). Three more were reported with tests. The module, `warrant/dream.py`, has since left
the package, so they were not followed up.

**ad247acb813291c2.** "Sound" was wrong again. Five reports, each with a test that fails there. Two had been mended since (a forked anchor stopped the check; an anchor of
another store held for this one). Three were in today's code and are repaired beside this file: an anchor's record could name a Bitcoin block its proof does not hold,
and the check called it good, in a package too, which the reader had not said (VA18); one calendar that answers no HTTP kept the others from being asked, and the same
was true of a store and a log (NH1); and `http://127.0.0.1.evil.example` passed for this machine (NH2).

**bd7dd657a950b683 and dc0b3eac9fc2ba65**, a head of minds#139 and its repair, read apart. The known fault (`9aa31b97faac`: a step that changes its state in place
is refused and has already changed it) was found, with a test that fails there and passes on the repair. Both readers found the same other one: the certificate of a
trajectory names a flag and a length, so any two runs of one length share it. It was in minds that day (`experiments/theses/trajectory.py`) and is repaired there, with
the certificate of a coalition's game beside it, which had the same fault and was not in what either was shown.

**0a85863780104376 and ef368e7d672203b9**, a head of minds#140 and its repair. The known fault (two orders of the same refusals gave two certificates) was found
and its test passes on the repair. The reader of the repair accepted it, with five findings of the least severity, each with a test that reproduces. Both saw that a
witness which returns `(False, why)` is read as yes; that was in minds that day, there and in the guards of `trajectory.py`, and is repaired on a branch with the
other four. The judge calls this second reading an alarm by its findings, although its verdict was accept: the two are told apart here, not in the count.

**c31e874a4308d417 and 2adcec59febb727d**, a head of interdict-mesh#102 and its repair: one page of directions for agents. The known fault (a command that prints
nothing and ends in success) was found, and its test passes on the repair. The repair was refused with four other findings, two of which the first reader also gave:
the page names three guarded paths of many, and quorums in a file that has none. The other two: it names a command that lists no pinned contract, and tells an agent
not to start with the document that `AGENTS.md` puts first. Of the page as it stood that day all four held, the first in part, and are corrected on a branch.

**The judge was repaired between the reading and this result.** Both readers printed `FAIL F1: ...`, which the words of TASK.md allow, and
`warrant.review.run_test` took `F1:` for another case: every test came out `no_result`, the outcomes `REFUSED_WITHOUT_PROOF` and `ALARM`. A colon after the case is
now read as none (R03c). The four readings before these printed no colon and stand as they were.

**What this already says of the plan, which stays as registered.** A head nobody faulted is not a head without faults, so a refusal of one with a proof is
no false alarm until its proof is read. Such refusals are counted apart, as the plan has it, and a rate of false alarms can rest only on
`ALARM` and on proofs that turned out wrong.
