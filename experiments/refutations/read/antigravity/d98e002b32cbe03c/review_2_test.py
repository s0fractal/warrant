#!/usr/bin/env python3
"""Review test for F2: legal None action coexisting with another action type must not crash."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import coalition as CO


def main() -> int:
    # None is the unique survival action at 's', coexisting with 'risky'
    game = CO.make_game(
        states=["s", "bad"],
        act_ok={"s": [None, "risky"], "bad": ["stay"]},
        env_ok={"s": ["e1", "e2"], "bad": ["e1"]},
        step={
            ("s", None, "e1"): ["s"],
            ("s", None, "e2"): ["s"],
            ("s", "risky", "e1"): ["s"],
            ("s", "risky", "e2"): ["bad"],
            ("bad", "stay", "e1"): ["bad"],
        },
    )
    safe = frozenset({"s"})

    try:
        live, dead = CO.check_live_env(game)
        if not live or dead:
            print(f"FAIL F2 check_live_env returned live={live}, dead={dead}")
            return 1

        pol = CO.synthesize_survival_policy(game, safe)
        if pol != {"s": None}:
            print(f"FAIL F2 synthesize_survival_policy returned {pol!r}, expected {{'s': None}}")
            return 1

        ok, info = CO.verify_survival_policy(game, safe, pol)
        if not ok or info.get("verified_states") != 1:
            print(f"FAIL F2 verify_survival_policy failed: ok={ok}, info={info}")
            return 1

        cert = CO.viability_certificate(game, safe)["certificate"]
        if cert.get("policy") != {"s": None} or not cert.get("policy_verified"):
            print(f"FAIL F2 viability_certificate mismatch: {cert}")
            return 1

        alt = CO.check_alternating_simulation(game, game, {"s": "s", "bad": "bad"})
        if not alt.get("is_alt_sim"):
            print(f"FAIL F2 identity check_alternating_simulation failed: {alt}")
            return 1
    except TypeError as exc:
        print(f"FAIL F2 TypeError with legal None action alongside str action: {exc}")
        return 1

    print("ok F2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
