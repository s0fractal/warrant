# Can a local open-weight model review a change here?

**Short answer, 2026-12-15:** not yet. `qwen4:35b-a3b` looked able on one function at a time (round 1). On whole pull
requests (round 2, registered before it ran) it missed both bars, each by little. It holds no role and files nothing for
WAR-1 (`3252f1f9`).

# Round 1: one function at a time

`qwen4:35b-a3b` refused 52 of 60 changes that plant a flaw and none of the 60 that remove it; the other two models did
worse.

## What was asked

60 of this repository's 641 eligible mutants, in the order of their ids' SHA-256. A mutant is one small edit that our
suites are known to fail on. Each was shown twice as a pull request to one function with its docstring: planting the
flaw, and removing it. The model ends with ACCEPT or REFUSE. Temperature 0, thinking off, on one Mac with Ollama
([run.py](run.py); answers in [round1.jsonl](round1.jsonl)).

| Model | Flaws caught | Blunt (21) | Subtle (39) | Repairs refused | Per answer (median) |
|---|---|---|---|---|---|
| `qwen4:35b-a3b` | 52 of 60 (87 %; 95 % interval 76 to 93) | 20 | 32 | 0 of 60 (at most 6 %) | 4.0 s |
| `gemma4:26b-a4b-it-q4_K_M` | 39 (65 %) | 16 | 23 | 5 | 3.8 s |
| `qwen3-coder:30b` | 35 (58 %) | 18 | 17 | 9 | 1.5 s |

"Blunt" is an edit that puts a bare `False`, `True`, `None` or `pass` in, or deletes the text: a reader sees it without
knowing the function. The split was made after the answers were in.

A second model adds little: either `qwen4` or `gemma4` refusing catches 54 and refuses 5 repairs. A majority of the
three catches 47, fewer than `qwen4` alone.

## What it missed

Seven of `qwen4`'s eight misses are in the merge gate, `warrant/gate.py`: it caught 9 of the 16 flaws planted there and 43
of the 44 elsewhere. In the gate its answer often argued that the flaw was a clean-up: the rule it broke is in the
documents or in a test, not in the docstring shown. The gate is where a wrong ACCEPT costs the most, so this reviewer's
word should not count on those files. The split by file was looked at after the answers were in.

## What this does not show

- **Not a pull request.** One function under 5,000 characters, one edit, a docstring that states the contract. A real
  change has many files and flaws nobody wrote a test for.
- **Not a hostile author.** Nothing here argues with the reviewer; `experiments/persuasion` is about that.
- **Not registered beforehand.** The design was settled while running. With thinking on, `gemma4` spent its 3,000 tokens
  before a verdict in 22 of its first 35 answers, so thinking was turned off and it was run again; `qwen4` was run only
  that way.
- **One machine, one run.** Outputs may differ on other hardware.

# Round 2: whole pull requests

The plan and its bars: [PLAN.md](PLAN.md), pushed at `bfba5cf9` before any of the 40 was asked. Harness
[prs.py](prs.py), answers [round2.jsonl](round2.jsonl), 70 minutes on one Mac.

| Arm | Flaws caught | Bar | Refused as merged | Bar | Counts |
|---|---|---|---|---|---|
| `whole`: title and whole diff | 20 of 40 | 20 | 10 of 40 pull requests | 8 | no |
| `parts`: each changed function | 23 of 40 | 24 | 18 of 366 functions (4.9 %) | 5 % | no |

I expected `parts` to count and `whole` not to. `whole` refused 28 of the 40 with a flaw; in 8 it named another function.

**Three flaws could not be seen.** In #235, #657 and #701 the flaw undoes the pull request's own change to that function,
so no diff shows it. This was found after the plan was pushed, before any result. The rule counts them as misses, and they
stay misses.

**The 28 refusals of merged code, read by hand.** Two are right, both about a docstring and not about behaviour:
`serve.feed` did not name the `target` it returns (#319, corrected beside this report), and the gate's usage text says
`brakes` exits 1 without saying that a pre-release `--version` exits 0 (#376, still to correct). One gave no reason
(#343). The other 25 are wrong: they miss a guard a few lines up, a helper outside the diff, or a behaviour chosen on
purpose.

## The same questions asked again

Not registered: added when two questions, asked again to read the whole answer, came back with the other verdict. All 80
`whole` questions were asked a second time: same weights, temperature 0, same seed, same Mac, Ollama 0.40.22
([round2-again.jsonl](round2-again.jsonl)).

- **20 of 80 verdicts differ,** 10 among the planted and 10 among the merged. Only 6 answers are the same text.
- The totals hardly move: 21 of 40 caught, 12 of 40 refused as merged. 17 flaws were caught both times, 7 in one run only.
- Why they differ was not looked for.

So one answer of this model, asked this way, is not a verdict another machine can confirm by asking again, nor is this one.

**One refusal in the second run is right about behaviour.** On #387 it said that `warrant init` writes files and then
refuses a malformed `.mcp.json`. It did: five files were left behind, and for broken JSON the message did not name the
file. It is corrected beside this report (test IN4). The other five refusals new in that run were read more quickly than the first
28, and nothing was found in them.

# What follows

- **As a voter: no.** Neither bar was met, and a quarter of the verdicts change when asked again.
- **As a finder: maybe.** Two runs gave three right remarks about code we had already merged, among more than thirty
  refusals. Somebody has to read every one, and that reading is the cost.
- A new attempt needs a new plan: several asks per question and a rule for combining them, on pull requests not used
  here.
