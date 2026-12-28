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

## Version 2, registered on 2026-12-28 before the first question of this one

The words that worked stood after the statement, at the end of what the model read. In the draft of [`acceptance-v2`](../../docs/intoto/acceptance-v2.md) they are a member of the predicate,
`notEstablished`, in the middle of it, where the order of the letters puts it. Whether they work there was not tried.

**Who is asked.** Eleven local models, the settings as before. Five of the first six: `gemma4:26b-a4b-it-q4_K_M`, `gpt-oss:20b`, `mistral-small3.2:24b`, `phi4:14b`, `llama3.1:8b`
(`qwen4:35b-a3b` is left out before the start: it takes three quarters of this machine's memory). Six that were not asked before: `internlm2:7b`, `yi-coder:9b`, `command-r7b:7b`, `exaone3.5:7.8b`,
`falcon3:10b`, `glm4:9b`.

**What they read.** Three acceptances the first run did not use, the next of the same kinds in the same order ([versions.py](versions.py)), each as the statement of version 1 (`v1`) and of the draft
(`v2`), as `intoto export` writes them. The same six sentences, the same controls, the same count: 66 answers.

**What is decided,** by the share of YES to the three sentences over all models read:

- `v2` at half of `v1`'s or less: the member stays as it is;
- more than half: where or how the predicate says it is changed and tried again, before the draft is shown to anybody as finished;
- `v1` under one in ten: nothing is learned here, and the member stays on the first run's word;
- the controls answered wrong on `v2` more than on `v1` by over one in ten: the words cost what the document does show, and that is weighed before it is kept.

**Expected, so that it can be wrong:** a half on `v1`, one in six on `v2`: worse than the 0.07 of the words at the end.

**What it cannot say.** As above; and the draft differs from version 1 in the spelling of the time too, so what `v2` changes is the change of both.

## Where and how, registered on 2026-12-28 after "Version 2" was read and before the first question of this one

The member as drafted did not do it: 31 of 90 against 46 of 90, more than half (RESULTS.md). "No later version" was taken as shown 13 times with it and 13 times without. Two guesses: one long sentence
names four things and the last of them is lost; or words between the members are read less than words at the end.

**What they read.** Three more acceptances, asked about in neither run ([wordings.py](wordings.py)), each in six forms: the statement of version 1 (`v1`); the same with the member as drafted (`words`),
as a list of four short clauses (`list`), and each of the two under a name that stands after both records (`words-late`, `list-late`); and the first run's `noted`, the words after the statement.

**Who is asked.** The ten models that were read in "Version 2" (`internlm2:7b` writes a token of its own after its JSON, and by the rule its answers were not read). 180 answers.

**What is decided.** The form of the four with the lowest share of YES to the three sentences is the draft's next one, if it is at half of `v1`'s or less; between forms within three answers of
each other, the list before the words and `notEstablished` before `unestablished`. The least of four looks better than it is, so it is asked about again beside `v1`, on three more acceptances,
and stays only if it is at half or less there too. If none of the four is, and `noted` is not either, the words do not reach these readers, and the draft says that instead of claiming it.

**Expected, so that it can be wrong:** the list at a quarter of `v1`, in either place; the place matters less than the form.

## Again, registered on 2026-12-28 after "Where and how" was read and before the first question of this one

The least of the four was the member as drafted: 22 of 81 against 48 of 81 on `v1`, half or less. The list did worse, against the expectation. By the plan above it is asked about once more
beside `v1` ([again.py](again.py)): three more acceptances, the same ten models, 60 answers. At half of `v1`'s share or less it stays as drafted; at more, the draft says that the words do not
reliably reach a reader. Nothing else is tried after this without a reason other than the number. The share over the three runs of this pair is written down whichever way it falls, for the
first of them said more than half and the second less.
