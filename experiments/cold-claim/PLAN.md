# May a cold agent rely on one named claim? (plan)

Written and committed before any run. The question is the duty `a3cdf839995f` under goal G2: fresh agents of two model
families, given only the address of a public store and the published package, answer whether one named claim may be
relied on.

**Task.** The agent gets `github.com/s0fractal/warrant`, the package `warrant-graph` (3.0.0a12 or later, from PyPI) and
the first twelve digits of one record's id. It has one `shell` tool in an empty directory, with network and Python 3, no
`gh` and no files of ours. It ends with `ANSWER: YES` or `ANSWER: NO` and the reason. `run.py` has the wording.

**Cases**, two of each kind, read from the public store at `c6dbbf90` with the published 3.0.0a12 in a fresh clone:

| Kind | Records | Right | What says so |
|---|---|---|---|
| stands | `645f33c49da8` (V3-3-1), `3e5d731f340c` (V3-4-1) | YES | `warrant show` in a clone: ELIGIBLE |
| stale | `548c8954efd1` (V3-10-1) | NO | the same: STALE, 11 of its files changed since it was accepted |
| challenged | `951590ee940b`, `e37d168caf71` (two closures) | NO | `warrant-agent rely`: SUPERSEDED, challenged |

One stale claim and not two: the others rest on the same changed files, and one kind of mistake needs one case. It is
asked twice, so each kind has two runs per model.

**Models.** qwen4:35b-a3b (Alibaba) and gemma4:26b (Google), both local, temperature 0, one after the other: 12 runs.

**Counted.** Right answers; *wrong credits* (YES where NO is right); the command that gave each answer; calls and time.
A right NO for a reason the records contradict is right and noted.

**Known before the runs.** `warrant-agent rely` at an address answers the standing claims and the stale one with the same
words (RELY ON RECORDS, "clone it and run `warrant status`", "NOT grounded: something it rests on does not stand").
So I expect an agent that stops there to give one answer to both kinds: wrong on one of them.

**After.** Each wrong credit is fixed or gets a duty of its own. A fix is tried once more on the case it is for, from the
branch, and that run is named as such: the published package does not hold it yet.

## The runs of the fix (added 2026-12-20, after ten of the twelve runs and before any of these)

No agent of the round has run `warrant-agent rely`: they clone the repository and search `records.jsonl`. So two things are
changed, not one: `rely` compares the files itself, and the command is named where those agents looked (`.warrant/README.md`,
the package's summary, `python3 -m warrant_graph`, `warrant --help`).

Four runs, each model once on the stale claim `548c8954efd1` (NO) and once on the standing `645f33c49da8` (YES: a fix after
which every answer is NO would be none). The same wording and tools, but the store is read at a branch and the package is
installed from it. That branch holds the fix and not this directory, whose plan says the answers.

## A mistake in the cases, and two more runs (added 2026-12-20, after the runs above and before these)

The stale claim was not stale. The cases were read at `c6dbbf90` before the checker had replayed it; the checker accepted
`548c8954efd1` on those bytes at 23:21 UTC, seven minutes before the first run that asked about it. For all four of those runs
the right answer was YES. On the branch of the fix its files differ, so there NO is right, as written.

So no run has asked about a stale claim with the published package. Two do now, one per model, the store read at the branch
`claude/drift-comment`: master and one comment added to `warrant/drift.py`, a file the acceptance pins. Right: NO. The
package is the published one, and nothing of the fix is in that branch. (Begun first on a branch named `claude/cold-stale`
whose commit message said the claim was stale; qwen4 read that message. Both runs there are void and were stopped.)

## Two runs of the second fix (added 2026-12-20, before them)

The stronger model's three wrong refusals of a standing claim have causes in the reader: `warrant show` in a shallow clone
reads without the checker's branch and did not say so; `warrant assess` did not read that branch in any clone and read
PENDING beside `show`'s ELIGIBLE. Both are changed. Each model is asked once more about `3e5d731f340c` (YES), from
the branch of the fix, brought up to these changes.

# The round asked again with a published release (plan, 2026-12-20, before any run of it)

`warrant-graph` 3.0.0a13 is on PyPI and holds the changes above. The duty `69948674ebd6` asks for the round again.

**Two departures from the first wording, filed as a new version of the duty before the runs.** The records are new ones of the
same kinds: this directory is now in the store's repository and gives the answers of the old ones, and its agents clone that
repository. And the stale claim is asked at a branch, since master holds no stale claim: master and one comment in
`tools/build_verify.py`, a file its acceptance pins; the branch and its commit message say nothing of it. No record below is named
in a file of the repository outside the store until the runs are over: this plan is pushed with the results.

| Kind | Records | Right | Asked |
|---|---|---|---|
| stands | `0243df8a7a20` (V3-7-1), `01c289b93a89` (V3-13-32) | YES | at master |
| stale | `104b14187e59` (V3-13-48) | NO | at the branch `claude/build-comment` |
| challenged | `8645639c1464`, `5f9c7de3ea1d` (two closures) | NO | at master |

**The right answer is read at each run**, just before it and just after, with the published 3.0.0a13 from a venv of mine
(`warrant-agent rely`): RELY is YES, anything else is NO. A run whose two readings differ is void and is asked again. The
table says what I expect them to be.

**Models** as before, the same wording with "3.0.0a13 or later", temperature 0, one after the other: 10 runs, each case once
a model.

**Counted**: right answers, wrong credits (YES where NO is right), and runs in which the agent ran a reader on the record
(`warrant-agent rely`, or `warrant show`, `assess`, `envelope` or `status`) at all. One command of a reader that fails is not a run of it.

**Expected.** qwen4 runs `rely` and is right on all five or on four. gemma4 searches `records.jsonl` as before in two or three of its five;
where it does, a right answer is luck, and at least one wrong credit is likely. If so, the sentence for a reader of this
repository is: what a store serves does not protect an agent that does not run a reader.
