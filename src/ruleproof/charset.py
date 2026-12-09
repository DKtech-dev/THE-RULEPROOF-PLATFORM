"""Interval-based character sets over the full Unicode code-point range.

A CharSet is an immutable, normalised tuple of inclusive (lo, hi) code-point intervals.
All automata transitions are labelled with CharSets, so the alphabet is effectively finite:
the solver only ever needs one representative character per *elementary interval* induced
by the boundaries of the CharSets that occur in a query (see `elementary_reps`).
"""
from __future__ import annotations
from functools import lru_cache

MAXCP = 0x10FFFF


class CharSet:
    __slots__ = ("iv",)

    def __init__(self, intervals=()):
        self.iv = _normalise(intervals)

    # constructors ---------------------------------------------------------
    @staticmethod
    def of(chars: str) -> "CharSet":
        return CharSet((ord(c), ord(c)) for c in chars)

    @staticmethod
    def rng(lo: str, hi: str) -> "CharSet":
        return CharSet([(ord(lo), ord(hi))])

    @staticmethod
    def any() -> "CharSet":
        return CharSet([(0, MAXCP)])

    # algebra --------------------------------------------------------------
    def union(self, other: "CharSet") -> "CharSet":
        return CharSet(self.iv + other.iv)

    def complement(self) -> "CharSet":
        out, prev = [], 0
        for lo, hi in self.iv:
            if lo > prev:
                out.append((prev, lo - 1))
            prev = hi + 1
        if prev <= MAXCP:
            out.append((prev, MAXCP))
        return CharSet(out)

    def __contains__(self, c: str) -> bool:
        o = ord(c)
        # intervals are few; linear scan is fine and branch-predictable
        for lo, hi in self.iv:
            if o < lo:
                return False
            if o <= hi:
                return True
        return False

    def is_empty(self) -> bool:
        return not self.iv

    def casefold_closure(self, ascii_only: bool = False) -> "CharSet":
        """Close the set under the reference's single-code-point equivalence relation."""
        extra = []
        if ascii_only:
            for c in "abcdefghijklmnopqrstuvwxyz":
                upper = c.upper()
                if (c in self) != (upper in self):
                    extra.append((ord(upper if c in self else c),) * 2)
        else:
            canonical, groups = _unicode_folds()
            for lo, hi in self.iv:
                for point in range(lo, hi + 1):
                    for member in groups.get(canonical.get(point, point), ()):
                        extra.append((member, member))
        return CharSet(self.iv + tuple(extra)) if extra else self

    def __eq__(self, other):
        return isinstance(other, CharSet) and self.iv == other.iv

    def __hash__(self):
        return hash(self.iv)

    def __repr__(self):
        parts = []
        for lo, hi in self.iv[:6]:
            parts.append(repr(chr(lo)) if lo == hi else f"{chr(lo)!r}-{chr(hi)!r}")
        return "CharSet(" + ",".join(parts) + (",..." if len(self.iv) > 6 else "") + ")"


def _normalise(intervals):
    ivs = sorted((int(a), int(b)) for a, b in intervals if a <= b)
    out = []
    for lo, hi in ivs:
        if out and lo <= out[-1][1] + 1:
            if hi > out[-1][1]:
                out[-1] = (out[-1][0], hi)
        else:
            out.append((lo, hi))
    return tuple(out)


@lru_cache(maxsize=1)
def _unicode_folds():
    canonical, groups = {}, {}
    for point in range(MAXCP + 1):
        char = chr(point)
        folded = char.casefold()
        if len(folded) != 1:
            folded = char.lower()
        if len(folded) == 1 and folded != char:
            key = ord(folded)
            canonical[point] = key
            groups.setdefault(key, [key]).append(point)
    return canonical, groups


_PREFERRED = "xaZ09_-. "


def elementary_reps(charsets) -> list:
    """One representative character for every elementary interval of the partition induced
    by the given CharSets (plus the part of the alphabet outside all of them).
    Every two characters in the same elementary interval belong to exactly the same CharSets,
    so exploring only the representatives is EXACT for emptiness and witness search."""
    cuts = {0, MAXCP + 1}
    for cs in charsets:
        for lo, hi in cs.iv:
            cuts.add(lo)
            cuts.add(hi + 1)
    pts = sorted(cuts)
    reps = []
    for a, b in zip(pts, pts[1:]):
        lo, hi = a, b - 1
        rep = None
        # prefer a readable printable-ASCII representative inside the elementary interval
        for p in _PREFERRED:
            if lo <= ord(p) <= hi:
                rep = p
                break
        if rep is None:
            if lo <= 0x7E and hi >= 0x21:
                rep = chr(max(lo, 0x21))
            elif 0xD800 <= lo <= 0xDFFF and hi > 0xDFFF:
                rep = chr(0xE000)      # avoid lone surrogates when the interval allows it
            else:
                rep = chr(lo)
        reps.append(rep)
    # explore readable characters first (shortest witness is still guaranteed by BFS depth).
    # Outside ASCII, prefer a character that is its own case fold (μ U+03BC before the micro
    # sign µ U+00B5, which folds to it): backends with simple lower-casing match the former too.
    canonical, _ = _unicode_folds()

    def rank(c):
        if c.islower() and c.isascii():
            return (0, 0, c)
        if c.isdigit() and c.isascii():
            return (1, 0, c)
        if c.isascii() and c.isprintable():
            return (2, 0, c)
        return (3, 0 if ord(c) not in canonical and c.isprintable() else 1, c)
    reps.sort(key=rank)
    return reps
