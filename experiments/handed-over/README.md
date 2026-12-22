# Does a package say what the store says? (2026-12-22)

Each lineage's effective version is exported as an agent would hand it over (`handoff export`) and read by `warrant verify` under the
store's own trust and profile. `rely` should be true exactly where the store reads `ELIGIBLE`.

489 lineages: all of myc (127), minds (126) and interdict-mesh (178), and up to four of each schema, state and reliance of warrant (58 of
1007). **None differed**, read beside the checkout. Read alone, four of warrant's were not relied on though the store reads them
`ELIGIBLE`: their acceptances pin files, and with no checkout nobody compares those. That is the rule (docs/V3.md §10).

Size: of 84 lineages of warrant, a claim's package is 467 KB at the median, of which 444 KB is one blob, the map of the migration from
Warrant 2. It has to travel, since the older versions of the claim are unsigned and only the map vouches for them. A part of the map proves
nothing, because the migrator signed the hash of the whole.
