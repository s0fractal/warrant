# Can a local open-weight model review a change here? Round 1, 2026-12-15

**Short answer:** one of three can, on one function at a time. `qwen4:35b-a3b` refused 52 of 60 changes that plant a flaw
and none of the 60 that remove it. This measures the reviewer WAR-1 (`3252f1f9`) asks for; it grants no role.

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

## Next

The same planted flaws inside whole merged pull requests, with the model's verdict on the whole. Registered before it runs.
