# A witness that signs real histories, day by day (2026-12-22)

Obligation `cf5a5d116d22` named what nobody had tried on witnessed roots (docs/V3.md §16): snapshots signed over time, and stores other
than this one. `days.py` clones a repository into a temporary folder, gives a scratch witness a scratch key, puts the store back as it was at
the end of each day, and has the witness sign it. Then it proves up to 18 lineages against the last snapshot, asks for a rollback, and leaves
challenges out. Nothing is written to the repository it reads.

```bash
PYTHONPATH=. python experiments/witness-days/days.py minds 2        # one of its STORES, every 2nd day
```

| store | days signed | a whole package, before → now | a challenge left out |
|---|---|---|---|
| minds | 31 | holds → holds | named |
| myc | 8 | holds → holds | named |
| interdict-mesh | 21 | refused where a migration carried a record → holds | named |
| warrant, since 2026-11-18 | 9 | refused there, and where a source keeps the acceptance → holds | named |

- No lineage of snapshots forked, and each snapshot looked at (`snapshot check`, about eight a store) held.
- A witness of this store that had begun before 2026-11-18 would have stopped there: 4191 lines moved to the checkers' own store.
- The Python and the JavaScript engine gave the same assessment of six stores (minds, myc, interdict-mesh, primitives, time-lab,
  `stores/anchors`), and the browser reader's frame was the engine's in 129 lineages of theirs, about 25 a store.

The days are those of the first runs. After the fix the script was rewritten and run again: every day of minds, myc and interdict-mesh, and
every ninth of warrant's (80 s).
