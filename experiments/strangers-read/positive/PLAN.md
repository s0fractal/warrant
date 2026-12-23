# Say what must hold (WAR-15), fixed before anyone was asked

Two rules stayed misread: what a weaker guard is (docs/V3.md §6) and that a schema's filer is counted once (§4). Both were mended by adding a
remark about the misreading, and the remarks did not help. Here each is said the other way round: §6 by what a guard must ask for and not by
what makes it weaker, §4 by who stands behind a record and not by how the counting goes.

- **Readers who have read none of these texts:** `glm4:9b` (Zhipu), `falcon3:10b` (TII), `exaone3.5:7.8b` (LG), `command-r7b` (Cohere),
  `yi-coder:9b` (01.AI), `internlm2:7b` (Shanghai AI Lab), `qwen4:35b-a3b` (Alibaba, a generation later than those that read). One that cannot be
  had or gives no answer at all is named and left out.
- **Three texts of each rule**, with one coding, two examples, reference and grid: `now` (docs/V3.md as it stands), `new`, and `control`, which says the
  reference in the coding's own names. Each once, alone, temperature 0.
- **The control parts the reader from the words.** A reader who gets the control of a rule wrong cannot write such a function at all and is not
  counted for that rule.
- **The new words are taken** for a rule if more than half of the counted readers read them rightly, and no fewer than read `now`. With fewer than
  four counted readers nothing is decided.
- **If `new` fails** while the controls pass: the words are still at fault when several write the same wrong program, and the readers are when
  their wrong programs differ.

I expect `new` to win on §6 and little change on §4, whose coding (`again`) invites counting the filer twice.
