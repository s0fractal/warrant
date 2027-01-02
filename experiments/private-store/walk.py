"""Two stores, one published and one not, with what Warrant has (PRIV-1). Each line is checked; the exit status is 1 when one fails.

    python3 experiments/private-store/walk.py          # from the repository's root, in a throwaway home"""
import hashlib, json, os, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from warrant import records as R  # noqa: E402

TERMS = "The supplier agreed to 40 days."
bad = []


def check(what, ok, seen=""):
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f": {seen}"))
    ok or bad.append(what)


def walk(top):
    env = {"PATH": os.environ["PATH"], "HOME": str(top), "XDG_CONFIG_HOME": str(top / "c"), "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
           "GIT_CONFIG_GLOBAL": str(top / "gc"), "GIT_CONFIG_NOSYSTEM": "1"}

    def w(store, *argv, raw=False):
        r = subprocess.run([sys.executable, "-P", "-m", "warrant", *map(str, argv)], cwd=top / store, env=env, capture_output=True, text=True)
        if r.returncode and not raw:
            raise SystemExit(f"{argv}: {r.stderr or r.stdout}")
        return r.stdout.strip()
    for s in ("open", "shut"):
        (top / s).mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(top / s)], env=env, check=True)
        w(s, "init", "--as", "alice")
    seed = next(top.glob(".warrant/*.seed"))

    def goal(store, text, *refs):
        body = json.dumps({"state": "open", "key": f"T{len(refs)}", "text": text})
        return w(store, "put", "--kind", "entity", "--schema", "goal@1", body, "--actor", "alice", "--key", seed, "--id", *(x for r in refs for x in ("--ref", r)))

    def held(store):
        return (top / store / ".warrant/records.jsonl").read_text()
    since = int(time.time()) - 60
    plain = goal("shut", TERMS)
    (top / "shut/salt").write_bytes(os.urandom(32))
    salt = json.loads(w("shut", "blob", "salt"))["blob"]
    salted = goal("shut", TERMS, salt)
    said = goal("open", "Terms were agreed before the start.", salted)

    w("open", "home", "remove", "shut")
    there = "".join(p.read_text(errors="replace") for p in (top / "open").rglob("*") if p.is_file() and ".git/" not in str(p))
    check("1 what is published names the record by its hash and holds none of its words", salted in there and "40 days" not in there)
    out = w("open", "resolve", salted)
    check("2 a reader of the open store alone is told that nobody holds it here, not that it does not exist", "MISSING" in out and "40 days" not in out, out)
    out = w("open", "show", said)
    check("3 and reads the open record itself as before", "Terms were agreed" in out, out)
    w("open", "home", "add", top / "shut")
    out = w("open", "across", "rests", salted)
    check("4 one who may read both stores sees the record and what rests on it", said[:12] in out and salted[:12] in out, out[:600])

    shown = w("shut", "intoto", "blob", salted).encode()                 # handed to one person, by any way
    check("5 one record handed over: its SHA-256 is the name in the open store, with no tool of ours", hashlib.sha256(shown).hexdigest() == salted,
          shown[:200])
    check("6 a changed word is another name", hashlib.sha256(shown.replace(b"40", b"45")).hexdigest() != salted)

    # Who knows the wording and about when: the records `init` files are the same for everybody but their actor and second.
    lines = [json.loads(x)["record"] for x in held("shut").splitlines()]
    at = {R.rid(r): r for r in lines}

    def guess(target, refs=(), window=600):
        """Every second of the window, with the clock turning once at any place in the chain of `target`, whose own records the guesser
        knows word for word but for what `target` rests on: that is `refs`."""
        chain, r = [], at[target]
        while r:
            chain.insert(0, r)
            r = at.get(r["prev"])
        for t in range(since - 60, since - 60 + window):
            for turned in range(1, len(chain) + 1):
                prev = None
                for n, r in enumerate(chain):
                    last = n == len(chain) - 1
                    prev = R.rid(dict(r, at=t + (n >= turned), prev=prev, refs=sorted(refs) if last else r["refs"]))
                if prev == target:
                    return True
        return False
    check("7 a first record with nothing random under it is found by trying", guess(plain))
    check("8 the same record over 32 random bytes is not", not guess(salted))
    check("9 and the random bytes alone hide it: with their hash the same search finds it", guess(salted, [salt]))


with tempfile.TemporaryDirectory(dir=Path.home()) as d:
    walk(Path(d).resolve())
sys.exit(bool(bad))
