# Does a reader without the history find other faults: not as far as nine heads show (WAR-27, 2026-12-31)

All 36 readings of [PLAN.md](PLAN.md) are made, 27 of them between 2026-12-27 and 2026-12-31, and none was cut off or failed. `same.py found > F; compare.py say F` derives what follows
from `readings.jsonl` and `answers.jsonl`.

| | |
|---|---|
| proven findings in the 36 readings | 113 |
| different real faults among them | 32 |
| found by the first and second `cold` reading | 27, 26 |
| found by the first and second `history` reading | 26, 22 |
| found by both kinds, by `cold` alone, by `history` alone | 25, 5, 2 |
| `T`, `p` | 44, 0.41 |

**Decided by the plan:** `p` is above 0.05, so WAR-27 is dropped. That was the expectation, and the reason given for it (that the reader with history would spend its time on what the store names)
was not tested. No proposal follows about who is asked without history.

**What it does not show.** Not that the kinds are alike. In six of the nine heads the three ways to pair the readings gave the same count, because nearly every reading found nearly every fault, so
those heads could not tell the kinds apart, whatever they are. The plan's estimate of what the trial can see took faults to be harder than these were. The trial was weaker than planned.

**The answers.** The two blind answers joined every pair of statements alike and differed on whether one finding of 113 is real; either answer alone gives the same `p`. Both called unreal 10 others:
seven of the ten proven findings on `7d047bb184655fb8`, two on `8b20026ae8efa941`, one on `0a85863780104376`. A test that prints `FAIL` shows what the code
does, and not that anyone promised otherwise.

**Added after the plan, and decides nothing.** One reading found 22 to 27 of the 32 faults that four readings found together. The seven that one kind alone found are of every sort: a wrong count in a document, a line
break that lets a record's text pass for a heading, a missing check of a witness.
