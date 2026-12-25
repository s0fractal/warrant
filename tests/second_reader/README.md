# A second reader of `acceptance-v1`

`acceptance_v1.py` was written by antigravity (another model family) on 2026-12-25 from three files alone: `docs/intoto/acceptance-v1.md`, its JSON Schema and
`unicode-14.0.0-assigned.txt`. The session ran in a sandbox (`sandbox-exec`, the review waker's profile) that denies reading this machine's checkouts; its
log shows no web tool and no address opened. `PROMPT.txt` is what it was given. The file is kept byte for byte, so do not repair it: if it and
`warrant/intoto.py` differ on an input, one of them or the document is wrong, and that is the finding.

What it answered, before anybody told it anything: 192 of 192 vectors and all 2581 envelopes of `tests/intoto_odd.py`. The session then reached its usage limit, so
the list of what it had found unclear was never written. An earlier session, over the document as it stood before, got 176 of 177 vectors; its list led to
the sentences on Unicode, the cofactor, the spare bits of BASE64 and `-0`.

Since then the document changed in one rule (warrant#887): an empty array or object inside 255 others is the last that may stand. `SHARPENED` in
`tests/intoto_odd.py` names the one vector on which this reader still gives the older answer.

What this does not show: that the document can be followed by everybody. It is one family, asked twice, and in Python both times.

`tests/tools_test.py` holds the two readers against each other (case `IT19`).
