#!/usr/bin/env python3
"""Review test for F1: dead target actions must not vacuously satisfy alternating simulation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import coalition as CO


def main() -> int:
    # g1 is live: a --(go, e)--> b, b --(stay, e)--> b
    g1 = CO.make_game(
        states=["a", "b"],
        act_ok={"a": ["go"], "b": ["stay"]},
        env_ok={"a": ["e"], "b": ["e"]},
        step={
            ("a", "go", "e"): ["b"],
            ("b", "stay", "e"): ["b"],
        },
    )
    # g2 drops the transition from a, leaving (a, go) dead (zero successors)
    g2 = CO.make_game(
        states=["a", "b"],
        act_ok={"a": ["go"], "b": ["stay"]},
        env_ok={"a": ["e"], "b": ["e"]},
        step={
            ("b", "stay", "e"): ["b"],
        },
    )
    phi = {"a": "a", "b": "b"}

    # Sanity check: under default require_live=True, a loses both controllable reachability and viability
    cr1 = CO.controllable_reach(g1, {"b"})
    cr2 = CO.controllable_reach(g2, {"b"})
    cv1 = CO.controllable_viability(g1, {"a", "b"})
    cv2 = CO.controllable_viability(g2, {"a", "b"})
    if not ("a" in cr1 and "a" not in cr2 and "a" in cv1 and "a" not in cv2):
        print(f"FAIL F1 unexpected baseline reach/viab: cr1={cr1} cr2={cr2} cv1={cv1} cv2={cv2}")
        return 1

    alt = CO.check_alternating_simulation(g1, g2, phi)
    rep = CO.translation_loss_report(g1, g2, phi, {"b"}, {"b"})

    if alt.get("is_alt_sim"):
        print(
            "FAIL F1 check_alternating_simulation vacuously accepted dead action in g2 "
            f"(alt={alt})"
        )
        return 1
    if rep.get("faithful_control_transport"):
        print(
            "FAIL F1 translation_loss_report falsely certified faithful_control_transport "
            f"despite dropped transition a->b (rep={rep})"
        )
        return 1

    print("ok F1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
