"""Length-preserving default case equivalence (semantics.md, "Strings and modifiers").

fold(c) = c.casefold() if that is a single code point,
          else c.lower() if that is a single code point,
          else c.
Two code points are case-equivalent iff their folds are equal.  The table is computed
from the running Python's Unicode database (recorded in DESIGN.md / JSON output).
"""

import unicodedata

MAX_CP = 0x10FFFF

_FOLD = None  # cp -> folded cp, only for non-identity mappings
_INV = None   # folded cp -> tuple of all cps with that fold (only for classes of size > 1)


def _fold_char(c: str) -> str:
    f = c.casefold()
    if len(f) == 1:
        return f
    lo = c.lower()
    if len(lo) == 1:
        return lo
    return c


def _build():
    global _FOLD, _INV
    fold = {}
    inv = {}
    for cp in range(MAX_CP + 1):
        f = ord(_fold_char(chr(cp)))
        if f != cp:
            fold[cp] = f
            inv.setdefault(f, set()).add(cp)
    full_inv = {}
    for f, members in inv.items():
        s = set(members)
        if fold.get(f, f) == f:  # f is a fixed point, hence in its own class
            s.add(f)
        full_inv[f] = tuple(sorted(s))
    _FOLD, _INV = fold, full_inv


def fold_cp(cp: int) -> int:
    if _FOLD is None:
        _build()
    return _FOLD.get(cp, cp)


def fold_str(s: str) -> str:
    if _FOLD is None:
        _build()
    fd = _FOLD
    return "".join(chr(fd.get(ord(c), ord(c))) for c in s)


def ci_class(cp: int) -> tuple:
    """All code points case-equivalent to cp (including cp), sorted."""
    if _FOLD is None:
        _build()
    f = _FOLD.get(cp, cp)
    cls = _INV.get(f)
    if cls is None:
        return (cp,)
    return cls


def unicode_version() -> str:
    return unicodedata.unidata_version
