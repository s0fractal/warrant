# Flow: what work is for, and how much it may take

An experiment outside the core (AGENTS.md, rule 7). It answers WAR-21 and WAR-22 of goal G23: before an agent starts, a
reader can see which living purpose the work serves, how much of a named resource it may take and until when; and a
person sees the shape they meant beside the one that came about. [PLAN.md](PLAN.md) says how it will be judged. Nothing
of it is in `warrant/` or `warrant_agent/`, and its records live in a store of their own, not in `.warrant/`.

| Record | What it says | In force by |
| --- | --- | --- |
| `purpose@1` | what work is for: `named` by a person, or `open` and serving another; `elsewhere` names the goal it stands for in another store | `named`: a person's acceptance |
| `source@1` | what comes in: a currency, an amount, the cycles (ISO weeks, UTC) | a person's acceptance |
| `grant@1` | from what, for which purpose, to whom, its share, floor, ceiling and last cycle | from a source: a person's acceptance; from a grant: its holder's signature |
| `spend@1` | what was taken, in which cycle, on which grant, or why on none | the signature of a meter |

An agent drafts and the person says yes: nobody's acceptance of their own record counts. `show` puts what waits as one question, in words, with what everybody would have if it is agreed to, and gives the one command
that agrees to all of it, whole or not at all. Where it does not add up it offers no yes, and says by how much, and who could make room by taking less.

`worlds.py` files at random and then asks whether the yes did what the page said: run it for a minute after each change of what `show` tells (`PYTHONPATH=. python experiments/flow/worlds.py 60`).

## The nine rules

`flow(records, cycle)` is pure. Each rule has a case in `flow_test.py` and mutants (`FL..`, `FR..` in `tests/mutants.py`).

1. **Nothing appears and nothing is lost.** At every node, in = passed on + spent + left. Whole numbers: shares in basis points, amounts in the smallest unit; what rounding leaves stays with the giver. (FL1, FL2, FL3)
2. **A grant is no wider than what it is taken from**, in amount or in time, and only its holder passes it on: a person gives from a source alone. (FL4, FL5, FL6, FL7, FL28)
3. **Shares, not sums.** Another amount of a source moves everything under it. Shares over the whole give nothing to any of them. (FL8, FL9, FL10)
4. **A floor.** A branch given less than its floor sleeps; what it would have had stays with the giver and goes to no other. (FL11)
5. **Currencies are not added.** There is no rate between them. (FL12)
6. **What comes back feeds a later cycle.** A grant stays on what it was first taken from, so none is taken from itself in a circle, and what runs on it stays with the giver that promised it. (FL13, FL14, FL32)
7. **A purpose is reached, not circled.** Every path of `serves` that counts ends at a purpose a person named. (FL15)
8. **Dead ground gives nothing new.** When a purpose ends or is objected to, the grants on it stop, with all under them; what was spent stays in sight. Of two copies of the store a goal lies in, the one that objects decides. (FL16, FL17, FL23, FL30)
9. **Not measured is not zero.** It is said, and its limit is held; what a grant's runs may take beyond what it has, for it ended or its share was cut, is held above it, and nobody there is promised it again. An objection to a spend frees nothing, nor does a second next version of it or of its grant: each grant that one of the two names holds the most they say of it; its meter's next version does. A number below zero measures nothing. Where a store this one names was not read, no work starts under a grant. (FL18, FL19, FL20, FL25, FL27, FL29, FL31, FL36, FL37, FL38, FR12, FR13, FR14, FR16)

## Use

```
python3 experiments/flow/flow.py init STORE --name OWNER/NAME --owner WHO=PUBLIC --meter launcher=PUBLIC --agent claude=PUBLIC --key OWNER_SEED
python3 experiments/flow/flow.py file grant@1 '{"state": "given", "from": "…", "serves": "…", "to": "claude", "share_bp": 4000, "floor": 0, "until": "2027-W03"}' --root STORE --actor claude --key SEED
python3 experiments/flow/flow.py show --root STORE --beside .
python3 experiments/flow/flow.py yes CODE --root STORE --actor OWNER --key OWNER_SEED --why "the auditor wrote"
python3 experiments/flow/flow.py no ID --why "not before Friday" --root STORE --actor OWNER --key OWNER_SEED
python3 experiments/flow/run.py --root STORE --meter launcher --key METER_SEED --by claude --what "…" --grant ID --limit 90m --beside . -- COMMAND
python3 experiments/flow/run.py --root STORE --meter launcher --key METER_SEED --by claude --what "…" --unplanned "why" -- COMMAND
```

`init` takes public keys: `warrant key --out SEED` makes a seed and prints its public key; `--agent` and the others may be repeated. An agent files what the person will say yes to (`--why TEXT` is shown to them beside it):

```
purpose@1  {"state": "named", "text": "ship the newsletter"}
source@1   {"state": "flowing", "text": "agents' hours", "currency": "s", "amount": 36000, "cycle": "2027-W02", "until": "2027-W05"}
```

The launcher measures seconds and calls them `s`: 36000 is ten hours, in every week from `cycle` to `until`. `show` says first, in sentences, where the time went, beside where it was meant to go,
what a person changed in that week and why, and what waits for them; `--all` adds every id and number. To move a share from one grant to another, the holder of each files a next version of it (`--lineage ID`); until the last of them is filed
the question does not add up. On a Monday, before anything was done, `show` opens on the week before; `--cycle` reads any other.
`flow.py stop ID --why TEXT --actor PERSON --key SEED --root STORE` ends a purpose, a source or a grant, whoever filed it.

## What it does not do

- **A record stops nobody.** The launcher does, and only work started through it. Whoever runs the command without it is seen by nothing here.
- The launcher measures the time from start to end on a clock that on some systems stands still while the machine sleeps, and nothing else: not tokens, not money, not whether the time was well spent. Tokens come when the tool itself reports them.
- The meter's seed is a file. An agent of the same user can read it, and `--by` is what the caller says. It keeps an honest agent's account out of its own hands; it does not hold off one that forges.
- What leaves the command's process group (a daemon) outlives the limit.
- A limit holds the work and its ending: the command is told to end ten seconds before the limit is out, or a quarter of a short limit before, and is ended by force half a second
  before (FR5). On a machine so busy that this takes longer, what it took is written down as it was, over the limit. Work that ran and could not be written down is said so
  (exit 125), and is not to be run again for that (FR15).
- A run is counted to the week it began in. When the week turns, or the grant's end comes too near, before the work has started, nothing is started, and a promise already
  written down is settled at 0 s: run it again.
- Each grant is taken from one thing. Several grants may serve one purpose, so what flows into a purpose is a sum over grants; the figure does not draw that sum yet.
- Only who filed a purpose or a grant files its next version, whoever accepted it. A person stops one that another filed by an objection (`flow.py stop ID --why TEXT`), which can stop work, never widen it.
- It buys nothing and moves no money.
