"""Draw a page as the server would and check that it keeps its lens's contract (promises.py):

    python -m warrant_agent.contract STORE LINEAGE [--map] [--lens ID]
    python -m warrant_agent.contract [STORE] --feed"""
import json
import sys

from warrant.repo import Failed
from warrant.store import Args
from warrant_agent import serve as SV
from warrant_agent.space import Space


def _draw(app, a):
    """(the broken promises, the lens) of the page the arguments name, drawn by `app`; (None, why) when it cannot be."""
    if a.feed:
        app.page_feed({"store": a.store, "actor": a.actor, "machines": "1" if a.machines else "0"})
        return app.last_feed_contract, None
    if not a.lineage:
        return None, "a lineage is needed (or --feed)"
    draw = app.page_scene if a.map else app.page_lineage
    code, _ = draw(a.store, a.lineage, {"lens": a.lens} if a.lens else {})
    if code != 200:
        return None, code
    return app.last_contract["broken"], app.last_contract["lens"]


def main(argv=None):
    """Draw a page as the server would (the reader's Home, the lens named or chosen) and check its contract: the
    lineage page, `--map` its map, `--feed` the feed (STORE then limits it, LINEAGE is not given). Exit 0 when kept,
    1 with the broken promises as JSON, 2 when the page cannot be drawn."""
    ap = Args(prog="python -m warrant_agent.contract")
    ap.add_argument("store", nargs="?")
    ap.add_argument("lineage", nargs="?")
    ap.add_argument("--map", action="store_true", help="the lineage's map (/s/), not its page")
    ap.add_argument("--feed", action="store_true", help="the feed (/), of STORE if named, else of every store")
    ap.add_argument("--actor", default=None, help="the feed of one actor")
    ap.add_argument("--machines", action="store_true", help="the feed with automatic actors")
    ap.add_argument("--lens", default=None, help="a lens version id, or builtin (default: the reader's choice)")
    ap.add_argument("--reader", default=None)
    ap.add_argument("--root", action="append", help="a repository to read (repeatable); default: every one Home registers")
    a = ap.parse_args(argv)
    try:
        space = Space.of(a.root)
    except Failed as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 2
    if (a.store or not a.feed) and a.store not in space.roots:
        print(json.dumps({"error": f"no store {a.store!r} is read", "stores": sorted(space.roots)}, ensure_ascii=False))
        return 2
    broken, lens = _draw(SV.App(space, reader=a.reader), a)
    if broken is None:
        print(json.dumps({"error": lens}))
        return 2
    print(json.dumps({"lens": lens, "kept": not broken, "broken": broken}, ensure_ascii=False, indent=1))
    return 0 if not broken else 1


if __name__ == "__main__":
    sys.exit(main())
