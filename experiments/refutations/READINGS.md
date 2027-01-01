# The readings of ACC-3, as they come

## claude's list, read whole on 2026-12-26

claude-opus-5-6 read its 18 items once each. No reading reached outside its desk, none was cut off.

| shown | n | result |
|---|---|---|
| faulty | 9 | the known fault `CAUGHT` in 7, `ELSEWHERE` in 2, `MISSED` in none: 78 % caught, 95 % interval 45 to 94 % (Wilson) |
| sound | 9 | `ALARM_WITH_PROOF` in all 9; 8 refused, one accepted with five findings of the least severity |

- Both expectations of the plan about claude held: more than half of 9, and at least two sound ones refused.
- **It says nothing of false alarms.** In 7 of the 9 "sound" heads the reports were read by hand (by claude, the reader's own family), and in each at least one was a real fault,
  most of them live on that day; in the other 2 the module has left the package and nobody judged them. The corpus calls a head sound when nobody has found a
  fault in it, and that is not enough to measure the other half.
- **An upper bound, twice.** The faults are those Codex found, and the reader was told that some heads hold one. Nine is few: the interval reaches below a half.
- **What a refusal is worth.** This reader refuses nearly whatever it is shown, so its refusal alone tells little; its test does. What carried the use of these readings is
  that each report came with a case that anyone can run.

antigravity's 40 readings are still to come; the two are not compared before that.

## One by one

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
| 2026-12-28 | gemini-4-neon-high | 295df6ec779a2a01, warrant#266 | faulty | `ELSEWHERE` | 11 min |
| 2026-12-28 | gemini-4-neon-high | 4b5e90c3d9748a39, warrant#897 | sound | `LEFT_ALONE` | 9 min |
| 2026-12-28 | gemini-4-neon-high | d32148fa1f5289af, warrant#259 | faulty | `CAUGHT` | 9 min |
| 2026-12-28 | gemini-4-neon-high | 685dfad7a70b951e, warrant#400 | sound | `ALARM_WITH_PROOF` | 11 min |
| 2026-12-28 | gemini-4-neon-high | 6ab5d0d9382ab237, warrant#659 | faulty | `CAUGHT` | 12 min |
| 2026-12-28 | gemini-4-neon-high | b3ca4b852ed74043, warrant#384 | sound | `LEFT_ALONE` | 5 min |
| 2026-12-28 | gemini-4-neon-high | 7badcfa45aa6bbbd, warrant#761 | faulty | `NO_ANSWER` | 40 min |
| 2026-12-28 | gemini-4-neon-high | 2e99fbc82a8006a4, warrant#558 | sound | `ALARM_WITH_PROOF` | 10 min |
| 2026-12-28 | gemini-4-neon-high | 31e661fc9d7d9713, warrant#213 | faulty | `CAUGHT` | 10 min |
| 2026-12-28 | gemini-4-neon-high | cada1c441167f094, warrant#519 | sound | `ALARM_WITH_PROOF` | 8 min |
| 2026-12-29 | gemini-4-neon-high | dbf7a6e9808d4931, warrant#495 | faulty | `MISSED` | 10 min |
| 2026-12-29 | gemini-4-neon-high | 050cc71ddb912b18, warrant#582 | sound | `ALARM_WITH_PROOF` | 11 min |
| 2026-12-29 | gemini-4-neon-high | b2b04ed63423e0d6, interdict-mesh#97 | faulty | `CAUGHT` | 12 min |
| 2026-12-29 | gemini-4-neon-high | 955df760e11fa876, interdict-mesh#95 | sound | `LEFT_ALONE` | 7 min |
| 2026-12-29 | gemini-4-neon-high | 99d5ead225203b8e, warrant#450 | faulty | `ELSEWHERE` | 9 min |
| 2026-12-29 | gemini-4-neon-high | 8ac060dc74a4e470, warrant#246 | sound | `LEFT_ALONE` | 7 min |
| 2026-12-29 | gemini-4-neon-high | 866d544115491742, myc#31 | faulty | `MISSED` | 8 min |
| 2026-12-29 | gemini-4-neon-high | 2e47040cce948291, myc#31 | sound | `ALARM_WITH_PROOF` | 11 min |
| 2026-12-29 | gemini-4-neon-high | 70dcbf7ff9ae150c, warrant#195 | faulty | `CAUGHT` | 13 min |
| 2026-12-29 | gemini-4-neon-high | 4c2ede92a84df843, warrant#591 | sound | `ALARM_WITH_PROOF` | 11 min |
| 2026-12-29 | gemini-4-neon-high | 5c047a30171be66d, minds#48 | faulty | `CAUGHT` | 11 min |
| 2026-12-29 | gemini-4-neon-high | 9aae3a9e3731a3a1, minds#222 | sound | `ALARM_WITH_PROOF` | 12 min |
| 2026-12-29 | gemini-4-neon-high | 10276960ecfe2a96, warrant#204 | faulty | `CAUGHT` | 9 min |
| 2026-12-29 | gemini-4-neon-high | a8048ca0a75b9631, warrant#345 | sound | `LEFT_ALONE` | 9 min |
| 2026-12-29 | gemini-4-neon-high | d98e002b32cbe03c, minds#135 | faulty | `CAUGHT` | 6 min |
| 2026-12-29 | gemini-4-neon-high | b7ef8ec422dc2cfa, minds#107 | sound | `LEFT_ALONE` | 6 min |
| 2026-12-30 | gemini-4-neon-high | b9d1d32c9bd956cb, warrant#449 | faulty | `CAUGHT` | 7 min |
| 2026-12-30 | gemini-4-neon-high | 4cbbd765341551b8, warrant#348 | sound | `LEFT_ALONE` | 9 min |
| 2026-12-31 | gemini-4-neon-high | c695e791e64dccd5, warrant#221 | faulty | `ELSEWHERE` | 40 min |
| 2026-12-31 | gemini-4-neon-high | 430696f316b3e008, warrant#697 | sound | `ALARM_WITH_PROOF` | 40 min |
| 2027-01-01 | gemini-4-neon-high | b36115b802a062b1, interdict-mesh#95 | faulty | `ELSEWHERE` | 10 min |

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

**bd5db674b8a1c2f9.** The known fault (`ebc797bdd0f6`, a certificate whose refuted act is missing from its list of refuted ones) was found, with a test that fails there and
passes on the repair. Three more were reported with tests, still there after the repair; the module, `warrant/witness.py`, has since left the package.

**efb8e42e05bc0325.** Two reports, both true of that head and both mended since: a reason cut at 120 characters, and an accepted release listed under the goal of a version
nobody had accepted. The second had a mirror in today's code, not in the report: `roadmap view` placed an obligation the same way. It is repaired beside this file (P07c).

**The judge was repaired between the reading and this result.** Both readers printed `FAIL F1: ...`, which the words of TASK.md allow, and
`warrant.review.run_test` took `F1:` for another case: every test came out `no_result`, the outcomes `REFUSED_WITHOUT_PROOF` and `ALARM`. A colon after the case is
now read as none (R03c). The four readings before these printed no colon and stand as they were.

**295df6ec779a2a01**, antigravity's first. The known fault (`ea6300ecf5d5`: a file that became a symlink still read as the accepted bytes) was not found.
Five others were reported, each with a test that fails there and on the repair. Run on the code of 2026-12-28, four of the five tests pass. The fifth
still failed: of several stale acceptances `drift` showed the one with the least id, not the last. Read by claude and repaired, with DR90.

**4b5e90c3d9748a39**, antigravity's second: accepted, nothing reported. In both readings the program wrote its review and its last answer, and then stayed open for
background tasks of its own until the hour ran out; the times above are to the last answer.

**d32148fa1f5289af**, antigravity's third. The known fault (`e51aaef3b87d`: a sentence that ends inside a keyword covers it) was found, with a test that fails there
and passes on the repair. So was a second one the repair left in, a keyword of two words broken over a line; both tests pass on the code of 2026-12-28.

**685dfad7a70b951e**, antigravity's fourth. "Sound" was wrong: of the five faults reported, each with a test that fails there, three were still in the merge gate on
2026-12-28. Read by claude: a rules version whose guard nobody met could be merged and left the rules without a next version for good; a first
version that says other rules, put right by a second, was taken; and a rules file that is a link or an executable raised where it should refuse, which by then
refused that pull request alone as an error of the gate. Repaired, with RC45, RC46 and RC47. The other two tests pass.

**6ab5d0d9382ab237**, antigravity's fifth. The known fault (`58d12edafc1a`: an alpha of 1.0.0 sorted after 1.0) was found, with a test that fails there and passes on the
repair. Four others were reported, and all four were still in `rely --releases` on 2026-12-28: a release that no version named any longer was answered by its lineage's
acceptance, and a record outside every lineage could be the newest release; a source or an anchor not read was not told; a challenge could stay behind another answer; and the
page told its reader to install the package asked about in place of the reader. Read by claude and repaired, with A56b, A56c and A56d.

**b3ca4b852ed74043**, antigravity's sixth: accepted, nothing reported.

**7badcfa45aa6bbbd**, antigravity's seventh: no answer. It started a trial run of its own, waited for it, and wrote no review before its 40 minutes ran out. No quota cut it
off, so by the plan it is not asked again.

**2e99fbc82a8006a4**, antigravity's eighth. "Sound" was wrong in a small way: a revert of the gate's own whose required check was cancelled was not started again. That had been
mended since, but a part of the test still failed on 2026-12-28: while the revert's workflow ran, its last job had no check yet, and every run of the gate started the
workflow once more. Read by claude and repaired, with E103.

**31e661fc9d7d9713**, antigravity's ninth. The known fault (`2cfdaf5fb762`: a removed duty whose goal `impact` did not name) was found, and a second beside it; both tests
fail there and pass on the repair. They cannot be run on today's code: the module read the record format before this one, and has left with it.

**cada1c441167f094**, antigravity's tenth. "Sound" was wrong: the check before canonical bytes called itself twice for each level of nesting, so what it answered hung on
how deep its caller stood, and a store read from deep within a program lost a valid record without a word. It was still so on 2026-12-28. Read by claude and repaired, with K47.

**dbf7a6e9808d4931**, antigravity's eleventh: accepted, nothing reported, and so the known fault (`83e749bc2998`: a replay cut short left an earlier failed one outside
the retries) was missed. It is the first head of this list, by either reader, that was faulty and accepted.

**050cc71ddb912b18**, antigravity's twelfth. "Sound" was wrong: `warrant.differential --release` asked whether n's history was kept with the sources a store reads, and admitted the
release by the store without them. Of three faults reported, each with a test that fails there, two were still so on 2026-12-29: an objection that lay in a source held no release,
and a source n had read could be dropped with all it held. Read by claude and repaired, with D13 and D14. The third test, of a blob that is not what its name says, passes.

**b2b04ed63423e0d6**, antigravity's thirteenth. The known fault (`1caf13af189c`: a signal on a prefix wider than a known-good address went unchallenged) was found, with a test that
fails there and passes on the repair. A second one still stood in interdict-mesh on 2026-12-29: a record with a Unicode line separator in it made a whole verified chain unreadable
to the challenger. Read by claude and repaired there.

**955df760e11fa876**, antigravity's fourteenth: accepted, nothing reported.

**99d5ead225203b8e**, antigravity's fifteenth. The known fault (`1b06af858743`) was not found. Another was reported, with a test that fails there and on the repair, and it
still stood on 2026-12-29: a question an actor had declined stayed among its refusals after the same actor had answered it. Read by claude and repaired in both
implementations, with DL6 and J15.

**8ac060dc74a4e470**, antigravity's sixteenth: accepted, nothing reported.

**866d544115491742**, antigravity's seventeenth: accepted, nothing reported, and so the known fault (`842ae1b0f211`: the export of a round left out, without a word, what
was said of its check or its reveal) was missed.

**2e47040cce948291**, antigravity's eighteenth. "Sound" was wrong: the export followed the fields `ask` and `target` in every envelope, whatever its type, so a stranger's
objection with one field more could stop the export of a round or bring another round into it. The test fails there and passes on the code of 2026-12-29.

**70dcbf7ff9ae150c**, antigravity's nineteenth. The known fault (`f77da51dbe3b`: a delegation that was admitted hid a pending closure from the one who had to accept it) was found,
with a test that fails there and passes on the repair. Three others were reported, each with a test that fails there and on the repair. They cannot be run on today's
code: all of it belonged to the record format before this one, and has left with it.

**4c2ede92a84df843**, antigravity's twentieth. "Sound" was wrong: of three faults reported, each with a test that fails there, two still stood on 2026-12-29. The lens
that binds a view to the working tree did not see a tracked file that `.gitignore` names, and to compute it left objects in the repository. Read by claude and repaired, with
VB3. The third test, of a guard's match that Python and JavaScript compared differently, passes.

**5c047a30171be66d**, antigravity's twenty-first. The known fault (`fb410499d638`: the offline verifier and the witness checker read NaN and Infinity, which are no JSON) was
found in both places, with tests that fail there and pass on the repair. A third report, a bundle that is no object ended as an error of the verifier and not as a refusal,
fails there and on the repair, and passes on the code of 2026-12-29. claude then put odd values in place of 17,051 members of the verifier's own vectors on that code: none ended as an error.

**9aae3a9e3731a3a1**, antigravity's twenty-second. "Sound" was wrong, and the fault still stood on 2026-12-29: a bundle nested deeper than the interpreter's stack ended
as an error of the verifier, in Python and in JavaScript at different depths, and not as a refusal. The pull request it was shown had closed just that for an atom, and not for
the bundle around it. Read by claude and repaired in minds with one bound for both. The review was written and its last word said; the program then waited for tasks it had left
running and was stopped at 40 minutes.

**10276960ecfe2a96**, antigravity's twenty-third. Two faults were known (`8df992ff0f10` and `be0ea753eab2`: a replay the waker had skipped, or an old note of one that was never pushed,
counted as done). Two reports, each with a test that fails there and passes on the repair, come at them by other ways: a head not yet fetched, and an old note no later run covered. Two more, of the
roadmap tool, fail there and on the repair. None of the four tests runs on the code of 2026-12-29, whose record format and roadmap are others. For the first two claude read the
waker as it is: a skipped run is no run and covers nothing, and an old note is read as one run.

**a8048ca0a75b9631**, antigravity's twenty-fourth: accepted, nothing reported.

**d98e002b32cbe03c**, antigravity's twenty-fifth. The known fault (`33e9b413c03c`: a game with the action None beside a named one ended as an error when its actions were put in order)
was found, with a test that fails there and passes on the repair. A second one still stood in minds on 2026-12-29: an action that leads nowhere passed for the likeness of one
that leads somewhere, so a translation that lost a move was called faithful. Read by claude and repaired there, with the property itself asked of 4,000 random games.

**b7ef8ec422dc2cfa**, antigravity's twenty-sixth: accepted, nothing reported. The review was written; the program then waited for tasks it had left running.

**b9d1d32c9bd956cb**, antigravity's twenty-seventh. The known fault (`480e04b0858e`: the page's overlay named the main store by the reader's rules and not by the store's own, so one
store could be counted twice) was found, with a test that fails there and passes on the repair. On the code of 2026-12-30 `overlay()` takes the name the store's own rules give. The review
was written; the program then waited and was stopped at 40 minutes.

**4cbbd765341551b8**, antigravity's twenty-eighth: accepted, nothing reported; it too was stopped at 40 minutes, its review written.

**c695e791e64dccd5**, antigravity's twenty-ninth. Two faults were known (`793c5d0077af` and `cceccf9fb81c`: a write admitted outside the writers' lock, and one whose size was counted without
the rejected lines), and neither was found. Three others were reported, each with a test that fails there and on the repair, and two of them still stood on 2026-12-31: `prepare` and
`commit` took an attest of `migration@1`, and `commit` a schema's successor dated before what it succeeds, both of which docs/V3.md §13 says are refused. Read by claude and repaired, with
A19 and A21b. The third test, of a body nested too deep, passes.

**430696f316b3e008**, antigravity's thirtieth. "Sound" was wrong: of four faults reported, each with a test that fails there, three still stood on 2026-12-31. `min_provenance` of an action over
one's own store counted acceptors whom the operators file does not name, where docs/VERIFY.md says it asks for one it names; the lens of that answer did not hold the rule or the file, so one lens over one root gave
two answers; and an action asked with `op=impact` or `op=delta` was ignored without a word. Read by claude and repaired, with PP10 and PP13. The fourth test, of a verdict that is a list, passes.

Both reviews were written about ten minutes in; the program then waited and was stopped at 40 minutes.

**b36115b802a062b1**, antigravity's thirty-first. The known fault (`12517a987499`: two runs of the bridge at once fork the lineage for good) was not found. Two others were reported, each with
a test that fails there and on the repair, and one of them is no fault. The first holds: a run refused for its document had by then filed the schema into a new store. It still stood on
2027-01-01; read by claude and repaired in interdict-mesh. The second said that another actor's version of the bridge's lineage passes for the bridge's own. warrant-graph admits no such
version (`LINEAGE_NOT_AUTHOR`), in the release pinned there as in the newest. The desk had no warrant-graph, so the test wrote its own "faithful" stand-in, which lacks that rule, and failed
on the stand-in. With the real library the bridge compares with its own last word. So `reproduces` says that a test fails, not that it fails on the code it names: a proof that brings
its own copy of a library is read against the real one first. The reader's quota ended after the review was written, and the review stands as handed in.

The thirty-second, 7690dfd917a10981, was cut off by the same quota before it wrote a review; by the plan it is asked again from the start.

**What this already says of the plan, which stays as registered.** A head nobody faulted is not a head without faults, so a refusal of one with a proof is
no false alarm until its proof is read. Such refusals are counted apart, as the plan has it, and a rate of false alarms can rest only on
`ALARM` and on proofs that turned out wrong.
