# A new rule is read before it is merged (WAR-15, the ended key), fixed before anyone was asked

WAR-15 asks that one new rule of docs/V3.md be read by strangers before its claim stands. The rule is §10 "A key that ended" of pull request #893,
in three questions: 11, whether a record signed by an ended key counts; 12, what a reader takes from two sources; 13, which version of the rules stands.

- **Readers**, one of a family, none of whom has seen this rule: `glm4:9b`, `falcon3:10b`, `exaone3.5:7.8b`, `command-r7b:7b`, `internlm2:7b`, `phi4:14b`,
  `olmo2:13b`, `granite3.3:8b`, `llama3.1:8b`, `gpt-oss:20b`. One that gives no program is named and left out.
- **Two texts of each question**: `now`, the rule's own sentences, and `control`, the reference in the coding's own names. Each once, alone, temperature 0. A reader
  who gets a control wrong is not counted for that question; with fewer than four counted readers nothing is decided.
- **The words stay** when more than half of the counted readers read them rightly. When not, and two or more wrote the same wrong program, the sentence is
  changed; the change is read by the readers who erred and by others who read neither, and is taken only if the others read it better than the old words.
- **Whatever the words do**, each wrong program that two readers wrote, and each `expected` below, becomes a change of impl-js in tests/misreadings.py, or of the
  browser's reader where the rule lives there, and some vector or case must refuse it. This is what holds another implementation.

I expect 11 to be read rightly, 12 to be misread (a source that has not ended the key taken as one that names nothing), and 13 in between.

## The second round, fixed after the first answers and before the second

The first round, by truth value (`compare.py`): of the readers who passed each control, 11 was read rightly by 2 of 6, 12 by 2 of 7, 13 by none of 5. No two wrote one
wrong program under 13, so by the plan its words would stay. **I depart from the plan there**, and in what the changes answer: the programs show what each text never said.
11: four of six let the two dates decide about the second key's line. 12: nothing says what holds when no source ended the key. 13: nothing says that the version before
must bind the key, and "takes away" is passed over. The new words say these.

- **Readers:** the ten again, and five who have read neither: `mistral-small3.2:24b`, `gemma4:26b-a4b-it-q4_K_M`, `qwen4:35b-a3b`, `deepseek-coder-v2:16b`, `muse-glimmer-1.5:30b-nvfp4`. The five read
  `control`, `now` and `new`; the ten read `new`.
- **The new words are taken** for a question when, among those of the five who pass its control, more read `new` rightly than `now`; or as many, and more of the ten than before.
