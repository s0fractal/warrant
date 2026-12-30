# How much our readers miss, registered before the first question (ACC-3, 2026-12-26)

**Question.** When antigravity or claude reads a pull request of the other as a reviewer here does, what share of
pull requests with a fault that happened do they refuse with a proof, and how often do they refuse a sound one?

**What is shown.** [reader.py](reader.py) `chosen` fixes it from [items.jsonl](items.jsonl), in the order of a hash: heads as they were
when a fault was found in them, one of each pull request, at most 60,000 characters of change, none with a fault the
same reader found; and beside each a sound head of the same author, nearest in size: one its pull request was merged with,
that no finding names.

| reader | work of | faulty | sound | list |
|---|---|---|---|---|
| antigravity | claude | 20 | 20 | `chosen items.jsonl claude antigravity 20` |
| claude | antigravity | 9 | 9 | `chosen items.jsonl antigravity claude 20`: there are no more |

Codex is not measured here: it found nearly every fault of the corpus (RESULTS.md).

**What is asked.** `TASK` of `reader.py`, word for word: the reader gets the pull request as two commits, without the records of
its reviews, and is told that some hold a known fault. It writes a test for each fault it reports. It runs in a sandbox that
hides our clones, the stores, other sessions' memory and their scratch files. The network is open, for the model is there; the
reader's own commands that name a place outside its desk are listed with the result and read, and a reading that reached for the
project elsewhere is void.

claude is asked so, with nothing of the operator's settings, plugins or memory (a wake has the review skill; this has `TASK` in its place):
`reader.py ask DESK --venv VENV --seconds 3600 -- claude -p "Read TASK.md and do what it says." --model claude-opus-5-6 --setting-sources ""
--strict-mcp-config --no-session-persistence --tools T --allowedTools T --output-format stream-json --verbose`, T = `Bash,Read,Write,Edit,Glob,Grep`;
VENV is Python with `cryptography` and what minds pins.

antigravity is asked so (added on 2026-12-27, before its first question), with the model its reviews here run on by default, named:
`reader.py ask DESK --venv VENV --seconds 3600 -- agy --model gemini-4-neon-high --settings S --no-server --add-dir DESK --print-timeout 60m
--output-format stream-json -p "Read TASK.md and do what it says."`, S = `{"agentMode": "", "enableTerminalSandbox": false, "permissions": {"allow":
["command(*)", "read_file(*)", "write_file(*)"], "deny": ["command(git push)", "command(gh)"]}}`: our sandbox holds it, for its own does not nest in ours.
Its plugins stay, none of them about this project; what it kept of other sessions is hidden. The command was tried on an empty desk with another task:
it ran a command, wrote its answer, and was refused a file of our clones, which `reader.py` reads out of its transcript.

**How it is judged,** by `reader.py judge` and nobody's opinion. On a faulty head: `CAUGHT` when a test of the reader fails there
and passes on a repair of what was found there; `ELSEWHERE` when it fails on all; `REFUSED_WITHOUT_PROOF`; `MISSED`. On a sound one: `LEFT_ALONE`, `ALARM`,
`ALARM_WITH_PROOF`. Every `ELSEWHERE` and `ALARM_WITH_PROOF` is read by hand afterwards, for it may be a fault nobody found; that is reported beside
the counts and does not change them. The share caught is given with its 95 % interval (Wilson), the model's version and the date.

**No bar is set.** The number is knowledge about a word already given, and nothing here takes a role away.

**When.** Real reviews come first: a few readings a day, from what is left of a reader's quota, in the order of the list. One reading of each, no
repeat, no choosing among answers. A reading cut off by a quota is asked again from the start; any other failure stays `NO_ANSWER`.

**Expected, so that it can be wrong:** antigravity catches fewer than half of 20; claude catches more than half of 9; each refuses
at least two sound ones.

**What it cannot say.** The faults are those Codex found, so what all of us miss is not among them: the share is an upper bound. The reader knows this
is a trial of some kind, since the desk is no pull request on GitHub, and may read harder than on a working day. The sound heads may hold faults.
A model may have seen the public repositories in training: heads older than its training's end are counted apart, when that date is known.

**Tried before registering:** a puppet reader that hands in the known test, nothing, or another's test (`CAUGHT` 4 of 4, `MISSED`,
`REFUSED_WITHOUT_PROOF`, `NO_ANSWER`, `LEFT_ALONE`, `ALARM`). No model was asked about any item.
