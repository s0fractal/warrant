"""Where and how the statement says what it does not establish, so that a reader takes it in (PLAN.md, "Where and how").

  wordings.py cases KEY | run MODEL... | count
"""
import json
import sys

import ask
import versions

SECOND = versions.ask.CASES
WORDS = ask.NOTE
LIST = ["that the actor held a role the reader asks for", "that enough others accepted it", "that no objection stands against it", "that it is the latest version"]
# the member's name says where it stands: the members go in the order of their letters, `unestablished` after both records
MADE = {"words": ("notEstablished", WORDS), "list": ("notEstablished", LIST), "words-late": ("unestablished", WORDS), "list-late": ("unestablished", LIST)}
ask.FORMS, ask.CASES, ask.ANSWERS = ("v1", *MADE, "noted"), ask.HERE / "wordings-cases.json", ask.HERE / "wordings-answers.jsonl"


def cases(key):
    def forms(i):
        text = versions.exported(i, key)
        if text is None:
            return None
        out = {"v1": text}
        for name, (member, says) in MADE.items():
            s = json.loads(text)
            s["predicate"] = dict(sorted({**s["predicate"], member: says}.items()))
            out[name] = json.dumps(s, indent=1, ensure_ascii=False)
        return dict(out, noted=text + "\n\n" + WORDS)
    versions.chosen(versions.asked(versions.FIRST, SECOND), forms)


if __name__ == "__main__":
    a = sys.argv[1:]
    cases(a[1]) if a[:1] == ["cases"] and len(a) == 2 else ask.run(a[1:]) if a[:1] == ["run"] else ask.count() if a == ["count"] else sys.exit(__doc__)
