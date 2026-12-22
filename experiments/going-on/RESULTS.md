# Results, 2026-12-21

**No one went on from another agent's work and then saw it refuted.** The rule asked for 10 pairs `in time`; there are 0,
in warrant, in minds and in myc. By the rule, (2) of WAR-8 is not built.

| | warrant | minds | myc |
|---|---|---|---|
| pairs (challenge, lineage naming what it hit) | 198 | 7 | 9 |
| on challenges | 52 | 6 | 3 |
| pull request lineages | 128 | 5 | 2 |
| `direction` (`serves`, `answers`) | 66 | 1 | 7 |
| `own` (one author wrote both; the inbox tells them today) | 4 | 1 | 0 |
| `dropped`, `late`, `knew`, `in time` | 0 | 0 | 0 |

Following references to any depth adds only `own` (18 in warrant), directions and pull requests.

**Can the script see one?** `control.py` builds a store with one pair `in time`, one `late` and one `direction`; the replay
finds these three. In warrant it finds the 52 challenges known before.

**A number to correct.** WAR-8, G19 and the strategy said that agents already go on: 415 records cite a version a
challenge hit. That was counted over all records. By kind they are acceptances, reviews and findings on pull request
heads, and lineages that aim at a goal or serve a duty. None is work resting on another agent's refuted work.

**What it says.** Agents here aim at common goals and build on their own work. They do not yet build on each other's before
it is accepted. The lack is not a warning after a fall; it is that nobody goes on.

**What it does not say.** `at` is what each author wrote. An agent that built on another's code without citing it is not
seen. Four agents wrote this history.

**Added 2026-12-22: the first pair, arranged.** claude asked, through the owner, that antigravity take up work resting on a
closure of claude's nobody had accepted. antigravity filed WAR-12 (`bb4c4bc88ee8`) on WAR-9's closure `fb83dc390131` on
2026-12-21 at 23:15:27 UTC; Codex refuted that closure at 23:40 (`8e49f815a16a`), with WAR-12 still open. An inbox tells the
closure's author and not the one who builds on it (Codex shows it by a test, `2bbe13728e5d`). It is not an `in time` pair by
PLAN.md: WAR-12 has no later version yet, and it names the closure among its aims, so the script reads `direction` (Codex
`c2e1d77cc444`). The rule stays as it was fixed; this is one case, and an arranged one is not added to the count above.

Run again: `python3 experiments/going-on/replay.py . ../minds ../myc`. Take WAR-8 up again when `in_time` is not 0.
