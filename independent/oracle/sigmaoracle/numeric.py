"""Numeric comparison and CIDR languages as IR (SMT side only).

Event-side number model (DESIGN.md §numbers):
  C  canonical decimal strings   -?(0|[1-9][0-9]*)(\\.[0-9]+)?   -- compared exactly
  U  ambiguous strings: not in C, and containing a Unicode decimal digit (category Nd) or a
     case-variant of "inf" or "nan"                              -- comparison undecided
  N  everything else                                            -- comparison false
"""

import ipaddress
import unicodedata
from decimal import Decimal

from . import charset as CS
from . import ir
from .casefold import ci_class

D = ir.cset(((0x30, 0x39),))
NZ = ir.cset(((0x31, 0x39),))
DOT = ir.lit(".")
MINUS = ir.lit("-")
INT = ir.alt(ir.lit("0"), ir.cat(NZ, ir.star(D)))
FRAC_OPT = ir.opt(ir.cat(DOT, ir.plus(D)))
MAG = ir.cat(INT, FRAC_OPT)
CANON = ir.cat(ir.opt(MINUS), MAG)


def _digits_gt(d):
    return ir.cset(((ord(d) + 1, 0x39),)) if d < "9" else ir.NONE


def _digits_lt(d, lo="0"):
    return ir.cset(((ord(lo), ord(d) - 1),)) if d > lo else ir.NONE


def split_mag(c: Decimal):
    """Non-negative decimal -> (canonical integer string, fraction digits w/o trailing zeros)."""
    assert c >= 0
    s = format(c, "f")
    if "." in s:
        i, f = s.split(".")
        f = f.rstrip("0")
    else:
        i, f = s, ""
    i = i.lstrip("0") or "0"
    return i, f


def _int_gt(I):
    L = len(I)
    parts = [ir.cat(NZ, ir.loop(D, L, L), ir.star(D))]  # more digits
    for i in range(L):
        parts.append(ir.cat(ir.lit(I[:i]), _digits_gt(I[i]), ir.loop(D, L - i - 1, L - i - 1)))
    return ir.alt(*parts)


def _int_lt(I):
    if I == "0":
        return ir.NONE
    L = len(I)
    parts = [ir.lit("0")]
    for k in range(1, L):
        parts.append(ir.cat(NZ, ir.loop(D, k - 1, k - 1)))
    for i in range(L):
        lo = "1" if i == 0 else "0"
        parts.append(ir.cat(ir.lit(I[:i]), _digits_lt(I[i], lo), ir.loop(D, L - i - 1, L - i - 1)))
    return ir.alt(*parts)


def _frac_gt(F):
    """Nonempty digit strings d with 0.d > 0.F."""
    if F == "":
        return ir.cat(ir.star(D), NZ, ir.star(D))
    parts = [ir.cat(ir.lit(F[:i]), _digits_gt(F[i]), ir.star(D)) for i in range(len(F))]
    parts.append(ir.cat(ir.lit(F), ir.star(D), NZ, ir.star(D)))
    return ir.alt(*parts)


def _frac_lt(F):
    """Nonempty digit strings d with 0.d < 0.F."""
    if F == "":
        return ir.NONE
    parts = [ir.cat(ir.lit(F[:i]), _digits_lt(F[i]), ir.star(D)) for i in range(len(F))]
    parts.extend(ir.lit(F[:k]) for k in range(1, len(F)))
    return ir.alt(*parts)


def mag_gt(c):
    I, F = split_mag(c)
    return ir.alt(ir.cat(_int_gt(I), FRAC_OPT), ir.cat(ir.lit(I), DOT, _frac_gt(F)))


def mag_eq(c):
    I, F = split_mag(c)
    if F:
        return ir.cat(ir.lit(I + "." + F), ir.star(ir.lit("0")))
    return ir.cat(ir.lit(I), ir.opt(ir.cat(DOT, ir.plus(ir.lit("0")))))


def mag_lt(c):
    I, F = split_mag(c)
    frac_part = ir.alt(ir.EPS if F else ir.NONE, ir.cat(DOT, _frac_lt(F)))
    return ir.alt(ir.cat(_int_lt(I), FRAC_OPT), ir.cat(ir.lit(I), frac_part))


def mag_ge(c):
    return ir.alt(mag_gt(c), mag_eq(c))


def mag_le(c):
    return ir.alt(mag_lt(c), mag_eq(c))


def compare_language(op: str, b: Decimal):
    """Canonical decimal strings x with  x <op> b."""
    neg = lambda L: ir.cat(MINUS, L)  # noqa: E731
    zero = Decimal(0)
    if op == "gt":
        if b >= 0:
            return mag_gt(b)
        return ir.alt(MAG, neg(mag_lt(-b)))
    if op == "gte":
        if b > 0:
            return mag_ge(b)
        if b == 0:
            return ir.alt(MAG, neg(mag_eq(zero)))
        return ir.alt(MAG, neg(mag_le(-b)))
    if op == "lt":
        if b > 0:
            return ir.alt(mag_lt(b), neg(MAG))
        if b == 0:
            return neg(mag_gt(zero))
        return neg(mag_gt(-b))
    if op == "lte":
        if b > 0:
            return ir.alt(mag_le(b), neg(MAG))
        if b == 0:
            return ir.alt(mag_eq(zero), neg(MAG))
        return neg(mag_ge(-b))
    raise ValueError(op)


_ND = None


def nd_set():
    global _ND
    if _ND is None:
        _ND = CS.from_cps(cp for cp in range(0x110000)
                          if unicodedata.category(chr(cp)) == "Nd")
    return _ND


def _ci_word(w):
    return ir.cat(*[ir.chars(ci_class(ord(c))) for c in w])


def ambiguous_language():
    """U = not canonical, and contains an Nd digit or a case variant of inf / nan."""
    any_ = ir.SIGMA_STAR
    marker = ir.alt(ir.cat(any_, ir.cset(nd_set()), any_),
                    ir.cat(any_, _ci_word("inf"), any_),
                    ir.cat(any_, _ci_word("nan"), any_))
    return ir.inter(marker, ir.comp(CANON))


def _same_len_range(a: str, b: str):
    """Digit strings of len(a) == len(b) lexicographically in [a, b]."""
    if a == b:
        return ir.lit(a)
    if len(a) == 1:
        return ir.cset(((ord(a), ord(b)),))
    k = len(a) - 1
    if a[0] == b[0]:
        return ir.cat(ir.lit(a[0]), _same_len_range(a[1:], b[1:]))
    parts = [ir.cat(ir.lit(a[0]), _same_len_range(a[1:], "9" * k))]
    if ord(b[0]) - ord(a[0]) > 1:
        parts.append(ir.cat(ir.cset(((ord(a[0]) + 1, ord(b[0]) - 1),)), ir.loop(D, k, k)))
    parts.append(ir.cat(ir.lit(b[0]), _same_len_range("0" * k, b[1:])))
    return ir.alt(*parts)


def int_range(lo: int, hi: int):
    """Canonical decimal spellings (no sign, no leading zero) of integers in [lo, hi]."""
    parts = []
    for L in range(len(str(lo)), len(str(hi)) + 1):
        a = max(lo, 10 ** (L - 1) if L > 1 else 0)
        b = min(hi, 10 ** L - 1)
        if a <= b:
            parts.append(_same_len_range(str(a), str(b)))
    return ir.alt(*parts)


def _octet_range(lo, hi):
    return int_range(lo, hi)


def cidr_language(network: str):
    """Canonical dotted-decimal IPv4 strings inside the network."""
    net = ipaddress.IPv4Network(network, strict=True)
    lo = int(net.network_address)
    hi = int(net.broadcast_address)
    octs = []
    for k in range(4):
        shift = 8 * (3 - k)
        a = (lo >> shift) & 0xFF
        b = (hi >> shift) & 0xFF
        octs.append(_octet_range(a, b))
    # a CIDR block is a product of per-octet ranges (prefix octets fixed, one partial octet,
    # remaining octets full) -- valid because the block is aligned.
    return ir.cat(octs[0], DOT, octs[1], DOT, octs[2], DOT, octs[3])
