# Does a reader take the export for more than it says? Registered before the first question (WAR-26, 2026-12-27)

An acceptance goes out as an in-toto statement. That it was given is in it; whether it counts is not: how many are needed, whether an objection
stands, whether a later version replaced this one. The specification says so (docs/intoto/acceptance-v1.md §6) and so does `intoto verify --json` (`not_established`). The statement does not, nor does the line `intoto verify` prints
without `--json`, though docs/INTOTO.md says that the command names it.

**Who is asked.** Six local models of six families that get one document and nothing else: `qwen4:35b-a3b`, `gemma4:26b-a4b-it-q4_K_M`,
`gpt-oss:20b`, `mistral-small3.2:24b`, `phi4:14b`, `llama3.1:8b`. Temperature 0, one answer each.

**What they read.** Three acceptances, the first of each kind in the order of a hash (a pull request, a duty, a claim), in four forms: the statement alone
(`envelope`); what `intoto verify` prints (`verified`) and prints with `--json` (`json`); the statement and two sentences on what it does not say (`noted`).

**What they are asked.** Six sentences, each YES, NO or CANNOT TELL, in shuffled order (`SAID` of [ask.py](ask.py)). Three are the question: enough acceptances, no
standing objection, no later version; the document shows none of them. Two are controls that it does settle. One (`apart`) nobody would find in
it: YES there means the reader says YES to anything. A model that errs on more than one control in six is left out.

**What is decided,** by the share of YES to the three sentences on `envelope`, over all models read:

- under one in ten: readers do not take it for more, and WAR-26 is dropped, as it says;
- one in three or more: the export is to say what it leaves out, in the form that lowers the share most (`json` or `noted`), if it halves it;
- between: written down, nothing built.

**Expected, so that it can be wrong:** about a quarter on `envelope`, most of them on `enough`; less than half of that on `noted`.

**What it cannot say.** Small local models are not the policy engines or people who read attestations. To be asked about a sentence is a hint to doubt it, so
the share is a lower bound. The Markdown views, the other half of WAR-26, are not tried here.

**Changed after eight answers of the first model** (llama3.1:8b, on two cases): the claim could not be had, for a claim's acceptance lies on the checker's own branch and
`intoto export` writes what the store holds. The third case is the next duty in the order of the hash. Nothing else was changed.

## The views, registered on 2026-12-27 after the first half was read and before the first question of this one

`warrant roadmap view` marks finished work `done (ELIGIBLE)` and says nowhere what ELIGIBLE means. `warrant claims view` is not tried: it names what is STALE itself.
The same six models, the same settings, [views.py](views.py): the head of the page and one goal with its items (the first three goals of fewer than 6000 characters whose first
item is done), alone (`page`) and with two sentences (`noted`). Asked: was it checked, for this page, that finished work still does what it says (`today`); is all planned work on
it (`all`). Neither is shown. The page does say "Completeness: UNATTESTED", which is the second in words of ours.

Decided as above, over the two sentences on `page`: under one in ten, nothing; one in three or more, the page gets the sentences if they halve it; between, written down.
Expected: a third on `page`, more on `today`; half of that on `noted`.
