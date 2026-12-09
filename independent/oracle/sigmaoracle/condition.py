"""Own parser for the Sigma condition language (supported subset).

Grammar (lowest to highest precedence):
    expr   := and ("or" and)*
    and    := unary ("and" unary)*
    unary  := "not" unary | primary
    primary:= "(" expr ")" | quant | IDENT
    quant  := ("1" | "any" | "all") "of" (PATTERN | "them")
Keywords must be lower case.  Anything else (pipes, aggregation, `near`, upper-case
keywords, `N of` with N != 1, bare wildcard identifiers) is unsupported.
"""

import re

from .errors import Unsupported, malformed

_KEYWORDS = {"and", "or", "not", "of", "them", "all", "any"}
_TOKEN = re.compile(r"\s*(\(|\)|[^\s()]+)")
_IDENT = re.compile(r"[A-Za-z0-9_*]+\Z")


def tokenize(s: str):
    toks = []
    pos = 0
    s = s.rstrip()
    while pos < len(s):
        m = _TOKEN.match(s, pos)
        if not m:
            break
        toks.append(m.group(1))
        pos = m.end()
    return toks


def _pattern_ids(pattern, identifiers):
    if pattern == "them":
        ids = [i for i in identifiers if not i.startswith("_")]
    else:
        rx = re.compile("".join(".*" if c == "*" else re.escape(c) for c in pattern) + r"\Z", re.S)
        ids = [i for i in identifiers if rx.match(i)]
        if not pattern.startswith("_"):
            ids = [i for i in ids if not i.startswith("_")]
    if not ids:
        raise Unsupported(f"condition pattern {pattern!r} matches no search identifier", "malformed")
    return ids


def parse_condition(cond: str, identifiers):
    """Return an AST: ("id", name) | ("and"/"or", [..]) | ("not", x)."""
    toks = tokenize(cond)
    if not toks:
        raise malformed("empty condition")
    for t in toks:
        if t in ("(", ")"):
            continue
        if "|" in t:
            raise Unsupported("condition pipe / aggregation is not supported")
        if t.lower() in _KEYWORDS and t not in _KEYWORDS:
            raise Unsupported(f"condition keyword {t!r} is not lower case")
        if t.lower() in ("near", "count") or "(" in t:
            raise Unsupported(f"condition construct {t!r} is not supported")
        if t not in _KEYWORDS and not _IDENT.match(t):
            raise Unsupported(f"condition token {t!r} outside the supported identifier syntax")
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take(expected=None):
        nonlocal pos
        if pos >= len(toks):
            raise malformed("unexpected end of condition")
        t = toks[pos]
        if expected is not None and t != expected:
            raise malformed(f"expected {expected!r} in condition, got {t!r}")
        pos += 1
        return t

    def expr():
        xs = [conj()]
        while peek() == "or":
            take()
            xs.append(conj())
        return xs[0] if len(xs) == 1 else ("or", xs)

    def conj():
        xs = [unary()]
        while peek() == "and":
            take()
            xs.append(unary())
        return xs[0] if len(xs) == 1 else ("and", xs)

    def unary():
        if peek() == "not":
            take()
            return ("not", unary())
        return primary()

    def primary():
        t = take()
        if t == "(":
            e = expr()
            take(")")
            return e
        if t in ("1", "any", "all") or (t.isdigit() and peek() == "of"):
            if t not in ("1", "any", "all"):
                raise Unsupported(f"'{t} of' with N != 1 is not supported")
            if peek() != "of":
                raise malformed(f"expected 'of' after {t!r}")
            take("of")
            pat = take()
            if pat in _KEYWORDS - {"them"} or pat in ("(", ")"):
                raise malformed(f"bad quantifier target {pat!r}")
            ids = _pattern_ids(pat, identifiers)
            leaves = [("id", i) for i in ids]
            if len(leaves) == 1:
                return leaves[0]
            return ("and" if t == "all" else "or", leaves)
        if t in _KEYWORDS or t in (")",):
            raise malformed(f"unexpected {t!r} in condition")
        if "*" in t:
            raise Unsupported(f"bare wildcard identifier {t!r} outside 'of'")
        if t not in identifiers:
            raise malformed(f"unresolved search identifier {t!r}")
        return ("id", t)

    ast = expr()
    if pos != len(toks):
        raise malformed(f"trailing tokens in condition: {toks[pos:]}")
    return ast
