"""The stores a reader's pages are drawn from: each repository's report, kept while its files are unchanged, and which actors
sign by program. The pages (serve.py), their contract and the questions all read through this."""
import os
import stat
from pathlib import Path

from warrant import drift as D
from warrant import home as H
from warrant import sources as SRC
from warrant.repo import Failed, Repo

MACHINES = ("claims-checker", "review-replayer")        # actors that sign by program; hidden from the feed by default


def is_machine(actor):
    return actor in MACHINES or actor.startswith("checker ")


class Space:
    """The stores read, by name: each a repository root; its report is kept while its store files are unchanged."""

    def __init__(self, roots):
        self.roots = dict(roots)
        self.cache = {}
        self.named = {}                 # root: (the store's files as stamped, the sources they name)

    @classmethod
    def from_home(cls):
        doc = H.load()
        return cls({n: os.path.expanduser(r["path"]) for n, r in sorted(doc["repositories"].items())})

    @classmethod
    def of(cls, roots):
        """The repositories `roots` names, each called by its directory; every one Home registers when none is named. Two
        of one name are refused: one would stand for both, and nothing would say the other was not read."""
        if not roots:
            return cls.from_home()
        named = {}
        for p in dict.fromkeys(Path(r).resolve() for r in roots):
            if p.name in named:
                raise Failed("ROOT", f"{named[p.name]} and {p} are both called {p.name}: read them one at a time")
            named[p.name] = str(p)
        return cls(named)

    def _stamp(self, root):
        """What the report depends on: the store's files, its blobs among them (an acceptance may pin its files by one,
        and a blob not named by its hash refuses the store), and the commit the ref of each source names now (a source's
        ref advancing changes no local file: Codex c6be9748, the receipts read stale until a restart). Which sources
        those are, its signed store@1 records among them, is read once per state of the files."""
        dot = Path(root) / ".warrant"
        files = []
        for p in (*sorted(x for x in dot.glob("*") if x.suffix in (".jsonl", ".json")), *sorted(dot.glob("blobs/*"))):
            try:
                st = p.stat()
            except FileNotFoundError:        # gone since it was listed: as if listed a moment later
                continue
            if stat.S_ISREG(st.st_mode):
                files.append((p.name, st.st_size, st.st_mtime_ns))
        files = tuple(files)
        try:
            if self.named.get(root, (None,))[0] != files:
                self.named[root] = (files, SRC.of(Repo(root)))
            tips = tuple((x["name"], SRC._commit(root, x["ref"])) for x in self.named[root][1])
        except (Failed, ValueError, OSError) as e:
            tips = (("refused", str(e)[:200]),)
        return files, tips, D.checkout(root)["tree"]     # the gate compares HEAD's tree: a new commit is a new report

    def report(self, name):
        root = self.roots[name]
        stamp = self._stamp(root)
        hit = self.cache.get(name)
        if hit and hit[0] == stamp:
            return hit[1]
        try:
            repo = Repo(root)
            rep = repo.report()
            D.reading(rep, root)  # reliance as status reads it: the gate beside a checkout, else PINS_NOT_CHECKED (Codex e91f50f1)
            rep["_trust"], rep["_profile"] = repo.config()[:2]   # named by digest in the report; the frontier and voices read them
        except (Failed, OSError, ValueError) as e:
            rep = {"_error": f"{type(e).__name__}: {e}"}
        self.cache[name] = (stamp, rep)
        return rep
