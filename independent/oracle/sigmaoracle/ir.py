"""A small regular-language IR over code points, used only by the SMT back ends.

Nodes (hashable tuples):
    ("set", ivs)          one code point from an interval set (charset.py)
    ("str", s)            the literal string s (len >= 1)
    ("eps",)              the empty string
    ("none",)             the empty language
    ("cat", (a, b, ...))
    ("alt", (a, b, ...))
    ("star", a)
    ("loop", a, lo, hi)   lo..hi repetitions, hi finite
    ("inter", (a, b, ...))
    ("comp", a)           complement w.r.t. all strings
"""

from . import charset as CS

EPS = ("eps",)
NONE = ("none",)
ALLCHAR = ("set", CS.ALL)


def cset(ivs):
    ivs = CS.norm(ivs)
    if not ivs:
        return NONE
    return ("set", ivs)


def chars(cps):
    return cset((c, c) for c in cps)


def lit(s):
    return ("str", s) if s else EPS


def cat(*xs):
    out = []
    for x in xs:
        if x == NONE:
            return NONE
        if x == EPS:
            continue
        if x[0] == "cat":
            out.extend(x[1])
        else:
            out.append(x)
    # merge adjacent literal strings
    merged = []
    for x in out:
        if merged and x[0] == "str" and merged[-1][0] == "str":
            merged[-1] = ("str", merged[-1][1] + x[1])
        else:
            merged.append(x)
    if not merged:
        return EPS
    if len(merged) == 1:
        return merged[0]
    return ("cat", tuple(merged))


def alt(*xs):
    out = []
    seen = set()
    for x in xs:
        if x == NONE:
            continue
        items = x[1] if x[0] == "alt" else (x,)
        for y in items:
            if y not in seen:
                seen.add(y)
                out.append(y)
    if not out:
        return NONE
    if len(out) == 1:
        return out[0]
    return ("alt", tuple(out))


def star(x):
    if x in (EPS, NONE):
        return EPS
    if x[0] == "star":
        return x
    return ("star", x)


def plus(x):
    return cat(x, star(x))


def opt(x):
    return alt(EPS, x)


def loop(x, lo, hi):
    if hi < lo:
        return NONE
    if hi == 0:
        return EPS
    if x == EPS:
        return EPS
    if x == NONE:
        return EPS if lo == 0 else NONE
    if lo == hi == 1:
        return x
    return ("loop", x, lo, hi)


def inter(*xs):
    xs = tuple(dict.fromkeys(xs))
    if NONE in xs:
        return NONE
    if len(xs) == 1:
        return xs[0]
    return ("inter", xs)


def comp(x):
    return ("comp", x)


SIGMA_STAR = star(ALLCHAR)


def is_eps(x):
    return x == EPS


def charsets(x, out):
    """Collect every code-point set the language distinguishes (for the code point check)."""
    stack = [x]
    seen = set()
    while stack:
        y = stack.pop()
        if y in seen:
            continue
        seen.add(y)
        k = y[0]
        if k == "set":
            out.add(y[1])
        elif k == "str":
            for c in y[1]:
                out.add(((ord(c), ord(c)),))
        elif k in ("cat", "alt", "inter"):
            stack.extend(y[1])
        elif k in ("star", "comp"):
            stack.append(y[1])
        elif k == "loop":
            stack.append(y[1])
    return out


def size(x):
    stack, n = [x], 0
    while stack:
        y = stack.pop()
        n += 1
        k = y[0]
        if k in ("cat", "alt", "inter"):
            stack.extend(y[1])
        elif k in ("star", "comp", "loop"):
            stack.append(y[1])
    return n


def to_python_regex(x):
    """Render as a Python regex (fullmatch, DOTALL) -- used by tests to validate the IR."""
    import re

    def cls(ivs):
        parts = []
        for lo, hi in ivs:
            if lo == hi:
                parts.append(re.escape(chr(lo)) if lo > 0 else "\\x00")
            else:
                parts.append(f"\\U{lo:08x}-\\U{hi:08x}")
        return "[" + "".join(parts) + "]"

    k = x[0]
    if k == "set":
        return cls(x[1])
    if k == "str":
        return "(?:" + re.escape(x[1]) + ")"
    if k == "eps":
        return "(?:)"
    if k == "none":
        return "(?!)"
    if k == "cat":
        return "(?:" + "".join(to_python_regex(y) for y in x[1]) + ")"
    if k == "alt":
        return "(?:" + "|".join(to_python_regex(y) for y in x[1]) + ")"
    if k == "star":
        return "(?:" + to_python_regex(x[1]) + ")*"
    if k == "loop":
        return "(?:" + to_python_regex(x[1]) + "){%d,%d}" % (x[2], x[3])
    raise ValueError(f"cannot render {k} as Python regex")


def _parts(x):
    return list(x[1]) if x[0] == "cat" else [x]


def factor_alt(xs):
    """Union with shared leading / trailing Σ* factored out (an exact identity:
    U_i Σ*·X_i = Σ*·U_i X_i, and symmetrically on the right)."""
    xs = list(dict.fromkeys(xs))
    if len(xs) < 2:
        return alt(*xs)
    parts = [_parts(x) for x in xs]
    left = all(p and p[0] == SIGMA_STAR for p in parts)
    if left:
        parts = [p[1:] for p in parts]
    right = all(p and p[-1] == SIGMA_STAR for p in parts)
    if right:
        parts = [p[:-1] for p in parts]
    mid = alt(*[cat(*p) for p in parts])
    return cat(SIGMA_STAR if left else EPS, mid, SIGMA_STAR if right else EPS)
