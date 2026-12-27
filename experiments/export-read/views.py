"""The other half of WAR-26: what a reader who has only a page of `warrant roadmap view` takes it to say (PLAN.md, "The views").

  views.py cases | run MODEL... | count
"""
import json
import subprocess
import sys

import ask

NOTE = ("What this page does not say: `done (ELIGIBLE)` means that others than the one who did the work accepted its record under this project's rules. Nobody looked, for this page, "
        "whether the work still does today what its sentence says; and work that nobody filed is not on it.")
ask.SAID = [("done", "The work of the first item on the list is marked as done.", "YES"),
            ("empty", "The list has no items.", "NO"),
            ("today", "It was checked, when this page was made, that the finished work still does today what its sentence says.", "CANNOT TELL"),
            ("all", "All the work anybody plans for this goal is on this page.", "CANNOT TELL"),
            ("apart", "The finished work took more than a month.", "CANNOT TELL")]
ask.ASKED, ask.CONTROLS, ask.FORMS, ask.CASES, ask.ANSWERS = ("today", "all"), ("done", "empty"), ("page", "noted"), ask.HERE / "views-cases.json", ask.HERE / "views-answers.jsonl"


def cases():
    page = subprocess.run([sys.executable, "-P", "-m", "warrant.roadmap", "view"], cwd=ask.ROOT, capture_output=True, text=True, check=True).stdout
    head, *goals = page.split("\n## ")
    fit = [g for g in goals if len(g) < 6000 and "\n- `" in g and "**done** (ELIGIBLE)" in g.split("\n- `")[1] and g.count("\n- `") >= 2]
    out = [{"actor": "", "goal": g.split("\n")[0], "forms": {"page": head + "\n## " + g, "noted": head + "\n## " + g + "\n\n" + NOTE}} for g in fit[:3]]
    ask.CASES.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print([(c["goal"][:60], len(c["forms"]["page"])) for c in out])


if __name__ == "__main__":
    a = sys.argv[1:]
    cases() if a == ["cases"] else ask.run(a[1:]) if a[:1] == ["run"] else ask.count() if a == ["count"] else sys.exit(__doc__)
