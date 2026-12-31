"""The least of the four forms asked about again, beside version 1, on three more acceptances (PLAN.md, "Again").

  again.py cases KEY | run MODEL... | count
"""
import sys

import ask
import versions
import wordings

SEEN = (versions.FIRST, wordings.SECOND, ask.CASES)
ask.FORMS, ask.CASES, ask.ANSWERS = ("v1", "v2"), ask.HERE / "again-cases.json", ask.HERE / "again-answers.jsonl"


def cases(key):
    def forms(i):
        made = {"v1": versions.exported(i, key), "v2": versions.exported(i, key, "--draft-v2")}
        return None if None in made.values() else made
    versions.chosen(versions.asked(*SEEN), forms)


if __name__ == "__main__":
    a = sys.argv[1:]
    cases(a[1]) if a[:1] == ["cases"] and len(a) == 2 else ask.run(a[1:]) if a[:1] == ["run"] else ask.count() if a == ["count"] else sys.exit(__doc__)
