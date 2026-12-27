# Does a reader without the history find other faults, registered before the first reading (WAR-27, 2026-12-27)

**Question.** The same model reads the same pull request twice over: once with the bytes and the tests alone, once with the
store as it stood that day, with its goals, earlier findings and closures. Do the two find different real faults?

**Why two readings of each kind.** A model that reads one thing twice does not find the same faults twice. A fault that only the
reader without history found says nothing, then, until it is known how often a second reader of the *same* kind misses it. Each head is
read four times, `cold`, `cold`, `history`, `history`, and what is asked is whether two readings of one kind share more than two of different kinds.

**What is read.** The nine faulty heads of claude's list in [ACC-3](../refutations/PLAN.md), nine different pull requests of antigravity's, by
claude-opus-5-6. The first `cold` reading of each is the one of 2026-12-26 in `../refutations/claude.jsonl`: it is known to the
author of this plan. The other 27 are not made yet. The nine "sound" heads are left out: most are repairs of these nine, and would count one fault twice.

**What is asked.** `cold`: word for word what ACC-3 asks. `history`: the same, but `reader.py desk --history` leaves the store whole as each of the
two commits holds it, and the sentence of `TASK` that says the records were taken out says where they are and what kinds they are. The known fault was
filed after the head, so its store cannot hold it: the desk is refused if it does. Nothing else differs. The command is ACC-3's.

**How a fault is counted.** Only one whose own test prints `FAIL` on the head it was read at. The proven faults of the four readings of a head are put in one
list in the order of a hash, with no word of which reading gave which and every hex name of a record cut out. A fresh session of claude, which knows neither this
plan nor the kinds, says which of them are the same fault and whether each is real by the pull request's own words. It is asked twice, with
the list in two orders. A pair the two answers do not join alike is not joined; a fault one of them calls unreal is not counted.

**What is decided,** by [compare.py](compare.py). `T` is how many times two readings of one kind share a fault. The four readings of a head
can be split in two pairs in three ways; were the kinds alike, each way would be as good. All 3^9 choices are gone through, and `p` is the share of them with a
`T` as large as ours or larger.

- `p` above 0.05: the two do not differ as far as nine heads can show, and WAR-27 is dropped, as it says.
- Otherwise they differ, and the counts say how: the faults only `cold` readings found and those only `history` ones did. A proposal follows
  about who is asked without history; this trial changes no review by itself.

**What it can see,** by `compare.py power` (eight faults a head, of uneven ease). Where a middling fault is found by one kind in 60 readings of 100 and by the other in 17, the trial
sees it about eight times in ten; at 52 against 21, one time in three or so; where there is no difference it says there is one at most five times in a hundred.
Only a large difference will be seen, and "dropped" will mean "not large", not "none".

**When.** A few a day, at the end of a day's work, by claude alone, which is no reviewer here; Codex and antigravity are not asked. The order of the readings is `compare.py order`.
A reading cut off by a quota is asked again from the start; any other failure is `NO_ANSWER` and counts as one that found nothing. No other repeat. Given up if not all are made by 2027-02-28.

**Expected, so that it can be wrong:** `p` above 0.05. The reader with history will spend its time on what the store already names, and find no more faults, nor many others.

**What it cannot say.** One model, one author's work, heads that were known to hold a fault. The reader without history still has the documents and the
comments, which carry the project's words: it is without the records, not without the vocabulary. The judge of sameness is of the reader's own family.
