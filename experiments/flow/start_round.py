"""Start the 14-day round of warrant's experiments/flow (PLAN.md) with one command, run by the owner.

    python3 start_round.py --warrant ~/projects/warrant --owner-key PATH [--store ~/flow-round]

What it does, in order, and nothing else:
1. Makes an agent key (claude) and a meter key (launcher) under ~/.warrant-flow/ if they are not there.
2. Creates the experiment's own store (not warrant's .warrant/), signed by the owner's key.
3. As claude, drafts two purposes, one source and two grants (Claude's proposal; the amounts are not the owner's yet).
4. Prints them and asks the owner y/N. Only on y, the owner's key accepts each one (warrant attest): that is the start.
Nothing is sent anywhere. Keys stay on this machine."""
import argparse
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PURPOSES = ["warrant: перший сторонній користувач", "Живе доручення: продукт з experiments/flow"]
SOURCE_TEXT, HOURS = "час запусків агентів на m4", 20      # hours of agent runs per ISO week
SHARES = [6000, 4000]                                       # basis points, in the order of PURPOSES


def week(dt):
    y, w, _ = dt.isocalendar()
    return f"{y}-W{w:02d}"


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--warrant", required=True, help="a checkout of s0fractal/warrant")
    p.add_argument("--owner-key", required=True, help="the owner's seed file (under your home, private)")
    p.add_argument("--owner", default="s0fractal")
    p.add_argument("--store", default=str(Path.home() / "flow-round"))
    a = p.parse_args()
    W = Path(a.warrant).expanduser().resolve()
    sys.path[:0] = [str(W), str(W / "experiments" / "flow")]
    import flow as F
    from warrant import keys as K
    from warrant.repo import load_key

    kd = Path.home() / ".warrant-flow"
    kd.mkdir(mode=0o700, exist_ok=True)
    os.chmod(kd, 0o700)
    seeds = {}
    for who in ("claude", "launcher"):
        f = kd / f"{who}.key"
        if not f.exists():
            f.write_text(K.Key.generate().seed_hex() + "\n")
            os.chmod(f, 0o600)
        seeds[who] = f
    owner_key = Path(a.owner_key).expanduser().resolve()
    if not owner_key.exists():                      # a new owner key, made here, on the owner's own command
        owner_key.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        owner_key.write_text(K.Key.generate().seed_hex() + "\n")
        os.chmod(owner_key, 0o600)
        print(f"made a new owner key at {owner_key}; keep it, it is the only one that can change the round")
    pub = {w: K.Key.from_seed_hex(f.read_text().strip()).public for w, f in seeds.items()}
    opub = K.Key.from_seed_hex(owner_key.read_text().strip()).public

    root = Path(a.store).expanduser()
    root.mkdir(exist_ok=True)
    roles = {"schema/author": [a.owner], F.OWNER: [a.owner], F.METER: ["launcher"], "challenger": [a.owner]}
    keys = {a.owner: opub, "claude": pub["claude"], "launcher": pub["launcher"]}
    F.start(root, f"{a.owner}/flow-round", roles, keys, load_key(str(owner_key), str(root)))

    now = datetime.now(timezone.utc)
    first, last = week(now), week(now + timedelta(days=14))
    ck = load_key(str(seeds["claude"]), str(root))

    def put(schema, body):
        return F.put(root, "claude", ck, schema, body)

    ps = [put("purpose@1", {"state": "named", "text": t, "serves": []}) for t in PURPOSES]
    src = put("source@1", {"state": "flowing", "text": SOURCE_TEXT, "currency": "s", "amount": HOURS * 3600,
                           "cycle": first, "until": last})
    gs = [put("grant@1", {"state": "given", "from": src, "serves": pp, "to": "claude", "share_bp": sh, "floor": 0,
                          "until": last}) for pp, sh in zip(ps, SHARES)]

    print(f"Claude's proposal for the round, {first} to {last}:")
    print(f"  source: {SOURCE_TEXT}, {HOURS} h of agent runs a week")
    for t, sh in zip(PURPOSES, SHARES):
        print(f"  purpose: {t}  ->  {sh // 100}% to claude")
    if input("Accept these as yours and start the round? [y/N] ").strip().lower() != "y":
        print(f"Nothing accepted. The drafts wait in {root}; `flow.py show --root {root}` lists them.")
        return 1
    env = dict(os.environ, PYTHONPATH=str(W))
    for rid in ps + [src] + gs:
        subprocess.run([sys.executable, "-m", "warrant", "attest", "--actor", a.owner, "--key", str(owner_key), rid],
                       cwd=root, env=env, check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, str(W / "experiments/flow/flow.py"), "show", "--root", str(root)], check=True)
    print(f"Round started {now:%Y-%m-%d %H:%M} UTC. Agents run through experiments/flow/run.py --root {root}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
