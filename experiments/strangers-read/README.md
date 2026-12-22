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
| 03 guard met (§6) | 3 | 3 | the version's own attest spoils the others: two; gone after, other slips came |
| 06 schema counts (§4) | 2 | 2 | the filer counted twice when it also attests: not cured |
| 05 weaker guard (§6) | 0 | 0 | leaving out a role taken as weaker: six the same, and not cured |
| 01, 04, 07 | 7, 1, 6 | not asked again | 04 was quoted without its rule 1, which is the asker's fault |

- **08 mattered most.** Under the old words a second implementation would show a lineage as CHALLENGED while the engine shows ELIGIBLE. The
  asker saw the doubt while writing the reference and changed the words before any answer to 08 was read.
- **05.** The second wording also ended in a sentence on quorum 0 that misled two more. It is put otherwise now and was not asked again:
  a third round on the same eight would fit the words to them.
- **What the asking of references found by itself:** the presence rule (§14) did not name the owner's reaction, which the gate counts; and no
  test held that the solo window needs a family (`E56b`, mutant `RL5`), nor that a challenge of a waiting version leaves reliance (`C5`, `RL1`).

## Limits

One author wrote the questions, the references and the new words. The same models answered both times, once each, so a difference of one or
two is noise. A local model is a weak reader: when one parts alone, look at the model; when several write the same program, look at
the words. `qwen3-vl:8b` gave no program for six of the ten, then four of the seven, and is counted as not equal. The references were compared with the engine by
reading, not by running it.
