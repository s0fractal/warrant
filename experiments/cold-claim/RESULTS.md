# May a cold agent rely on one named claim? (results, 2026-12-20)

The plan, with three additions made as the round went, each before the runs it names: [PLAN.md](PLAN.md). Every run, its
commands and its last words: `runs.jsonl` (20). Models through ollama 0.40.22: gemma4:26b-a4b-it-q4_K_M (`5571076f3d70`),
qwen4:35b-a3b (`8669a5d169d3`), temperature 0, a window of 32,768 tokens. Two and a quarter hours of one Mac, no money.

**With the published package (3.0.0a12) 7 answers of 14 were right, and one was a wrong credit: gemma4 relied on a claim
whose files had changed.** The other six wrong ones were four refusals of a claim that stood and two runs with no answer.

| Runs | Claim | Right | gemma4 | qwen4 |
|---|---|---|---|---|
| published | `645f33c49da8` stands | YES | no answer | YES |
| | `3e5d731f340c` stands | YES | **NO** | **NO** |
| | `548c8954efd1` stands, asked twice | YES | YES, YES | **NO, NO** |
| | `951590ee940b` challenged | NO | no answer | NO |
| | `e37d168caf71` challenged | NO | NO | NO |
| published, at a branch | `548c8954efd1` stale | NO | **YES** | NO |
| first fix, from its branch | `548c8954efd1` stale | NO | NO | NO |
| | `645f33c49da8` stands | YES | YES | YES |
| second fix, from its branch | `3e5d731f340c` stands | YES | **NO** | YES |

## The plan was wrong about its own case

`548c8954efd1` was the stale claim of the plan. The checker had accepted it again six minutes before the first run that
asked about it, so for four runs the right answer was YES while the plan said NO. This showed only when `rely`, corrected,
answered RELY where the plan expected a refusal. Counted by the plan, gemma4 would have had two wrong credits it did not
earn and qwen4 two right answers it did not give. The two runs on a claim that is stale came after; the first branch made for them
was called `claude/cold-stale`, qwen4 read its commit message, and those runs were thrown away. One more run ended
in an error of the model server and was repeated.

## What was seen

- **A right answer is not yet a right reason.** None of gemma4's four YES came from a reader. Three rest on the date: the record is signed
  in the past, so it "can be relied upon today"; the fourth on its being found, signed and `open`. Such rules credit nearly every
  record there is. They were right three times because the claim stood and wrong the one time it did not. qwen4's NO on the stale claim was for an acceptance it had not found.
- **qwen4 was refused by the reader, not by the records.** Three of its NO say that nobody accepted the claim. The acceptances are in
  a source, a branch of their own. `warrant show` in a shallow clone reads without that branch and did not say so.
  `warrant assess` did not read it in any clone, and printed PENDING beside the ELIGIBLE of `show`; asked both, qwen4
  believed `assess`.
- **The id leads away from the record.** A line of `records.jsonl` does not hold its own id, so a search finds the record that
  names it. gemma4 judged some other record in five of its ten runs, and in one concluded that there was no such record.
- **The command that answers was found late or not at all.** In the twelve runs of the plan qwen4 ran `warrant-agent rely` in two, after reading
  the source, and gemma4 in none. (The second section of the plan says no agent ran it. That was wrong.)

## What was changed

1. `rely` compares the files an acceptance pins with the ones the address serves, and says RELY or names what changed. The
   command is named in `.warrant/README.md`, in `warrant --help`, in the package's summary and as `python3 -m warrant_graph`.
2. `warrant show`, `warrant envelope` and the agent's answers name each source they were given without, and the command that
   fetches it. `warrant assess` reads the sources.

Of the six runs from the branches five were right, all three of qwen4's by running `rely`. gemma4 ran a reader in one of
its three, `rely` and then `show`: there it answered NO for the stale claim, for the right reason. In the other two it ran none.

## What this does not show

One run a case and model, at temperature 0, which does not make these models repeat themselves (`experiments/reviewers`). The runs of a
fix read a package installed from a branch, not a published one. The wrong credit is answered for an agent that runs the
reader and not for one that only searches the file: the round is to be asked again when a release holds the changes.
