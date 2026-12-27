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
word for word those tried. A person or a policy engine was not asked, nor were the Markdown views.
