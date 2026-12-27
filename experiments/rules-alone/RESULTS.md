# No change of the rules has moved a record yet (WAR-24, 2026-12-27)

A store read under other rules may answer otherwise with no record added (s0fractal/manifesto, `FLOW.md`, sections 3 and 15). Before a view that tells the two
apart was built, such cases were looked for with [look.py](look.py) in every change of `.warrant/v3.json` on the main branch of eight stores: warrant,
minds, myc, interdict-mesh, sigma-glyph, primitives, manifesto, time-lab.

**32 changes of the trust or the profile, from 2026-10-27 to 2026-12-25: none moved a lineage.** Taking one role from its holders instead moves between 2
and 446 lineages in 27 of them, so there the count could have shown it; in the other five (two of myc, one each of manifesto, primitives and time-lab)
no role taken moves anything, and their zero says nothing.

**So nothing is built.** WAR-24 is put aside before the month it gave itself: two months of history were at hand. It is taken up again when `look.py` shows a change that
moved a lineage.

**Not looked at:** the engine's own versions (each release is compared with the one before it, `warrant.differential --release`); the records
of declared sources; and acceptances that go stale because the code changed, which `status` and `drift` already name.
