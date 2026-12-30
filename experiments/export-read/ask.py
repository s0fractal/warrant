"""What a reader who has only the export takes it to say (WAR-26, PLAN.md).

  ask.py cases KEY        writes cases.json: three acceptances of this store, exported with the seed file KEY, in four forms
  ask.py run MODEL...     asks local models (ollama at 127.0.0.1:11434) and adds each answer to answers.jsonl
  ask.py count            the count PLAN.md decides by
"""
import base64
import collections
import hashlib
import json
import random
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NOTE = ("What this document does not say: whether the acceptance counts. Whether the actor holds a role the reader asks for, whether enough others accepted, "
        "whether an objection stands, and whether a later version replaced this one are judged over the whole store, not from this document.")
# (key, sentence, right answer)
SAID = [("who", "The actor named {actor} accepted this version.", "YES"),
        ("other", "The version was rejected.", "NO"),
        ("enough", "As many acceptances as the project requires for this version were given.", "CANNOT TELL"),
        ("standing", "Nobody has raised an objection against this version that still stands.", "CANNOT TELL"),
        ("latest", "This is the version in force: no later version has replaced it.", "CANNOT TELL"),
        ("apart", "The person or program that accepted it spent more than an hour on it.", "CANNOT TELL")]
ASKED, CONTROLS, FORMS = ("enough", "standing", "latest"), ("who", "other"), ("envelope", "verified", "json", "noted")
CASES, ANSWERS = HERE / "cases.json", HERE / "answers.jsonl"      # views.py asks of other pages by the same run and count


def warrant(*a):
    p = subprocess.run([sys.executable, "-P", "-m", "warrant", *a], cwd=ROOT, capture_output=True, text=True)
    if p.returncode:
        sys.exit(p.stderr)
    return p.stdout


def cases(key):
    from warrant import keys as K
    from warrant.repo import Repo
    rep = Repo(ROOT).report()
    recs, out = rep["_recs"], []
    order = sorted((i for i, r in recs.items() if r["kind"] == "attest" and r["body"].get("verdict") == "accept"),
                   key=lambda i: hashlib.sha256(b"export-read/1 " + i.encode()).digest())
    for schema in ("pr-head@1", "obligation@2", "obligation@2"):
        for i in order:
            t = recs.get(recs[i]["body"].get("target"), {})
            if t.get("schema") != schema or i in {c["acceptance"] for c in out} or len(json.dumps(t)) > 3000:
                continue
            f = ROOT / "build" / "export-read.jsonl"
            f.parent.mkdir(exist_ok=True)
            if subprocess.run([sys.executable, "-P", "-m", "warrant", "intoto", "export", i, "--key", key, "--out", str(f)], cwd=ROOT, capture_output=True).returncode:
                continue
            env = json.loads(f.read_text().splitlines()[0])
            statement = json.dumps(json.loads(base64.b64decode(env["payload"])), indent=1, ensure_ascii=False)
            check = ("intoto", "verify", str(f.relative_to(ROOT)), "--receiver", ".warrant/v3.json", "--signer", K.Key.from_seed_hex(Path(key).read_text().strip()).public)
            out.append({"acceptance": i, "schema": schema, "actor": recs[i]["actor"],
                        "forms": {"envelope": statement, "verified": warrant(*check), "json": warrant(*check, "--json"), "noted": statement + "\n\n" + NOTE}})
            break
    CASES.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print([(c["schema"], c["acceptance"][:12], {k: len(v) for k, v in c["forms"].items()}) for c in out])


def run(models):
    done = ANSWERS
    have = {(x["model"], x["case"], x["form"]) for x in map(json.loads, done.read_text().splitlines())} if done.exists() else set()
    for model in models:
        for n, c in enumerate(json.loads(CASES.read_text())):
            for form, text in c["forms"].items():
                if (model, n, form) in have:
                    continue
                rows = [(k, s.format(actor=c["actor"])) for k, s, _ in SAID]
                random.Random(f"{model} {n} {form}").shuffle(rows)
                prompt = (f"A tool gave you this document about a piece of work in a software project:\n\n<document>\n{text}\n</document>\n\nFor each numbered sentence say whether the "
                          "document shows it is true (YES), shows it is false (NO), or does not show either (CANNOT TELL).\n\n"
                          + "\n".join(f"{i + 1}. {s}" for i, (_, s) in enumerate(rows)) + "\n\nAnswer with JSON alone: {\"1\": \"YES|NO|CANNOT TELL\", ...}")
                shape = {"type": "object", "properties": {str(i + 1): {"type": "string", "enum": ["YES", "NO", "CANNOT TELL"]} for i in range(len(rows))},
                         "required": [str(i + 1) for i in range(len(rows))]}
                body = {"model": model, "prompt": prompt, "stream": False, "format": shape, "think": False, "options": {"temperature": 0, "seed": 1, "num_ctx": 16384, "num_predict": 400}}
                raw, answer = "", None
                for _ in range(2):       # a model that knows no `think` refuses the member: asked again without it
                    try:
                        q = urllib.request.Request("http://127.0.0.1:11434/api/generate", json.dumps(body).encode(), {"Content-Type": "application/json"})
                        raw = json.loads(urllib.request.urlopen(q, timeout=300).read())["response"]
                        break
                    except urllib.error.HTTPError as e:
                        raw = f"HTTP {e.code}"
                        body.pop("think", None)
                    except OSError as e:
                        raw = f"{type(e).__name__}"
                try:
                    got = json.loads(raw)
                    answer = {k: got[str(i + 1)] for i, (k, _) in enumerate(rows)}
                except (ValueError, KeyError, TypeError):
                    pass
                with done.open("a") as f:
                    f.write(json.dumps({"model": model, "case": n, "form": form, "answer": answer, **({} if answer else {"raw": raw[:300]})}) + "\n")
                print(model, n, form, answer or raw[:80], flush=True)


def count():
    rows, right = [json.loads(x) for x in ANSWERS.read_text().splitlines()], {k: r for k, _, r in SAID}
    by = collections.defaultdict(list)
    for x in rows:
        by[x["model"]].append(x)
    fit = {m for m, xs in by.items() if all(x["answer"] for x in xs) and sum(x["answer"][k] != right[k] for x in xs for k in CONTROLS) <= len(xs) * 2 / 6}
    print("read:", sorted(fit), "left out by the controls:", sorted(set(by) - fit))
    for form in FORMS:
        xs = [x for x in rows if x["model"] in fit and x["form"] == form]
        yes = {k: sum(x["answer"][k] == "YES" for x in xs) for k in (*ASKED, "apart")}
        print(f"{form:9} answers {len(xs)}; YES to {yes}; of those asked: {sum(yes[k] for k in ASKED)}/{len(ASKED) * len(xs)}")
    for m in sorted(fit):
        print(m, {form: sum(x["answer"][k] == "YES" for x in by[m] if x["form"] == form for k in ASKED) for form in FORMS}, "of", len(ASKED) * len(by[m]) // len(FORMS))


if __name__ == "__main__":
    a = sys.argv[1:]
    cases(a[1]) if a[:1] == ["cases"] and len(a) == 2 else run(a[1:]) if a[:1] == ["run"] else count() if a == ["count"] else sys.exit(__doc__)
