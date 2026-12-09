"""Sigma wildcard strings.

A pattern is a tuple of symbols:
    ("lit", ch)   a literal code point
    ("any",)      `?`  - exactly one code point
    ("star",)     `*`  - zero or more code points
    ("dash",)     a windash position: one of the five dash forms
Escapes (semantics.md): `\\*`, `\\?`, `\\\\` escape the corresponding character; a backslash
before any other character (or at the end) is a literal backslash.
"""

import re

STAR = ("star",)
ANY = ("any",)
DASH = ("dash",)
# pySigma windash replacement characters, per the Sigma modifier appendix:
# hyphen-minus, slash, en dash, em dash, horizontal bar.
DASH_CHARS = ("-", "/", "–", "—", "―")


def parse(text: str) -> tuple:
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            if i + 1 < n and text[i + 1] in "*?\\":
                out.append(("lit", text[i + 1]))
                i += 2
                continue
            out.append(("lit", "\\"))
            i += 1
            continue
        if c == "*":
            out.append(STAR)
        elif c == "?":
            out.append(ANY)
        else:
            out.append(("lit", c))
        i += 1
    return tuple(out)


def literal(text: str) -> tuple:
    """A pattern matching exactly `text` (no wildcard interpretation)."""
    return tuple(("lit", c) for c in text)


def is_literal(p) -> bool:
    return all(s[0] == "lit" for s in p)


def literal_text(p) -> str:
    assert is_literal(p)
    return "".join(s[1] for s in p)


def add_star_left(p):
    return p if p[:1] == (STAR,) else (STAR,) + tuple(p)


def add_star_right(p):
    return p if p[-1:] == (STAR,) else tuple(p) + (STAR,)


_WINDASH_RE = re.compile(r"\B[-/]\b")  # pySigma's rule, Python Unicode str semantics


def windash(p):
    """Replace dash positions selected by pySigma's `\\B[-/]\\b` rule.

    The regex is applied separately to each maximal run of literal symbols, like
    pySigma applies it to each plain-text part of a SigmaString.
    Returns (new_pattern, number_of_dash_positions)."""
    out = []
    count = 0
    run = []

    def flush():
        nonlocal count
        if not run:
            return
        s = "".join(run)
        hits = {m.start() for m in _WINDASH_RE.finditer(s)}
        for i, ch in enumerate(s):
            if i in hits:
                out.append(DASH)
                count += 1
            else:
                out.append(("lit", ch))
        run.clear()

    for sym in p:
        if sym[0] == "lit":
            run.append(sym[1])
        else:
            flush()
            out.append(sym)
    flush()
    return tuple(out), count


def fixed_count(p) -> int:
    return sum(1 for s in p if s[0] != "star")


def max_any_run(p) -> int:
    best = cur = 0
    for s in p:
        if s[0] == "any":
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


def render(p) -> str:
    """Human-readable form with Sigma escaping (for reports only)."""
    out = []
    for s in p:
        if s[0] == "lit":
            out.append("\\" + s[1] if s[1] in "*?\\" else s[1])
        elif s[0] == "any":
            out.append("?")
        elif s[0] == "star":
            out.append("*")
        else:
            out.append("<dash>")
    return "".join(out)
