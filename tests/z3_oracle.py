"""Independent oracle: encode a RuleProof formula into Z3's string theory (regex membership)
and decide it. Supports atom kinds 'str' (wildcards, case-(in)sensitive), 'null', 'exists'.
Used only in tests; shares no decision code with the solver."""
import sys
from functools import lru_cache

import z3

_ALL = z3.Full(z3.ReSort(z3.StringSort()))
# SMT-LIB strings range over code points 0..0x2FFFF; the event model ranges over all of Unicode.
SMT_MAX_CODE_POINT = 0x2FFFF


def _fold(c):
    """The documented case equivalence (docs/concepts/semantics.md), written independently of
    the solver: single-code-point casefold(), else single-code-point lower(), else itself."""
    for mapped in (c.casefold(), c.lower()):
        if len(mapped) == 1:
            return mapped
    return c


@lru_cache(maxsize=1)
def _fold_classes():
    classes = {}
    for cp in range(sys.maxunicode + 1):
        if 0xD800 <= cp <= 0xDFFF:
            continue
        ch = chr(cp)
        classes.setdefault(_fold(ch), []).append(ch)
    return classes


def _char(c, cased):
    if cased:
        if ord(c) > SMT_MAX_CODE_POINT:
            raise NotImplementedError("character outside the SMT-LIB code-point range")
        return z3.Re(z3.StringVal(c))
    members = [m for m in _fold_classes()[_fold(c)] if ord(m) <= SMT_MAX_CODE_POINT]
    if any(ord(m) > SMT_MAX_CODE_POINT for m in _fold_classes()[_fold(c)]) or not members:
        raise NotImplementedError("case class outside the SMT-LIB code-point range")
    res = [z3.Re(z3.StringVal(m)) for m in members]
    return res[0] if len(res) == 1 else z3.Union(*res)


def _parts_re(parts, cased):
    items = []
    for p in parts:
        if p[0] == "c":
            items.append(_char(p[1], cased))
        elif p[0] == "*":
            items.append(z3.Star(z3.AllChar(z3.ReSort(z3.StringSort()))))
        elif p[0] == "?":
            items.append(z3.AllChar(z3.ReSort(z3.StringSort())))
        else:
            raise NotImplementedError(p)
    if not items:
        return z3.Re(z3.StringVal(""))
    return items[0] if len(items) == 1 else z3.Concat(*items)


class Enc:
    def __init__(self):
        self.vals, self.pres, self.nonnull = {}, {}, {}

    def var(self, f):
        if f not in self.vals:
            self.vals[f] = z3.String("v_" + f)
            self.pres[f] = z3.Bool("p_" + f)
            self.nonnull[f] = z3.Bool("n_" + f)
        return self.vals[f], self.pres[f], z3.And(self.pres[f], self.nonnull[f])

    def enc(self, f):
        k = f[0]
        if k == "true":
            return z3.BoolVal(True)
        if k == "false":
            return z3.BoolVal(False)
        if k == "not":
            return z3.Not(self.enc(f[1]))
        if k == "and":
            return z3.And(*[self.enc(x) for x in f[1]])
        if k == "or":
            return z3.Or(*[self.enc(x) for x in f[1]])
        if k == "atom":
            a = f[1]
            if a.kind not in ("null", "exists", "str") or not isinstance(a.field, str):
                raise NotImplementedError(a.kind)   # keywords range over every field: not encoded
            v, p, has_value = self.var(a.field)
            if a.kind == "null":
                return z3.Not(has_value)
            if a.kind == "exists":
                return p if a.payload else z3.Not(p)
            if a.kind == "str":
                parts, cased = a.payload
                return z3.And(has_value, z3.InRe(v, _parts_re(parts, cased)))
            raise NotImplementedError(a.kind)
        raise NotImplementedError(k)


def z3_status(formula, timeout_ms=20000):
    e = Enc()
    s = z3.Solver()
    s.set("timeout", timeout_ms)
    s.add(e.enc(formula))
    r = s.check()
    return "SAT" if r == z3.sat else ("UNSAT" if r == z3.unsat else "UNKNOWN")
