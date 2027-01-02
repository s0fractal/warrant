"""`warrant-agent anchor witness|check --of ADDRESS`: anchor a store read by its address, with no clone (docs/V3.md §16).

    warrant-agent anchor witness --of github.com/OWNER/NAME[/tree/BRANCH] [--commit C] --actor W --key K [--root DIR]
    warrant-agent anchor check   --of ADDRESS [--commit C] [--json] [--root DIR] [--allow-host H ...]

warrant.anchor does the rest (the core reads no network); this reads the store. A GitHub address is read at one commit,
`--commit` or the one its branch names now (GitHub's commits API, or its list of refs), at raw.githubusercontent.com/OWNER/NAME/COMMIT/, so
an anchor by address names the bytes an anchor by clone of that commit would; another HTTPS root has no commit (`""`)
and takes none. Reading is warrant_agent.remote's: its host rules (no private host unless `--allow-host` names it) and
its budget. Only the store's own records.jsonl is anchored, never a source it declares."""
import argparse
import sys
import time

from warrant import anchor as AN
from warrant import removed as RV
from warrant.repo import Failed, Repo, dump, env_root, load_key, main
from warrant import shapes as S
from warrant.store import Args, Snapshot, _line_id

from . import remote as RM
from .config import DEFAULT_LIMITS
from .errors import AgentError
from .rely import address


WAITS = (0, 5, 30)           # seconds before each time GitHub is asked: a refusal of a shared address often ends within a minute


def _named(url, ref, said):
    """The commit `ref` names now, or None and in `said` what GitHub answered last. A refusal is asked again: the daily anchor of two stores was red three times in a
    month (2026-12-22 to 2027-01-02), and its log did not say which answer it got; that there is no such commit is an answer, and is not asked again."""
    def get(u, *a):
        try:
            got = RM._get(u, *a)
        except AgentError as e:
            said.append(f"{e.code}: {e}")
            raise
        said.append(f"{u} names no {ref}")       # said only where no commit was found in it
        return got
    for wait in WAITS:
        time.sleep(wait)
        said.clear()
        if (commit := RM.source_commit(url, ref, get)) or not said or not said[-1].startswith("REFUSED"):
            return commit
    return None


def reader(allow=frozenset()):
    """A `read` for warrant.anchor's witness and check: (commit, snapshot, identity, repository, now, then) by address. No archive is
    listed there and no older commit read: what an anchor names is told of the records served now."""
    def read(of, commit=None):
        try:
            url = RM._checked(address(of), set(allow))
            m = RM.RAW.match(url)
            if m:
                ref = url[len(m[0]):].rstrip("/")
                said = []
                commit = commit or _named(url, ref, said)
                if not commit:
                    raise Failed("ANCHOR_COMMIT", f"GitHub names no commit for {ref!r} of {url}" + (f" ({'; '.join(said)})" if said else ""))
                url = RM.source_base(url, commit)
            elif commit:
                raise Failed("BAD_REQUEST", "--commit names a commit of a GitHub address; this root serves no commits")
            ws = RM.Remote(url, dict(DEFAULT_LIMITS), allow=allow)
        except AgentError as e:
            raise Failed("ANCHOR_READ", f"{of}: {e.code}: {e}") from None
        why = ws.rules()["why"]
        if why:
            raise Failed("ANCHOR_RULES", f"{of}: {why}")
        snap = Snapshot([ln for ln in ws.snap.raw if _line_id(ln)[0] in ws.own], {})
        return (commit or "", snap, *AN.identity_of(snap, ws.doc), RV.Now(ws.snap, ws.doc["trust"]), lambda _: None)
    return read


def run(argv=None):
    root, argv = env_root(list(sys.argv[1:] if argv is None else argv))
    ap = Args(prog="warrant-agent anchor", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("witness", "check"):
        p = sub.add_parser(n)
        p.add_argument("--of", required=True, help="github.com/OWNER/NAME[/tree/BRANCH], or an HTTPS root serving .warrant/")
        p.add_argument("--commit")
        p.add_argument("--allow-host", action="append", default=[], metavar="HOST",
                       help="a host of your own network to read from (otherwise refused, as remote's are)")
    sub.choices["witness"].add_argument("--actor", required=True)
    sub.choices["witness"].add_argument("--key", required=True)
    sub.choices["check"].add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.commit is not None and not S.hex_of(a.commit, 40):
        raise Failed("BAD_REQUEST", "--commit is a full commit id")
    repo, read = Repo(root), reader(a.allow_host)
    if a.cmd == "witness":
        dump({"anchor": AN.witness(repo, a.of, a.actor, load_key(a.key, root), a.commit, read)})
        return 0
    out = AN.check(repo, a.of, a.commit, read)
    AN.show(out, a.of, a.json)
    return 0 if out["holds"] else 1


if __name__ == "__main__":
    sys.exit(main(run))
