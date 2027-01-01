"""What gittuf refuses by itself, in throwaway repositories with throwaway keys (PRIOR-2). Needs git, ssh-keygen and gittuf on PATH:

    python3 trial.py

Each case starts from the same protected repository: `main` takes two of alice, bob and carol, `.github/` takes the owner, and no force push.
A case names what gittuf should say of `main` afterwards; the exit status is 1 if it says otherwise."""
import os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

WHO = ("root", "owner", "alice", "bob", "carol", "stranger")


class Repo:
    def __init__(self, base, keys):
        self.keys, self.dir = keys, base / "repo"
        home = base / "home"
        home.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1"}
        self.dir.mkdir()
        self.git("init", "-q", "-b", "main")
        self.as_("alice")
        self.commit("alice", "readme", "one")

    def run(self, *argv, ok=True):
        r = subprocess.run(argv, cwd=self.dir, env=self.env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if ok and r.returncode:
            raise SystemExit(f"{' '.join(argv)}: {r.stderr.strip() or r.stdout.strip()}")
        return r

    def git(self, *a, **k):
        return self.run("git", *a, **k)

    def as_(self, who):
        for k, v in (("user.name", who), ("user.email", f"{who}@example.invalid"), ("gpg.format", "ssh"), ("commit.gpgsign", "true"),
                     ("user.signingkey", str(self.keys / who))):
            self.git("config", k, v)

    def g(self, *a, **k):
        return self.run("gittuf", *a, **k)

    def protect(self):
        pub = {w: str(self.keys / f"{w}.pub") for w in WHO}
        ids = {w: self.run("ssh-keygen", "-lf", pub[w]).stdout.split()[1] for w in WHO}
        key = ("-k", str(self.keys / "root"))
        self.as_("root")
        self.g("trust", "init", *key)
        self.g("trust", "add-policy-key", "--policy-key", pub["root"], *key)
        self.g("trust", "add-global-rule", "--rule-name", "no-force", "--type", "block-force-pushes", "--rule-pattern", "git:refs/heads/*", *key)
        self.g("policy", "init", *key)
        for w in WHO[1:-1]:
            self.g("policy", "add-key", "--public-key", pub[w], *key)
        rule = lambda name, pattern, who, n: self.g("policy", "add-rule", "--rule-name", name, "--rule-pattern", pattern, "--threshold", str(n),
                                                    *(x for w in who for x in ("--authorize", ids[w])), *key)
        rule("owner-paths", "file:.github/*", ("owner",), 1)
        self.g("policy", "stage", "--local-only", *key)
        self.g("policy", "apply", "--local-only", *key)
        self.record("alice", "main")            # under a policy that does not guard main yet: its start had nobody to approve it
        self.as_("root")
        rule("main", "git:refs/heads/main", ("alice", "bob", "carol"), 2)
        self.g("policy", "stage", "--local-only", *key)
        self.g("policy", "apply", "--local-only", *key)

    def commit(self, who, path, text):
        self.as_(who)
        f = self.dir / path
        f.parent.mkdir(exist_ok=True)
        f.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"{path}: {text}")

    def record(self, who, ref, **k):
        self.as_(who)
        return self.g("rsl", "record", ref, "--local-only", **k)

    def feature(self, who="alice", path="readme", text="two"):
        self.git("checkout", "-q", "-B", "feature", "main")
        self.commit(who, path, text)
        self.record(who, "feature")

    def approve(self, who):
        self.as_(who)
        return self.g("attest", "authorize", "-f", "feature", "main", "-k", str(self.keys / who), "--create-rsl-entry", ok=False)

    def revoke(self, who):
        """`who` takes back an approval of this very change."""
        at = self.git("rev-parse", "main").stdout.strip(), self.git("rev-parse", "feature^{tree}").stdout.strip()
        self.as_(who)
        return self.g("attest", "authorize", "-r", "main", *at, "-k", str(self.keys / who), "--create-rsl-entry", ok=False)

    def merge(self, who="alice"):
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "feature")
        self.record(who, "main")

    def verdict(self):
        r = self.g("verify-ref", getattr(self, "ref", "main"), ok=False)
        return r.returncode == 0, (r.stderr.strip() or r.stdout.strip()).splitlines()[-1:]


def no_approval(r): r.feature(); r.merge()
def approved(r): r.feature(); r.approve("bob"); r.merge()
def by_stranger(r): r.feature(); r.approve("stranger"); r.merge()
def by_author(r): r.feature(); r.approve("alice"); r.merge()
def revoked(r): r.feature(); r.approve("bob"); r.said = r.revoke("bob"); r.merge()
def owner_path(r): r.feature(path=".github/ci.yml", text="steal"); r.approve("bob"); r.merge()


def changed_after(r):
    r.feature()
    r.approve("bob")
    r.commit("alice", "readme", "not what bob saw")
    r.record("alice", "feature")
    r.merge()


def unrecorded(r):
    approved(r)
    r.commit("alice", "readme", "pushed past the log")


def forced(r, back="HEAD~1"):
    """On a branch that asks for no approval, so that only the rewriting can be wrong."""
    r.git("checkout", "-q", "-b", "open")
    r.commit("alice", "readme", "first")
    r.record("alice", "open")
    r.git("reset", "-q", "--hard", back)
    r.commit("alice", "readme", "second")
    r.record("alice", "open")
    r.ref = "open"


def onward(r): forced(r, "HEAD")


def objected(r):
    """carol, who may approve, holds a counterexample. The nearest thing to say it with is a revocation of an approval that is not hers."""
    r.feature()
    r.approve("bob")
    r.said = r.revoke("carol")
    r.merge()


CASES = [("a merge that another approved, as a control", approved, True), ("a merge nobody else approved", no_approval, False),
         ("an approval by a key with no role", by_stranger, False), ("an approval by the author alone", by_author, False),
         ("an approval taken back before the merge", revoked, False), ("other bytes than were approved", changed_after, False),
         ("an owner's path changed without the owner", owner_path, False), ("a push that the log does not hold", unrecorded, False),
         ("a branch moved on, as a control", onward, True), ("a branch rewritten by force", forced, False), ("a reader with a role objects to an approved merge", objected, True)]


def one(case, keys, top):
    name, act, want = case
    r = Repo(Path(tempfile.mkdtemp(dir=top)), keys)
    r.protect()
    act(r)
    return name, want, r.verdict(), getattr(r, "said", None)


def main():
    top = Path(tempfile.mkdtemp())
    try:
        keys = top / "keys"
        keys.mkdir(mode=0o700)
        for w in WHO:
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", w, "-f", str(keys / w)], check=True)
        bad = 0
        with ThreadPoolExecutor(5) as pool:
            for name, want, (got, why), said in pool.map(lambda c: one(c, keys, top), CASES):
                bad += got != want
                print(f"{'ok  ' if got == want else 'DIFF'} {'verifies' if got else 'refused '}  {name}  {'' if got else why}"
                      + (f"  [what was said: exit {said.returncode} {said.stderr.strip()[:160]}]" if said else ""))
        print(subprocess.run(["gittuf", "version"], capture_output=True, text=True).stdout.strip())
        return bool(bad)
    finally:
        shutil.rmtree(top)


if __name__ == "__main__":
    sys.exit(main())
