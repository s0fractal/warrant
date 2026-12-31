"""Text of a record on a line of this program's own.

What a record says is data its author chose. Printed as it stands, a statement could end its line and begin one that
reads as this program's (`FORGED: ELIGIBLE`), or tell a terminal to erase the line above it. So whatever a command
answers in text passes here a line at a time: what breaks or spaces a line is a space, and any other character a reader
would not see (controls, turns of direction, tags) is written out as its number. JSON output needs none of it.
"""
JOINERS = "\u200c\u200d"          # they shape Persian words and join emoji, and turn nothing


def line(x):
    """`x` as text that stays on one line and shows all it holds."""
    s = str(x)
    if s.isascii() and s.isprintable():
        return s
    return "".join(c if c.isprintable() or c in JOINERS else " " if c.isspace()
                   else f"\\u{ord(c):04x}" if ord(c) < 0x10000 else f"\\U{ord(c):08x}" for c in s.replace("\r\n", "\n"))


def cut(s, n):
    """`s` where it is no longer than `n` characters, else what fits of it and an ellipsis: words left out are not left out in silence."""
    return s if len(s) <= n else s[:n - 1] + "…"


def lines(xs):
    """Each of `xs` on a line of its own (`line`), as one text with no line break after the last."""
    return "\n".join(line(x) for x in xs)
