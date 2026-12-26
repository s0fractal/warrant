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
