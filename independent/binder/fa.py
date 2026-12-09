"""Finite automata over Unicode code-point intervals (independent implementation).

Nothing here comes from RuleProof. The design:

* A *charset* is a tuple of disjoint, sorted, inclusive code-point intervals ((lo, hi), ...).
* An :class:`NFA` has character edges labelled by charsets and epsilon edges.
* A :class:`Partition` splits [0, 0x10FFFF] into *symbols*: maximal sets of code points that no
  registered charset distinguishes. Every registered charset is a union of symbols, so an NFA
  whose labels are registered becomes an automaton over the finite alphabet of symbols without
  changing its character-level language.
* A :class:`DFA` is complete and dense over the symbols of one partition. Boolean operations are
  product constructions followed by Moore minimisation.
"""

from __future__ import annotations

import bisect
from collections import deque

MAXCP = 0x10FFFF
ANY: tuple = ((0, MAXCP),)


# --------------------------------------------------------------------------- charsets

def cs_norm(ivs) -> tuple:
    """Sort and merge intervals (adjacent intervals are merged)."""
    out = []
    for lo, hi in sorted(ivs):
        if lo > hi:
            continue
        if out and lo <= out[-1][1] + 1:
            if hi > out[-1][1]:
                out[-1] = (out[-1][0], hi)
        else:
            out.append((lo, hi))
    return tuple(out)


def cs_of_cps(cps) -> tuple:
    return cs_norm((c, c) for c in cps)


def cs_union(*sets) -> tuple:
    return cs_norm(iv for s in sets for iv in s)


def cs_complement(s) -> tuple:
    out, nxt = [], 0
    for lo, hi in cs_norm(s):
        if lo > nxt:
            out.append((nxt, lo - 1))
        nxt = hi + 1
    if nxt <= MAXCP:
        out.append((nxt, MAXCP))
    return tuple(out)


def cs_intersect(a, b) -> tuple:
    return cs_complement(cs_union(cs_complement(a), cs_complement(b)))


def cs_contains(s, c) -> bool:
    return any(lo <= c <= hi for lo, hi in s)


# --------------------------------------------------------------------------- NFA

class NFA:
    """NFA over charsets. States are 0..n-1."""

    def __init__(self):
        self.n = 0
        self.edges: list[list] = []   # per state: list of (charset, dst)
        self.eps: list[list] = []     # per state: list of dst
        self.start = 0
        self.finals: set[int] = set()

    def add(self) -> int:
        self.edges.append([])
        self.eps.append([])
        self.n += 1
        return self.n - 1

    def edge(self, a, cs, b):
        cs = cs_norm(cs)
        if cs:
            self.edges[a].append((cs, b))

    def epsilon(self, a, b):
        self.eps[a].append(b)

    def labels(self):
        return {cs for es in self.edges for cs, _ in es}

    def closure(self, states):
        seen = set(states)
        stack = list(states)
        while stack:
            q = stack.pop()
            for r in self.eps[q]:
                if r not in seen:
                    seen.add(r)
                    stack.append(r)
        return frozenset(seen)


def nfa_word(charsets) -> NFA:
    """NFA accepting exactly the sequences c1..ck with ci in charsets[i]."""
    a = NFA()
    q = a.add()
    a.start = q
    for cs in charsets:
        r = a.add()
        a.edge(q, cs, r)
        q = r
    a.finals = {q}
    return a


# --------------------------------------------------------------------------- partition

class Partition:
    """Common refinement of a family of charsets (and optionally a class table)."""

    def __init__(self, charsets, class_table=None):
        charsets = [cs_norm(c) for c in charsets]
        charsets = sorted({c for c in charsets if c and c != ANY})
        bounds = {0, MAXCP + 1}
        for cs in charsets:
            for lo, hi in cs:
                bounds.add(lo)
                bounds.add(hi + 1)
        if class_table is not None:
            for lo, hi, _k in class_table:
                bounds.add(lo)
                bounds.add(hi + 1)
        self.bounds = sorted(bounds)              # elementary interval i = [b[i], b[i+1]-1]
        m = len(self.bounds) - 1
        sig = [[] for _ in range(m)]
        for sid, cs in enumerate(charsets):
            for lo, hi in cs:
                i = bisect.bisect_left(self.bounds, lo)
                j = bisect.bisect_left(self.bounds, hi + 1)
                for k in range(i, j):
                    sig[k].append(sid)
        if class_table is not None:
            ct = sorted((lo, hi, k) for lo, hi, k in class_table)
            los = [x[0] for x in ct]
            for e in range(m):
                p = bisect.bisect_right(los, self.bounds[e]) - 1
                sig[e].append(("class", ct[p][2]))
        key2sym: dict = {}
        self.elem_sym = []
        self.sym_ivs: list[list] = []
        for e in range(m):
            key = tuple(sig[e])
            s = key2sym.get(key)
            if s is None:
                s = key2sym[key] = len(self.sym_ivs)
                self.sym_ivs.append([])
            self.elem_sym.append(s)
            self.sym_ivs[s].append((self.bounds[e], self.bounds[e + 1] - 1))
        self.size = len(self.sym_ivs)
        self._cache: dict = {}

    def sym_of_cp(self, c: int) -> int:
        return self.elem_sym[bisect.bisect_right(self.bounds, c) - 1]

    def syms(self, cs) -> frozenset:
        """The symbols whose union is the charset cs (cs must be a union of symbols)."""
        cs = cs_norm(cs)
        r = self._cache.get(cs)
        if r is not None:
            return r
        out = set()
        for lo, hi in cs:
            i = bisect.bisect_left(self.bounds, lo)
            j = bisect.bisect_left(self.bounds, hi + 1)
            if i >= len(self.bounds) - 1 or self.bounds[i] != lo or self.bounds[j] != hi + 1:
                raise ValueError("charset is not registered in this partition")
            for k in range(i, j):
                out.add(self.elem_sym[k])
        r = frozenset(out)
        for s in r:   # a registered charset is a union of whole symbols
            for lo, hi in self.sym_ivs[s]:
                if not all(cs_contains(cs, x) for x in (lo, hi)):
                    raise ValueError("charset splits a symbol")
        self._cache[cs] = r
        return r

    def rep(self, s: int, prefer=None) -> int:
        """A representative code point of symbol s (the least one, or the least in prefer)."""
        if prefer is not None:
            for lo, hi in self.sym_ivs[s]:
                x = cs_intersect(((lo, hi),), prefer)
                if x:
                    return x[0][0]
        return self.sym_ivs[s][0][0]


# --------------------------------------------------------------------------- DFA

class DFA:
    """Complete DFA over the symbols 0..k-1 of a partition."""

    def __init__(self, k, trans, accept, start=0):
        self.k = k
        self.trans = trans      # list of lists of length k
        self.accept = accept    # list of bool
        self.start = start

    @property
    def n(self):
        return len(self.trans)


def determinize(nfa: NFA, part: Partition, limit=200000) -> DFA:
    k = part.size
    lab = {cs: part.syms(cs) for cs in nfa.labels()}
    start = nfa.closure([nfa.start])
    index = {start: 0}
    order = [start]
    trans = []
    i = 0
    while i < len(order):
        S = order[i]
        i += 1
        buckets: dict = {}
        for q in S:
            for cs, r in nfa.edges[q]:
                for a in lab[cs]:
                    buckets.setdefault(a, set()).add(r)
        row = [None] * k
        cache: dict = {}
        for a in range(k):
            tgt = buckets.get(a)
            key = frozenset(tgt) if tgt else frozenset()
            T = cache.get(key)
            if T is None:
                T = nfa.closure(key) if key else frozenset()
                cache[key] = T
            j = index.get(T)
            if j is None:
                j = index[T] = len(order)
                order.append(T)
                if len(order) > limit:
                    raise MemoryError("DFA state limit exceeded")
            row[a] = j
        trans.append(row)
    accept = [bool(S & nfa.finals) for S in order]
    return minimize(DFA(k, trans, accept, 0))


def minimize(d: DFA) -> DFA:
    """Hopcroft minimisation restricted to reachable states."""
    seen = {d.start}
    order = [d.start]
    for q in order:
        for r in d.trans[q]:
            if r not in seen:
                seen.add(r)
                order.append(r)
    idx = {q: i for i, q in enumerate(order)}
    trans = [[idx[r] for r in d.trans[q]] for q in order]
    acc = [d.accept[q] for q in order]
    block_of = hopcroft(len(order), d.k, trans, acc)
    # quotient, renumbered in BFS order from the start state
    rep = {}
    for q in range(len(order)):
        rep.setdefault(block_of[q], q)
    ren = {block_of[0]: 0}
    order2 = [block_of[0]]
    out_t = []
    i = 0
    while i < len(order2):
        b = order2[i]
        i += 1
        row = []
        for r in trans[rep[b]]:
            br = block_of[r]
            j = ren.get(br)
            if j is None:
                j = ren[br] = len(order2)
                order2.append(br)
            row.append(j)
        out_t.append(row)
    out_a = [acc[rep[b]] for b in order2]
    return DFA(d.k, out_t, out_a, 0)


def hopcroft(n, k, trans, acc):
    """Coarsest partition of the states of a complete DFA compatible with acceptance and the
    transitions (Hopcroft 1971). Returns the block index of every state."""
    fin = [q for q in range(n) if acc[q]]
    non = [q for q in range(n) if not acc[q]]
    blocks = [set(b) for b in (fin, non) if b]
    block_of = [0] * n
    for i, b in enumerate(blocks):
        for q in b:
            block_of[q] = i
    if len(blocks) < 2:
        return block_of
    inv = [dict() for _ in range(k)]
    for q in range(n):
        row = trans[q]
        for a in range(k):
            inv[a].setdefault(row[a], []).append(q)
    small = 0 if len(blocks[0]) <= len(blocks[1]) else 1
    work = {(small, a) for a in range(k)}
    while work:
        b, a = work.pop()
        ia = inv[a]
        X = set()
        for r in blocks[b]:
            ps = ia.get(r)
            if ps:
                X.update(ps)
        if not X:
            continue
        touched: dict = {}
        for q in X:
            touched.setdefault(block_of[q], []).append(q)
        for y, qs in touched.items():
            if len(qs) == len(blocks[y]):
                continue
            new = set(qs)
            blocks[y] -= new
            nid = len(blocks)
            blocks.append(new)
            for q in new:
                block_of[q] = nid
            smaller_new = len(new) <= len(blocks[y])
            for c in range(k):
                if (y, c) in work:
                    work.add((nid, c))
                else:
                    work.add((nid, c) if smaller_new else (y, c))
    return block_of


def minimize_moore(d: DFA) -> DFA:
    """Reference Moore minimisation (used by the tests to cross-check Hopcroft)."""
    seen = {d.start}
    order = [d.start]
    for q in order:
        for r in d.trans[q]:
            if r not in seen:
                seen.add(r)
                order.append(r)
    idx = {q: i for i, q in enumerate(order)}
    trans = [[idx[r] for r in d.trans[q]] for q in order]
    acc = [d.accept[q] for q in order]
    n = len(order)
    block = [1 if a else 0 for a in acc]
    nb = len(set(block))
    while True:
        sigs: dict = {}
        newb = [0] * n
        for q in range(n):
            key = (block[q], tuple(map(block.__getitem__, trans[q])))
            newb[q] = sigs.setdefault(key, len(sigs))
        block = newb
        if len(sigs) == nb:
            break
        nb = len(sigs)
    return len(set(block))


def const_dfa(k, value: bool) -> DFA:
    return DFA(k, [[0] * k], [value], 0)


def complement(d: DFA) -> DFA:
    return DFA(d.k, [list(r) for r in d.trans], [not a for a in d.accept], d.start)


def product(d1: DFA, d2: DFA, op) -> DFA:
    assert d1.k == d2.k
    k = d1.k
    start = (d1.start, d2.start)
    index = {start: 0}
    order = [start]
    trans = []
    i = 0
    while i < len(order):
        p, q = order[i]
        i += 1
        row = []
        for t in zip(d1.trans[p], d2.trans[q]):
            j = index.get(t)
            if j is None:
                j = index[t] = len(order)
                order.append(t)
            row.append(j)
        trans.append(row)
    acc = [op(d1.accept[p], d2.accept[q]) for p, q in order]
    return minimize(DFA(k, trans, acc, 0))


def d_and(a, b):
    return product(a, b, lambda x, y: x and y)


def d_or(a, b):
    return product(a, b, lambda x, y: x or y)


def is_universal(d: DFA) -> bool:
    return d.n == 1 and d.accept[0]


def is_empty(d: DFA) -> bool:
    return d.n == 1 and not d.accept[0]


def shortest_accepted(dfas, pred, k):
    """BFS over the product of DFAs (same alphabet). Returns the shortest symbol word reaching a
    product state whose accept-vector satisfies pred, or None."""
    start = tuple(d.start for d in dfas)
    parent = {start: None}
    dq = deque([start])
    while dq:
        st = dq.popleft()
        if pred(tuple(d.accept[q] for d, q in zip(dfas, st))):
            word = []
            while parent[st] is not None:
                prev, a = parent[st]
                word.append(a)
                st = prev
            return word[::-1]
        for a in range(k):
            nx = tuple(d.trans[q][a] for d, q in zip(dfas, st))
            if nx not in parent:
                parent[nx] = (st, a)
                dq.append(nx)
    return None
