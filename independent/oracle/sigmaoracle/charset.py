"""Sets of code points as normalised tuples of inclusive (lo, hi) intervals."""

MAX_CP = 0x10FFFF


def norm(ivs):
    ivs = sorted((lo, hi) for lo, hi in ivs if lo <= hi)
    out = []
    for lo, hi in ivs:
        if out and lo <= out[-1][1] + 1:
            if hi > out[-1][1]:
                out[-1] = (out[-1][0], hi)
        else:
            out.append((lo, hi))
    return tuple(out)


def from_cps(cps):
    return norm((c, c) for c in cps)


def union(*sets):
    ivs = []
    for s in sets:
        ivs.extend(s)
    return norm(ivs)


def complement(s):
    out = []
    prev = 0
    for lo, hi in s:
        if lo > prev:
            out.append((prev, lo - 1))
        prev = hi + 1
    if prev <= MAX_CP:
        out.append((prev, MAX_CP))
    return tuple(out)


def intersect(a, b):
    return complement(union(complement(a), complement(b)))


def contains(s, cp):
    for lo, hi in s:
        if lo <= cp <= hi:
            return True
        if cp < lo:
            return False
    return False


def clip(s, maxcp):
    return tuple((lo, min(hi, maxcp)) for lo, hi in s if lo <= maxcp)


def members(s):
    for lo, hi in s:
        yield from range(lo, hi + 1)


def size(s):
    return sum(hi - lo + 1 for lo, hi in s)


ALL = ((0, MAX_CP),)
EMPTY = ()
