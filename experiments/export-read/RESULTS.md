# Readers do take the export for more than it says (WAR-26, 2026-12-27)

Six local models, three acceptances, four forms, 72 answers, asked by [PLAN.md](PLAN.md); [answers.jsonl](answers.jsonl) holds all of them and `ask.py count` counts them. No
model was left out by the controls. YES to one of three sentences the document does not show (enough acceptances, no standing objection, no later version):

| what the reader got | YES | share |
|---|---|---|
| the statement alone | 28 of 54 | 0.52 |
| what `intoto verify` printed | 17 of 54 | 0.31 |
| the same with `--json` (`not_established`) | 9 of 54 | 0.17 |
| the statement and two sentences on what it does not say | 4 of 54 | 0.07 |

Every model said YES at least twice to the statement alone. With the two sentences only the smallest (llama3.1:8b, 4 of 9) still did.
The expectation was a quarter: it is twice that. As expected, most went to `enough` (that as many accepted as were needed).

**Decided by the plan** (one in three or more, and the sentence more than halves it): the export is to say what it leaves out.

- Done now: `intoto verify` says it under its lines, without `--json` too, in nearly the words that worked.
- Owed: the statement itself says it. Its predicate is `acceptance-v1`, which refuses any member it does not name, so this is a change of a published format
  and a decision of its own; best taken before the predicate is offered to in-toto's registry (SIG-8), for afterwards others hold to it.

**What it cannot say.** The three cases are not independent of each other and the answers of one model still less, so no interval is given. The words now printed are not
word for word those tried. A person or a policy engine was not asked.

## Where the words could stand, 2026-12-28

`acceptance-v1` has its verifiers ignore a member of the statement beside `subject` and `predicate` (docs/intoto/acceptance-v1.md §5.3), so the words might have gone there with no change of the
format. One statement, signed three ways and given to Warrant and to the Go readers of tests/interop_go:

| a member `notEstablished` | Warrant | in-toto's Go statement (attestation v1.2.0, protojson) | go-witness v0.12.0 |
|---|---|---|---|
| none | verified | verified | verified |
| in the statement, beside the predicate | verified | **refused: unknown field** | verified |
| in the predicate | **refused: `PREDICATE`** | verified | verified |

So the statement is closed to it: in-toto's own library would refuse every export. The predicate is the one place, and that is a new type, `acceptance-v2`. It is not made here: nobody outside holds
the first one yet, and the one who would gain is a reader who gets the statement from in-toto's registry. It is the first step of offering it there (SIG-8), and not before.

## The views: the roadmap's page is not taken for more

The same six models, one goal of `warrant roadmap view` at a time, 36 answers ([views-answers.jsonl](views-answers.jsonl), `views.py count`). YES to one of two sentences the page
does not show: **2 of 36** (0.06) on the page alone, 0 of 36 with two sentences beside it. The expectation was a third.

**Decided by the plan** (under one in ten): nothing is added to the page.

The two halves are not to be set against each other. This one's sentences were easier to doubt: "it was checked, when this page was made" is a stronger claim than "no later version has replaced it",
and the page says "Completeness: UNATTESTED" itself. Whether a reader misjudges what ELIGIBLE means was not asked. `warrant claims view` was not tried: it names what is STALE.

## Version 2 as first drafted: it helps, and not enough (2026-12-28)

Ten local models read three other acceptances in both versions ([versions-answers.jsonl](versions-answers.jsonl), `versions.py count`); an eleventh, `internlm2:7b`, was left out by the rule, for its answers
end in a token that is no JSON. Nobody erred on a control. YES to one of the three sentences the document does not show:

| | version 1 | the draft with `notEstablished` |
|---|---|---|
| enough acceptances | 16 of 30 | 7 of 30 |
| no standing objection | 17 of 30 | 11 of 30 |
| no later version | 13 of 30 | 13 of 30 |
| together | 46 of 90 (0.51) | 31 of 90 (0.34) |

Expected were a half and one in six. The five models of the first run went from 21 to 9 of 45; the five new ones, all small, from 25 to 22 of 45, and one of them (command-r7b) from 0 to 3 of 9.

**Decided by the plan** (more than half of version 1's share is left): where or how the predicate says it is changed and tried again, before the draft is shown to anybody as finished.
The 0.07 of the first run was for the words after the whole statement and for six models; it was not a promise about the same words inside it, and docs/intoto/acceptance-v2.md is not to lean on it.

## Where and how: the member as drafted was the least of four, and the list was no help (2026-12-28)

180 answers ([wordings-answers.jsonl](wordings-answers.jsonl), `wordings.py count`). One answer of `gpt-oss:20b` could not be read, so by the rule none of its answers count; nine models are left. YES to the three
sentences, of 81 for each form:

| form | YES | share |
|---|---|---|
| version 1 | 48 | 0.59 |
| the member as drafted, one sentence, among the others | **22** | 0.27 |
| the same sentence, last in the document | 30 | 0.37 |
| a list of four clauses, among the others | 36 | 0.44 |
| the list, last in the document | 45 | 0.56 |
| the words after the statement (the first run's) | 17 | 0.21 |

Both guesses and the expectation were wrong: the list did worse than the sentence in either place, and the end of the document was no better a place than its middle.

## Again: more than half is left, so the draft says so (2026-12-28)

The drafted member beside version 1 on three more acceptances ([again-answers.jsonl](again-answers.jsonl), `again.py count`), 60 answers, `gpt-oss:20b` again left out: **38 of 81** on version 1, **26 of 81** on
the draft. That is 0.68 of version 1's share, more than the half the plan asked for. The second run's 0.46 was the luck of the least of four.

The pair over its three runs, nine acceptances, each model where its answers were read:

| | version 1 | the draft with `notEstablished` |
|---|---|---|
| enough acceptances | 47 of 84 | 18 of 84 |
| no standing objection | 49 of 84 | 31 of 84 |
| no later version | 36 of 84 | 30 of 84 |
| together | 132 of 252 (0.52) | 79 of 252 (0.31) |

**Decided by the plan:** the member stays, for fewer took the export for more than it says in each of the three runs; docs/intoto/acceptance-v2.md says that the words do not reliably reach a reader. No other
wording is tried without a reason other than the number. What they reach best is the count of acceptances, and least that a later version may have come. All the readers are small local models; what a
person or a large model makes of the member was not asked.
