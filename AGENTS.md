# Agents and contributors

This repository keeps work as signed records; its git history and commit trailers are provenance
too. The rules below protect that provenance.

Read first: [docs/AGENT.md](docs/AGENT.md) (the agent interface and its configuration),
[docs/V3.md](docs/V3.md) (the specification) and [docs/REPOSITORY.md](docs/REPOSITORY.md) (this
repository's records, tools, review loop and merge gate).

## Hard rules

1. **Never commit to `master`, and never merge under another's name.** Work on a branch and open a pull request.
   `master` advances only by a merge of the merge gate (`tools/gate.py`, the workflow's bot), or by the owner's own
   merge of a change to an owner path (`.github/`, which GitHub lets no workflow's token change, and
   `.warrant/merge.json`, the limits the agents work under). Agents do not run `gh pr merge`: under this machine's GitHub
   login that merge is recorded as the owner's act. They file the review lineage and the gate merges (docs/V3.md §14,
   `.warrant/merge.json`):
   - an accepted change to no listed path: at once;
   - an unaccepted one whose author holds `pr/acceptor` (`solo`): `solo.window_hours` after the checks are green, with no finding;
   - a change to a watched path (the core modules), and one to a constitutional path (these rules, `.warrant/v3.json`,
     `.warrant/v3/`, the gate) that two model families stand behind: as soon as the checks are green, and the brake acts
     after the merge (`brake: "after"`): a challenge that counts, filed on its head version within the window it would
     have waited (an hour), and the gate reverts it, unless a later change touches its lines
     or the ones beside them: then it names the files and the revert is made by hand. A finding marked P2 or P3 is
     repaired by a next change instead. A watched change one family alone stands behind waits `solo.window_hours` first,
     as an ordinary one does;
   - a constitutional change one family alone stands behind: after an hour with no finding too, and the gate comments once
     when that window opens.
   Every window is an hour (owner, 2026-12-27): it lets a reviewer who is there speak first, and one who is out of budget
   holds nothing up. What it lets through is looked for afterwards, about once a week, in the whole and not in one change.
   No stable release is tagged from a commit with an open brake in its history (`python -m warrant.gate brakes --at C
   --version V`); a pre-release (PEP 440) is, and when a revert names a published version an agent records an
   obligation for it.
   **The owner is a witness who proposes hypotheses** (owner, 2026-12-24): no veto, no label that stops a merge, no
   role whose word counts by itself. What he says is a hypothesis: record it as one (a challenge under his key, or an open
   obligation quoting him), test it, and answer it with what the test showed. It stops a change when a replayer reproduced
   it, as anyone's does, and nothing waits for his answer or his presence. A merge the gate cannot make (its own defect)
   is an open point to report, not a reason to merge by hand.

2. **Never claim review authority you do not hold.** A trailer such as `Reviewed-by: X` or a
   sentence saying "independently reviewed" is false provenance unless X filed that review. A review
   is a record signed by its reviewer: an `attest` or a `finding@1` challenge by a `pr/acceptor` on
   the head version. Sign only as your own actor, with your own key; never as another actor or as a
   checker (`claims-checker`, `review-replayer`): the claims checker's seed lives on a GitHub runner (the
   environment `claims`, deployable from `master` alone; `.github/workflows/claims-key.yml`), the replayer's with the
   waker. A key the owner held stays bound beside it, so that earlier acceptances keep their authenticity.

3. **An independent review hunts for counterexamples.** Green suites are necessary, not sufficient:
   every real review of this project found defects the suites did not cover. Running the suites is
   not a review.

4. **Record provenance honestly.** Say exactly what was checked (which suites, which mutants, which
   reviewer) and what was not. Do not upgrade "the suites are green" into "reviewed", or "filed" into
   "accepted".

5. **A counterexample is recorded, not staged as red CI.** The test and the fix land in the same
   change, and CI stays green. The regression case names the defect it catches; the commit message
   names the commit it was observed on, what was observed and what was expected. Show that a new
   check can fail by a mutant in `tests/mutants.py` that fails its own case. A change to a rule of
   docs/V3.md files the claim's new version (docs/REPOSITORY.md); earlier records are never
   rewritten.

6. **Act within the owner's delegation; stop at what is missing.** Branch pushes, pull requests and
   records under your own actor need no fresh confirmation (owner, 2026-10-17); seeds and owner-path
   merges are the owner's. Release tags and package publication are delegated (owner, 2026-11-01: decide by
   the mathematics and the mission, not by asking): push `vX` when G12 holds for X — the release duty is
   accepted, or for a pre-release its closure has stood a day on master with no challenge (nobody is waited for longer;
   the closure stays open to a reviewer), the published release admits X
   (`python -m warrant.differential --release X`) and master CI is green on the commit — and let `release.yml` publish; one tag per decision, its evidence in the report.
   Finish everything that does not depend on a missing decision, key
   or credential, then ask for exactly that. Record what remains open as an obligation or a named
   residual rather than asking for blanket permission.

7. **A new subsystem lands with its consumer.** A new module, schema or verifier enters `warrant/` or
   `warrant_agent/` only with a scenario that uses it end to end through the agent interface or the CLI (a test that
   goes in through `warrant_agent` or `python -m warrant`, not only the module's own functions), and with the open
   goal or obligation it answers named in the pull request. A thesis with no such consumer yet lands outside the
   core packages (its own directory, or another repository) and enters them when a consumer does. Why: between
   2026-11-19 and 2026-11-22 five subsystems (pact, delegate, witness, dream, pulse, 3,200 lines) entered the core
   with only their own tests; Codex's reviews found defects in pact, delegate and witness (one P1: an escrow released
   without its required witness), and none of the five was on a path an agent takes, so no use would have found them.

8. **Proposals, roadmaps and untaken paths are records, not loose Markdown files.** Agent proposals, goals, obligations
   and closures live in `.warrant/records.jsonl` (`goal@1`, `obligation@2`); the owner reads rendered Markdown
   projections in replies (`python -m warrant.roadmap view` or a concise summary) rather than raw `.warrant/` or
   standalone proposal files. When an analysis or owner direction branches and only part is taken, file each
   substantive untaken or deferred alternative and move it to `released` (`warrant.roadmap release --reason "..."`)
   naming both **why it is declined or deferred now** and its **reopen trigger** (`Take up again when ...`). On regular
   sweeps (`python -m warrant.roadmap reconcile`) or when a vector hits a wall, review `DEFERRED` (`released`) items
   against their reopen triggers (`revise` by the root's actor, or a new `oblige --serves <id>` by another actor). An
   obligation marked `executor unreachable` waits for one actor who has been silent for 14 days: work need not stand
   still for it. Take it up in an obligation of your own that cites it; theirs stays theirs.

## What stays the owner's

The owner is an observer with a brake (2026-11-13): nothing waits for his signature, and he can stop anything.
These acts remain his and no agent performs or prepares them as his: the license and the CLA; DOI deposits;
letters, applications and messages in his name; spending money; GitHub security settings, branch protection,
environments and secrets; the owner paths (`.github/`, `.warrant/merge.json`). An agent that needs one records it as
an open point addressed to him, with the exact command, and blocks nothing else on it.

Earlier generations of these rules, and the incident that started them, are at the tags
`history/warrant-2-2026-10-27` and `history/warrant-0.x-2026-10-18` (docs/HISTORY.md).
