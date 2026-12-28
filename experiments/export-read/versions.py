"""Does the draft of version 2, which says itself what it does not establish, keep a reader from taking it for more? (PLAN.md, "Version 2")

  versions.py cases KEY | run MODEL... | count
"""
import base64
import hashlib
import json
import subprocess
import sys

import ask

FIRST = ask.CASES                       # the acceptances the first run asked about: not asked about again
ask.FORMS, ask.CASES, ask.ANSWERS = ("v1", "v2"), ask.HERE / "versions-cases.json", ask.HERE / "versions-answers.jsonl"


def exported(i, key, *more):
    f = ask.ROOT / "build" / "export-read.jsonl"
    f.parent.mkdir(exist_ok=True)
    if subprocess.run([sys.executable, "-P", "-m", "warrant", "intoto", "export", i, *more, "--key", key, "--out", str(f)], cwd=ask.ROOT, capture_output=True).returncode:
        return None
    return json.dumps(json.loads(base64.b64decode(json.loads(f.read_text().splitlines()[0])["payload"])), indent=1, ensure_ascii=False)


def chosen(seen, forms):
    """Three acceptances outside `seen`, of a pull request and of two duties, first in the order of the first run's hash, each in the `forms` made of it."""
    from warrant.repo import Repo
    recs, out, seen = Repo(ask.ROOT).report()["_recs"], [], set(seen)
    order = sorted((i for i, r in recs.items() if r["kind"] == "attest" and r["body"].get("verdict") == "accept"),
                   key=lambda i: hashlib.sha256(b"export-read/1 " + i.encode()).digest())
    for schema in ("pr-head@1", "obligation@2", "obligation@2"):
        for i in order:
            t = recs.get(recs[i]["body"].get("target"), {})
            if t.get("schema") != schema or i in seen or len(json.dumps(t)) > 3000:
                continue
            made = forms(i)
            if made is None:
                continue
            seen.add(i)
            out.append({"acceptance": i, "schema": schema, "actor": recs[i]["actor"], "forms": made})
            break
    if len(out) != 3:
        sys.exit(f"{len(out)} of 3 acceptances could be exported: is PYTHONPATH an absolute path?")
    ask.CASES.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print([(c["schema"], c["acceptance"][:12], {k: len(v) for k, v in c["forms"].items()}) for c in out])


def asked(*files):
    return {c["acceptance"] for f in files for c in json.loads(f.read_text())}


def cases(key):
    def forms(i):
        made = {"v1": exported(i, key), "v2": exported(i, key, "--draft-v2")}
        return None if None in made.values() else made
    chosen(asked(FIRST), forms)


if __name__ == "__main__":
    a = sys.argv[1:]
    cases(a[1]) if a[:1] == ["cases"] and len(a) == 2 else ask.run(a[1:]) if a[:1] == ["run"] else ask.count() if a == ["count"] else sys.exit(__doc__)
