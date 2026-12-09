"""Atoms and Boolean formulas of the oracle's own rule representation.

Formula: ("and", (f, ...)) | ("or", (f, ...)) | ("not", f) | ("atom", Atom) | ("const", bool)
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


@dataclass(frozen=True)
class WAtom:
    """Wildcard pattern match.  field=None means a keyword (any non-null field value)."""
    field: Optional[str]
    pattern: tuple
    cased: bool


@dataclass(frozen=True)
class NullAtom:
    field: str


@dataclass(frozen=True)
class ExistsAtom:
    field: str
    value: bool


@dataclass(frozen=True)
class ReAtom:
    field: str
    pattern: str
    ignorecase: bool
    dotall: bool


@dataclass(frozen=True)
class CidrAtom:
    field: str
    network: str  # canonical "a.b.c.d/p"


@dataclass(frozen=True)
class NumAtom:
    field: str
    op: str  # lt | lte | gt | gte
    bound: Decimal


TRUE = ("const", True)
FALSE = ("const", False)


def atom(a):
    return ("atom", a)


def mk_and(xs):
    xs = tuple(xs)
    if len(xs) == 1:
        return xs[0]
    return ("and", xs)


def mk_or(xs):
    xs = tuple(xs)
    if len(xs) == 1:
        return xs[0]
    return ("or", xs)


def mk_not(x):
    return ("not", x)


def atoms_of(f, out=None):
    if out is None:
        out = []
    seen = set(out)
    stack = [f]
    while stack:
        g = stack.pop()
        if g[0] == "atom":
            if g[1] not in seen:
                seen.add(g[1])
                out.append(g[1])
        elif g[0] in ("and", "or"):
            stack.extend(reversed(g[1]))
        elif g[0] == "not":
            stack.append(g[1])
    return out


def evaluate(f, val):
    """Kleene three-valued evaluation; `val(atom)` returns True/False/None."""
    k = f[0]
    if k == "atom":
        return val(f[1])
    if k == "const":
        return f[1]
    if k == "not":
        r = evaluate(f[1], val)
        return None if r is None else (not r)
    if k == "and":
        res = True
        for g in f[1]:
            r = evaluate(g, val)
            if r is False:
                return False
            if r is None:
                res = None
        return res
    if k == "or":
        res = False
        for g in f[1]:
            r = evaluate(g, val)
            if r is True:
                return True
            if r is None:
                res = None
        return res
    raise ValueError(k)


def fields_of(atoms):
    return sorted({a.field for a in atoms if getattr(a, "field", None) is not None})


def describe_atom(a) -> str:
    from .wildcard import render
    if isinstance(a, WAtom):
        tgt = a.field if a.field is not None else "<keyword>"
        return f"{tgt} {'cased ' if a.cased else ''}matches {render(a.pattern)!r}"
    if isinstance(a, NullAtom):
        return f"{a.field} is null/absent"
    if isinstance(a, ExistsAtom):
        return f"{a.field} exists={a.value}"
    if isinstance(a, ReAtom):
        return f"{a.field} re {a.pattern!r} i={a.ignorecase} s={a.dotall}"
    if isinstance(a, CidrAtom):
        return f"{a.field} cidr {a.network}"
    if isinstance(a, NumAtom):
        return f"{a.field} {a.op} {a.bound}"
    return repr(a)
