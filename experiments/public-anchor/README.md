# This store's first stamp in Bitcoin, 2026-12-15

`646320fa.ots` is an OpenTimestamps proof of the records at commit `646320fa` (3,426 of them). `646320fa.header` is the
80-byte header of the block it reaches: 980319, 2026-12-15 20:03 UTC, 1 hour 52 minutes after the commit.

```bash
python3 -m warrant.public_anchor check --ots experiments/public-anchor/646320fa.ots --header "$(cat experiments/public-anchor/646320fa.header)"
```

It needs a clone with its history, and no network. It answers `CONFIRMED`, names the commit, and lists any of those records the
store no longer holds. `python3 -m warrant_agent.public_anchor confirm --ots FILE` fetches the header itself.

**What it shows.** These records existed before that block. The history up to them cannot be rewritten unseen: the stamped
root would be in no commit, or its records would be gone.

**What it does not show.** Anything about records filed later, or that the history before the stamp was never rewritten.
The header shows that a block's work went into it, not which chain it is in: a reader who needs that asks a node.

**Cost, measured once.** No money and no account. One request sent the 32-byte digest; a second, about three hours later, fetched the
block (tries before that found none). The proof is 1,239 bytes. Checking takes half a second here.
