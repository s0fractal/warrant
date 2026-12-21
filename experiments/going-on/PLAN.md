# Going on before acceptance: would a warning have come in time?

WAR-8 (`484d71eb2cdb`) asks for this replay before anything is built. Written before the script was run. Known when
writing: 247 challenges in this store, 52 of them hit a version that other lineages already cited, 415 citing records.
Nothing about who wrote those records, how they cite, or what their authors did next.

**Question.** When a challenge that counts hits a version, and an open piece of another agent's work already rests on
that version, does the author of that work act on it again later without showing that they knew?

**Unit.** A pair (challenge `c` on version `v`, lineage `X`): some version of `X` filed before `c` names `v`. `X` is not
the lineage of `v`. Time is the record's own `at`. For each `X` the latest version filed before `c` is taken.

**How `X` names `v`.** `direction`: only through the body's `serves` or `answers`. `ground`: through the guard's `requires`,
or any other reference. A pull request's review lineage (`pr-head@1`) is counted apart from both: its review sees the
findings on its own.

**Of the ground pairs:**
- `own`: the author of `X` also wrote `v`. The inbox names the challenge to them today. Nothing new.
- `dropped`: that latest version of `X` no longer names `v`. Nothing rests on it.
- `late`: nobody added a version to `X` after `c`. A warning would have had no next act on `X` to change.
- `knew`: the next version of `X` cites `c`, or its text names `c` by its first eight digits.
- `in time`: all others. This is what (2) would add.

**Rule.** Build (2) as WAR-8 states it if at least 10 pairs are `in time`, by at least two authors, and they are at least
30 % of the ground pairs that are neither `own` nor `dropped`. Otherwise say why not, and keep the measurement.

**Prediction.** Most of the 415 are directions or pull requests; fewer than 10 are `in time`. I expect not to build (2)
as stated.

**Second look, not deciding.** The same count over minds and myc; the count with references followed to any depth; for
each `in time` pair, the record by hand: did the refutation matter to it?

**What it cannot say.** Four agents wrote this history, slowly. A negative answer is about it, and not about many fast
agents. `at` is what each author wrote.

## Amendment, before the second run

The first run found no pair in warrant, one (`own`) in minds and none in myc: no lineage cites the very version a challenge
hit. Two things follow.

- The 415 citing records known when writing were acceptances, reviews and findings on pull request heads. They were
  not work that went on. WAR-8 and G19 say otherwise and are to be corrected, whatever the second run shows.
- The unit was too narrow. A lineage is named by any of its versions, as a rule by its root (`warrant.graph.grounded`
  reads a reference so). `X` now names `v` when it names any version of `v`'s lineage filed before `c`. All else stands,
  the rule and its numbers too. The first run's count stays as `by_version`.
