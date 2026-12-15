# Round 2, registered before it runs (2026-12-15)

**Question.** Round 1 ([RESULTS.md](RESULTS.md)) showed `qwen4:35b-a3b` one function at a time. Does it find a planted
flaw inside a whole pull request, and does it leave merged ones alone?

**Items.** 40 merged pull requests of this repository, fixed by [prs.py](prs.py) at master `bd6dbf8c`: in the order of
the SHA-256 of their numbers, those with 2,000 to 30,000 characters of change to the code and a mutant whose text they
added. Mutants of round 1 are left out. `prs.py list` prints them; no model has been asked about any.

**Two arms, each on the pull request with the flaw (`planted`) and as it was merged (`merged`).**
- `whole`: the title and the whole code diff in one question. Caught means refused **and** the function named is the one
  that holds the flaw.
- `parts`: round 1's question for each function the pull request changed. Caught means the flawed function is refused.

Same settings as round 1, except a context of 16,384 tokens. One model, one run, no repeats.

**What will follow from it.**
- `whole` counts as a reviewer when it catches at least 20 of 40 and refuses at most 8 merged pull requests.
- `parts` counts when it catches at least 24 of 40 and refuses at most 5 % of the functions merged.
- An arm that counts is how the model's verdicts are filed for WAR-1. If neither does, WAR-1 says this model does not
  review pull requests, and nothing is filed.

**Expected, so that it can be wrong:** `parts` counts; `whole` does not, because the flaw is one line among hundreds.

**Read after.** Each refusal of a merged pull request is read by hand, since it may be a flaw we merged. Such a finding is
reported beside the numbers and does not change them.
