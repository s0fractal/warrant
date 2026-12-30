# Strangers read the rules

A rule of docs/V3.md is read by whoever writes another implementation, and nothing tests its words. Here eight local models, each alone,
write a rule as a function over whole numbers from its words, a coding of the inputs and two or three examples. Every program is run on a
grid beside a reference and compared (`fed draft` of s0fractal/myc, branch `claude/draft-words`; the form is that of myc's MYC-14).

Each `NN-*.json` holds the words, the coding, the examples and what is not sent: the reference, the grid, and `expected`, the misreading the
asker foretold. All were committed before anyone was asked; the first answers are in `answers-1.txt`. Then the words of seven rules were changed and
committed, and the same models were asked again (`again/`, `answers-2.txt`), with coding, examples and grid unchanged.

## Results, 2026-12-22

How many of the eight wrote a program equal to the reference on the whole grid:

| rule | first | after rewording | what was misread |
| --- | --- | --- | --- |
| 08 reliance (§10) | 1 | 6 | a challenge of any version lowers it: five wrote the same program |
| 10 solo window (§14) | 1 | 6 | merged with no family at all: four the same |
| 09 changed files (§15) | 2 | 5 | one changed file undoes the other acceptances: four |
| 02 a challenge stands (§5) | 4 | 6 | "until" turned round: four |
| 03 guard met (§6) | 3 | 3 | the version's own attest spoils the others: two |
| 06 schema counts (§4) | 2 | 2 | the filer counted twice when it also attests: not cured |
| 05 weaker guard (§6) | 0 | 0 | leaving out a role taken as weaker: six the same, and not cured |
| 01, 04, 07 | 7, 1, 6 | not asked again | 04 was quoted without its rule 1, which is the asker's fault |

- **08 mattered most.** Under the old words a second implementation would show a lineage as CHALLENGED while the engine shows ELIGIBLE. The
  asker saw the doubt while writing the reference and changed the words before any answer to 08 was read.
- **05.** Its story ends below: more words made it worse.
- **What the asking of references found by itself:** the presence rule (§14) did not name the owner's reaction, which the gate counts; and no
  test held that the solo window needs a family (`E56b`, mutant `RL5`), nor that a challenge of a waiting version leaves reliance (`C5`, `RL1`).

## New readers, the same day (`fresh/`)

Six models of other families read both wordings of these seven rules and of four sentences of s0fractal/minds. The plan (`fresh/PLAN.md`) was
committed first. Of six, by truth value:

| rule | old words | new words |
| --- | --- | --- |
| 08, 09, 10 | 1, 1, 0 | 3, 3, 2 |
| 02, 06, 05 | 1, 1, 1 | 1, 1, 1 (05 as it then stood in docs/V3.md: 0) |
| 03 | 1 | 0 |
| minds 01, 02, 04, 08 | 1, 3, 2, 2 | 3, 3, 2, 1 |

- **The new words are not shown to help as a whole.** Nine pairs of reader and rule turned right and three turned wrong: a one-sided sign test
  gives 0.073, and the bar was 0.05. The gain lies in four rules, two readers each and none lost: 08, 09, 10 and minds 01. The first
  eight had made all of it look better than it is, for the words were chosen on their answers.
- **03** lost a reader and won none; the remark added to it is out of docs/V3.md again.
- **05 is misread because of its words.** Asked of all fourteen with other names for the inputs, the old words were read rightly by none and
  the new by one. The old words led twelve to one and the same mistake (a role left out is weaker), the three added sentences to several
  different ones. docs/V3.md now says it inside the list, "though it may name fewer". **Nobody has read that wording yet**; WAR-15 stays open.
- **minds 08:** "a key sealed both" was read as exactly one. With "at least one key" 8 of 14 are right; four overlook that chains of different
  genesis are no fork.

## Said by what must hold, 2026-12-23 (`positive/`)

Seven models that had read none of this (Zhipu, TII, LG, Cohere, 01.AI, Shanghai AI Lab, Alibaba) read each of the two rules three times: as it
stands, turned round to say what must hold, and as a control that gives the reference in the coding's own names. The plan was committed first.

| rule | control | as it stands | turned round |
| --- | --- | --- | --- |
| 05 weaker guard (§6) | 7 of 7 | 0 | 1 |
| 06 schema counts (§4) | 3 of 7 | 0 | 0 |

- **Not taken**, and docs/V3.md stays: 05 asked for more than half of seven. Every reader can write that function, and six of the seven still took a
  role left out for a fault, "though it may name fewer" notwithstanding. I had expected the new words to win.
- **06 is not decided:** three readers passed its control, and the plan asked for four.
- **So the words cannot be what holds another implementation to these rules.** The vectors are, and they were asked next: each of 27 misreadings, those
  above and those the askers foretold, was made in a copy of impl-js. **Seven agreed with every vector**, all four of the weaker guard among them: that
  rule was tested only by calling the function, never by assessing a store. They have worlds now (`L18`, `C8`, `K3` of tests/core_test.py), and
  `J42` of tests/impl_js_test.py keeps asking (tests/misreadings.py).
- **Then the same was asked of changes nobody had read into the rules:** 907 small generated changes of impl-js (a comparison turned, a condition
  dropped). Of those in the assessment rules 68 agreed with every vector. Among them: a guard of two roles met only by an actor who holds both, a
  schema changed by another author, a forked schema dropped in silence, an optional member that may not be null, one closed requirement
  taken for all. New worlds (`unseen_cases` of tests/core_test.py) leave 41, which by reading change no answer, or stand at the size limits
  or in the signature code, whose vectors are others. The Python engine answered every new world as docs/V3.md says.

## A rule read before it was merged, 2026-12-26 (`ended/`)

The ended key (docs/V3.md §10, pull request #893) was read by ten models before its words were merged; they were then changed, and the ten and five more
read the new ones. Both plans were committed before they were asked. By truth value, of the readers who passed the control:

| question | the ten, first words | the ten, new words | the five, first words | the five, new words |
| --- | --- | --- | --- | --- |
| 11 does a record signed by an ended key count | 2 of 6 | 2 | 3 of 5 | 5 |
| 12 a key taken from two sources | 2 of 8 | 2 | 1 of 5 | 3 |
| 13 which version of the rules is one | 0 of 7 | 3 | 1 of 5 | 3 |

- **The new words are in docs/V3.md**, by the plan's bar: more of the five who had read neither read them rightly. Nine pairs of reader and question turned right and none
  wrong. The five also met the first words in the same run, each question alone.
- **One thing nobody read:** docs/V3.md adds to the words of 13 that the author must hold `pr/acceptor` in the version before; without it "alone" would have been false.
- **What the first words never said** was found by reading the programs: the dates were said not to bound the list, and four readers let them bound the second key's line;
  nothing said what holds when no source ended the key, nor that the version before must bind the key at all.
- **A departure from the plan and an error in it:** for 13 no two readers wrote one wrong program, so by the first plan its words would have stayed; the second plan says why they did
  not. It counts 5 and 7 readers where compare.py counts 7 and 8 past the controls of 13 and 12; the table is right.
- **The mistakes are held by tests:** three as misreadings of impl-js (`11 …` of tests/misreadings.py; the vectors already refused all three), four where the rule lives elsewhere (mutants KE46M to KE49M).
- **Two shared mistakes were missed at first.** Codex found one on 2026-12-28 in the second round's answers: DeepSeek and Granite, both right on the control, took a source that names the
  record as a reason to reject it (12, wrong on 10 of 32 inputs). Both rounds counted together show another: Gemma and gpt-oss let a version of the rules pass whose own trust only
  drops the key that signed it (13). `compare.py` groups one round's answers at a time and was read for the first round alone. They are now held too: `12 …` of tests/misreadings.py,
  every input of 12 in both languages (impl_js_test J48; KE125M, KE126M), and KE127M for 13.

## What each input does, said outright, 2026-12-26 (`plain/`)

The two rules no wording had cured, §6 and §4, were written the way that had helped the ended key: the text says what the inputs that change nothing do. Ten judges
whose programs the words were not fitted to read them; plan and bar were committed first. Of the judges who passed the control:

| rule | control | words as they stood | new words |
| --- | --- | --- | --- |
| 05 weaker guard (§6) | 9 of 10 | 1 | 6 |
| 06 schema counts (§4), 0 standing for an absent quorum | 3 of 10 | 2 | 3 |
| 07 the same, the quorum always present | 4 of 10 | 2 | 4 |

- **Both are taken into docs/V3.md.** 06 decided nothing (the plan asked for four judges); 07 was planned after it as the last round.
- **§4 rests on four judges.** The other six wrote a wrong program from the control as well, which hands them the reference: most of them counted the filer's own attest after being told that it
  changes nothing. For those the reader is at fault and not the words.
- **Of the seven whose mistakes the words were written on** three now read §6 rightly, where none had, and none reads §4.
- The new words name the inputs of the coding that change nothing, as the control does: they close a question the old ones left open, and do not show that a reader without this coding would ask it.

- **The judges were strangers to the words and not to the two questions** (antigravity's challenge, 2026-12-30): nine of the ten had read older wordings of them on 2026-12-22, and only
  `muse-glimmer-1.5:30b-nvfp4` had read none. Counted by readers who had met neither rule, one judge decides nothing. The words stay; that strangers read them rightly is not shown, and WAR-15 is put
  off until there are such readers.

## Limits

One author wrote the questions, the references and the new words. The same models answered both times, once each, so a difference of one or
two is noise. A local model is a weak reader: when one parts alone, look at the model; when several write the same program, look at
the words. `qwen3-vl:8b` gave no program for six of the ten, then four of the seven, and is counted as not equal. The references were compared with the engine by
reading, not by running it.
