"""The publisher's rules read from its signed records, for a reader at a distance (docs/V3.md §14, obligation of G16).

`.warrant/v3.json` is the projection of a store's `rules@1` lineage, and nobody signs the file. `rules` says which version
of the lineage a served file is, reading nothing under the file. warrant.graph.identity names the store; this says
whether the file beside the records is that store's own. Data only: nothing is executed or written."""

from pathlib import Path

from . import jcs as C
# `rules` itself is in graph.py, a watched path: the merge gate reads it too
from .graph import RULES, rules  # noqa: F401
from .store import read_inside


def line(r):
    """`rules`' answer in one line for a person."""
    if r is None:
        return "no .warrant/v3.json beside the records: the rules are the ones given"
    if r["why"]:
        return f"{r['state']}: {r['why']}"
    if r["state"] == "UNRECORDED":
        return "no signed record names those rules: .warrant/v3.json is the word of whoever gave it"
    return f".warrant/v3.json is version {r['number']} of the rules this store's signed records name"


def of(dot, snap, void=frozenset()):
    """`rules` of the v3.json beside a store's own records (`dot` its directory, `snap` those records), or None where
    there is no such file, or none that can be read: whoever reads the store under it has said so."""
    try:
        return rules(snap, C.parse(read_inside(Path(dot) / "v3.json", dot)), void=void)
    except (OSError, ValueError):
        return None
