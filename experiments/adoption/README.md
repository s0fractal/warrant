# Adoption experiment (closed): what stays here

The experiment (plan record 4dd5fdc4, result 4f239352, s0fractal/warrant#385) is closed. Kept in the tree:

| file | why it stays |
| --- | --- |
| `PLAN.md` | the pre-registration; the registered record names its digest |
| `REGISTERED` | that record's id |
| `RESULTS.md` | what was measured |
| `entry/AGENTS.block.md` | the block measured; `warrant/entry.py` serves it byte for byte (tools_test IN1) |

The harness (`facts.py`, `fixture.py`, `scorer.py`, `mutants.py`, `run.py`, `summarize.py`), the smoke round and
round 1's transcripts (229 files) were removed from the tree on 2026-11-29: they answer nothing a reader of the
repository asks now, and listed a quarter of its files to every agent that looked. They are kept, unchanged, at the
tag `archive/2026-11-29/experiments-adoption`:

```sh
git fetch origin tag archive/2026-11-29/experiments-adoption
git checkout archive/2026-11-29/experiments-adoption -- experiments/adoption    # then its README is the procedure
```
