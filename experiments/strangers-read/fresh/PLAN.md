# New readers for both wordings (WAR-15), fixed before anyone was asked

The new words were chosen after reading the answers of eight models, and the same eight read them again. That shows a fit to those eight.
Here readers who took no part read **both** wordings: `gpt-oss:20b` (OpenAI), `mistral-small3.2:24b` (Mistral), `phi4:14b` (Microsoft),
`llama3.1:8b` (Meta), `granite3.3:8b` (IBM), `olmo2:13b` (Ai2).

- **Asked:** the seven reworded rules of docs/V3.md as they were (`../02 … 10`) and as they were reworded (`../again/`), the wording the
  weaker-guard rule has now (`05-weaker-guard-now.json`), and the four reworded sentences of s0fractal/minds, old and new. Coding, examples,
  reference and grid are the same for both wordings. Each reader once for each text, alone, temperature 0, in no conversation.
- **Counted:** programs whose truth value equals the reference's on the whole grid (`compare.py`; as numbers where the answer is a code). An answer
  without a program that runs counts as not equal.
- **The new words helped** if, summed over the eleven rules, more (reader, rule) pairs turn from unequal to equal than back, with a one-sided
  sign test below 0.05. Said for a single rule only as counts: six readers cannot decide one rule.
- **WAR-15 asks** that 05 (as it stands now) and 06 (as reworded) be read rightly by most of the readers: at least 4 of 6. If they are not, and
  several write the same wrong program, the words are still at fault. If the wrong programs differ, the readers are.
- **A wording that lost** more readers than it won here is named, and goes back or is changed; it is not left because it is newer.

I expect 08, 10 and minds 01 to gain, and 03 and 06 to stay where they are.

## Added after the first count, before the second asking

`answers.txt`: the new words won 9 pairs and lost 3 (one-sided sign test 0.073), so by the bar above they are **not shown to help** as a whole.
On the weaker-guard rule two programs read `roles_left` where the rule speaks of `roles_extra`. Those names are the asker's, not the rule's. So
the first wording and the present one are asked again with `new_roles` and `dropped_roles` in their place and nothing else changed, of all
fourteen readers. If at least 8 of 14 then read the present wording rightly, the names were at fault; if not, the words stay so (WAR-15).
minds' exit rule is asked once more with "at least one key" for "a key", which several took for exactly one. No other text is asked again.
