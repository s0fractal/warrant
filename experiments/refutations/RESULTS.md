# Faults that happened, with their repairs (ACC-2)

2026-12-26. `corpus.py` draws them from the stores of warrant, myc, minds and interdict-mesh, and runs them.

A finding often carries its own test: one new file and a case that prints `FAIL` where the fault is. Its pair is the
commit it was found at and the commit of the first later head that says it answers it. A pair **holds** when the
test fails on the first and passes on the second. The judge is `warrant.review.run_test`, the one the store's replay
checker uses. This is stricter than the way ACC-2 proposed (the repair's own tests on both commits): the test was
written by whoever found the fault, before the repair.

## What was found

| store | pairs | hold on macOS (arm64) | hold on Linux too (arm64) |
|---|---|---|---|
| warrant | 104 | 88 | 88 |
| myc | 49 | 45 | 40 |
| minds | 23 | 18 | 18 |
| interdict-mesh | 28 | 18 | 6 (20 pairs that build with cargo not run) |
| **all** | **204** | **169** | **152** |

The 152 are 95 distinct pairs of commits: 12 of severity P1, 127 P2, 13 P3. Every pair was run
twice on macOS, and no verdict changed. Linux ran once.
The stopping rule asked for 60; 152 stand.

Of the 35 that do not hold on macOS, the test gave no verdict on the repair or did not apply to it (15), gave none on
either commit (14), or did otherwise (6). Four still print `FAIL` on the commit that answers them. None is a fault
of today: two of warrant pass now (#221 repaired them in a later commit than its record says), the one of myc calls a
parameter that was since renamed. In interdict-mesh 38a8356ac659 the repair went into the
writer, while the test feeds the reader a trace of the old kind, and Codex accepted it.
Five of myc gave no verdict on Linux and hold on macOS. At least one of them stopped where `deno task` would not start in
that machine; the others were not looked into.

`macos.jsonl` and `linux.jsonl` hold every verdict; `corpus.py say macos.jsonl linux.jsonl` prints the counts.

## What it does not give

1. **It cannot measure Codex.** 147 of the 152 were found by Codex, five by antigravity, none by claude. A reader shown
   what it once found is asked whether it finds it again, which is less than whether it finds what is there. For
   claude and antigravity the corpus is a measure, with the next point. For Codex, ACC-3 needs faults others found: 65
   challenges of antigravity in warrant alone carry no test and would each need one written.
2. **It holds what somebody found.** What every reader missed is not in it, so a share measured here is an upper bound.
3. **Whose fault it was matters.** 122 of the 152 answered heads are claude's and 30 antigravity's. A model that reads its
   own work is not the second reader whose word counts, so the two are counted apart.
4. **Nothing can be sealed.** ACC-2 wanted every fifth new pair kept secret. A finding is public the moment it is filed,
   test and all. What can be done instead: a reader gets a checkout without `.warrant/` and without later commits, no network, and only
   pairs dated after its model's training ended; the pairs carry their commits, so their dates are known.

## Used again: does an old fault come back?

The same tests were run on the heads of 2026-12-26. Two printed `FAIL`. One calls an MCP tool that was since retired, one
a parameter that was since renamed. **No repaired fault was found to have come back.** Many of the old tests say nothing
of today's code, though: 80 of 184 gave no verdict, one did not apply, and none of the 20 cargo ones gave one.

## Run it

```
corpus.py draw warrant=~/warrant myc=~/myc > pairs.jsonl
corpus.py run pairs.jsonl warrant=~/warrant,~/warrant/.venv/bin/python myc=~/myc,PYTHON --jobs 4 > here.jsonl
corpus.py say here.jsonl macos.jsonl
```

The tests are code of whoever filed the finding. Each runs in a checkout of its own under a temporary directory, which is no sandbox.
