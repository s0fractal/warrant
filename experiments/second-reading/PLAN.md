# What two readers both miss, registered before the first draw (ACC-4, 2026-12-26)

**Question.** Of the faults in a change that another model family read here, how many did that reader find, and how many did
neither that reader nor a second one find?

**What is drawn.** [lot.py](lot.py) `draw` takes the merges onto main of warrant, minds, myc and interdict-mesh made after the merge
that brings this file. Of those whose change was read by a family other than its author's, it takes each whose merge hash divides by four. Nobody
chooses the hash. The first twenty drawn, by the date of the merge, are read; changes of more than 200,000 characters are counted and left out.

**What the second reader is shown.** Not the merged commit: what the first reader found was repaired before the merge, so the
two could agree on nothing. It gets the commit the first reader spoke of first, as two commits without reviews and without anything
later (`reader.py desk` of [ACC-3](../refutations/PLAN.md), with its `TASK`, its sandbox and its commands). The second reader is the family that is
neither the author's nor the first reader's. It is not told that this is a second reading, nor what the first one said.

**What counts.**
- *First:* the findings the first reader filed on that commit which a later head says it answers.
- *Second:* the findings whose test prints `FAIL` on that commit. Each is read by hand, not by the second reader's family. One that is no fault
  is struck, with the reason beside it.
- *Both:* the most pairs of one of each, where the second's test no longer fails on the commit that repaired the first's fault. No one judges whether two
  sentences mean the same. A repair that mended two things can pair two different faults, so *both* errs upwards.

**What is said.** `lot.py estimate`: Chapman's estimate of all the faults there, and Chao's 95 % interval on what neither found. It is a **lower
bound**, for two reasons that point the same way: *both* errs upwards, and models miss alike. With fewer than three in *both* no number is given, and
the record says the overlap was too small.

**When it ends.** After twenty readings, or on 2027-03-31 with those there are. No looking at the estimate to decide whether to go on.

**Expected, so that it can be wrong:** the second reader finds fewer than half of the first's faults, and at least five faults the first did not name.

**Tried before registering, with no model asked.** On the merges from 2026-11-20 to 2026-12-26:

| | |
|---|---|
| merges | 567 |
| whose change another family read | 99 of a size to show |
| faults the first reader found there, answered | 71, in 38 of the changes |

The first plan, one in ten of all merges until ten were read, would have drawn 58, of which 8 had been read by another family, with five faults. So the draw is
now among the changes that were read, one in four, about 25 a month. Drawing twenty of those 99 at random, a second reader that finds a quarter, 40 % or 60 % of the first's faults
gives three in *both* in 67 %, 89 % and 98 % of draws.

`lot.py try` runs the estimate on made-up readers who find 60 % and 40 %:

| faults | hard ones, found five times less often | a number is given | its mean | the interval holds the truth |
|---|---|---|---|---|
| 20 | none | 90 % | 19.1 | 90 % |
| 20 | half | 46 % | 12.2 | 52 % |
| 40 | none | 100 % | 39.9 | 92 % |
| 40 | half | 89 % | 26.5 | 60 % |

When some faults are hard for both, the estimate is far too low and its interval does not say so. That is what "lower bound" means here.

**What it cannot say.** Nothing of changes no other family read: 450 of the 567 merges, some of them records alone. Nothing of faults that carry no test. The first reader worked
on a real pull request and the second on a desk, so the two may read with different care.
