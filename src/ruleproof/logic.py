"""Boolean formulas over field atoms.  Nodes are tuples:
  ('true',) ('false',) ('atom', Atom) ('not', f) ('and', [f...]) ('or', [f...])
"""
from __future__ import annotations

TRUE = ("true",)
FALSE = ("false",)


def And(*fs):
    out = []
    for f in fs:
        if f == FALSE:
            return FALSE
        if f == TRUE:
            continue
        out.extend(f[1] if f[0] == "and" else [f])
    if not out:
        return TRUE
    return out[0] if len(out) == 1 else ("and", out)


def Or(*fs):
    out = []
    for f in fs:
        if f == TRUE:
            return TRUE
        if f == FALSE:
            continue
        out.extend(f[1] if f[0] == "or" else [f])
    if not out:
        return FALSE
    return out[0] if len(out) == 1 else ("or", out)


def Not(f):
    if f == TRUE:
        return FALSE
    if f == FALSE:
        return TRUE
    if f[0] == "not":
        return f[1]
    return ("not", f)


def nnf(f, neg=False):
    """Negation normal form; literals become ('lit', atom, polarity)."""
    k = f[0]
    if k == "true":
        return FALSE if neg else TRUE
    if k == "false":
        return TRUE if neg else FALSE
    if k == "atom":
        return ("lit", f[1], not neg)
    if k == "not":
        return nnf(f[1], not neg)
    if k in ("and", "or"):
        kids = [nnf(x, neg) for x in f[1]]
        flip = (k == "and") == neg      # De Morgan
        return Or(*kids) if flip else And(*kids)
    raise ValueError(k)


def atoms(f, acc=None):
    acc = [] if acc is None else acc
    k = f[0]
    if k == "atom":
        acc.append(f[1])
    elif k == "not":
        atoms(f[1], acc)
    elif k in ("and", "or"):
        for x in f[1]:
            atoms(x, acc)
    return acc


def size(f):
    k = f[0]
    if k in ("and", "or"):
        return 1 + sum(size(x) for x in f[1])
    if k == "not":
        return 1 + size(f[1])
    return 1
